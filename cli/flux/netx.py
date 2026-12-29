"""Jaringan lanjutan: flux mirror, flux net dns|path|bench, dan target cek khas Indonesia."""
import json
import os
import random
import re
import shutil
import socket
import struct
import subprocess
import time
import urllib.request

from .i18n import T

# Mirror Ubuntu di Indonesia yang terverifikasi menyajikan noble (diperiksa 2026-12-29).
# `flux mirror` tetap memverifikasi isi Release setiap kali: domain mirror bisa mati atau berpindah tangan.
MIRRORS_ID = [
    ("http://id.archive.ubuntu.com/ubuntu", "Ubuntu ID (official)"),
    ("http://kartolo.sby.datautama.net.id/ubuntu", "Datautama, Surabaya"),
    ("https://buaya.klas.or.id/ubuntu", "KLAS, Yogyakarta"),
    ("http://mirror.nevacloud.com/ubuntu/ubuntu-archive", "Nevacloud"),
    ("http://mirror.unair.ac.id/ubuntu", "Universitas Airlangga"),
    ("http://suro.ubaya.ac.id/ubuntu", "Universitas Surabaya"),
    ("http://mirror.poliwangi.ac.id/ubuntu", "Politeknik Negeri Banyuwangi"),
    ("https://mirror.unej.ac.id/ubuntu", "Universitas Jember"),
    ("http://mr.heru.id/ubuntu", "mr.heru.id"),
    ("http://archive.ubuntu.com/ubuntu", "Ubuntu global (fallback)"),
]
SECURITY_URI = "http://security.ubuntu.com/ubuntu"

# `flux net check --id`: titik acuan jaringan Indonesia (TCP saja; tidak mengunduh apa pun)
TARGETS_ID = [
    ("id.archive.ubuntu.com", 80, ("mirror Ubuntu Indonesia", "Indonesian Ubuntu mirror")),
    ("kartolo.sby.datautama.net.id", 80, ("mirror Surabaya", "Surabaya mirror")),
    ("www.detik.com", 443, ("media nasional", "national media")),
    ("www.kompas.com", 443, ("media nasional", "national media")),
    ("www.telkom.co.id", 443, ("Telkom Indonesia", "Telkom Indonesia")),
    ("www.bca.co.id", 443, ("perbankan", "banking")),
]

PUBLIC_RESOLVERS = [("1.1.1.1", "Cloudflare"), ("8.8.8.8", "Google"), ("9.9.9.9", "Quad9")]


# ---------- mirror ----------

def probe_mirror(uri, codename="noble", timeout=6, size=65536):
    """Unduh awal berkas Release. Valid hanya bila isinya benar-benar Release Ubuntu untuk `codename`."""
    url = f"{uri.rstrip('/')}/dists/{codename}/Release"
    req = urllib.request.Request(url, headers={"Range": f"bytes=0-{size - 1}", "User-Agent": "flux-mirror"})
    t = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            first = time.monotonic() - t
            data = r.read(size)
            total = time.monotonic() - t
            final = r.geturl()
    except Exception as e:  # noqa: BLE001 - jaringan bisa gagal dengan banyak cara
        return {"uri": uri, "ok": False, "error": str(getattr(e, "reason", e))[:80]}
    text = data[:2048].decode("utf-8", "replace")
    ok = bool(re.search(rf"^Codename: {codename}$", text, re.M)) and "Origin: Ubuntu" in text
    res = {"uri": uri, "ok": ok, "ms": round(first * 1000), "kbps": round(len(data) / 1024 / max(total, 1e-3)),
           "final_url": final}
    if not ok:
        res["error"] = T("isi bukan Release Ubuntu (domain parkir / dialihkan?)", "content is not an Ubuntu Release file (parked/redirected domain?)")
    return res


def rank_mirrors(results):
    ok = [r for r in results if r["ok"]]
    # Utamakan throughput, lalu latensi
    return sorted(ok, key=lambda r: (-r["kbps"], r["ms"]))


def current_codename():
    try:
        with open("/etc/os-release") as f:
            m = re.search(r"^(?:UBUNTU_CODENAME|VERSION_CODENAME)=(\w+)", f.read(), re.M)
            return m.group(1) if m else "noble"
    except OSError:
        return "noble"


def ubuntu_sources(uri, codename):
    return (f"# Dibuat oleh `flux mirror`. Kembalikan: sudo flux undo <id> (lihat flux history)\n"
            f"Types: deb\nURIs: {uri}\nSuites: {codename} {codename}-updates {codename}-backports\n"
            f"Components: main restricted universe multiverse\n"
            f"Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n\n"
            f"Types: deb\nURIs: {SECURITY_URI}\nSuites: {codename}-security\n"
            f"Components: main restricted universe multiverse\n"
            f"Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n")


def current_mirror(path="/etc/apt/sources.list.d/ubuntu.sources"):
    try:
        with open(path) as f:
            m = re.search(r"^URIs:\s*(\S+)", f.read(), re.M)
            return m.group(1) if m else None
    except OSError:
        return None


# ---------- DNS ----------

def build_query(name, qtype=1, qid=None):
    qid = qid if qid is not None else random.randint(0, 0xFFFF)
    header = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0)
    q = b"".join(bytes([len(p)]) + p.encode("idna") for p in name.rstrip(".").split(".")) + b"\0"
    return qid, header + q + struct.pack(">HH", qtype, 1)


def parse_response(data, qid):
    """Return (rcode, jumlah jawaban). ValueError bila bukan jawaban untuk query ini."""
    if len(data) < 12:
        raise ValueError("jawaban terlalu pendek")
    rid, flags, _, an, _, _ = struct.unpack(">HHHHHH", data[:12])
    if rid != qid or not flags & 0x8000:
        raise ValueError("id jawaban tidak cocok")
    return flags & 0x000F, an


RCODES = {0: "OK", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}


def dns_query(server, name, timeout=2.0):
    qid, pkt = build_query(name)
    family = socket.AF_INET6 if ":" in server else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        t = time.monotonic()
        try:
            s.sendto(pkt, (server, 53))
            data, _ = s.recvfrom(4096)
        except OSError as e:
            return {"server": server, "ok": False, "error": str(e) or "timeout"}
        ms = round((time.monotonic() - t) * 1000, 1)
    try:
        rcode, an = parse_response(data, qid)
    except ValueError as e:
        return {"server": server, "ok": False, "error": str(e)}
    return {"server": server, "ok": rcode == 0 and an > 0, "ms": ms, "rcode": RCODES.get(rcode, str(rcode)),
            "answers": an}


def system_resolvers(path="/etc/resolv.conf"):
    out = []
    try:
        with open(path) as f:
            for line in f:
                m = re.match(r"\s*nameserver\s+(\S+)", line)
                if m:
                    out.append(m.group(1))
    except OSError:
        pass
    # systemd-resolved: 127.0.0.53 hanya stub; tampilkan juga server upstream bila ada
    up = "/run/systemd/resolve/resolv.conf"
    if "127.0.0.53" in out and os.path.exists(up):
        for s in system_resolvers(up):
            if s not in out:
                out.append(s)
    return out


# ---------- path & bench ----------

def path_report(host, count=5):
    if shutil.which("mtr"):
        r = subprocess.run(["mtr", "-r", "-n", "-c", str(count), "-j", host], capture_output=True, text=True,
                           timeout=60 + count * 5)
        if r.returncode == 0 and r.stdout.strip().startswith("{"):
            hubs = json.loads(r.stdout)["report"].get("hubs", [])
            return [{"hop": h.get("count"), "host": h.get("host"), "loss": h.get("Loss%"),
                     "avg_ms": h.get("Avg"), "worst_ms": h.get("Wrst")} for h in hubs], None, True
        return None, (r.stderr or r.stdout).strip()[-300:] or T("mtr gagal", "mtr failed"), False
    if shutil.which("tracepath"):
        r = subprocess.run(["tracepath", "-n", host], capture_output=True, text=True, timeout=90)
        return None, r.stdout, r.returncode == 0
    return None, T("mtr/tracepath tidak terpasang (sudo apt install mtr-tiny)",
                   "mtr/tracepath not installed (sudo apt install mtr-tiny)"), False


def parse_iperf(js):
    d = json.loads(js)
    if "error" in d:
        raise ValueError(d["error"])
    end = d.get("end", {})
    sent = end.get("sum_sent", {}).get("bits_per_second")
    recv = end.get("sum_received", {}).get("bits_per_second")
    return {"sent_mbps": round(sent / 1e6, 1) if sent else None,
            "received_mbps": round(recv / 1e6, 1) if recv else None,
            "retransmits": end.get("sum_sent", {}).get("retransmits")}


def bench_iperf(host, seconds=5, reverse=False):
    if not shutil.which("iperf3"):
        raise ValueError(T("iperf3 tidak terpasang", "iperf3 is not installed"))
    cmd = ["iperf3", "-c", host, "-t", str(seconds), "-J"] + (["-R"] if reverse else [])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=seconds + 30)
    return parse_iperf(r.stdout or json.dumps({"error": T("iperf3 tidak memberi keluaran", "iperf3 produced no output")}))


def bench_http(url, max_bytes=50 * 1024 * 1024, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "flux-bench"})
    t = time.monotonic()
    n = 0
    with urllib.request.urlopen(req, timeout=timeout) as r:
        while n < max_bytes:
            chunk = r.read(65536)
            if not chunk:
                break
            n += len(chunk)
            if time.monotonic() - t > timeout:
                break
    secs = max(time.monotonic() - t, 1e-3)
    return {"bytes": n, "seconds": round(secs, 2), "mbps": round(n * 8 / secs / 1e6, 1)}

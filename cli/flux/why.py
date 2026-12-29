"""flux why - telusuri penyebab: port -> proses -> unit systemd -> paket -> firewall.

  flux why :5432 | 5432     siapa yang membuka port ini, sejak kapan, terbuka ke mana, firewall?
  flux why nginx            kenapa layanan ini jalan, siapa yang mengaktifkan, config mana
  flux why ram              siapa yang memakan RAM (dikelompokkan per layanan) dan apakah aman dimatikan
  flux why pid:1234         proses dengan PID ini

Hanya membaca. Data dihubungkan dari ss, /proc, systemd, dpkg, dan ufw.
"""
import os
import re
import shutil
import subprocess

from .i18n import T

# Layanan yang jangan dimatikan sembarangan (sistem tidak bisa login/boot/berjaringan dengan benar)
ESSENTIAL = {"systemd-journald", "systemd-logind", "systemd-udevd", "systemd-networkd", "systemd-resolved",
             "systemd-timesyncd", "dbus", "ssh", "sshd", "cron", "chrony", "polkit", "getty@tty1",
             "serial-getty@ttyS0", "zramswap", "earlyoom", "init.scope", "user@0"}
# Layanan yang biasanya aman dimatikan di server (dengan konsekuensi yang dijelaskan)
_HINTS = {
    "networkd-dispatcher": ("hanya menjalankan skrip saat status jaringan berubah",
                            "only runs scripts when the network state changes"),
    "unattended-upgrades": ("hanya pemasang update saat shutdown; update otomatis tetap lewat timer apt-daily-upgrade",
                            "only installs updates at shutdown; automatic updates still run via the apt-daily-upgrade timer"),
    "fail2ban": ("proteksi brute-force; alternatif hemat RAM: sudo ufw limit 22/tcp",
                 "brute-force protection; RAM-free alternative: sudo ufw limit 22/tcp"),
    "docker": ("bisa memakai socket activation: dockerd jalan saat `docker` pertama dipakai",
               "can use socket activation: dockerd starts on the first `docker` command"),
    "containerd": ("dibutuhkan docker; ikut mati bila docker memakai socket activation",
                   "needed by docker; stops too when docker uses socket activation"),
    "ModemManager": ("hanya untuk modem seluler", "only for cellular modems"),
    "multipathd": ("hanya untuk storage SAN multipath", "only for multipath SAN storage"),
    "snapd": ("tidak dipakai Fluxa OS", "not used by Fluxa OS"),
    "packagekit": ("tidak dibutuhkan di server CLI", "not needed on a CLI server"),
    "udisks2": ("automount disk; tidak dibutuhkan di server", "disk automount; not needed on servers"),
}


class _Hints(dict):
    """Petunjuk dalam bahasa aktif (dibaca saat dipakai, bukan saat impor)."""

    def get(self, key, default=None):
        v = _HINTS.get(key)
        return T(*v) if v else default

    def __contains__(self, key):
        return key in _HINTS


OPTIONAL_HINTS = _Hints()


def _run(cmd, timeout=8):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _read(path):
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return None


# ---------- parsing (murni, mudah diuji) ----------

def parse_ss_processes(text):
    """`ss -H -tulnp` -> [{proto, address, port, processes:[(nama,pid)]}]"""
    rows = []
    for line in text.splitlines():
        f = line.split()
        if len(f) < 5:
            continue
        addr, _, port = f[4].rpartition(":")
        procs = [(m.group(1), int(m.group(2))) for m in re.finditer(r'\("([^"]+)",pid=(\d+)', line)]
        rows.append({"proto": f[0], "address": addr or "*", "port": port, "processes": procs})
    return rows


def unit_from_cgroup(text):
    """/proc/<pid>/cgroup -> (unit, jenis). jenis: service|scope|user|None"""
    for line in (text or "").splitlines():
        path = line.rsplit(":", 1)[-1]
        parts = [p for p in path.split("/") if p]
        for p in reversed(parts):
            if p.endswith(".service"):
                if p.startswith("user@"):
                    return p[:-8], "user"
                return p[:-8], "service"
        for p in reversed(parts):
            if p.endswith(".scope"):
                return p[:-6], "scope"
    return None, None


def parse_systemctl_show(text):
    out = {}
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep:
            out[k] = v
    return out


def is_public(address):
    return address in ("0.0.0.0", "*", "[::]", "::")


def ufw_allows(port, rules_text):
    """Cari aturan ufw untuk port di /etc/ufw/user.rules (+ user6.rules). Return 'allow'|'limit'|'deny'|None."""
    if not rules_text:
        return None
    for m in re.finditer(r"^### tuple ### (\w+) (\w+) (\S+) ", rules_text, re.M):
        action, proto, dport = m.groups()
        ports = set()
        for part in dport.split(","):
            if ":" in part:
                a, b = part.split(":")
                if a.isdigit() and b.isdigit() and int(a) <= int(port) <= int(b):
                    ports.add(int(port))
            elif part.isdigit():
                ports.add(int(part))
        if int(port) in ports:
            return action
    return None


# ---------- pengumpulan ----------

def proc_info(pid):
    base = f"/proc/{pid}"
    cmdline = (_read(f"{base}/cmdline") or "").replace("\0", " ").strip()
    try:
        exe = os.readlink(f"{base}/exe")
    except OSError:
        exe = None
    status = _read(f"{base}/status") or ""
    rss = re.search(r"VmRSS:\s+(\d+)", status)
    uid = re.search(r"Uid:\s+(\d+)", status)
    user = None
    if uid:
        try:
            import pwd
            user = pwd.getpwuid(int(uid.group(1))).pw_name
        except (KeyError, ImportError):
            user = uid.group(1)
    unit, kind = unit_from_cgroup(_read(f"{base}/cgroup"))
    return {"pid": pid, "cmdline": cmdline, "exe": exe, "user": user,
            "rss_mb": round(int(rss.group(1)) / 1024, 1) if rss else None, "unit": unit, "unit_kind": kind}


def package_of(path):
    if not path or not shutil.which("dpkg-query"):
        return None
    for p in (path, os.path.realpath(path)):
        out = _run(["dpkg-query", "-S", p])
        if out:
            return out.split(":")[0].split(",")[0].strip()
        if p.startswith("/usr/"):          # usrmerge: dpkg mencatat /bin, /sbin, /lib
            out = _run(["dpkg-query", "-S", p[4:]])
            if out:
                return out.split(":")[0].split(",")[0].strip()
    return None


UNIT_PROPS = ["Id", "Description", "LoadState", "ActiveState", "SubState", "UnitFileState", "FragmentPath",
              "DropInPaths", "ActiveEnterTimestamp", "MainPID", "MemoryCurrent", "TriggeredBy", "WantedBy",
              "ExecStart", "NRestarts", "User"]


def unit_info(name):
    if not shutil.which("systemctl"):
        return None
    unit = name if "." in name else name + ".service"
    d = parse_systemctl_show(_run(["systemctl", "show", unit, "--no-pager", "-p", ",".join(UNIT_PROPS)]))
    if not d or d.get("LoadState") == "not-found":
        return None
    mem = d.get("MemoryCurrent", "")
    d["memory_mb"] = round(int(mem) / 1048576, 1) if mem.isdigit() else None
    exe = re.search(r"path=(\S+)", d.get("ExecStart", ""))
    d["exec"] = exe.group(1) if exe else None
    d["package"] = package_of(d.get("FragmentPath")) or package_of(d["exec"])
    return d


def firewall_state():
    conf = _read("/etc/ufw/ufw.conf")
    if conf is None:
        return "tidak terpasang", None
    active = bool(re.search(r"^ENABLED=yes", conf, re.M))
    rules = (_read("/etc/ufw/user.rules") or "") + (_read("/etc/ufw/user6.rules") or "")
    readable = os.access("/etc/ufw/user.rules", os.R_OK)
    return ("aktif" if active else "tidak aktif"), (rules if readable else None)


def why_port(port):
    out = _run(["ss", "-H", "-tulnp"]) if shutil.which("ss") else ""
    rows = [r for r in parse_ss_processes(out) if r["port"] == str(port)]
    fw, rules = firewall_state()
    result = {"port": int(port), "listening": bool(rows), "sockets": [], "firewall": fw, "firewall_rule": None,
              "need_root": False}
    for r in rows:
        procs = []
        for name, pid in r["processes"]:
            info = proc_info(pid)
            info["name"] = name
            info["package"] = package_of(info["exe"])
            if info["unit"] and info["unit_kind"] == "service":
                u = unit_info(info["unit"])
                if u:
                    info["since"] = u.get("ActiveEnterTimestamp")
                    info["enabled"] = u.get("UnitFileState")
                    info["triggered_by"] = u.get("TriggeredBy")
            procs.append(info)
        if not r["processes"] and os.geteuid() != 0:
            result["need_root"] = True
        result["sockets"].append({"proto": r["proto"], "address": r["address"], "public": is_public(r["address"]),
                                  "processes": procs})
    if rules is not None:
        result["firewall_rule"] = ufw_allows(port, rules)
    elif fw == "aktif":
        result["need_root"] = True
    return result


def why_service(name):
    u = unit_info(name)
    if not u:
        return None
    pid = u.get("MainPID", "0")
    ports = []
    if pid.isdigit() and pid != "0" and shutil.which("ss"):
        for r in parse_ss_processes(_run(["ss", "-H", "-tulnp"])):
            if any(p == int(pid) for _, p in r["processes"]):
                ports.append(f"{r['proto']} {r['address']}:{r['port']}")
    u["ports"] = sorted(set(ports))
    u["essential"] = u["Id"].removesuffix(".service") in ESSENTIAL
    u["hint"] = OPTIONAL_HINTS.get(u["Id"].removesuffix(".service"))
    return u


def why_ram(top=10):
    """RAM per unit systemd (cgroup), fallback per proses."""
    groups = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        info = proc_info(int(d))
        if info["rss_mb"] is None:
            continue
        key = info["unit"] or (info["exe"] or info["cmdline"].split(" ")[0] or f"pid {d}")
        g = groups.setdefault(key, {"name": key, "kind": info["unit_kind"], "rss_mb": 0.0, "procs": 0})
        g["rss_mb"] = round(g["rss_mb"] + info["rss_mb"], 1)
        g["procs"] += 1
    rows = sorted(groups.values(), key=lambda g: g["rss_mb"], reverse=True)[:top]
    for g in rows:
        base = g["name"].split(".")[0]
        if g["kind"] == "service":
            g["verdict"] = "penting" if base in ESSENTIAL else ("bisa dimatikan" if base in OPTIONAL_HINTS else "periksa")
            g["hint"] = OPTIONAL_HINTS.get(base, "")
        else:
            g["verdict"], g["hint"] = "-", (T("sesi login", "login session") if g["kind"] in ("scope", "user") else "")
    return rows


def resolve(target):
    t = target.strip()
    if t.lower() in ("ram", "memory", "memori", "mem"):
        return "ram", None
    m = re.fullmatch(r"pid[:=]?(\d+)", t.lower())
    if m:
        return "pid", int(m.group(1))
    m = re.fullmatch(r":?(\d{1,5})", t)
    if m and 0 < int(m.group(1)) < 65536:
        return "port", int(m.group(1))
    return "service", t

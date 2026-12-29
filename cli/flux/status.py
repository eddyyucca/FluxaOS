"""flux / flux status - kartu kesehatan server dalam satu layar.

Menggabungkan: keamanan (flux audit), jejak (flux perf), jaringan (DNS + gateway), disk,
dan perubahan terbaru (flux history). Hanya membaca; selesai dalam beberapa detik.
"""
import datetime as dt
import os
import shutil
import socket
import struct
import subprocess
import time

from . import audit, history, netx, perf
from .i18n import T

DNS_TEST_NAME = "archive.ubuntu.com"


def default_gateway(route_text):
    """/proc/net/route -> IP gateway default atau None."""
    for line in route_text.splitlines()[1:]:
        f = line.split()
        if len(f) >= 3 and f[1] == "00000000" and f[2] != "00000000":
            return socket.inet_ntoa(struct.pack("<L", int(f[2], 16)))
    return None


def ping_ms(host, timeout=1):
    if not shutil.which("ping"):
        return None
    try:
        r = subprocess.run(["ping", "-n", "-c", "1", "-W", str(timeout), host], capture_output=True, text=True,
                           timeout=timeout + 2)
    except (OSError, subprocess.SubprocessError):
        return None
    import re
    m = re.search(r"time[=<]([\d.]+)", r.stdout)
    return float(m.group(1)) if r.returncode == 0 and m else None


def network():
    res = {"dns_ok": False, "dns_ms": None, "resolver": None, "gateway": None, "gateway_ms": None}
    resolvers = netx.system_resolvers()
    if resolvers:
        q = netx.dns_query(resolvers[0], DNS_TEST_NAME, timeout=2)
        res.update(resolver=resolvers[0], dns_ok=q["ok"], dns_ms=q.get("ms"))
    else:
        t = time.monotonic()
        try:
            socket.getaddrinfo(DNS_TEST_NAME, 443)
            res.update(dns_ok=True, dns_ms=round((time.monotonic() - t) * 1000, 1))
        except OSError:
            pass
    try:
        with open("/proc/net/route") as f:
            res["gateway"] = default_gateway(f.read())
    except OSError:
        pass
    if res["gateway"]:
        res["gateway_ms"] = ping_ms(res["gateway"])
    return res


def footprint_score(mem, services):
    """100 bila di bawah target; turun linear sampai 0 pada 3x target."""
    parts = []
    if mem:
        r = mem["used_mb"] / perf.TARGET_IDLE_RAM_MB
        parts.append(100 if r <= 1 else max(0, round(100 - (r - 1) * 50)))
    if services is not None:
        r = services / perf.TARGET_SERVICES
        parts.append(100 if r <= 1 else max(0, round(100 - (r - 1) * 50)))
    return round(sum(parts) / len(parts)) if parts else None


def collect():
    checks = audit.run_checks()
    sec, grade = audit.score(checks)
    advice = sum(1 for c in checks if c.status in (audit.WARN, audit.FAIL))
    p = perf.collect()
    foot = footprint_score(p["memory"], p["running_services"])
    net = network()
    net_score = 100 if net["dns_ok"] and (net["gateway"] is None or net["gateway_ms"] is not None) else \
        50 if net["dns_ok"] or net["gateway_ms"] is not None else 0
    total, used, _ = shutil.disk_usage("/")
    disk_pct = round(100 * used / total) if total else 0
    disk_score = 100 if disk_pct < 80 else 60 if disk_pct < 90 else 20
    since = (dt.datetime.now() - dt.timedelta(days=1))
    try:
        changes = [e for e in history.timeline(since) if e["kind"] in ("etc", "apt")]
    except history.HistoryError:
        changes = []
    scores = [(sec, 0.4), (foot, 0.2), (net_score, 0.25), (disk_score, 0.15)]
    known = [(s, w) for s, w in scores if s is not None]
    overall = round(sum(s * w for s, w in known) / sum(w for _, w in known)) if known else 0
    return {
        "hostname": socket.gethostname(), "overall": overall,
        "security": {"score": sec, "grade": grade, "advice": advice},
        "footprint": {"score": foot, "ram_used_mb": (p["memory"] or {}).get("used_mb"),
                      "services": p["running_services"], "boot_seconds": p["boot_seconds"]},
        "network": dict(net, score=net_score),
        "disk": {"used_percent": disk_pct, "score": disk_score},
        "changes_24h": len(changes), "history_enabled": history.initialized(),
        "reboot_required": os.path.exists("/var/run/reboot-required"),
    }


def verdict(score):
    if score >= 85:
        return T("Sehat", "Healthy"), "green"
    if score >= 65:
        return T("Perlu perhatian", "Needs attention"), "yellow"
    return T("Bermasalah", "Unhealthy"), "red"


CACHE = "/run/flux/status.json"


def save(d, path=CACHE):
    """Cache untuk MOTD (dibaca saat login SSH tanpa menjalankan pemeriksaan)."""
    import json
    os.makedirs(os.path.dirname(path), exist_ok=True)
    d = dict(d, saved_at=int(time.time()))
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)

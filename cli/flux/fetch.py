"""flux fetch - ringkasan sistem ala neofetch: shuriken Fluxa di kiri, detail di kanan.

Tanpa dependensi dan cepat (< 0,2 detik): hanya membaca /proc, /sys, /etc dan cache status.
"""
import json
import os
import platform
import pwd
import re
import shutil
import socket

from . import DOWNLOAD, SITE, VENDOR, __version__, ui
from .i18n import T

UBUNTU = {"noble": "24.04 LTS", "jammy": "22.04 LTS", "oracular": "24.10", "plucky": "25.04"}


def _read(path):
    try:
        with open(path, errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def os_release(text=None):
    text = _read("/etc/os-release") if text is None else text
    d = {}
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep:
            d[k] = v.strip().strip('"')
    return d


def uptime():
    try:
        s = int(float(_read("/proc/uptime").split()[0]))
    except (ValueError, IndexError):
        return None
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    return " ".join(p for p in (f"{d} {T('hari', 'days')}" if d else "", f"{h} {T('jam', 'h')}" if h else "",
                                f"{rem // 60} {T('menit', 'min')}") if p)


def package_count(status_path="/var/lib/dpkg/status"):
    text = _read(status_path)
    n = len(re.findall(r"^Status: install ok installed$", text, re.M))
    return n or None


def cpu():
    info = _read("/proc/cpuinfo")
    m = re.search(r"^model name\s*:\s*(.+)$", info, re.M)
    name = re.sub(r"\s+", " ", m.group(1)) if m else platform.processor() or platform.machine()
    name = re.sub(r"\((R|TM)\)|CPU |@.*$", "", name).strip()
    return f"{name} ({os.cpu_count()} core{'' if T('id', 'en') == 'id' else 's'})"


def memory():
    info = dict(re.findall(r"^(\w+):\s+(\d+)", _read("/proc/meminfo"), re.M))
    if "MemTotal" not in info:
        return None
    total = int(info["MemTotal"]) // 1024
    used = total - int(info.get("MemAvailable", info.get("MemFree", 0))) // 1024
    return used, total


def shell():
    sh = os.environ.get("SHELL") or pwd.getpwuid(os.getuid()).pw_shell
    name = os.path.basename(sh or "")
    ver = ""
    if name == "zsh" and os.environ.get("ZSH_VERSION"):
        ver = os.environ["ZSH_VERSION"]
    elif name == "bash" and os.environ.get("BASH_VERSION"):
        ver = os.environ["BASH_VERSION"].split("(")[0]
    return f"{name} {ver}".strip() or "-"


def terminal():
    if os.environ.get("TMUX"):
        return "tmux"
    if os.environ.get("SSH_CONNECTION"):
        return f"SSH ({os.environ.get('TERM', '?')})"
    return os.environ.get("TERM_PROGRAM") or os.environ.get("TERM") or "-"


def ip_address():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))          # tidak mengirim paket (UDP connect hanya memilih rute)
            return s.getsockname()[0]
    except OSError:
        return None


def health():
    try:
        with open("/run/flux/status.json") as f:
            d = json.load(f)
        return d.get("overall")
    except (OSError, ValueError):
        return None


def details():
    osr = os_release()
    code = osr.get("UBUNTU_CODENAME") or osr.get("VERSION_CODENAME")
    host = _read("/sys/devices/virtual/dmi/id/product_name")
    vendor = _read("/sys/devices/virtual/dmi/id/sys_vendor")
    if host and vendor and vendor.lower() not in host.lower():
        host = f"{vendor} {host}"
    mem = memory()
    total, used, _ = shutil.disk_usage("/")
    prof = _read("/etc/flux/profile")
    rows = [
        ("OS", f"{ui.version_label(__version__)} {platform.machine()}"
         if osr.get("ID") == "fluxa" or not osr else f"{osr.get('PRETTY_NAME', platform.system())} {platform.machine()}"),
        (T("Basis", "Base"), f"Ubuntu {UBUNTU.get(code, code)} ({code})" if code else None),
        ("Host", host or None),
        ("Kernel", platform.release()),
        ("Uptime", uptime()),
        (T("Paket", "Packages"), f"{package_count()} (dpkg)" if package_count() else None),
        ("Shell", shell()),
        ("Terminal", terminal()),
        ("CPU", cpu()),
        (T("Memori", "Memory"), f"{mem[0]} / {mem[1]} MB ({round(100 * mem[0] / mem[1])}%)" if mem else None),
        ("Disk (/)", f"{used / 1e9:.1f} / {total / 1e9:.1f} GB ({round(100 * used / total)}%)"),
        ("IP", ip_address()),
        (T("Profil", "Profile"), prof or None),
        (T("Kesehatan", "Health"), health()),
        ("Vendor", VENDOR),
        (T("Situs", "Website"), f"{DOWNLOAD.replace('https://', '')} · {SITE.replace('https://', '')}"),
    ]
    return [(k, v) for k, v in rows if v not in (None, "")]


def palette_rows():
    if not ui.enabled():
        return []
    codes = [("40", "100"), ("41", "101"), ("42", "102"), ("43", "103"), ("44", "104"), ("45", "105"),
             ("46", "106"), ("47", "107")]
    return ["".join(f"\033[{n}m   \033[0m" for n, _ in codes), "".join(f"\033[{b}m   \033[0m" for _, b in codes)]


def render():
    user = pwd.getpwuid(os.getuid()).pw_name
    host = socket.gethostname()
    title = ui.paint(user, "bold", "cyan") + ui.paint("@", "gray") + ui.paint(host, "bold", "magenta")
    right = [title, ui.paint("─" * (len(user) + len(host) + 1), "gray")]
    for k, v in details():
        if k == T("Kesehatan", "Health"):
            color = "green" if v >= 85 else "yellow" if v >= 65 else "red"
            v = ui.paint(f"{v}/100", color, "bold") + ui.paint(T("  (rincian: flux)", "  (details: flux)"), "gray")
        right.append(f"{ui.paint(f'{k:10}', 'bold', 'cyan')}{v}")
    pal = palette_rows()
    if pal:
        right += [""] + pal
    if ui.width_cols() < 64:
        return "\n".join(right)
    return "\n".join(ui.side_by_side(ui.shuriken(26), right, gap=3))

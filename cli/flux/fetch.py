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
import subprocess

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


TERMINAL_NAMES = {"Apple_Terminal": "Terminal.app", "iTerm.app": "iTerm2", "vscode": "VS Code"}


def terminal():
    if os.environ.get("TMUX"):
        outer = os.environ.get("FLUXA_OUTER_TERM", "")
        return f"{TERMINAL_NAMES.get(outer, outer)} + tmux" if outer else "tmux"
    if os.environ.get("SSH_CONNECTION"):
        return f"SSH ({os.environ.get('TERM', '?')})"
    prog = os.environ.get("TERM_PROGRAM", "")
    return TERMINAL_NAMES.get(prog, prog) or os.environ.get("TERM") or "-"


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


def _sysctl(*names):
    try:
        r = subprocess.run(["sysctl", "-n", *names], capture_output=True, text=True, timeout=3)
        return r.stdout.splitlines() if r.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        return []


def mac_details():
    """Detail untuk macOS (dipakai di terminal Mac pengembang/admin)."""
    ver = platform.mac_ver()[0]
    model, cpu_name, memsize, boot = (_sysctl("hw.model", "machdep.cpu.brand_string", "hw.memsize", "kern.boottime")
                                      + ["", "", "", ""])[:4]
    up = None
    m = re.search(r"sec = (\d+)", boot)
    if m:
        import time
        s = int(time.time()) - int(m.group(1))
        d, rem = divmod(s, 86400)
        h, rem = divmod(rem, 3600)
        up = " ".join(p for p in (f"{d} {T('hari', 'days')}" if d else "", f"{h} {T('jam', 'h')}" if h else "",
                                  f"{rem // 60} {T('menit', 'min')}") if p)
    mem = None
    try:
        vm = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=3).stdout
        page = int(re.search(r"page size of (\d+)", vm).group(1))
        pages = dict((k.strip(), int(v.strip().rstrip("."))) for k, v in re.findall(r"^(.+?):\s+(\d+\.?)$", vm, re.M))
        used = (pages.get("Pages active", 0) + pages.get("Pages wired down", 0)
                + pages.get("Pages occupied by compressor", 0)) * page
        total = int(memsize)
        mem = (used // 1048576, total // 1048576)
    except (OSError, subprocess.SubprocessError, AttributeError, ValueError):
        pass
    brew = None
    for cellar in ("/opt/homebrew/Cellar", "/usr/local/Cellar"):
        if os.path.isdir(cellar):
            brew = len(os.listdir(cellar))
            break
    total, used, _ = shutil.disk_usage("/System/Volumes/Data" if os.path.isdir("/System/Volumes/Data") else "/")
    rows = [
        ("OS", f"macOS {ver} {platform.machine()}"),
        ("Host", model or None),
        ("Kernel", f"Darwin {platform.release()}"),
        ("Uptime", up),
        (T("Paket", "Packages"), f"{brew} (brew)" if brew else None),
        ("Shell", shell()),
        ("Terminal", terminal()),
        ("CPU", f"{cpu_name or platform.processor()} ({os.cpu_count()} core{'' if T('id', 'en') == 'id' else 's'})"),
        (T("Memori", "Memory"), f"{mem[0]} / {mem[1]} MB ({round(100 * mem[0] / mem[1])}%)" if mem else None),
        ("Disk", f"{used / 1e9:.1f} / {total / 1e9:.1f} GB ({round(100 * used / total)}%)"),
        ("IP", ip_address()),
        ("Created By", VENDOR),
        (T("Situs", "Website"), f"{DOWNLOAD.replace('https://', '')} · {SITE.replace('https://', '')}"),
    ]
    return [(k, v) for k, v in rows if v not in (None, "")]


def details():
    if platform.system() == "Darwin":
        return mac_details()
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
        ("Created By", VENDOR),
        (T("Situs", "Website"), f"{DOWNLOAD.replace('https://', '')} · {SITE.replace('https://', '')}"),
    ]
    return [(k, v) for k, v in rows if v not in (None, "")]


def palette_rows():
    if not ui.enabled():
        return []
    codes = [("40", "100"), ("41", "101"), ("42", "102"), ("43", "103"), ("44", "104"), ("45", "105"),
             ("46", "106"), ("47", "107")]
    return ["".join(f"\033[{n}m   \033[0m" for n, _ in codes), "".join(f"\033[{b}m   \033[0m" for _, b in codes)]


def right_lines(palette=True, big=None):
    """Kolom kanan: (tulisan besar FLUXA OS), user@host, garis, detail, (palet warna)."""
    user = pwd.getpwuid(os.getuid()).pw_name
    host = socket.gethostname()
    title = ui.paint(user, "bold", "cyan") + ui.paint("@", "gray") + ui.paint(host, "bold", "magenta")
    # Tulisan besar "FLUXA OS" di atas detail bila terminal cukup lebar
    if big is None:
        big = ui.width_cols() >= 34 + 3 + ui.BIG_LOGO_WIDTH + 2
    top = ui.logo_lines(big=True) + [""] if big else []
    right = top + [title, ui.paint("─" * (len(user) + len(host) + 1), "gray")]
    for k, v in details():
        if k == T("Kesehatan", "Health"):
            color = "green" if v >= 85 else "yellow" if v >= 65 else "red"
            v = ui.paint(f"{v}/100", color, "bold") + ui.paint(T("  (rincian: flux)", "  (details: flux)"), "gray")
        right.append(f"{ui.paint(f'{k:11}', 'bold', 'cyan')}{v}")
    pal = palette_rows() if palette else []
    if pal:
        right += [""] + pal
    return right


def render():
    right = right_lines()
    if ui.width_cols() < 64:
        return "\n".join(right)
    return "\n".join(ui.side_by_side(ui.shuriken(26), right, gap=3))

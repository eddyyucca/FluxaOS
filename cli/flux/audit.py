"""flux audit (Fluxa OS) - skor keamanan server (0-100) dengan saran perbaikan.

Semua pemeriksaan membaca berkas lewat `root` sehingga mudah diuji dan aman:
perintah ini hanya MEMBACA, tidak mengubah sistem apa pun.
"""
import glob
import os
import re
import subprocess
from dataclasses import dataclass, asdict

from .i18n import T

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"


@dataclass
class Check:
    id: str
    title: str
    weight: int
    status: str
    detail: str = ""
    hint: str = ""


def _read(root, path):
    try:
        with open(os.path.join(root, path.lstrip("/")), errors="replace") as f:
            return f.read()
    except OSError:
        return None


def sshd_option(root, key, default=None):
    """Nilai opsi sshd: kemunculan pertama menang (sshd_config.d/*.conf dibaca lebih dulu)."""
    files = sorted(glob.glob(os.path.join(root, "etc/ssh/sshd_config.d/*.conf")))
    files.append(os.path.join(root, "etc/ssh/sshd_config"))
    for f in files:
        try:
            with open(f, errors="replace") as fh:
                for line in fh:
                    parts = line.split(None, 1)
                    if len(parts) == 2 and parts[0].lower() == key.lower() and not line.lstrip().startswith("#"):
                        return parts[1].strip().lower()
        except OSError:
            continue
    return default


def check_ssh_root(root):
    if _read(root, "/etc/ssh/sshd_config") is None:
        return Check("ssh_root", T("Login root via SSH", "Root login via SSH"), 15, SKIP, T("sshd tidak terpasang", "sshd not installed"))
    v = sshd_option(root, "PermitRootLogin", "prohibit-password")
    if v == "yes":
        return Check("ssh_root", T("Login root via SSH", "Root login via SSH"), 15, FAIL, "PermitRootLogin yes",
                     T("Set 'PermitRootLogin no' di /etc/ssh/sshd_config", "Set 'PermitRootLogin no' in /etc/ssh/sshd_config"))
    return Check("ssh_root", T("Login root via SSH", "Root login via SSH"), 15, OK, f"PermitRootLogin {v}")


def check_ssh_password(root):
    if _read(root, "/etc/ssh/sshd_config") is None:
        return Check("ssh_pw", T("Login SSH dengan password", "SSH password login"), 10, SKIP, T("sshd tidak terpasang", "sshd not installed"))
    v = sshd_option(root, "PasswordAuthentication", "yes")
    if v == "yes":
        return Check("ssh_pw", T("Login SSH dengan password", "SSH password login"), 10, WARN, "PasswordAuthentication yes",
                     T("Pasang kunci SSH lalu set 'PasswordAuthentication no'", "Install SSH keys, then set 'PasswordAuthentication no'"))
    return Check("ssh_pw", T("Login SSH dengan password", "SSH password login"), 10, OK, T("hanya kunci SSH", "SSH keys only"))


def check_firewall(root):
    conf = _read(root, "/etc/ufw/ufw.conf")
    if conf is None:
        return Check("firewall", T("Firewall (ufw)", "Firewall (ufw)"), 15, SKIP, T("ufw tidak terpasang", "ufw not installed"))
    if re.search(r"^ENABLED=yes", conf, re.M):
        return Check("firewall", T("Firewall (ufw)", "Firewall (ufw)"), 15, OK, T("aktif", "active"))
    return Check("firewall", T("Firewall (ufw)", "Firewall (ufw)"), 15, FAIL, T("tidak aktif", "inactive"),
                 T("sudo flux harden --apply  (atau: sudo ufw limit ssh && sudo ufw enable)", "sudo flux harden --apply  (or: sudo ufw limit ssh && sudo ufw enable)"))


def check_bruteforce(root):
    """fail2ban aktif ATAU ufw rate-limit pada port SSH (pengganti hemat RAM)."""
    title = T("Proteksi brute-force SSH", "SSH brute-force protection")
    f2b_installed = os.path.exists(os.path.join(root, "usr/bin/fail2ban-client"))
    f2b_on = os.path.exists(os.path.join(root, "etc/systemd/system/multi-user.target.wants/fail2ban.service"))
    port = sshd_option(root, "Port", "22") or "22"
    ufw_on = re.search(r"^ENABLED=yes", _read(root, "/etc/ufw/ufw.conf") or "", re.M)
    limit = f"### tuple ### limit tcp {port} " in (_read(root, "/etc/ufw/user.rules") or "")
    if ufw_on and limit:
        return Check("bruteforce", title, 10, OK, f"ufw limit {port}/tcp")
    if f2b_on:
        return Check("bruteforce", title, 10, OK, T("fail2ban aktif", "fail2ban active"))
    if _read(root, "/etc/ssh/sshd_config") is None:
        return Check("bruteforce", title, 10, SKIP, T("sshd tidak terpasang", "sshd not installed"))
    if not f2b_installed and _read(root, "/etc/ufw/ufw.conf") is None:
        return Check("bruteforce", title, 10, SKIP, T("ufw/fail2ban tidak terpasang", "ufw/fail2ban not installed"))
    return Check("bruteforce", title, 10, WARN, T("tidak ada rate-limit SSH", "no SSH rate limit"),
                 T(f"sudo ufw limit {port}/tcp  (atau: sudo flux harden)", f"sudo ufw limit {port}/tcp  (or: sudo flux harden)"))


def world_writable(root, dirs=("etc", "usr/local/bin", "usr/local/sbin"), limit=2000):
    found, seen = [], 0
    for d in dirs:
        for dirpath, dirnames, filenames in os.walk(os.path.join(root, d)):
            for name in filenames:
                seen += 1
                if seen > 20000:
                    return found
                p = os.path.join(dirpath, name)
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                if not os.path.islink(p) and st.st_mode & 0o002:
                    found.append("/" + os.path.relpath(p, root))
                    if len(found) >= limit:
                        return found
    return found


def check_world_writable(root):
    files = world_writable(root)
    if files:
        return Check("worldwrite", T("Berkas sistem bisa ditulis semua orang", "World-writable system files"), 10, FAIL,
                     ", ".join(files[:4]) + (f" (+{len(files) - 4})" if len(files) > 4 else ""),
                     T("sudo chmod o-w <berkas>", "sudo chmod o-w <file>"))
    return Check("worldwrite", T("Berkas sistem bisa ditulis semua orang", "World-writable system files"), 10, OK, T("tidak ada", "none"))


def cert_days_left(path):
    """Sisa hari sertifikat X.509 (PEM) lewat openssl, atau None."""
    try:
        r = subprocess.run(["openssl", "x509", "-enddate", "-noout", "-in", path], capture_output=True,
                           text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"notAfter=(.+)", r.stdout)
    if not m:
        return None
    import datetime as dt
    try:
        end = dt.datetime.strptime(m.group(1).strip().replace("  ", " "), "%b %d %H:%M:%S %Y %Z")
    except ValueError:
        return None
    return (end - dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)).days


def check_certs(root):
    certs = sorted(glob.glob(os.path.join(root, "etc/letsencrypt/live/*/cert.pem")))
    if not certs:
        return Check("certs", T("Sertifikat TLS (Let's Encrypt)", "TLS certificates (Let's Encrypt)"), 10, SKIP, T("tidak ada sertifikat", "no certificates"))
    days = {os.path.basename(os.path.dirname(c)): cert_days_left(c) for c in certs}
    days = {k: v for k, v in days.items() if v is not None}
    if not days:
        return Check("certs", T("Sertifikat TLS (Let's Encrypt)", "TLS certificates (Let's Encrypt)"), 10, SKIP, T("tidak terbaca (butuh root)", "unreadable (requires root)"))
    expired = [k for k, v in days.items() if v < 0]
    soon = [f"{k} ({v} {T('hari', 'days')})" for k, v in days.items() if 0 <= v < 14]
    if expired:
        return Check("certs", T("Sertifikat TLS (Let's Encrypt)", "TLS certificates (Let's Encrypt)"), 10, FAIL, T("kedaluwarsa: ", "expired: ") + ", ".join(expired),
                     "sudo certbot renew")
    if soon:
        return Check("certs", T("Sertifikat TLS (Let's Encrypt)", "TLS certificates (Let's Encrypt)"), 10, WARN, T("segera habis: ", "expiring soon: ") + ", ".join(soon),
                     T("sudo certbot renew --dry-run; pastikan timer certbot aktif", "sudo certbot renew --dry-run; make sure the certbot timer is active"))
    return Check("certs", T("Sertifikat TLS (Let's Encrypt)", "TLS certificates (Let's Encrypt)"), 10, OK,
                 T(f"{len(days)} sertifikat, paling cepat habis {min(days.values())} hari lagi",
                   f"{len(days)} certificates, earliest expires in {min(days.values())} days"))


def check_autoupdate(root):
    conf = _read(root, "/etc/apt/apt.conf.d/20auto-upgrades") or ""
    if re.search(r'Unattended-Upgrade\s+"1"', conf):
        return Check("autoupdate", T("Update keamanan otomatis", "Automatic security updates"), 10, OK, T("aktif", "active"))
    return Check("autoupdate", T("Update keamanan otomatis", "Automatic security updates"), 10, WARN, T("tidak aktif", "inactive"),
                 "sudo dpkg-reconfigure -plow unattended-upgrades")


def check_sysctl(root):
    bad = []
    for key, want in (("net/ipv4/tcp_syncookies", "1"), ("net/ipv4/conf/all/rp_filter", "1")):
        v = _read(root, f"/proc/sys/{key}")
        if v is None:
            return Check("sysctl", T("Hardening jaringan kernel", "Kernel network hardening"), 5, SKIP, T("/proc/sys tidak terbaca", "/proc/sys unreadable"))
        if v.strip() != want:
            bad.append(key.split("/")[-1])
    if bad:
        return Check("sysctl", T("Hardening jaringan kernel", "Kernel network hardening"), 5, WARN, T("belum: ", "missing: ") + ", ".join(bad),
                     T("Terapkan /etc/sysctl.d/99-flux.conf: sudo sysctl --system", "Apply /etc/sysctl.d/99-flux.conf: sudo sysctl --system"))
    return Check("sysctl", T("Hardening jaringan kernel", "Kernel network hardening"), 5, OK, T("syncookies + rp_filter aktif", "syncookies + rp_filter active"))


def check_empty_passwords(root):
    shadow = _read(root, "/etc/shadow")
    if shadow is None:
        return Check("emptypw", T("Akun tanpa password", "Accounts without a password"), 20, SKIP, T("butuh root untuk membaca /etc/shadow", "requires root to read /etc/shadow"))
    empty = [l.split(":")[0] for l in shadow.splitlines() if l.count(":") >= 1 and l.split(":")[1] == ""]
    if empty:
        return Check("emptypw", T("Akun tanpa password", "Accounts without a password"), 20, FAIL, ", ".join(empty),
                     T("sudo passwd <user> atau sudo passwd -l <user>", "sudo passwd <user> or sudo passwd -l <user>"))
    return Check("emptypw", T("Akun tanpa password", "Accounts without a password"), 20, OK, T("tidak ada", "none"))


def check_sudo_nopasswd(root):
    files = [os.path.join(root, "etc/sudoers")] + sorted(glob.glob(os.path.join(root, "etc/sudoers.d/*")))
    found, readable = [], False
    for f in files:
        try:
            with open(f, errors="replace") as fh:
                for line in fh:
                    readable = True
                    if "NOPASSWD" in line and not line.lstrip().startswith("#"):
                        found.append(os.path.basename(f))
        except OSError:
            continue
    if not readable:
        return Check("nopasswd", T("sudo tanpa password", "Passwordless sudo"), 5, SKIP, T("butuh root untuk membaca sudoers", "requires root to read sudoers"))
    if found:
        return Check("nopasswd", T("sudo tanpa password", "Passwordless sudo"), 5, WARN, T("di: ", "in: ") + ", ".join(sorted(set(found))),
                     T("Hapus NOPASSWD kecuali untuk akun otomasi", "Remove NOPASSWD except for automation accounts"))
    return Check("nopasswd", T("sudo tanpa password", "Passwordless sudo"), 5, OK, T("tidak ada", "none"))


def exposed_ports(ss_text):
    ports = set()
    for line in ss_text.splitlines():
        f = line.split()
        if len(f) >= 5:
            addr, _, port = f[4].rpartition(":")
            if addr in ("0.0.0.0", "*", "[::]", "::") and port.isdigit():
                ports.add(int(port))
    return sorted(ports)


def check_ports(ss_text):
    if ss_text is None:
        return Check("ports", T("Port terbuka ke semua interface", "Ports open on all interfaces"), 10, SKIP, T("'ss' tidak tersedia", "'ss' not available"))
    extra = [p for p in exposed_ports(ss_text) if p != 22]
    if len(extra) > 3:
        return Check("ports", T("Port terbuka ke semua interface", "Ports open on all interfaces"), 10, WARN,
                     T(f"{len(extra)} port selain SSH: ", f"{len(extra)} ports besides SSH: ") + ", ".join(map(str, extra[:8])),
                     T("Batasi dengan firewall atau bind ke 127.0.0.1 (lihat: flux why :<port>)", "Restrict with a firewall or bind to 127.0.0.1 (see: flux why :<port>)"))
    return Check("ports", T("Port terbuka ke semua interface", "Ports open on all interfaces"), 10, OK,
                 T(f"{len(extra)} port selain SSH", f"{len(extra)} ports besides SSH") if extra else T("hanya SSH / tidak ada", "SSH only / none"))


def check_reboot(root):
    if os.path.exists(os.path.join(root, "var/run/reboot-required")):
        return Check("reboot", T("Reboot setelah update", "Reboot after updates"), 5, WARN, T("reboot diperlukan", "reboot required"), "sudo reboot")
    return Check("reboot", T("Reboot setelah update", "Reboot after updates"), 5, OK, T("tidak diperlukan", "not required"))


def _ss():
    try:
        return subprocess.run(["ss", "-H", "-tuln"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def run_checks(root="/", ss_text="__auto__"):
    if ss_text == "__auto__":
        ss_text = _ss()
    return [check_ssh_root(root), check_ssh_password(root), check_firewall(root),
            check_bruteforce(root), check_autoupdate(root), check_sysctl(root),
            check_empty_passwords(root), check_sudo_nopasswd(root),
            check_ports(ss_text), check_reboot(root), check_world_writable(root), check_certs(root)]


def score(checks):
    """ok=penuh, warn=setengah, fail=0; 'skip' tidak dihitung. Return (0-100, huruf)."""
    total = sum(c.weight for c in checks if c.status != SKIP)
    if total == 0:
        return 0, "-"
    got = sum(c.weight * {OK: 1, WARN: 0.5, FAIL: 0}[c.status] for c in checks if c.status != SKIP)
    pct = round(100 * got / total)
    grade = "A" if pct >= 90 else "B" if pct >= 75 else "C" if pct >= 60 else "D" if pct >= 40 else "F"
    return pct, grade


def to_dict(checks):
    pct, grade = score(checks)
    return {"score": pct, "grade": grade, "checks": [asdict(c) for c in checks]}

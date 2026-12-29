"""flux harden - terapkan saran `flux audit` dengan aman, bisa dikembalikan.

  flux harden               tampilkan rencana (tidak mengubah apa pun)
  sudo flux harden --apply  terapkan (snapshot /etc sebelum & sesudah)
  sudo flux harden --rollback   kembalikan penerapan terakhir

Prinsip keamanan: tidak pernah mengunci admin keluar.
  * Login SSH dengan password hanya dimatikan bila ada pengguna sudo yang punya kunci SSH.
  * Firewall diaktifkan hanya setelah port SSH diizinkan (dengan rate-limit).
  * Konfigurasi sshd divalidasi (`sshd -t`) sebelum dipakai; gagal = dibatalkan.
"""
import glob
import json
import os
import pwd
import re
import shutil
import subprocess

from . import audit, history
from .i18n import T

DROPIN = "/etc/ssh/sshd_config.d/10-flux-harden.conf"
STATE_FILE = os.path.join(history.STATE, "harden.json")


class Step:
    def __init__(self, id, title, detail, apply=None, skip_reason=None):
        self.id, self.title, self.detail, self.apply, self.skip_reason = id, title, detail, apply, skip_reason

    def as_dict(self):
        return {"id": self.id, "title": self.title, "detail": self.detail,
                "action": "skip" if self.skip_reason else "apply", "reason": self.skip_reason}


def _run(cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def ssh_port(root="/"):
    v = audit.sshd_option(root, "Port", "22")
    return int(v) if v and v.isdigit() else 22


def sudo_users_with_keys(root="/"):
    """Pengguna anggota grup sudo/admin yang punya ~/.ssh/authorized_keys berisi kunci."""
    members = set()
    try:
        with open(os.path.join(root, "etc/group")) as f:
            for line in f:
                p = line.strip().split(":")
                if len(p) >= 4 and p[0] in ("sudo", "admin", "wheel"):
                    members |= {u for u in p[3].split(",") if u}
    except OSError:
        pass
    out = []
    for u in sorted(members):
        try:
            home = pwd.getpwnam(u).pw_dir
        except KeyError:
            continue
        ak = os.path.join(root, home.lstrip("/"), ".ssh/authorized_keys")
        try:
            with open(ak) as f:
                if any(re.match(r"\s*(ssh-|ecdsa-|sk-)", l) for l in f):
                    out.append(u)
        except OSError:
            continue
    return out


def dropin_text(root_login, password_off):
    lines = ["# Dibuat oleh `flux harden`. Kembalikan: sudo flux harden --rollback"]
    if root_login:
        lines.append("PermitRootLogin no")
    if password_off:
        lines += ["PasswordAuthentication no", "KbdInteractiveAuthentication no"]
    lines += ["MaxAuthTries 4", "LoginGraceTime 30"]
    return "\n".join(lines) + "\n"


def plan(root="/"):
    checks = {c.id: c for c in audit.run_checks(root)}
    steps = []
    sshd = checks.get("ssh_root")
    keys = sudo_users_with_keys(root)
    need_root = sshd and sshd.status == audit.FAIL
    pw = checks.get("ssh_pw")
    want_pw_off = pw and pw.status == audit.WARN
    if sshd and sshd.status != audit.SKIP:
        pw_off = bool(want_pw_off and keys)
        if need_root or pw_off or not os.path.exists(os.path.join(root, DROPIN.lstrip("/"))):
            detail = ["PermitRootLogin no"] + (["PasswordAuthentication no"] if pw_off else []) \
                + ["MaxAuthTries 4, LoginGraceTime 30"]
            steps.append(Step("sshd", T("Perketat SSH", "Harden SSH"), ", ".join(detail),
                              apply=lambda: apply_sshd(True, pw_off)))
        if want_pw_off and not keys:
            steps.append(Step("ssh_pw", T("Matikan login SSH dengan password", "Disable SSH password login"), "",
                              skip_reason=T("belum ada pengguna sudo dengan ~/.ssh/authorized_keys; "
                                            "pasang kunci dulu agar tidak terkunci di luar",
                                            "no sudo user has ~/.ssh/authorized_keys yet; "
                                            "install a key first so you are not locked out")))
    fw = checks.get("firewall")
    if fw and fw.status == audit.FAIL:
        port = ssh_port(root)
        steps.append(Step("firewall", T("Aktifkan firewall (ufw)", "Enable the firewall (ufw)"),
                          T(f"ufw limit {port}/tcp, lalu ufw enable", f"ufw limit {port}/tcp, then ufw enable"),
                          apply=lambda: apply_firewall(port)))
    elif fw and fw.status == audit.OK:
        rules = (audit._read(root, "/etc/ufw/user.rules") or "")
        port = ssh_port(root)
        if f"### tuple ### limit tcp {port} " not in rules:
            steps.append(Step("ssh_limit", T("Rate-limit SSH (pengganti fail2ban, hemat RAM)", "Rate-limit SSH (fail2ban replacement, saves RAM)"),
                              f"ufw limit {port}/tcp", apply=lambda: apply_limit(port)))
    au = checks.get("autoupdate")
    if au and au.status != audit.OK:
        steps.append(Step("autoupdate", T("Update keamanan otomatis", "Automatic security updates"), "/etc/apt/apt.conf.d/20auto-upgrades",
                          apply=apply_autoupdate))
    sc = checks.get("sysctl")
    if sc and sc.status == audit.WARN:
        steps.append(Step("sysctl", T("Hardening jaringan kernel", "Kernel network hardening"), "sysctl --system (99-flux.conf)",
                          apply=lambda: _run(["sysctl", "--system"])))
    ep = checks.get("emptypw")
    if ep and ep.status == audit.FAIL:
        users = [u.strip() for u in ep.detail.split(",") if u.strip()]
        steps.append(Step("emptypw", T("Kunci akun tanpa password", "Lock accounts without a password"), ", ".join(users),
                          apply=lambda: [_run(["passwd", "-l", u]) for u in users]))
    np = checks.get("nopasswd")
    if np and np.status == audit.WARN:
        steps.append(Step("nopasswd", T("sudo tanpa password", "Passwordless sudo"), np.detail,
                          skip_reason=T("tidak diubah otomatis (sering dipakai akun otomasi); tinjau manual",
                                        "not changed automatically (often used by automation accounts); review manually")))
    return steps


# ---------- penerapan ----------

def apply_sshd(root_login, password_off):
    os.makedirs(os.path.dirname(DROPIN), exist_ok=True)
    old = None
    if os.path.exists(DROPIN):
        with open(DROPIN) as f:
            old = f.read()
    with open(DROPIN, "w") as f:
        f.write(dropin_text(root_login, password_off))
    os.chmod(DROPIN, 0o644)
    if shutil.which("sshd") or os.path.exists("/usr/sbin/sshd"):
        os.makedirs("/run/sshd", exist_ok=True)
        r = subprocess.run(["/usr/sbin/sshd", "-t"], capture_output=True, text=True)
        if r.returncode != 0:
            if old is None:
                os.remove(DROPIN)
            else:
                with open(DROPIN, "w") as f:
                    f.write(old)
            raise RuntimeError(T("konfigurasi sshd tidak valid, dibatalkan: ", "invalid sshd configuration, aborted: ") + r.stderr.strip()[-200:])
    _run(["systemctl", "try-reload-or-restart", "ssh.service"], check=False)


def apply_firewall(port):
    _run(["ufw", "limit", f"{port}/tcp"])
    _run(["ufw", "--force", "enable"])


def apply_limit(port):
    _run(["ufw", "limit", f"{port}/tcp"])


def apply_autoupdate():
    with open("/etc/apt/apt.conf.d/20auto-upgrades", "w") as f:
        f.write('APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n')


def ufw_enabled():
    try:
        with open("/etc/ufw/ufw.conf") as f:
            return bool(re.search(r"^ENABLED=yes", f.read(), re.M))
    except OSError:
        return False


def apply(steps, log=print):
    if os.geteuid() != 0:
        raise RuntimeError(T("butuh root: sudo flux harden --apply", "requires root: sudo flux harden --apply"))
    todo = [s for s in steps if s.apply and not s.skip_reason]
    if not todo:
        return None
    before = history.snapshot(T("sebelum flux harden", "before flux harden"))
    state = {"ufw_was_enabled": ufw_enabled(), "before": before}
    done, failed = [], []
    for s in todo:
        try:
            s.apply()
            done.append(s.id)
            log(f"ok    {s.title}")
        except Exception as e:  # noqa: BLE001 - lanjutkan langkah lain, laporkan di akhir
            failed.append((s.id, str(e)))
            log(f"{T('gagal', 'fail '):5} {s.title}: {e}")
    after = history.snapshot("flux harden: " + ", ".join(done or [T("(tidak ada)", "(none)")]))
    state.update({"after": after, "done": done, "failed": failed})
    os.makedirs(history.STATE, exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)
    return state


def rollback(log=print):
    if os.geteuid() != 0:
        raise RuntimeError(T("butuh root: sudo flux harden --rollback", "requires root: sudo flux harden --rollback"))
    try:
        with open(STATE_FILE) as f:
            state = json.load(f)
    except (OSError, ValueError):
        raise RuntimeError(T("belum pernah menjalankan `flux harden --apply`", "`flux harden --apply` has never been run"))
    if not state.get("after"):
        raise RuntimeError(T("penerapan terakhir tidak mengubah berkas /etc", "the last apply did not change any /etc file"))
    _, files = history.undo(state["after"])
    log(T(f"ok    {len(files)} berkas /etc dikembalikan", f"ok    {len(files)} /etc files reverted"))
    if not state.get("ufw_was_enabled") and shutil.which("ufw"):
        _run(["ufw", "--force", "disable"], check=False)
        log(T("ok    firewall dikembalikan ke nonaktif", "ok    firewall restored to inactive"))
    elif shutil.which("ufw"):
        _run(["ufw", "reload"], check=False)
    _run(["sysctl", "--system"], check=False)
    _run(["systemctl", "try-reload-or-restart", "ssh.service"], check=False)
    os.remove(STATE_FILE)
    return files

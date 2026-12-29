"""flux history / flux undo - catatan perubahan mesin.

Tanpa daemon (tidak menambah RAM idle). Sumber data:
  * Snapshot /etc dalam repo git terpisah (/var/lib/flux/etc.git), dibuat oleh:
      - hook APT (sebelum & sesudah dpkg), timer systemd per jam (oneshot), `flux harden`, `flux undo`,
        dan `sudo flux history snapshot`.
  * Riwayat paket APT: /var/log/apt/history.log (+ arsip .gz).
  * Riwayat boot: journalctl --list-boots.

`flux undo <id>` mengembalikan berkas /etc ke keadaan SEBELUM snapshot <id>. Keadaan saat ini
di-snapshot dulu, jadi undo selalu bisa di-undo lagi.
"""
import datetime as dt
import glob
import gzip
import json
import os
import re
import shutil
import subprocess

from .i18n import T

STATE = os.environ.get("FLUX_STATE_DIR", "/var/lib/flux")
ETC = os.environ.get("FLUX_ETC_DIR", "/etc")
APT_LOG_DIR = "/var/log/apt"
# Berkas yang selalu berubah atau dibuat ulang otomatis: tidak berguna sebagai "perubahan"
EXCLUDES = ["/mtab", "/ld.so.cache", "/adjtime", "/.pwd.lock", "*.lock", "*~", "*.swp",
            "/machine-id", "/resolv.conf", "/apparmor.d/cache/", "/flux/installed"]


class HistoryError(Exception):
    pass


def git_dir():
    return os.path.join(STATE, "etc.git")


def _git(*args, check=True, input=None):
    if not shutil.which("git"):
        raise HistoryError(T("git tidak terpasang (sudo apt install git)", "git is not installed (sudo apt install git)"))
    env = dict(os.environ, GIT_DIR=git_dir(), GIT_WORK_TREE=ETC,
               GIT_AUTHOR_NAME="flux", GIT_AUTHOR_EMAIL="flux@localhost",
               GIT_COMMITTER_NAME="flux", GIT_COMMITTER_EMAIL="flux@localhost")
    r = subprocess.run(["git", "-c", "core.quotepath=off", "-c", "safe.directory=*", *args],
                       capture_output=True, text=True, env=env, input=input,
                       cwd=ETC if os.path.isdir(ETC) else None)
    if check and r.returncode != 0:
        raise HistoryError((r.stderr or r.stdout).strip() or f"git {' '.join(args)}: {T('gagal', 'failed')}")
    return r


def initialized():
    return os.path.isdir(os.path.join(git_dir(), "objects"))


def init():
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    os.chmod(STATE, 0o700)        # /etc berisi rahasia (shadow, kunci SSH): hanya root
    if initialized():
        return False
    if not shutil.which("git"):
        raise HistoryError(T("git tidak terpasang (sudo apt install git)", "git is not installed (sudo apt install git)"))
    r = subprocess.run(["git", "init", "-q", "--bare", git_dir()], capture_output=True, text=True)
    if r.returncode != 0:
        raise HistoryError(r.stderr.strip() or "git init gagal")
    _git("config", "core.bare", "false")
    with open(os.path.join(git_dir(), "info", "exclude"), "w") as f:
        f.write("# dibuat oleh flux history\n" + "\n".join(EXCLUDES) + "\n")
    return True


def snapshot(reason="manual", quiet=False):
    """Commit keadaan /etc bila ada perubahan. Return id pendek atau None bila tidak ada perubahan."""
    if os.geteuid() != 0:
        raise HistoryError(T("snapshot butuh root: sudo flux history snapshot", "snapshot requires root: sudo flux history snapshot"))
    first = init()
    _git("add", "-A")
    if not first and not _git("status", "--porcelain").stdout.strip():
        return None
    msg = T("awal: keadaan /etc saat pencatatan dimulai", "initial: /etc when tracking started") if first else reason
    _git("commit", "-q", "--allow-empty", "-m", msg)
    return _git("rev-parse", "--short", "HEAD").stdout.strip()


def etc_events(since=None):
    if not initialized() or not os.access(git_dir(), os.R_OK):
        return []
    args = ["log", "--format=\x1e%h\x1f%ct\x1f%s", "--name-status"]
    if since:
        args.append(f"--since=@{int(since.timestamp())}")
    out = _git(*args, check=False).stdout
    events = []
    for block in out.split("\x1e")[1:]:
        head, _, body = block.partition("\n")
        cid, ts, subject = head.split("\x1f")
        files = []
        for line in body.splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                files.append({"status": parts[0][0], "path": "/etc/" + parts[-1]})
        events.append({"time": int(ts), "kind": "etc", "id": cid, "title": subject, "files": files})
    return events


_APT_LINE = re.compile(r"^(Start-Date|Commandline|Requested-By|Install|Upgrade|Remove|Purge|End-Date): (.*)$")


def parse_apt_history(text):
    """Isi history.log -> daftar event paket."""
    events, cur = [], {}
    for line in text.splitlines() + [""]:
        m = _APT_LINE.match(line)
        if m:
            cur[m.group(1)] = m.group(2)
        elif not line.strip() and cur:
            if "Start-Date" in cur:
                try:
                    t = dt.datetime.strptime(cur["Start-Date"].strip(), "%Y-%m-%d  %H:%M:%S")
                except ValueError:
                    t = None
                if t:
                    changes = {}
                    for k in ("Install", "Upgrade", "Remove", "Purge"):
                        if k in cur:
                            changes[k.lower()] = re.findall(r"([^\s,()]+?)(?::\w+)? \(", cur[k] + " ")
                    who = cur.get("Requested-By", "").split(" ")[0]
                    events.append({"time": int(t.timestamp()), "kind": "apt",
                                   "title": cur.get("Commandline", "apt"), "by": who, "changes": changes})
            cur = {}
    return events


def apt_events(since=None, log_dir=APT_LOG_DIR):
    texts = []
    for f in sorted(glob.glob(os.path.join(log_dir, "history.log*")), reverse=True):
        try:
            if f.endswith(".gz"):
                with gzip.open(f, "rt", errors="replace") as fh:
                    texts.append(fh.read())
            else:
                with open(f, errors="replace") as fh:
                    texts.append(fh.read())
        except OSError:
            continue
    events = [e for t in texts for e in parse_apt_history(t)]
    if since:
        events = [e for e in events if e["time"] >= since.timestamp()]
    return events


def parse_boots(text):
    """Output `journalctl --list-boots` -> event boot."""
    events = []
    for line in text.splitlines():
        m = re.match(r"\s*(-?\d+)\s+\S+\s+\w{3}\s+(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", line)
        if m:
            t = dt.datetime.strptime(m.group(2), "%Y-%m-%d %H:%M:%S")
            events.append({"time": int(t.timestamp()), "kind": "boot",
                           "title": "boot" if m.group(1) != "0" else T("boot (sekarang)", "boot (current)")})
    return events


def boot_events(since=None):
    if not shutil.which("journalctl"):
        return []
    try:
        r = subprocess.run(["journalctl", "--list-boots", "--no-pager"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    events = parse_boots(r.stdout)
    if since:
        events = [e for e in events if e["time"] >= since.timestamp()]
    return events


def parse_since(text, now=None):
    """'1d', '12h', '30m', '2w', 'kemarin', 'hari-ini', 'YYYY-MM-DD' -> datetime."""
    now = now or dt.datetime.now()
    t = (text or "").strip().lower()
    if t in ("kemarin", "yesterday"):
        return (now - dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if t in ("hari-ini", "today"):
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    m = re.fullmatch(r"(\d+)\s*([mhdw])", t)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        key = {"m": "minutes", "h": "hours", "d": "days", "w": "weeks"}[unit]
        return now - dt.timedelta(**{key: n})
    try:
        return dt.datetime.strptime(t, "%Y-%m-%d")
    except ValueError:
        raise HistoryError(T(f"format --since tidak dikenal: {text} (contoh: 1d, 12h, kemarin, 2026-12-01)",
                             f"unknown --since format: {text} (examples: 1d, 12h, yesterday, 2026-12-01)"))


def timeline(since=None):
    ev = etc_events(since) + apt_events(since) + boot_events(since)
    return sorted(ev, key=lambda e: e["time"], reverse=True)


def diff(path, limit=5):
    rel = os.path.relpath(os.path.abspath(path), ETC)
    if rel.startswith(".."):
        raise HistoryError(T("hanya berkas di /etc yang dicatat", "only files in /etc are tracked"))
    if not initialized():
        raise HistoryError(T("belum ada catatan. Jalankan: sudo flux history snapshot", "nothing recorded yet. Run: sudo flux history snapshot"))
    return _git("log", f"-{limit}", "-p", "--format=== %h  %ci  %s", "--", rel).stdout


def undo(cid, paths=None, dry_run=False):
    """Kembalikan berkas yang diubah snapshot `cid` ke keadaan sebelumnya. Return (snapshot_pengaman, berkas)."""
    if os.geteuid() != 0 and not dry_run:
        raise HistoryError(T("undo butuh root: sudo flux undo <id>", "undo requires root: sudo flux undo <id>"))
    if not initialized():
        raise HistoryError(T("belum ada catatan perubahan", "no recorded changes yet"))
    r = _git("rev-parse", "--verify", "-q", f"{cid}^{{commit}}", check=False)
    if r.returncode != 0:
        raise HistoryError(T(f"id tidak ditemukan: {cid} (lihat: flux history)", f"id not found: {cid} (see: flux history)"))
    full = r.stdout.strip()
    if _git("rev-parse", "--verify", "-q", f"{full}^", check=False).returncode != 0:
        raise HistoryError(T("snapshot awal tidak bisa di-undo (tidak ada keadaan sebelumnya)", "the initial snapshot cannot be undone (no earlier state)"))
    changed = _git("diff", "--name-status", "--no-renames", f"{full}^", full).stdout.splitlines()
    files = []
    for line in changed:
        st, _, rel = line.partition("\t")
        if paths and not any(os.path.abspath(p) == os.path.join(ETC, rel) for p in paths):
            continue
        files.append((st, rel))
    if not files:
        raise HistoryError(T("tidak ada berkas yang cocok untuk dikembalikan", "no matching files to revert"))
    if dry_run:
        return None, files
    safety = snapshot(T(f"sebelum undo {cid}", f"before undo {cid}"))
    for st, rel in files:
        if st == "A":                      # berkas baru pada snapshot itu -> hapus
            try:
                os.remove(os.path.join(ETC, rel))
            except FileNotFoundError:
                pass
        else:
            restore_file(full + "^", rel)
    snapshot(T(f"undo {cid}: {len(files)} berkas dikembalikan", f"undo {cid}: {len(files)} files reverted"))
    return safety, files


# Izin bawaan untuk berkas sensitif yang dibuat ulang (git hanya menyimpan bit eksekusi)
SENSITIVE_MODES = {"shadow": (0o640, "shadow"), "gshadow": (0o640, "shadow"), "shadow-": (0o640, "shadow"),
                   "gshadow-": (0o640, "shadow"), "sudoers": (0o440, None)}


def restore_file(rev, rel):
    """git checkout satu berkas, tetapi pertahankan pemilik dan izin aslinya."""
    path = os.path.join(ETC, rel)
    tree = _git("ls-tree", rev, "--", rel).stdout.split()
    is_link = bool(tree) and tree[0] == "120000"
    # Berkas biasa yang masih ada: tulis isinya DI TEMPAT (inode, pemilik, izin, dan bind-mount tetap utuh)
    if not is_link and os.path.isfile(path) and not os.path.islink(path):
        r = subprocess.run(["git", "-c", "safe.directory=*", "--git-dir", git_dir(), "show", f"{rev}:{rel}"],
                           capture_output=True)
        if r.returncode != 0:
            raise HistoryError(r.stderr.decode(errors="replace").strip() or "git show")
        with open(path, "wb") as f:
            f.write(r.stdout)
        return
    try:
        st = os.lstat(path)
        meta = (st.st_mode & 0o7777, st.st_uid, st.st_gid)
    except FileNotFoundError:
        meta = None
    if meta and os.path.islink(path):
        os.remove(path)
    _git("checkout", rev, "--", rel)
    if os.path.islink(path):
        return
    if meta:
        mode, uid, gid = meta
    else:
        base = os.path.basename(path)
        mode, group = SENSITIVE_MODES.get(base, (None, None))
        if rel.startswith("sudoers.d/"):
            mode = 0o440
        elif base.startswith("ssh_host_") and base.endswith("_key"):
            mode = 0o600
        uid, gid = 0, 0
        if group:
            try:
                import grp
                gid = grp.getgrnam(group).gr_gid
            except (KeyError, ImportError):
                pass
        if mode is None:
            mode = os.lstat(path).st_mode & 0o7777
    try:
        os.chown(path, uid, gid)
    except PermissionError:
        pass
    os.chmod(path, mode)


def to_json(events):
    return json.dumps(events, indent=2, ensure_ascii=False)

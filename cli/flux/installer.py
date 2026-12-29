"""Installer Fluxa OS (TUI). Dijalankan dari sesi live: `sudo flux install` (atau `sudo flux-install`).

Alur: pilih disk -> hostname -> akun -> zona waktu -> profil -> konfirmasi -> instal.
Menyalin sistem dari squashfs live (/rofs) ke disk, lalu memasang GRUB:
  * BIOS/legacy: tabel partisi MBR, satu partisi ext4, grub i386-pc.
  * UEFI: tabel GPT, ESP FAT32 512 MB + ext4, grub x86_64-efi (juga di jalur fallback EFI/BOOT).

Keamanan:
  * Menolak disk tempat media live berjalan.
  * Konfirmasi akhir menuntut mengetik nama disk.
  * `--dry-run` hanya mencetak perintah, tidak menyentuh disk.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

from . import DOWNLOAD, SITE, VENDOR, __version__, i18n, tui, ui
from .i18n import T

TOTAL_STEPS = 7
MIN_DISK_BYTES = 8 * 1024 ** 3
LIVE_SOURCES = ("/rofs", "/run/live/rootfs/filesystem.squashfs", "/lib/live/mount/rootfs/filesystem.squashfs")

TIMEZONES = [
    ("Asia/Jakarta", ("WIB  - Sumatera, Jawa, Kalimantan Barat/Tengah", "WIB  - Sumatra, Java, West/Central Kalimantan")),
    ("Asia/Makassar", ("WITA - Kalimantan Timur/Selatan, Sulawesi, Bali, NTB/NTT",
                       "WITA - East/South Kalimantan, Sulawesi, Bali, NTB/NTT")),
    ("Asia/Jayapura", ("WIT  - Maluku, Papua", "WIT  - Maluku, Papua")),
    ("UTC", ("Universal (disarankan untuk server cloud)", "Universal (recommended for cloud servers)")),
]
PROFILES = [
    ("full", ("Lengkap", "Full"), ("semua tool; Docker menyala saat pertama dipakai (hemat RAM)",
                                   "all tools; Docker starts on first use (saves RAM)")),
    ("devops", ("DevOps", "DevOps"), ("container & otomasi; Docker selalu aktif (container auto-start)",
                                      "containers & automation; Docker always on (containers auto-start)")),
    ("network", ("Jaringan", "Network"), ("diagnostik & monitoring; Docker nonaktif (RAM terhemat)",
                                          "diagnostics & monitoring; Docker disabled (lowest RAM)")),
    ("dev", ("Programmer", "Developer"), ("toolchain pengembangan; Docker menyala saat pertama dipakai",
                                          "development toolchain; Docker starts on first use")),
]


def profile_name(key):
    return next(T(*n) for k, n, _ in PROFILES if k == key)


RESERVED_USERS = {"root", "daemon", "bin", "sys", "sync", "games", "man", "lp", "mail", "news",
                  "uucp", "proxy", "www-data", "backup", "list", "irc", "nobody", "sshd", "ubuntu"}


class InstallError(Exception):
    pass


# ---------- validasi & parsing (murni, mudah diuji) ----------

def validate_hostname(v):
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", v or ""):
        return T("Hostname: huruf kecil, angka, tanda '-' (maks 63 karakter, tidak diawali/diakhiri '-').",
                 "Hostname: lowercase letters, digits, '-' (max 63 chars, not starting/ending with '-').")


def validate_username(v):
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", v or ""):
        return T("Username: huruf kecil/angka/_/-, diawali huruf (maks 32 karakter).",
                 "Username: lowercase letters/digits/_/-, starting with a letter (max 32 chars).")
    if v in RESERVED_USERS:
        return T(f"Username '{v}' dicadangkan sistem.", f"Username '{v}' is reserved by the system.")


def validate_password(v):
    if len(v or "") < 8:
        return T("Password minimal 8 karakter.", "Password must be at least 8 characters.")


def validate_timezone(v):
    if not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+)*", v or ""):
        return T("Format zona waktu tidak valid (contoh: Asia/Jakarta).", "Invalid time zone format (example: Asia/Jakarta).")
    if os.path.isdir("/usr/share/zoneinfo") and not os.path.isfile(f"/usr/share/zoneinfo/{v}"):
        return T(f"Zona waktu '{v}' tidak ditemukan.", f"Time zone '{v}' not found.")


def part_path(disk, n=1):
    """/dev/sda -> /dev/sda1 ; /dev/nvme0n1 -> /dev/nvme0n1p1"""
    return f"{disk}p{n}" if disk[-1].isdigit() else f"{disk}{n}"


def human_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000


def _mountpoints(node):
    mps = [m for m in (node.get("mountpoints") or [node.get("mountpoint")]) if m]
    for ch in node.get("children") or []:
        mps += _mountpoints(ch)
    return mps


def parse_lsblk(text):
    """Output `lsblk -J -b` -> daftar disk yang aman dipilih (bukan loop/cdrom/media live)."""
    disks = []
    # Khusus tes otomatis (tests/install_loop.sh): izinkan loop device sebagai disk tujuan
    allow = ("disk", "loop") if os.environ.get("FLUX_INSTALL_ALLOW_LOOP") == "1" else ("disk",)
    for d in json.loads(text).get("blockdevices", []):
        if d.get("type") not in allow:
            continue
        mps = _mountpoints(d)
        live = any(m in ("/cdrom", "/run/live/medium", "/lib/live/mount/medium") or m.startswith("/run/live")
                   for m in mps)
        disks.append({
            "path": "/dev/" + d["name"], "size": int(d.get("size") or 0),
            "model": (d.get("model") or "Disk").strip(), "tran": d.get("tran") or "",
            "removable": bool(d.get("rm")), "live": live, "mounted": bool(mps),
        })
    return disks


def netplan_yaml():
    return (
        "network:\n  version: 2\n  renderer: networkd\n  ethernets:\n"
        "    fluxa-en:\n      match: {name: \"en*\"}\n      dhcp4: true\n      optional: true\n"
        "    fluxa-eth:\n      match: {name: \"eth*\"}\n      dhcp4: true\n      optional: true\n"
    )


def grub_default(extra_cmdline=""):
    return (
        'GRUB_DEFAULT=0\nGRUB_TIMEOUT=3\nGRUB_DISTRIBUTOR="Fluxa OS"\n'
        f'GRUB_CMDLINE_LINUX_DEFAULT="quiet"\nGRUB_CMDLINE_LINUX="{extra_cmdline}"\n'
        'GRUB_COLOR_NORMAL="light-cyan/black"\nGRUB_COLOR_HIGHLIGHT="black/light-magenta"\n'
    )


# Daemon yang dimatikan di sistem terpasang demi RAM idle (lihat docs/ROADMAP.md, A6):
#   networkd-dispatcher  ±26 MB, hanya menjalankan skrip saat status jaringan berubah
#   unattended-upgrades  ±27 MB, hanya pemasang-saat-shutdown; update otomatis tetap jalan lewat
#                        timer apt-daily-upgrade
#   fail2ban             ±40 MB, digantikan `ufw limit <ssh>/tcp` (rate-limit di kernel, 0 MB)
LEAN_DISABLE = ["networkd-dispatcher", "unattended-upgrades", "fail2ban"]


# ---------- mode tanpa interaksi (--config) ----------

CONFIG_KEYS = {"disk", "hostname", "user", "password", "password_hash", "timezone", "profile", "firewall",
               "ssh_key", "confirm_erase", "reboot", "extra_cmdline", "firmware", "language"}


def parse_config(text):
    """JSON, atau YAML datar sederhana (`kunci: nilai`, komentar #). Tanpa dependensi."""
    text = text.strip()
    if text.startswith("{"):
        data = json.loads(text)
    else:
        data = {}
        for n, line in enumerate(text.splitlines(), 1):
            line = line.split(" #", 1)[0].rstrip() if not line.lstrip().startswith("#") else ""
            if not line.strip():
                continue
            k, sep, v = line.partition(":")
            if not sep or line[0].isspace():
                raise InstallError(T(f"config baris {n}: format harus 'kunci: nilai'", f"config line {n}: format must be 'key: value'"))
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            elif v.lower() in ("true", "yes", "ya"):
                v = True
            elif v.lower() in ("false", "no", "tidak"):
                v = False
            data[k.strip()] = v
    unknown = set(data) - CONFIG_KEYS
    if unknown:
        raise InstallError(T("kunci config tidak dikenal: ", "unknown config keys: ") + ", ".join(sorted(unknown)))
    return data


def config_to_cfg(data, disks, uefi):
    """Validasi config -> cfg installer. InstallError dengan semua masalah sekaligus."""
    errs = []
    disk = next((d for d in disks if d["path"] == data.get("disk")), None)
    if not data.get("disk"):
        errs.append(T("disk wajib diisi (mis. disk: /dev/vda)", "disk is required (e.g. disk: /dev/vda)"))
    elif not disk:
        errs.append(T(f"disk {data['disk']} tidak ditemukan", f"disk {data['disk']} not found"))
    elif disk["live"]:
        errs.append(T(f"{disk['path']} adalah media instalasi", f"{disk['path']} is the installation media"))
    elif disk["size"] < MIN_DISK_BYTES:
        errs.append(T(f"{disk['path']} terlalu kecil (minimal {human_size(MIN_DISK_BYTES)})",
                      f"{disk['path']} is too small (minimum {human_size(MIN_DISK_BYTES)})"))
    if disk and data.get("confirm_erase") != os.path.basename(disk["path"]):
        errs.append(T(f"confirm_erase harus '{os.path.basename(disk['path'])}' (pengaman: disk akan DIHAPUS)",
                      f"confirm_erase must be '{os.path.basename(disk['path'])}' (safeguard: the disk will be ERASED)"))
    hostname = data.get("hostname", "fluxa")
    user = data.get("user", "")
    tz = data.get("timezone", "UTC")
    profile = data.get("profile", "full")
    for err in (validate_hostname(hostname), validate_username(user), validate_timezone(tz)):
        if err:
            errs.append(err)
    if profile not in [p[0] for p in PROFILES]:
        errs.append(T("profile harus salah satu: ", "profile must be one of: ") + ", ".join(p[0] for p in PROFILES))
    if data.get("language", "id") not in i18n.LANGS:
        errs.append(T("language harus id atau en", "language must be id or en"))
    pw, pw_hash = data.get("password"), data.get("password_hash")
    if bool(pw) == bool(pw_hash):
        errs.append(T("isi tepat satu: password atau password_hash (disarankan, dari `openssl passwd -6`)",
                      "set exactly one: password or password_hash (recommended, from `openssl passwd -6`)"))
    elif pw and validate_password(pw):
        errs.append(validate_password(pw))
    elif pw_hash and not re.fullmatch(r"\$(6|y|5)\$\S+", pw_hash):
        errs.append(T("password_hash harus hash crypt ($6$… atau $y$…)", "password_hash must be a crypt hash ($6$… or $y$…)"))
    key = data.get("ssh_key", "")
    if key and not re.match(r"(ssh-|ecdsa-|sk-)", key):
        errs.append(T("ssh_key harus kunci publik OpenSSH (ssh-ed25519 …)", "ssh_key must be an OpenSSH public key (ssh-ed25519 …)"))
    if not re.fullmatch(r"[\w=,.:/ -]*", str(data.get("extra_cmdline", ""))):
        errs.append(T("extra_cmdline berisi karakter tidak valid", "extra_cmdline contains invalid characters"))
    if errs:
        raise InstallError(T("config tidak valid:", "invalid config:") + "\n  - " + "\n  - ".join(errs))
    return {"disk": disk, "hostname": hostname, "user": user, "password": pw, "password_hash": pw_hash,
            "tz": tz, "profile": profile, "firewall": data.get("firewall", True) is not False,
            "ssh_key": key, "uefi": uefi, "extra_cmdline": data.get("extra_cmdline", ""),
            "reboot": data.get("reboot", False) is True, "language": data.get("language") or i18n.lang()}


def docker_units(profile):
    """Perintah systemctl untuk Docker menurut profil (jejak RAM idle vs kebutuhan container)."""
    if profile == "devops":      # container harus auto-start sesudah reboot
        return [["enable", "docker", "containerd"]]
    if profile == "network":     # tidak butuh Docker sama sekali
        return [["disable", "docker", "containerd", "docker.socket"]]
    # full/dev: dockerd baru jalan saat `docker` pertama dipakai (socket activation)
    return [["disable", "docker", "containerd"], ["enable", "docker.socket"]]


def fstab(uuid, esp_uuid=None):
    s = (f"# /etc/fstab - dibuat oleh installer Fluxa OS. Swap memakai zram (tanpa partisi swap).\n"
         f"UUID={uuid}  /  ext4  errors=remount-ro,noatime  0  1\n")
    if esp_uuid:
        s += f"UUID={esp_uuid}  /boot/efi  vfat  umask=0077  0  1\n"
    return s


def layout(disk, uefi):
    """Rencana partisi -> (perintah parted, partisi root, partisi ESP atau None)."""
    if uefi:
        cmd = ["parted", "-s", disk, "mklabel", "gpt",
               "mkpart", "ESP", "fat32", "1MiB", "513MiB", "set", "1", "esp", "on",
               "mkpart", "fluxa-root", "ext4", "513MiB", "100%"]
        return cmd, part_path(disk, 2), part_path(disk, 1)
    cmd = ["parted", "-s", disk, "mklabel", "msdos", "mkpart", "primary", "ext4", "1MiB", "100%",
           "set", "1", "boot", "on"]
    return cmd, part_path(disk, 1), None


def grub_commands(disk, uefi):
    """Perintah grub-install (dijalankan di chroot). UEFI juga dipasang ke jalur fallback EFI/BOOT/BOOTX64.EFI
    agar tetap boot walau firmware/VM tidak menyimpan entri NVRAM."""
    if uefi:
        base = ["grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi", "--bootloader-id=fluxa"]
        return [(base + ["--removable"], True), (base + ["--recheck"], False)]
    return [(["grub-install", "--target=i386-pc", "--recheck", disk], True)]


def hosts(hostname):
    return (f"127.0.0.1 localhost\n127.0.1.1 {hostname}\n\n"
            "::1 localhost ip6-localhost ip6-loopback\nff02::1 ip6-allnodes\nff02::2 ip6-allrouters\n")


# ---------- eksekusi ----------

class Runner:
    def __init__(self, dry_run=False):
        self.dry_run = dry_run

    def run(self, cmd, input=None, check=True, quiet=True):
        if self.dry_run:
            print(ui.paint("  $ " + " ".join(cmd), "gray"))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        r = subprocess.run(cmd, input=input, text=True, capture_output=True)
        if check and r.returncode != 0:
            raise InstallError(T("Perintah gagal: ", "Command failed: ") + f"{' '.join(cmd)}\n{(r.stderr or r.stdout).strip()[-600:]}")
        return r

    def chroot(self, target, cmd, input=None, check=True):
        return self.run(["chroot", target] + cmd, input=input, check=check)

    def write(self, path, content, mode=0o644):
        if self.dry_run:
            print(ui.paint(f"  > tulis {path} ({len(content)} byte)", "gray"))
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(content)
        os.chmod(path, mode)


def on_disk(dev, disk):
    """True bila `dev` adalah disk itu sendiri atau salah satu partisinya (sda1, nvme0n1p2, loop0p1)."""
    name, base = os.path.basename(dev), os.path.basename(disk)
    if name == base:
        return True
    rest = name[len(base):] if name.startswith(base) else ""
    if base[-1].isdigit():
        return rest.startswith("p") and rest[1:].isdigit()
    return rest.isdigit()


def target_swaps(disk, runner=None):
    """Swap AKTIF yang berada di disk tujuan (dari /proc/swaps)."""
    if runner is not None and runner.dry_run:
        return []
    try:
        with open("/proc/swaps") as f:
            rows = [l.split() for l in f.read().splitlines()[1:]]
    except OSError:
        return []
    return [r[0] for r in rows if r and on_disk(r[0], disk)]


def ensure_uuid_link(runner, dev):
    """Pastikan /dev/disk/by-uuid/<uuid> -> dev ada (seperti yang dibuat udev)."""
    if runner.dry_run:
        print(ui.paint(f"  > /dev/disk/by-uuid/<uuid> -> {dev}", "gray"))
        return
    uuid = runner.run(["blkid", "-s", "UUID", "-o", "value", dev], check=False).stdout.strip()
    if not uuid:
        return
    link = f"/dev/disk/by-uuid/{uuid}"
    if not os.path.exists(link):
        os.makedirs("/dev/disk/by-uuid", exist_ok=True)
        os.symlink(os.path.relpath(os.path.realpath(dev), "/dev/disk/by-uuid"), link)


def wait_for_devices(paths, timeout=15.0):
    """Tunggu node partisi muncul setelah parted (di VM, udev kadang terlambat)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if all(os.path.exists(p) for p in paths):
            return
        subprocess.run(["udevadm", "settle"], capture_output=True)
        time.sleep(0.5)
    missing = [p for p in paths if not os.path.exists(p)]
    raise InstallError(T("Partisi tidak muncul: ", "Partitions did not appear: ") + ", ".join(missing))


LIVE_KERNELS = ("/cdrom/casper/vmlinuz", "/run/live/medium/casper/vmlinuz", "/run/live/medium/live/vmlinuz")


def kernel_release(target):
    """Versi kernel untuk sistem terpasang: kernel sesi live bila modulnya ada di target, selain itu yang terbaru."""
    live = os.uname().release
    mods = os.path.join(target, "lib/modules")
    if os.path.isdir(os.path.join(mods, live)):
        return live
    try:
        found = sorted(os.listdir(mods))
    except OSError:
        found = []
    if not found:
        raise InstallError(T("Modul kernel tidak ada di sistem tujuan (/lib/modules).",
                             "No kernel modules in the target system (/lib/modules)."))
    return found[-1]


def ensure_kernel(runner, target):
    """Pastikan /boot/vmlinuz-<versi> ada di target. live-build dapat memindahkan kernel ke casper/ di media,
    sehingga /boot hasil salinan squashfs kosong; tanpa ini GRUB tidak menemukan kernel."""
    if runner.dry_run:
        print(ui.paint("  > " + T("pastikan kernel di /boot (salin dari media live bila perlu)",
                                  "ensure a kernel in /boot (copy from the live media if needed)"), "gray"))
        return os.uname().release if os.path.isdir(f"/lib/modules/{os.uname().release}") else "<kernel>"
    kver = kernel_release(target)
    dst = os.path.join(target, "boot", f"vmlinuz-{kver}")
    if not os.path.exists(dst):
        src = next((k for k in LIVE_KERNELS if os.path.exists(k)), None)
        if not src or kver != os.uname().release:
            raise InstallError(T(f"Kernel {kver} tidak ditemukan di /boot maupun media live.",
                                 f"Kernel {kver} not found in /boot or on the live media."))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        runner.run(["cp", src, dst])
        runner.run(["chmod", "600", dst])
    return kver


def live_source():
    for p in LIVE_SOURCES:
        if os.path.isdir(p):
            return p
    return None


def is_live():
    try:
        with open("/proc/cmdline") as f:
            cmdline = f.read()
    except OSError:
        return False
    return "boot=casper" in cmdline or "boot=live" in cmdline


def is_uefi():
    return os.path.isdir("/sys/firmware/efi")


REQUIRED_TOOLS = ("parted", "rsync", "mkfs.ext4", "grub-install", "update-grub", "lsblk", "blkid", "chroot")


def preflight(dry_run, force, uefi=False):
    problems = []
    if not dry_run:
        if os.geteuid() != 0:
            problems.append(T("Harus dijalankan sebagai root: sudo flux install", "Must run as root: sudo flux install"))
        if not is_live() and not force:
            problems.append(T("Bukan sesi live Fluxa OS. Installer hanya untuk media ISO (gunakan --force bila yakin).",
                              "Not a Fluxa OS live session. The installer is for the ISO media only (use --force if sure)."))
        if live_source() is None:
            problems.append(T("Sumber sistem live (/rofs) tidak ditemukan.", "Live system source (/rofs) not found."))
        path = os.environ.get("PATH", "/usr/sbin:/usr/bin:/sbin:/bin").split(":")
        path += ["/usr/sbin", "/sbin"]
        for tool in REQUIRED_TOOLS + (("mkfs.vfat",) if uefi else ()):
            if not any(os.access(os.path.join(p, tool), os.X_OK) for p in path):
                problems.append(T("Tool tidak ditemukan: ", "Tool not found: ") + tool)
    return problems


def list_disks():
    r = subprocess.run(["lsblk", "-J", "-b", "-d", "-o", "NAME,SIZE,MODEL,TYPE,RM,TRAN"],
                       capture_output=True, text=True)
    # -d menyembunyikan anak; ambil juga mountpoint lewat panggilan kedua
    full = subprocess.run(["lsblk", "-J", "-b", "-o", "NAME,SIZE,MODEL,TYPE,RM,TRAN,MOUNTPOINTS"],
                          capture_output=True, text=True)
    return parse_lsblk(full.stdout if full.returncode == 0 else r.stdout)


# ---------- layar ----------

def stage(name):
    """Nama tahap instalasi dalam bahasa aktif (dipakai untuk daftar tahap dan label progres)."""
    return T(*{
        "disk": ("Menyiapkan disk", "Preparing the disk"),
        "fs": ("Membuat filesystem", "Creating filesystems"),
        "copy": ("Menyalin sistem Fluxa OS", "Copying the Fluxa OS system"),
        "config": ("Mengonfigurasi sistem", "Configuring the system"),
        "boot": ("Memasang bootloader GRUB", "Installing the GRUB bootloader"),
        "tidy": ("Merapikan", "Finishing up"),
    }[name])


def install_stages():
    return [stage(k) for k in ("disk", "fs", "copy", "config", "boot", "tidy")]


INSTALL_TIPS = [
    ("ketik `flux` setelah login: kartu kesehatan server dalam satu layar",
     "type `flux` after login: a one-screen server health card"),
    ("`flux why :22` menjelaskan siapa yang membuka port 22, sejak kapan, dan apakah firewall mengizinkan",
     "`flux why :22` explains who opened port 22, since when, and whether the firewall allows it"),
    ("`flux history` mencatat setiap perubahan /etc; `sudo flux undo <id>` mengembalikannya",
     "`flux history` records every /etc change; `sudo flux undo <id>` reverts it"),
    ("`sudo flux harden --apply` menerapkan saran keamanan dan bisa di-rollback",
     "`sudo flux harden --apply` applies security advice and can be rolled back"),
    ("`flux mirror` memilih mirror APT Indonesia tercepat untuk server Anda",
     "`flux mirror` picks the fastest Indonesian APT mirror for your server"),
    ("`flux fetch` menampilkan detail sistem dengan logo shuriken Fluxa",
     "`flux fetch` shows system details with the Fluxa shuriken logo"),
    ("`sudo flux get kubectl` memasang kubectl dari sumber resmi dengan checksum terverifikasi",
     "`sudo flux get kubectl` installs kubectl from the official source with a verified checksum"),
    ("`flux lang en` / `flux lang id` mengganti bahasa kapan saja",
     "`flux lang en` / `flux lang id` switches the language at any time"),
]


def screen_language():
    """Layar pertama installer: pilih bahasa (Bahasa Indonesia / English)."""
    tui.header(__version__)
    from . import galaxy
    if galaxy.can_animate() and ui.width_cols() >= 78:
        galaxy.play(ui.banner_text(__version__, VENDOR, SITE, DOWNLOAD), duration=2.6)
    else:
        print(ui.banner(__version__, VENDOR, SITE, DOWNLOAD))
    print()
    cur = i18n.lang()
    i = tui.select("Bahasa / Language", [("Bahasa Indonesia", "id"), ("English", "en")], 0 if cur == "id" else 1)
    i18n.set_lang("id" if i == 0 else "en")
    return i18n.lang()
QUICK_DEFAULTS = {"hostname": "fluxa", "tz": "Asia/Jakarta", "profile": "full", "firewall": True}


def screen_welcome():
    """Layar pembuka. Return 'quick' atau 'custom'."""
    tui.header(__version__)
    print(ui.banner(__version__, VENDOR, SITE, DOWNLOAD))
    print()
    dot = ui.paint("◆", "magenta")
    lines = [
        ui.paint(T("Selamat datang di installer Fluxa OS", "Welcome to the Fluxa OS installer"), "bold", "cyan"),
        "",
        f" {dot} " + T(f"Kartu kesehatan server: ketik {ui.paint('flux', 'cyan')} setelah login",
                       f"Server health card: type {ui.paint('flux', 'cyan')} after login"),
        f" {dot} {ui.paint('flux why', 'cyan')}  " + T("telusuri port, layanan, dan RAM sampai ke akarnya",
                                                      "trace ports, services and RAM to the root cause"),
        f" {dot} {ui.paint('flux history', 'cyan')} + {ui.paint('undo', 'cyan')}  "
        + T("setiap perubahan /etc tercatat dan bisa dikembalikan", "every /etc change is recorded and revertible"),
        f" {dot} " + T("Ringan: tanpa snap, zram + earlyoom, daemon opsional mati",
                       "Lightweight: no snap, zram + earlyoom, optional daemons off"),
    ]
    print(tui.box(lines, "FLUXA OS", "magenta"))
    print()
    i = tui.select(T("Pilih cara instalasi", "Choose how to install"), [
        (T("Instalasi Cepat", "Quick Install"), T("disarankan: cukup nama pengguna & password, sisanya pilihan terbaik",
                                                  "recommended: just a username & password, the best defaults for the rest")),
        (T("Kustom", "Custom"), T("pilih sendiri disk, nama komputer, zona waktu, profil, firewall",
                                  "choose disk, hostname, time zone, profile, firewall yourself")),
    ])
    return "quick" if i == 0 else "custom"


def usable_disks(disks):
    return [d for d in disks if not d["live"] and d["size"] >= MIN_DISK_BYTES]


def quick_flow(disks, uefi):
    """Instalasi Cepat: 2 langkah (3 bila ada lebih dari satu disk)."""
    usable = usable_disks(disks)
    total = 2 if len(usable) == 1 else 3
    if not usable:
        raise InstallError(T("Tidak ada disk yang cocok (minimal 8 GB).", "No suitable disk (minimum 8 GB)."))
    step = 1
    if len(usable) == 1:
        disk = usable[0]
    else:
        disk = screen_disk(disks, step, total)
        step += 1
    tui.header(__version__, step, total, T("Akun Anda", "Your account"))
    d = disk
    print(ui.paint(f"  Disk: {d['path']} ({human_size(d['size'])}, {d['model']})  ·  "
                   + T("zona waktu WIB  ·  profil Lengkap  ·  firewall aktif", "time zone WIB  ·  Full profile  ·  firewall on")
                   + "\n", "gray"))
    user, pw = ask_account()
    cfg = dict(QUICK_DEFAULTS, disk=disk, user=user, password=pw, uefi=uefi)
    cfg["_step"] = (step + 1, total)
    return cfg


def screen_disk(disks, step=1, total=TOTAL_STEPS):
    tui.header(__version__, step, total, T("Pilih disk tujuan", "Choose the target disk"))
    usable = [d for d in disks if not d["live"] and d["size"] >= MIN_DISK_BYTES]
    for d in disks:
        if d["live"]:
            print(ui.paint(T(f"  (disembunyikan: {d['path']} - media instalasi)", f"  (hidden: {d['path']} - installation media)"), "gray"))
        elif d["size"] < MIN_DISK_BYTES:
            print(ui.paint(T(f"  (disembunyikan: {d['path']} - terlalu kecil, minimal {human_size(MIN_DISK_BYTES)})",
                             f"  (hidden: {d['path']} - too small, minimum {human_size(MIN_DISK_BYTES)})"), "gray"))
    if not usable:
        raise InstallError(T("Tidak ada disk yang cocok (minimal 8 GB).", "No suitable disk (minimum 8 GB)."))
    opts = [(f"{d['path']}  {human_size(d['size'])}",
             f"{d['model']}{'  USB' if d['tran'] == 'usb' else ''}{T('  (ada partisi terpasang)', '  (has mounted partitions)') if d['mounted'] else ''}")
            for d in usable]
    print(ui.paint(T("  SEMUA DATA pada disk yang dipilih akan DIHAPUS.\n", "  ALL DATA on the selected disk will be ERASED.\n"), "red", "bold"))
    return usable[tui.select("Disk", opts)]


def screen_identity():
    tui.header(__version__, 2, TOTAL_STEPS, T("Nama komputer", "Hostname"))
    return tui.ask("Hostname", "fluxa", validate_hostname)


def screen_account():
    tui.header(__version__, 3, TOTAL_STEPS, T("Akun pengguna", "User account"))
    return ask_account()


def ask_account():
    user = tui.ask("Username", None, validate_username)
    while True:
        pw = tui.ask("Password", None, validate_password, secret=True)
        if tui.ask(T("Ulangi password", "Repeat password"), None, secret=True) == pw:
            return user, pw
        print(ui.paint(T("  Password tidak sama, ulangi.", "  Passwords do not match, try again."), "red"))


def screen_timezone():
    tui.header(__version__, 4, TOTAL_STEPS, T("Zona waktu", "Time zone"))
    opts = [(n, T(*d)) for n, d in TIMEZONES] + [(T("Lainnya", "Other"), T("ketik manual, mis. Asia/Singapore", "type it, e.g. Asia/Singapore"))]
    i = tui.select(T("Zona waktu", "Time zone"), opts)
    if i < len(TIMEZONES):
        return TIMEZONES[i][0]
    return tui.ask(T("Zona waktu", "Time zone"), "UTC", validate_timezone)


def screen_profile():
    tui.header(__version__, 5, TOTAL_STEPS, T("Profil penggunaan", "Usage profile"))
    print(ui.paint(T("  Semua profil memakai image yang sama; profil menentukan layanan bawaan.\n",
                     "  All profiles use the same image; the profile decides which services run by default.\n"), "gray"))
    i = tui.select(T("Profil", "Profile"), [(T(*n), T(*d)) for _, n, d in PROFILES])
    return PROFILES[i][0]


def screen_options():
    tui.header(__version__, 6, TOTAL_STEPS, T("Keamanan", "Security"))
    return tui.confirm(T("Aktifkan firewall (ufw) dengan SSH diizinkan?", "Enable the firewall (ufw) with SSH allowed?"), True)


def screen_confirm(cfg):
    step, total = cfg.get("_step", (7, TOTAL_STEPS))
    tui.header(__version__, step, total, T("Konfirmasi", "Confirm"))
    d = cfg["disk"]
    rows = [
        ("Disk", f"{d['path']}  ({human_size(d['size'])}, {d['model']})"),
        ("Hostname", cfg["hostname"]), (T("Pengguna", "User"), cfg["user"] + "  (sudo)"),
        (T("Zona waktu", "Time zone"), cfg["tz"]), (T("Profil", "Profile"), profile_name(cfg["profile"])),
        ("Firewall", T("aktif (SSH diizinkan, rate-limit)", "on (SSH allowed, rate-limited)") if cfg["firewall"]
         else T("tidak diaktifkan", "not enabled")),
        ("Boot", "UEFI (GPT + ESP)" if cfg.get("uefi") else "BIOS/legacy (MBR)"),
        (T("Bahasa", "Language"), i18n.LANGS[i18n.lang()]),
    ]
    print(tui.box([f"{ui.paint(f'{k:12}', 'gray')} {ui.paint(v, 'bold')}" for k, v in rows], T("RINGKASAN", "SUMMARY"), "cyan"))
    print(ui.paint(T(f"\n  PERINGATAN: seluruh isi {d['path']} akan dihapus permanen.",
                     f"\n  WARNING: all contents of {d['path']} will be permanently erased."), "red", "bold"))
    want = os.path.basename(d["path"])
    got = input(ui.paint(T(f"  Ketik '{want}' untuk melanjutkan (atau ENTER untuk batal): ",
                           f"  Type '{want}' to continue (or ENTER to cancel): "), "yellow")).strip()
    return got == want


# ---------- proses instalasi ----------

def install(cfg, runner, target="/target"):
    disk, uefi = cfg["disk"]["path"], cfg.get("uefi", False)
    part_cmd, part, esp = layout(disk, uefi)
    prog = tui.Progress(stages=install_stages(), tips=[T(*t) for t in INSTALL_TIPS])
    mounted = []

    def mount(*args, tgt):
        runner.run(["mount", *args, tgt])
        mounted.append(tgt)

    try:
        prog.update(2, stage("disk"))
        if not runner.dry_run:
            lsblk = runner.run(["lsblk", "-ln", "-o", "NAME,MOUNTPOINT", disk], check=False).stdout
            for line in lsblk.splitlines():
                p = line.split()
                if len(p) == 2 and p[1] != "/" and not p[1].startswith(("/run/live", "/cdrom")):
                    runner.run(["umount", "-l", p[1]], check=False)
        # Hanya swap yang berada di disk tujuan. JANGAN `swapoff -a`: zram sesi live dibutuhkan selama
        # penyalinan di VM ber-RAM kecil (mis. VirtualBox 1 GB).
        for dev in target_swaps(disk, runner):
            runner.run(["swapoff", dev], check=False)
        runner.run(["wipefs", "-a", disk], check=False)
        runner.run(part_cmd)
        runner.run(["partprobe", disk], check=False)
        runner.run(["udevadm", "settle"], check=False)
        if not runner.dry_run:
            wait_for_devices([p for p in (part, esp) if p])

        prog.update(8, stage("fs"))
        runner.run(["mkfs.ext4", "-F", "-q", "-L", "fluxa-root", part])
        os.makedirs(target, exist_ok=True) if not runner.dry_run else None
        mount(part, tgt=target)
        if esp:
            runner.run(["mkfs.vfat", "-F", "32", "-n", "FLUXA-ESP", esp])

        prog.update(10, stage("copy"))
        src = live_source() or "/rofs"
        copy_system(runner, src.rstrip("/") + "/", target + "/", prog)

        prog.update(78, stage("config"))
        for m, kind in (("/dev", "--bind"), ("/proc", "--bind"), ("/sys", "--bind"), ("/run", "--bind")):
            runner.run(["mount", kind, m, target + m])
            mounted.append(target + m)
        if esp:
            runner.run(["mkdir", "-p", target + "/boot/efi"])
            mount(esp, tgt=target + "/boot/efi")
            if runner.run(["mount", "-t", "efivarfs", "efivarfs", target + "/sys/firmware/efi/efivars"],
                          check=False).returncode == 0:
                mounted.append(target + "/sys/firmware/efi/efivars")
        configure(cfg, runner, target, part, esp)

        prog.update(90, stage("boot") + (" (UEFI)" if uefi else " (BIOS)"))
        for cmd, required in grub_commands(disk, uefi):
            runner.chroot(target, cmd, check=required)
        # grub-mkconfig hanya menulis root=UUID=... bila /dev/disk/by-uuid/<uuid> ada (dibuat udev).
        # Bila udev terlambat, ia jatuh ke root=/dev/sdX yang bisa berubah nama -> gagal boot.
        for dev in (part, esp):
            if dev:
                ensure_uuid_link(runner, dev)
        runner.chroot(target, ["update-grub"])

        prog.update(97, stage("tidy"))
    finally:
        runner.run(["sync"], check=False)
        for m in reversed(mounted):
            runner.run(["umount", "-l", m], check=False)
    prog.done(T("Instalasi selesai", "Installation complete"))


def copy_system(runner, src, dst, prog):
    cmd = ["rsync", "-aHAXx", "--info=progress2", "--no-inc-recursive", src, dst]
    if runner.dry_run:
        print(ui.paint("  $ " + " ".join(cmd), "gray"))
        return
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    buf = b""
    while True:
        chunk = p.stdout.read(256)
        if not chunk:
            break
        buf = (buf + chunk)[-200:]
        m = re.findall(rb"(\d+)%", buf)
        if m:
            prog.update(10 + int(m[-1]) * 0.68, stage("copy"))
    err = p.stderr.read().decode(errors="replace")
    if p.wait() != 0:
        raise InstallError(T("Penyalinan sistem gagal:\n", "Copying the system failed:\n") + err[-600:])


def configure(cfg, runner, t, part, esp=None):
    uuid, esp_uuid = "<UUID>", "<ESP-UUID>" if esp else None
    if not runner.dry_run:
        uuid = runner.run(["blkid", "-s", "UUID", "-o", "value", part]).stdout.strip()
        if esp:
            esp_uuid = runner.run(["blkid", "-s", "UUID", "-o", "value", esp]).stdout.strip()
        if not uuid or (esp and not esp_uuid):
            raise InstallError(T("UUID partisi tidak terbaca.", "Could not read the partition UUID."))
    runner.write(f"{t}/etc/fstab", fstab(uuid, esp_uuid))
    runner.write(f"{t}/etc/hostname", cfg["hostname"] + "\n")
    runner.write(f"{t}/etc/hosts", hosts(cfg["hostname"]))
    runner.write(f"{t}/etc/default/grub", grub_default(cfg.get("extra_cmdline", "")))
    runner.write(f"{t}/etc/netplan/01-fluxa.yaml", netplan_yaml(), 0o600)
    runner.write(f"{t}/etc/timezone", cfg["tz"] + "\n")
    runner.write(f"{t}/etc/flux/profile", cfg["profile"] + "\n")
    runner.write(f"{t}/etc/flux/lang", cfg.get("language", i18n.lang()) + "\n")
    runner.write(f"{t}/etc/flux/installed", f"{__version__} {time.strftime('%Y-%m-%d')} "
                 f"{'uefi' if esp else 'bios'}\n")
    runner.run(["ln", "-sf", f"/usr/share/zoneinfo/{cfg['tz']}", f"{t}/etc/localtime"])
    runner.write(f"{t}/etc/default/locale", "LANG=C.UTF-8\n")

    # Identitas unik per instalasi
    runner.run(["rm", "-f", f"{t}/etc/machine-id", f"{t}/var/lib/dbus/machine-id"])
    runner.chroot(t, ["systemd-machine-id-setup"])
    runner.run(["sh", "-c", f"rm -f {t}/etc/ssh/ssh_host_*"])
    runner.chroot(t, ["ssh-keygen", "-A"])

    # Akun: pengguna dipilih; root dikunci
    runner.chroot(t, ["useradd", "-m", "-s", "/bin/zsh", "-G", "sudo,docker", cfg["user"]])
    if cfg.get("password_hash"):
        runner.chroot(t, ["chpasswd", "-e"], input=f"{cfg['user']}:{cfg['password_hash']}\n")
    else:
        runner.chroot(t, ["chpasswd"], input=f"{cfg['user']}:{cfg['password']}\n")
    runner.chroot(t, ["passwd", "-l", "root"], check=False)
    if cfg.get("ssh_key"):
        home = f"{t}/home/{cfg['user']}"
        runner.write(f"{home}/.ssh/authorized_keys", cfg["ssh_key"].strip() + "\n", 0o600)
        runner.run(["chmod", "700", f"{home}/.ssh"])
        runner.chroot(t, ["chown", "-R", f"{cfg['user']}:{cfg['user']}", f"/home/{cfg['user']}/.ssh"])

    # Layanan menurut profil
    runner.chroot(t, ["systemctl", "enable", "systemd-networkd", "systemd-resolved"], check=False)
    for cmd in docker_units(cfg["profile"]):
        runner.chroot(t, ["systemctl"] + cmd, check=False)
    # Ringan saat idle: daemon opsional dimatikan (bisa dinyalakan lagi: sudo systemctl enable --now <nama>)
    # Satu per satu: `systemctl disable a b c` membatalkan SEMUA bila satu unit tidak ada
    for unit in LEAN_DISABLE:
        runner.chroot(t, ["systemctl", "disable", unit], check=False)
    if cfg["firewall"]:
        # rate-limit SSH (maks. 6 koneksi baru/30 detik per IP) menggantikan fail2ban
        runner.chroot(t, ["ufw", "limit", "22/tcp"], check=False)
        runner.run(["sed", "-i", "s/^ENABLED=.*/ENABLED=yes/", f"{t}/etc/ufw/ufw.conf"], check=False)

    # Komponen khusus media live tidak dibutuhkan di sistem terpasang
    runner.chroot(t, ["dpkg", "--purge", "casper"], check=False)
    kver = ensure_kernel(runner, t)
    # -c membuat initrd baru untuk kernel yang dipakai media live (selalu ada modulnya di squashfs)
    runner.chroot(t, ["update-initramfs", "-c" if not runner.dry_run and not
                      os.path.exists(f"{t}/boot/initrd.img-{kver}") else "-u", "-k", kver])


def screen_done(cfg):
    tui.header(__version__)
    print(ui.banner(__version__, VENDOR, SITE, DOWNLOAD))
    print()
    tui.typewrite(ui.paint(T("  Fluxa OS berhasil dipasang. Selamat datang!", "  Fluxa OS is installed. Welcome!"), "bold", "green"))
    print(tui.box([
        f"{ui.paint('Login', 'gray')}       {ui.paint(cfg['user'] + '@' + cfg['hostname'], 'bold')}",
        f"{ui.paint('Boot', 'gray')}        {'UEFI' if cfg.get('uefi') else 'BIOS'}  ·  {T('zona waktu', 'time zone')} {cfg['tz']}",
        "",
        ui.paint(T("Langkah pertama:", "First steps:"), "bold"),
        f"  {ui.paint('flux', 'cyan')}                 " + T("kartu kesehatan server", "server health card"),
        f"  {ui.paint('flux fetch', 'cyan')}           " + T("detail sistem + logo Fluxa", "system details + Fluxa logo"),
        f"  {ui.paint('sudo flux mirror --apply', 'cyan')}  " + T("pakai mirror APT Indonesia tercepat", "use the fastest Indonesian APT mirror"),
        f"  {ui.paint('sudo flux harden', 'cyan')}     " + T("rencana pengamanan (bisa rollback)", "hardening plan (with rollback)"),
        "",
        ui.paint(T(f"Dokumentasi: {DOWNLOAD}   Resmi: {SITE}", f"Docs: {DOWNLOAD}   Official: {SITE}"), "gray"),
    ], T("SIAP", "READY"), "green"))
    print(ui.paint(T("\n  Setelah reboot, menu ISO otomatis memilih sistem terpasang. Cabut ISO kapan saja\n"
                     "  (VirtualBox: Devices > Optical Drives > Remove disk).",
                     "\n  After reboot the ISO menu picks the installed system automatically. Remove the ISO any time\n"
                     "  (VirtualBox: Devices > Optical Drives > Remove disk)."), "gray"))


def main_unattended(data, disks, uefi, runner, target):
    try:
        cfg = config_to_cfg(data, disks, uefi)
    except InstallError as e:
        print(ui.paint(str(e), "red", "bold"))
        return 2
    d = cfg["disk"]
    i18n.set_lang(cfg["language"])
    print(ui.paint(f"Fluxa OS {__version__}: " + T(f"instalasi tanpa interaksi ke {d['path']}", f"unattended install to {d['path']}")
                   + f" ({human_size(d['size'])}, {'UEFI' if uefi else 'BIOS'}, {T('profil', 'profile')} {cfg['profile']})", "bold", "cyan"))
    try:
        install(cfg, runner, target)
    except InstallError as e:
        print(ui.paint(T("Instalasi gagal: ", "Installation failed: ") + str(e), "red", "bold"))
        return 1
    print(ui.paint(f"FLUX-INSTALL-OK {cfg['user']}@{cfg['hostname']}", "green", "bold"))
    if cfg["reboot"] and not runner.dry_run:
        reboot_live()
    return 0


def reboot_live():
    """Reboot dari sesi live. Shutdown normal bisa macet berulang kali mencoba melepas /cdrom (media live
    adalah sumber root), jadi setelah sync kita reboot paksa: disk tujuan sudah dilepas & di-sync, dan sesi
    live tidak menyimpan data apa pun."""
    subprocess.run(["sync"])
    if subprocess.run(["systemctl", "reboot", "-ff"]).returncode != 0:
        subprocess.run(["reboot", "-f"])


def run_install(cfg, runner, args):
    tui.header(__version__)
    print(ui.paint(T(f"  Memasang Fluxa OS v{__version__} “Nova” - jangan matikan komputer.\n",
                     f"  Installing Fluxa OS v{__version__} “Nova” - do not turn off the computer.\n"), "bold", "cyan"))
    install(cfg, runner, args.target)
    screen_done(cfg)
    if not args.dry_run and tui.confirm(T("\n  Reboot sekarang?", "\n  Reboot now?"), True):
        reboot_live()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="flux install", description=T("Installer Fluxa OS (juga: flux-install)",
                                                                    "Fluxa OS installer (also: flux-install)"))
    ap.add_argument("--dry-run", action="store_true", help=T("hanya cetak perintah, tidak menyentuh disk",
                                                             "only print commands, never touch the disk"))
    ap.add_argument("--force", action="store_true", help=T("lewati pemeriksaan sesi live", "skip the live-session check"))
    ap.add_argument("--lang", choices=sorted(i18n.LANGS), help=T("bahasa installer & sistem (tanpa ditanya)",
                                                                 "installer & system language (no prompt)"))
    ap.add_argument("--target", default="/target")
    ap.add_argument("--firmware", choices=["auto", "bios", "uefi"], default="auto",
                    help=T("mode boot sistem terpasang (auto = sama dengan mode boot sesi live)",
                           "boot mode of the installed system (auto = same as the live session)"))
    ap.add_argument("--config", metavar="BERKAS",
                    help=T("instalasi tanpa interaksi dari berkas YAML/JSON (lihat docs/install-config.yaml)",
                           "unattended install from a YAML/JSON file (see docs/install-config.yaml)"))
    args = ap.parse_args(argv)
    if args.lang:
        i18n.set_lang(args.lang)
    data = None
    if args.config:
        try:
            with open(args.config) as f:
                data = parse_config(f.read())
        except (OSError, ValueError, InstallError) as e:
            print(ui.paint(T("Config tidak bisa dibaca: ", "Cannot read config: ") + str(e), "red", "bold"))
            return 2
        if args.firmware == "auto" and data.get("firmware") in ("bios", "uefi"):
            args.firmware = data["firmware"]
    uefi = is_uefi() if args.firmware == "auto" else args.firmware == "uefi"

    problems = preflight(args.dry_run, args.force, uefi)
    if problems:
        print(ui.paint(T("Tidak dapat memulai instalasi:", "Cannot start the installation:"), "red", "bold"))
        for p in problems:
            print(f"  - {p}")
        return 1
    runner = Runner(args.dry_run)
    disks = list_disks() if not args.dry_run else [{
        "path": "/dev/vda", "size": 20 * 1000 ** 3, "model": "DRY-RUN", "tran": "",
        "removable": False, "live": False, "mounted": False}]
    if data is not None:
        return main_unattended(data, disks, uefi, runner, args.target)
    try:
        if not args.lang:
            screen_language()
        if screen_welcome() == "quick":
            cfg = quick_flow(disks, uefi)
            if not screen_confirm(cfg):
                print(ui.paint(T("\n  Dibatalkan. Tidak ada perubahan pada disk.", "\n  Cancelled. The disk was not changed."), "yellow"))
                return 0
            return run_install(cfg, runner, args)
        cfg = {"disk": screen_disk(disks), "hostname": screen_identity(), "uefi": uefi}
        cfg["user"], cfg["password"] = screen_account()
        cfg["tz"], cfg["profile"] = screen_timezone(), screen_profile()
        cfg["firewall"] = screen_options()
        if not screen_confirm(cfg):
            print(ui.paint(T("\n  Dibatalkan. Tidak ada perubahan pada disk.", "\n  Cancelled. The disk was not changed."), "yellow"))
            return 0
        return run_install(cfg, runner, args)
    except InstallError as e:
        print(ui.paint(T("\n  Instalasi gagal: ", "\n  Installation failed: ") + str(e), "red", "bold"))
        return 1
    except (KeyboardInterrupt, EOFError):
        print(ui.paint(T("\n  Dibatalkan.", "\n  Cancelled."), "yellow"))
        return 130

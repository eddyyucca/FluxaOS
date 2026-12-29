#!/usr/bin/env python3
"""Boot disk Fluxa OS yang SUDAH terpasang (hasil `make install-test`) di QEMU dengan perangkat ala
VirtualBox (SATA/AHCI + Intel e1000), login lewat serial, lalu jalankan perintah flux.

Pemakaian: boot_installed.py <disk.img> <bios|uefi> [timeout_detik]
Exit 0 hanya bila sistem boot sampai login dan semua pemeriksaan lulus.
"""
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time

img, mode = sys.argv[1], sys.argv[2]
timeout = int(sys.argv[3]) if len(sys.argv) > 3 else 1200
USER, PASSWORD = "admin", "fluxa-uji-123"
qemu = shutil.which("qemu-system-x86_64")
if not qemu:
    sys.exit("qemu-system-x86_64 tidak ditemukan")
share = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(qemu))), "share", "qemu")
cmd = [qemu, "-m", "2048", "-smp", "2", "-display", "none", "-serial", "stdio", "-no-reboot",
       "-drive", f"file={img},if=none,id=d0,format=raw", "-device", "ich9-ahci,id=ahci",
       "-device", "ide-hd,drive=d0,bus=ahci.0", "-nic", "user,model=e1000"]
if mode == "uefi":
    pairs = [("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),       # Ubuntu (paket ovmf)
             (os.path.join(share, "edk2-x86_64-code.fd"), os.path.join(share, "edk2-i386-vars.fd")),  # Homebrew
             ("/usr/share/ovmf/OVMF.fd", "")]
    code, vars_src = next((c, v) for c, v in pairs if os.path.exists(c))
    vars_copy = os.path.join(tempfile.mkdtemp(), "vars.fd")
    if vars_src and os.path.exists(vars_src):
        shutil.copy(vars_src, vars_copy)
        cmd += ["-drive", f"if=pflash,format=raw,readonly=on,file={code}", "-drive", f"if=pflash,format=raw,file={vars_copy}"]
    else:  # tanpa berkas vars: OVMF memakai variabel volatil (cukup untuk boot lewat EFI/BOOT/BOOTX64.EFI)
        cmd += ["-drive", f"if=pflash,format=raw,readonly=on,file={code}"]
accel = "kvm" if os.path.exists("/dev/kvm") else "tcg"
cmd += ["-accel", accel] + (["-cpu", "host"] if accel == "kvm" else ["-cpu", "max"])

ANSI = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]|\r")
p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
raw, pos, t0 = bytearray(), 0, time.time()


def text():
    return ANSI.sub(b"", bytes(raw)).decode("utf-8", "replace")


def send(s):
    p.stdin.write(s.encode())
    p.stdin.flush()


def wait(pattern, secs):
    global pos
    end, rx = time.time() + secs, re.compile(pattern)
    while time.time() < end and p.poll() is None:
        r, _, _ = select.select([p.stdout], [], [], 1.0)
        if r:
            chunk = os.read(p.stdout.fileno(), 65536)
            if not chunk:
                break
            raw.extend(chunk)
        m = rx.search(text(), pos)
        if m:
            pos = m.end()
            return m
    return None


def run(command, secs=180):
    marker = f"__RC{int(time.time() * 1000) % 100000}__"
    send(f"{command}; echo {marker}$?\n")
    m = wait(re.escape(marker) + r"(\d+)", secs)
    if not m:
        return None, ""
    # Potong pada gema perintah (berisi penanda unik), bukan pada teks perintah yang bisa muncul di keluaran
    body = text()[:m.start()].rsplit(f"echo {marker}$?", 1)[-1]
    return int(m.group(1)), body


def finish(code, why):
    print(f"\n== BOOT {mode.upper()} ({accel}): {'LULUS' if code == 0 else 'GAGAL'} - {why} ({time.time() - t0:.0f}s) ==")
    if code:
        print("--- serial (ekor) ---\n" + text()[-3000:])
    try:
        p.kill()
    except OSError:
        pass
    sys.exit(code)


print(f"== QEMU {mode.upper()} ({accel}), SATA/AHCI + e1000: {img} ==", flush=True)
if not wait(r"login: ", timeout):
    finish(1, "tidak sampai prompt login")
print(f"login prompt setelah {time.time() - t0:.0f}s", flush=True)
send(USER + "\n")
if not wait(r"Password: ", 60):
    finish(1, "tidak ada prompt password")
send(PASSWORD + "\n")
if not wait(r"❯ |\$ |% ", 120):
    finish(1, "login gagal (tidak ada prompt shell)")
send("export TERM=dumb NO_COLOR=1\n")
time.sleep(1)
checks = [
    ("flux version", r"Fluxa OS v\d"),
    ("cat /etc/flux/lang", r"\ben\b"),
    ("flux fetch", r"Fluxa OS v"),
    ("flux", r"Security"),
    ("hostname", r"fluxa-uji"),
    ("ip -br a | grep -v lo", r"UP"),
    (f"echo {PASSWORD} | sudo -S -p '' systemctl is-system-running --wait; true", r"running|degraded"),
    ("systemctl --failed --no-legend --plain | wc -l", r"\d"),
    (f"echo {PASSWORD} | sudo -S -p '' ufw status", r"Status: active"),
    ("flux perf --json | head -c 300", r"used_mb"),
    ("findmnt -no FSTYPE /", r"ext4"),
]
problems = []
for c, pat in checks:
    rc, out = run(c)
    good = rc is not None and re.search(pat, out or "")
    print(f"  {'OK  ' if good else 'FAIL'} $ {c}" + ("" if good else f"   (rc={rc})"), flush=True)
    if not good:
        problems.append(c)
rc, out = run("systemctl --failed --no-legend --plain")
failed = [l.split()[0] for l in (out or "").splitlines() if l.strip().endswith(("failed", "failed ")) or " failed " in l]
if failed:
    print("  unit gagal: " + ", ".join(failed))
send(f"echo {PASSWORD} | sudo -S -p '' poweroff\n")
time.sleep(2)
finish(1 if problems else 0, "; ".join(problems) or "boot -> login -> flux berjalan")

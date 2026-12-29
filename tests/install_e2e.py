#!/usr/bin/env python3
"""Tes end-to-end installer di QEMU: boot ISO -> `flux install --config` ke disk kosong -> boot dari disk
-> login sebagai pengguna baru -> jalankan perintah flux. BIOS atau UEFI (FIRMWARE=uefi, paket `ovmf`).

Pemakaian: install_e2e.py <iso> [report.txt] [timeout_detik]
Exit 0 hanya bila sistem TERPASANG boot sampai login dan `flux version` berjalan di sana.
Butuh ISO; dijalankan CI setelah job build ISO (tidak pernah membangun ISO sendiri).
"""
import os
import re
import select
import subprocess
import sys
import tempfile
import time

iso = sys.argv[1]
report_path = sys.argv[2] if len(sys.argv) > 2 else "install-report.txt"
timeout = int(sys.argv[3]) if len(sys.argv) > 3 else 1500
FIRMWARE = os.environ.get("FIRMWARE", "bios")
OVMF = os.environ.get("OVMF", "/usr/share/ovmf/OVMF.fd")
USER, PASSWORD = "admin", "fluxa-e2e-uji"
kvm = os.path.exists("/dev/kvm") and os.access("/dev/kvm", os.R_OK | os.W_OK)
work = tempfile.mkdtemp(prefix="flux-e2e-")
disk = os.path.join(work, "disk.qcow2")
subprocess.run(["qemu-img", "create", "-f", "qcow2", disk, "12G"], check=True, capture_output=True)

log = []
def out(msg):
    print(msg, flush=True)
    log.append(msg)

def finish(code, why, raw=b""):
    out(f"\n== HASIL E2E ({FIRMWARE.upper()}): {'LULUS' if code == 0 else 'GAGAL'} - {why} ==")
    with open(report_path, "w") as f:
        f.write("\n".join(log) + "\n\n--- SERIAL (ekor) ---\n" + raw.decode("utf-8", "replace")[-8000:])
    sys.exit(code)

class VM:
    ANSI = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]|\r")

    def __init__(self, with_cdrom):
        cmd = ["qemu-system-x86_64", "-m", "2048", "-smp", "2", "-display", "none", "-serial", "stdio",
               "-no-reboot", "-drive", f"file={disk},if=virtio,format=qcow2"]
        if with_cdrom:
            cmd += ["-cdrom", iso, "-boot", "d"]
        if FIRMWARE == "uefi":
            cmd += ["-bios", OVMF]
        cmd += ["-enable-kvm", "-cpu", "host"] if kvm else ["-cpu", "max"]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.raw, self.pos = bytearray(), 0

    def text(self):
        return self.ANSI.sub(b"", bytes(self.raw)).decode("utf-8", "replace")

    def send(self, s):
        self.p.stdin.write(s.encode())
        self.p.stdin.flush()

    def wait(self, pattern, secs):
        end, rx = time.time() + secs, re.compile(pattern)
        while time.time() < end and self.p.poll() is None:
            r, _, _ = select.select([self.p.stdout], [], [], 1.0)
            if r:
                chunk = os.read(self.p.stdout.fileno(), 65536)
                if not chunk:
                    break
                self.raw.extend(chunk)
            m = rx.search(self.text(), self.pos)
            if m:
                self.pos = m.end()
                return m
        return None

    def run(self, command, secs=300):
        self.send(f"{command}; echo __RC__$?\n")
        m = self.wait(r"__RC__(\d+)", secs)
        return int(m.group(1)) if m else None

    def login(self, user, password=None, secs=600):
        if not self.wait(r"login: ", secs):
            return False
        self.send(user + "\n")
        m = self.wait(r"Password:|\[Y/n\]|❯ |[$#] ", 90)
        if m and m.group(0) == "Password:":
            self.send((password or "") + "\n")
            m = self.wait(r"\[Y/n\]|❯ |[$#] ", 90)
        if m and "[Y/n]" in m.group(0):
            self.send("n\n")
            m = self.wait(r"❯ |[$#] ", 60)
        return bool(m)

    def stop(self):
        """Matikan QEMU dan TUNGGU sampai benar-benar keluar (melepas kunci tulis disk qcow2)."""
        try:
            self.p.kill()
            self.p.wait(timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            pass

# Literal "\\n": diubah menjadi baris baru oleh `printf` di dalam VM
config = (f"disk: /dev/vda\\nconfirm_erase: vda\\nhostname: fluxa-e2e\\nuser: {USER}\\n"
          f'password: "{PASSWORD}"\\ntimezone: Asia/Jakarta\\nprofile: full\\nfirewall: true\\n'
          'extra_cmdline: "console=tty0 console=ttyS0,115200n8"\\n')

out(f"== Tahap 1: boot ISO ({FIRMWARE.upper()}, {'KVM' if kvm else 'TCG'}) dan instal ke disk kosong ==")
t0 = time.time()
vm = VM(with_cdrom=True)
if not vm.login("fluxa", secs=timeout):
    vm.stop()
    finish(1, "sesi live tidak sampai login", vm.raw)
vm.send(f"printf '{config}' > /tmp/install.yaml\n")
rc = vm.run("sudo flux install --config /tmp/install.yaml 2>&1 | tail -40", secs=timeout)
installed = "FLUX-INSTALL-OK" in vm.text()
out(f"instalasi: exit {rc}, penanda OK {'ada' if installed else 'TIDAK ada'}  ({time.time() - t0:.0f}s)")
# Shutdown normal sesi live dapat macet melepas /cdrom; sama seperti installer, matikan paksa setelah sync
vm.send("sync; sudo systemctl poweroff -ff\n")
vm.wait(r"reboot: Power down|Power down", 120)
vm.stop()
if not installed:
    finish(1, "flux install --config gagal", vm.raw)

out("== Tahap 2: boot dari disk terpasang (tanpa ISO) ==")
vm2 = VM(with_cdrom=False)
if not vm2.login(USER, PASSWORD, secs=timeout):
    vm2.stop()
    finish(1, "sistem terpasang tidak sampai login", vm.raw + b"\n----- BOOT DISK -----\n" + vm2.raw)
problems = []
for name, c in [("version", "flux version"), ("status", "flux status --json | head -c 300"),
                ("installed", "cat /etc/flux/installed"), ("hostname", "hostname"),
                ("audit", "sudo -n true 2>/dev/null; flux audit --json | head -c 200"),
                ("history", f"echo '{PASSWORD}' | sudo -S flux history snapshot"),
                ("perf", "flux perf --json | head -c 400")]:
    rc = vm2.run(c)
    out(f"$ {c}  [exit {rc}]")
    if rc != 0:
        problems.append(f"{name} exit {rc}")
text = vm2.text()
if "fluxa-e2e" not in text:
    problems.append("hostname tidak sesuai config")
if FIRMWARE not in text.split("cat /etc/flux/installed", 1)[-1][:400]:
    problems.append(f"/etc/flux/installed tidak mencatat mode {FIRMWARE}")
vm2.send(f"echo '{PASSWORD}' | sudo -S systemctl poweroff\n")
vm2.wait(r"Power down|reboot: ", 60)
vm2.stop()

# Tahap 3 (skenario VirtualBox): ISO MASIH terpasang & boot dari CD dulu. Menu GRUB ISO harus mendeteksi
# Fluxa OS terpasang (label fluxa-root) dan memilihnya otomatis, bukan masuk ke sesi live lagi.
out("== Tahap 3: ISO masih terpasang, boot dari CD dulu -> harus masuk sistem terpasang ==")
vm3 = VM(with_cdrom=True)
if not vm3.login(USER, PASSWORD, secs=timeout):
    problems.append("dengan ISO terpasang, tidak masuk ke sistem terpasang")
else:
    rc = vm3.run("cat /etc/flux/installed && ! grep -q boot=casper /proc/cmdline")
    out(f"$ cat /etc/flux/installed && bukan sesi live  [exit {rc}]")
    if rc != 0:
        problems.append("dengan ISO terpasang, yang ter-boot ternyata sesi live")
vm3.stop()
finish(1 if problems else 0, "; ".join(problems) or "instal -> reboot -> login -> flux berjalan; ISO terpasang tetap boot ke disk",
       vm.raw + vm2.raw + vm3.raw)

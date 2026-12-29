#!/bin/bash
# Instalasi SUNGGUHAN Fluxa OS ke disk virtual (loop) di container privileged, lalu periksa hasilnya.
# Pemakaian (lewat make install-test): flux-install-test <bios|uefi> <direktori-keluaran>
# Hasil: <dir>/fluxa-<mode>.img (disk raw yang bisa di-boot QEMU/VirtualBox) + laporan pemeriksaan.
set -u
MODE=${1:-bios}
OUT=${2:-/out}
# Disk dibuat DI DALAM filesystem container: loop device di atas folder share host (virtiofs) dapat
# membuat VM Docker Desktop crash. Hasil disalin (sparse) ke $OUT setelah selesai.
# /work = volume terpisah (bukan bagian rootfs sumber), jadi tidak ikut tersalin oleh `rsync -x`.
WORK=/work; mountpoint -q "$WORK" || { echo "butuh volume terpisah di /work (docker run -v /work ...)"; exit 2; }
IMG="$WORK/fluxa-$MODE.img"
FINAL="$OUT/fluxa-$MODE.img"
PASS=0 FAIL=0
ok()   { PASS=$((PASS + 1)); printf '  \033[32mOK  \033[0m %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); printf '  \033[31mFAIL\033[0m %s\n' "$1"; }
check() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1"; fi; }

mkdir -p "$OUT" /rofs
rm -f "$IMG" "$FINAL"
truncate -s 12G "$IMG"
LOOP=$(losetup -fP --show "$IMG") || { echo "losetup gagal"; exit 1; }
echo "== disk uji: $LOOP ($MODE) =="
# /dev container adalah tmpfs tanpa udev: buat node partisi loop (loopNpM) dari /sys saat muncul.
# Sengaja TIDAK me-mount devtmpfs host (itu membuka seluruh perangkat VM Docker ke container).
L=$(basename "$LOOP")
( while :; do
    for p in /sys/block/"$L"/"$L"p*; do
      [ -e "$p/dev" ] || continue
      n=$(basename "$p"); [ -e "/dev/$n" ] || mknod "/dev/$n" b "$(cut -d: -f1 "$p/dev")" "$(cut -d: -f2 "$p/dev")"
    done
    sleep 0.2
  done ) &
NODES=$!
# Sumber "sesi live": rootfs container ini (bind non-rekursif = tanpa /proc, /sys, /dev, /out)
mount --bind / /rofs
rm -f /rofs/.dockerenv 2>/dev/null || true

cat > /tmp/install.yaml <<CFG
disk: $LOOP
confirm_erase: $(basename "$LOOP")
hostname: fluxa-uji
user: admin
password: "fluxa-uji-123"
timezone: Asia/Jakarta
profile: full
firewall: true
language: en
ssh_key: "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFluxaUjiKeyForTestOnly admin@test"
extra_cmdline: "console=tty0 console=ttyS0,115200n8"
CFG

START=$(date +%s)
FLUX_INSTALL_ALLOW_LOOP=1 flux install --force --firmware "$MODE" --config /tmp/install.yaml 2>&1 | tee /tmp/install.log
RC=${PIPESTATUS[0]}
echo "== installer: exit $RC dalam $(( $(date +%s) - START )) detik =="
[ "$RC" -eq 0 ] && ok "flux install --config selesai (exit 0)" || bad "flux install --config (exit $RC)"
grep -q "FLUX-INSTALL-OK" /tmp/install.log && ok "penanda FLUX-INSTALL-OK" || bad "penanda FLUX-INSTALL-OK"

echo "== periksa disk terpasang =="
partprobe "$LOOP" 2>/dev/null; sleep 1
if [ "$MODE" = uefi ]; then ROOT=${LOOP}p2 ESP=${LOOP}p1; else ROOT=${LOOP}p1 ESP=; fi
T=/mnt/check; mkdir -p $T
mount "$ROOT" $T || { bad "mount root $ROOT"; }
check "tabel partisi $( [ "$MODE" = uefi ] && echo gpt || echo dos )" "[ \"\$(blkid -o value -s PTTYPE $LOOP)\" = $( [ "$MODE" = uefi ] && echo gpt || echo dos ) ]"
check "root ext4 berlabel fluxa-root" "[ \"\$(blkid -o value -s LABEL $ROOT)\" = fluxa-root ]"
check "fstab memakai UUID root yang benar" "grep -q \"UUID=\$(blkid -o value -s UUID $ROOT) */ \" $T/etc/fstab"
check "kernel ada di /boot" "ls $T/boot/vmlinuz-* "
check "initrd ada di /boot" "ls $T/boot/initrd.img-* "
check "grub.cfg ada & menyebut Fluxa OS" "grep -q 'Fluxa OS' $T/boot/grub/grub.cfg"
check "grub.cfg boot dengan root=UUID" "grep -q \"root=UUID=\$(blkid -o value -s UUID $ROOT)\" $T/boot/grub/grub.cfg"
check "konsol serial di kernel cmdline" "grep -q 'console=ttyS0' $T/boot/grub/grub.cfg"
check "hostname fluxa-uji" "grep -qx fluxa-uji $T/etc/hostname"
check "pengguna admin (zsh, grup sudo)" "grep -q '^admin:.*:/bin/zsh$' $T/etc/passwd && grep -q '^sudo:.*admin' $T/etc/group"
check "password admin terisi (bukan kosong/terkunci)" "grep -q '^admin:\\\$' $T/etc/shadow"
check "root dikunci" "grep -q '^root:!' $T/etc/shadow"
check "kunci SSH terpasang (600)" "[ \"\$(stat -c %a $T/home/admin/.ssh/authorized_keys)\" = 600 ]"
check "machine-id baru" "[ -s $T/etc/machine-id ] && ! cmp -s $T/etc/machine-id /etc/machine-id"
check "kunci SSH host dibuat" "ls $T/etc/ssh/ssh_host_ed25519_key"
check "zona waktu Asia/Jakarta" "grep -qx Asia/Jakarta $T/etc/timezone"
check "bahasa sistem en" "grep -qx en $T/etc/flux/lang"
check "profil full" "grep -qx full $T/etc/flux/profile"
check "/etc/flux/installed mencatat $MODE" "grep -q $MODE $T/etc/flux/installed"
check "ufw aktif + rate-limit SSH" "grep -q '^ENABLED=yes' $T/etc/ufw/ufw.conf && grep -q 'limit tcp 22' $T/etc/ufw/user.rules"
check "daemon opsional dimatikan (fail2ban)" "[ ! -e $T/etc/systemd/system/multi-user.target.wants/fail2ban.service ]"
check "netplan DHCP" "grep -q 'dhcp4: true' $T/etc/netplan/01-fluxa.yaml"
check "paket flux terpasang di target" "[ -x $T/usr/bin/flux ]"
check "casper dihapus dari sistem terpasang" "! chroot $T dpkg -s casper"
if [ "$MODE" = uefi ]; then
  mkdir -p $T/boot/efi && mount "$ESP" $T/boot/efi
  check "ESP FAT32 dengan EFI/BOOT/BOOTX64.EFI (fallback)" "ls $T/boot/efi/EFI/BOOT/BOOTX64.EFI"
  check "fstab memuat /boot/efi" "grep -q '/boot/efi' $T/etc/fstab"
  umount $T/boot/efi
else
  check "GRUB di MBR disk" "dd if=$LOOP bs=512 count=1 2>/dev/null | grep -aq GRUB"
fi
umount $T
kill "$NODES" 2>/dev/null
losetup -d "$LOOP"
umount /rofs
cp --sparse=always "$IMG" "$FINAL" && rm -f "$IMG"
echo
echo "Hasil instalasi $MODE: $PASS lulus, $FAIL gagal  ->  $FINAL"
[ "$FAIL" -eq 0 ]

#!/bin/bash
# Uji asap: jalankan SETIAP perintah flux di rootfs uji (tests/rootfs/Dockerfile) dan periksa exit code + output.
# Pemakaian: make smoke   (atau langsung di sistem Fluxa OS sebagai root: flux-smoke)
set -u
PASS=0 FAIL=0
FAILED=()
LOG=$(mktemp)

# expect <exit-code-yang-diharapkan> <pola-output-atau-''> <perintah...>
expect() {
  local want=$1 pat=$2; shift 2
  "$@" >"$LOG" 2>&1 </dev/null
  local rc=$?
  if [ "$rc" = "$want" ] && { [ -z "$pat" ] || grep -qE -- "$pat" "$LOG"; }; then
    PASS=$((PASS + 1)); printf '  \033[32mOK  \033[0m %s\n' "$*"
  else
    FAIL=$((FAIL + 1)); FAILED+=("$*")
    printf '  \033[31mFAIL\033[0m %s  (exit %s, harap %s%s)\n' "$*" "$rc" "$want" "${pat:+, pola /$pat/}"
    sed 's/^/        | /' "$LOG" | tail -15
  fi
}
# sama seperti expect, tapi stdin dari string
expect_in() {
  local input=$1; shift
  local want=$1 pat=$2; shift 2
  printf '%b' "$input" | "$@" >"$LOG" 2>&1
  local rc=$?
  if [ "$rc" = "$want" ] && { [ -z "$pat" ] || grep -qE -- "$pat" "$LOG"; }; then
    PASS=$((PASS + 1)); printf '  \033[32mOK  \033[0m %s\n' "$*"
  else
    FAIL=$((FAIL + 1)); FAILED+=("$*")
    printf '  \033[31mFAIL\033[0m %s  (exit %s, harap %s%s)\n' "$*" "$rc" "$want" "${pat:+, pola /$pat/}"
    sed 's/^/        | /' "$LOG" | tail -15
  fi
}
as_user() { su fluxa -s /bin/bash -c "$*"; }

echo "== Perintah dasar =="
expect 0 "FLUXA"                  flux
expect 0 "usage: flux"            flux --help
expect 0 "Fluxa OS"               flux --version
expect 0 "Fluxa OS .* by Fluxa"   flux version
expect 0 "Fluxa Tritama"          flux banner
expect 0 "Fluxa Tritama"          flux banner --static
expect 2 "invalid choice"         flux perintah-salah
expect 0 "kernel"                 flux info
expect 0 '"kernel"'               flux info --json

echo "== doctor =="
expect 0 "git"                    flux doctor
expect 0 '"tool": "ansible"'      flux doctor --json
expect 0 ""                       flux doctor --strict
expect 0 "podman"                 flux doctor

echo "== net =="
expect 0 "PROTO"                  flux net ports
expect 0 "^\["                    flux net ports --json
python3 -m http.server 18080 --bind 127.0.0.1 >/dev/null 2>&1 &
SRV=$!; sleep 1
expect 0 "OK"                     flux net check 127.0.0.1:18080
expect 0 '"tcp": true'            flux net check --json 127.0.0.1:18080 localhost:18080
expect 1 "FAIL"                   flux net check --timeout 1 127.0.0.1:1
expect 1 "FAIL"                   flux net check nama-tidak-ada.invalid
expect 2 "tidak valid"            flux net check host:abc
expect 0 "NET WATCH"              flux net watch --once --interval 0.2
expect 2 "interval"               flux net watch --once --interval 0
expect 1 "butuh root"             as_user "flux net top process"
expect 1 "butuh root"             as_user "flux net top connections"
# monitor interaktif butuh TTY: jalankan lewat `script`, harus tetap hidup sampai timeout (exit 124)
for mode in bandwidth process connections packets; do
  expect 124 ""                   env -u TERM timeout 3 script -qec "flux net top $mode" /dev/null
done
kill $SRV 2>/dev/null

echo "== audit / perf =="
expect 0 "FLUXA OS AUDIT"         flux audit
expect 0 '"score"'                flux audit --json
expect 1 ""                       flux audit --min 101
expect 0 "sudo flux audit"        as_user "flux audit"
expect 0 "FLUXA OS PERF"          flux perf
expect 0 '"targets"'              flux perf --json

echo "== welcome / update / install =="
expect 0 "flux doctor"            flux welcome
expect 0 "sudo flux install"      flux welcome --live
expect 0 "dry-run\] apt-get update" as_user "flux update --dry-run"
expect 1 "butuh root"             as_user "flux update"
expect 0 "dry-run\] apt-get -y upgrade" flux update --dry-run
expect 0 "firmware"               flux install --help
expect 0 "firmware"               flux-install --help
expect 1 "root"                   as_user "flux install"
expect 1 "sesi live"              flux install
expect 130 "Dibatalkan"           flux install --dry-run
# alur penuh installer (dry-run) lewat jawaban di stdin: BIOS lalu UEFI
ANS='\n2\n1\nfluxbox\neddy\nrahasia-123\nrahasia-123\n1\n1\ny\nvda\n'
expect_in "$ANS" 0 "grub-install --target=i386-pc"   flux install --dry-run --firmware bios
expect_in "$ANS" 0 "--target=x86_64-efi"             flux install --dry-run --firmware uefi
expect_in "$ANS" 0 "mkfs.vfat"                       flux-install --dry-run --firmware uefi
expect_in '\n2\n1\nfluxbox\neddy\nrahasia-123\nrahasia-123\n1\n1\ny\nsalah\n' 0 "Dibatalkan" flux install --dry-run
# Instalasi Cepat: ENTER, username, password x2, konfirmasi nama disk
expect_in '\n\neddy\nrahasia-123\nrahasia-123\nvda\n' 0 "Langkah 1/2" flux install --dry-run --firmware bios

echo "== Ciri khas: status, why =="
expect 0 "FLUXA"                  flux
expect 0 "Keamanan"               flux status
expect 0 '"overall"'              flux status --json
python3 -m http.server 18081 --bind 0.0.0.0 >/dev/null 2>&1 &
SRV2=$!; sleep 1
expect 0 "python3"                flux why :18081
expect 0 "SEMUA interface"        flux why 18081
expect 0 '"listening": true'      flux why :18081 --json
expect 1 "Tidak ada yang listen"  flux why :18999
kill $SRV2 2>/dev/null
expect 0 "RAM"                    flux why ram
expect 0 "rss_mb"                 flux why ram --json
expect 0 "cmdline"                flux why pid:1
expect 1 "tidak ditemukan"        flux why layanan-tidak-ada

echo "== history / undo (+ hook APT) =="
expect 1 "snapshot butuh root"    as_user "flux history snapshot"
expect 0 "snapshot [0-9a-f]+"     flux history snapshot
expect 0 "tidak ada perubahan"    flux history snapshot
ORIG_HOSTNAME=$(cat /etc/hostname)
echo "fluxa-uji" > /etc/hostname
expect 0 "snapshot [0-9a-f]+"     flux history snapshot --reason "ubah hostname"
expect 0 "ubah hostname"          flux history
expect 0 "fluxa-uji"              flux history diff /etc/hostname
CID=$(flux history --json | python3 -c 'import json,sys; print([e for e in json.load(sys.stdin) if e.get("title")=="ubah hostname"][0]["id"])')
expect 0 "dry-run"                flux undo --dry-run "$CID"
expect 0 "Selesai"                flux undo "$CID"
expect 0 ""                       grep -qx "$ORIG_HOSTNAME" /etc/hostname
expect 1 "tidak ditemukan"        flux undo zzzzzzz
expect 0 '"kind": "etc"'          flux history --json --since 1d
apt-get update -qq >/dev/null 2>&1
expect 0 ""                       apt-get install -y -qq --no-install-recommends nano
expect 0 "apt-get install"        flux history --since 1h
expect 0 "sesudah apt"            flux history --since 1h

echo "== harden (rencana, terapkan, rollback) =="
printf 'PermitRootLogin yes\n' > /etc/ssh/sshd_config.d/00-uji.conf
expect 0 "Perketat SSH"           flux harden
expect 0 '"id": "sshd"'           flux harden --json
expect 1 "butuh root"             as_user "flux harden --apply --yes"
expect 0 "Selesai"                flux harden --apply --yes
expect 0 "PermitRootLogin no"     cat /etc/ssh/sshd_config.d/10-flux-harden.conf
expect 0 "Rollback selesai"       flux harden --rollback
expect 1 ""                       test -e /etc/ssh/sshd_config.d/10-flux-harden.conf
rm -f /etc/ssh/sshd_config.d/00-uji.conf

echo "== get (unduhan resmi terverifikasi) =="
expect 0 "kubectl"                flux get --list
expect 1 "butuh root"             as_user "flux get kubectl"
for t in kubectl helm terraform; do
  expect 0 "terverifikasi"        flux get "$t"
done
expect 0 "Client Version"         kubectl version --client
expect 0 "v[0-9]"                 helm version --short
expect 0 "Terraform v"            terraform version
expect 0 "dihapus"                flux get --remove helm
expect 1 "tidak dikenal"          flux get rahasia

echo "== mirror / jaringan lanjutan =="
expect 0 "★"                      flux mirror
expect 0 '"best"'                 flux mirror --json
expect 0 "Mirror diganti"         flux mirror --apply
expect 0 "URIs: http"             cat /etc/apt/sources.list.d/ubuntu.sources
expect 0 "OK"                     flux net check --id
expect 0 "Resolusi"               flux net dns
expect 0 '"server"'               flux net dns fluxa.co.id --json
expect 0 "Unduh"                  flux net bench http://id.archive.ubuntu.com/ubuntu/dists/noble/Release
expect 1 "flux net bench"         flux net bench 127.0.0.1 --seconds 1
expect 0 "Jalur"                  flux net path 1.1.1.1 --count 2
expect 0 ""                       sh -c 'flux perf --check >/dev/null; [ $? -le 1 ]'
expect 0 "budget_problems"        sh -c 'flux perf --check --json; true'

echo "== installer tanpa interaksi (--config) =="
cat > /tmp/install.yaml <<'CFG'
disk: /dev/vda
confirm_erase: vda
hostname: fluxa-01
user: admin
password_hash: "$6$uji$abc"
timezone: Asia/Makassar
profile: network
ssh_key: "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIUji admin@laptop"
CFG
expect 0 "FLUX-INSTALL-OK"        flux install --dry-run --config /tmp/install.yaml --firmware uefi
expect 2 "confirm_erase"          sh -c "sed '/confirm_erase/d' /tmp/install.yaml > /tmp/bad.yaml; flux install --dry-run --config /tmp/bad.yaml"

echo "== fetch / neofetch (logo Fluxa + detail) =="
expect 0 "Fluxa OS v1.0.0"        flux fetch
expect 0 "Basis .*Ubuntu 24.04"   flux fetch
expect 0 "Paket .*dpkg"           flux fetch
expect 0 "Memori"                 flux fetch
expect 0 "os.fluxa.co.id"         flux fetch
expect 0 '"Kernel"'               flux fetch --json
expect 0 "▀"                      sh -c 'FORCE_COLOR=1 flux fetch'
expect 0 "Fluxa OS"               bash -ic 'neofetch --stdout'
expect 0 "c1}"                    cat /usr/share/flux/neofetch.txt
expect 0 "neofetch.txt"           bash -ic 'alias neofetch'
expect 0 "Kernel"                 bash -ic 'COLUMNS=100 neofetch'

echo "== Bahasa: Indonesia / English =="
expect 0 "Bahasa Indonesia"       flux lang
expect 0 "Language: English"      flux lang en
expect 0 "Security"               flux
expect 0 "server health card"     flux --help
expect 0 "Root login via SSH"     flux audit
expect 0 "Website"                flux fetch
expect 0 "Quick Install"          sh -c "printf '\\n\\neddy\\nrahasia-123\\nrahasia-123\\nsalah\\n' | flux install --dry-run --firmware bios"
expect 0 "Bahasa: Bahasa Indonesia" flux lang id
expect 0 "Keamanan"               flux
expect 0 "Security"               env FLUX_LANG=en flux
expect 1 "requires root"          as_user "FLUX_LANG=en flux lang --system en"
expect 0 "/etc/flux/lang"         flux lang --system id
expect 0 "Kernel"                 env FLUX_LANG=en flux fetch

echo "== Paket, tampilan, konsol =="
expect 0 "/usr/bin/flux"          dpkg -L flux
expect 0 "flux-snapshot.timer"    dpkg -L flux
expect 0 "1.0.0"                  dpkg-query -W flux
expect 0 "v1.0.0"                 flux version
expect 0 "Nova"                   flux banner --static
expect 0 "fluxa.co.id"            cat /etc/issue
expect 0 ""                       grep -q "$(printf '\033')\[" /etc/issue
expect 0 "setvtrgb"               sh -c 'command -v setvtrgb'
expect 0 "^3,"                    head -1 /etc/flux/vtrgb
expect 0 "ExecStart=/usr/bin/setvtrgb" cat /etc/systemd/system/flux-console-palette.service

echo "== Shell, completion, MOTD =="
expect 0 ""                       bash -n /etc/profile.d/flux.sh
expect 0 ""                       bash -n /etc/flux/shell-common.sh
expect 0 ""                       bash -n /usr/share/bash-completion/completions/flux
expect 0 ""                       zsh -n /etc/zsh/zshrc
expect 0 "^ok$"                   sh -c '. /etc/profile.d/flux.sh; echo ok'
expect 0 "_flux"                  bash -ic 'complete -p flux'
expect 0 "ports check top watch"  bash -ic 'COMP_WORDS=(flux net ""); COMP_CWORD=2; _flux; echo "${COMPREPLY[*]}"'
expect 0 "harden"                 bash -ic 'COMP_WORDS=(flux ""); COMP_CWORD=1; _flux; echo "${COMPREPLY[*]}"'
expect 0 "terraform"              bash -ic 'COMP_WORDS=(flux get ""); COMP_CWORD=2; _flux; echo "${COMPREPLY[*]}"'
expect 0 "uefi"                   bash -ic 'COMP_WORDS=(flux install --firmware ""); COMP_CWORD=3; _flux; echo "${COMPREPLY[*]}"'
expect 0 "^ports$"                bash -ic 'alias ports | sed "s/.*flux net ports.*/ports/"'
expect 0 "zsh-ok"                 su fluxa -c 'zsh -ic "echo zsh-ok"'
expect 0 "complete -F _flux"      su fluxa -c 'zsh -ic "complete -p flux"'
expect 0 "flux why"               sh /etc/update-motd.d/00-flux

echo
echo "Hasil: $PASS lulus, $FAIL gagal"
for f in "${FAILED[@]}"; do echo "  - $f"; done
rm -f "$LOG"
[ "$FAIL" -eq 0 ]

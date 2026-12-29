<p align="center">
  <img src="assets/banner.svg" alt="Fluxa OS Nova - Linux CLI by Fluxa Tritama Indonesia" width="900">
</p>

<p align="center">
  <img alt="Base" src="https://img.shields.io/badge/base-Ubuntu%2024.04%20LTS-E95420?style=flat-square">
  <img alt="Arch" src="https://img.shields.io/badge/arch-amd64-00d7ff?style=flat-square">
  <img alt="Mode" src="https://img.shields.io/badge/mode-CLI%20only-ff5fd7?style=flat-square">
  <img alt="Versi" src="https://img.shields.io/badge/versi-1.0.0%20%E2%80%9CNova%E2%80%9D-8F7BFF?style=flat-square">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-3fb950?style=flat-square">
  <img alt="CI" src="https://github.com/eddyyucca/FluxaOS/actions/workflows/build.yml/badge.svg">
</p>

<p align="center">
  <b>Fluxa OS</b> (codename <b>Nova</b>) adalah distro Linux <b>CLI-only</b> yang ringan dan berwarna,<br>
  dibuat untuk <b>server DevOps</b>, <b>engineer jaringan</b>, dan <b>programmer</b>.<br>
  Karya orisinal <a href="https://fluxa.co.id"><b>Fluxa Tritama Indonesia</b></a>.
</p>

<p align="center">
  <a href="https://os.fluxa.co.id"><b>⬇ Unduh Fluxa OS: os.fluxa.co.id</b></a>
  &nbsp;·&nbsp;
  <a href="https://fluxa.co.id">Situs resmi: fluxa.co.id</a>
</p>

---

## Demo

> Video brand 3D (Remotion + three.js, 41 detik, Inggris dan Indonesia): kode sumbernya ada di [`video/`](video/README.md).

<p align="center">
  <img src="assets/demo.svg" alt="Demo terminal Fluxa OS" width="760">
</p>

> Animasi di atas dibuat dari SVG (tanpa GIF, tanpa JavaScript) oleh [`tools/gen_assets.py`](tools/gen_assets.py).

## Unduh dan instal

> **Fluxa OS** adalah nama produk; **Nova** adalah codename rilis 1.x. Perintah utama di terminal adalah `flux`
> (mis. `flux doctor`, `flux audit`, `sudo flux install`).

| | |
|---|---|
| **Unduh ISO** | **https://os.fluxa.co.id** |
| Situs resmi Fluxa Tritama Indonesia | https://fluxa.co.id |
| Rilis di GitHub | https://github.com/eddyyucca/FluxaOS/releases |

1. Unduh ISO dan verifikasi: `sha256sum -c fluxa-os-<versi>-amd64.iso.sha256`
2. Pasang di VM (QEMU, VirtualBox, UTM, VMware). ISO dibuat dengan `grub-mkrescue` (hybrid), sehingga **seharusnya** bisa ditulis ke USB dan boot di BIOS maupun UEFI. Ini belum diuji di perangkat nyata (lihat [Status](#status-dan-roadmap)).
3. Boot dalam mode **BIOS/legacy** atau **UEFI**. Sistem *terpasang* memakai shim + GRUB bertanda tangan
   (Secure Boot); ISO live dibuat `grub-mkrescue` dan belum bertanda tangan, jadi untuk boot ISO matikan Secure Boot.
   Installer mengikuti mode boot sesi live.
4. Layar login menampilkan shuriken Fluxa. Masuk sebagai `fluxa` (tanpa password); sistem live menawarkan
   instalasi. Jawab `Y`, atau jalankan kapan saja:

```bash
sudo flux install      # sama dengan: sudo flux-install
```

<p align="center">
  <img src="assets/installer.svg" alt="Installer Fluxa OS" width="760">
</p>

**Installer Fluxa OS** (TUI berwarna, bahasa Indonesia) punya dua jalur:

| Jalur | Yang ditanyakan | Pilihan otomatis |
|---|---|---|
| **Instalasi Cepat** (disarankan, tekan ENTER) | Username + password, lalu ketik nama disk untuk konfirmasi. Total 2 langkah (3 bila ada lebih dari satu disk) | Disk satu-satunya, hostname `fluxa`, zona waktu WIB, profil Lengkap, firewall aktif + rate-limit SSH |
| **Kustom** | Disk, hostname, akun, zona waktu (WIB/WITA/WIT/UTC/manual), profil (Lengkap/DevOps/Jaringan/Programmer), firewall, konfirmasi | - |
| **Tanpa interaksi** | Tidak ada: `sudo flux install --config install.yaml` (contoh: [docs/install-config.yaml](docs/install-config.yaml)) | Untuk otomasi/fleet; wajib `confirm_erase: <disk>` sebagai pengaman |

Selama instalasi, layar menampilkan daftar tahap (✓ selesai, ● berjalan, ○ menunggu), bar gradasi cyan → ungu,
dan tips `flux` yang berganti. Layar akhir merangkum login dan langkah pertama.

Yang dilakukan installer: membuat partisi di disk (BIOS: MBR + satu partisi ext4; UEFI: GPT + ESP FAT32 512 MB
+ ext4; tanpa partisi swap, memakai zram), menyalin sistem dari media live, membuat `machine-id` dan kunci SSH
host **baru per instalasi**, mengonfigurasi jaringan DHCP (netplan), mematikan daemon opsional (lihat
[Ringan](#ringan-besar-di-disk-kecil-saat-berjalan)), lalu memasang GRUB. Uji tanpa risiko dengan
`flux install --dry-run` (tambahkan `--firmware uefi` atau `bios`; hanya mencetak perintah, tidak menyentuh disk).

> **Perhatian:** installer menghapus seluruh isi disk yang dipilih dan belum pernah diuji pada
> mesin nyata. Cobalah di VM dulu. Status lengkapnya ada di [Status dan roadmap](#status-dan-roadmap).

### Pasang di VirtualBox

| Pengaturan VM | Nilai |
|---|---|
| Type / Version | Linux / Ubuntu (64-bit) |
| Memori | 2048 MB (minimal 1024 MB) |
| Disk | VDI baru, **minimal 8 GB** (disarankan 20 GB); pengendali SATA (bawaan) atau NVMe |
| EFI | Bebas: matikan = boot BIOS, nyalakan = boot UEFI (installer mengikuti mode yang dipakai saat boot ISO) |
| Secure Boot | Matikan untuk boot ISO |
| Jaringan | NAT (bawaan) |

1. Pasang ISO di *Optical Drive*, nyalakan VM, pilih **Fluxa OS (live)** di menu GRUB.
2. Login `fluxa` (tanpa password). Jawab `Y` untuk memasang, pilih bahasa, lalu **Instalasi Cepat**.
3. Setelah selesai: *Devices → Optical Drives → Remove disk from virtual drive*, lalu reboot.
4. Login dengan akun yang dibuat. Layar menampilkan shuriken Fluxa dan detail sistem; ketik `flux`.

Alur ini diuji otomatis: `make install-test` menjalankan installer sungguhan ke disk virtual (BIOS dan UEFI),
lalu `make boot-installed` mem-boot hasilnya di QEMU dengan perangkat ala VirtualBox (SATA/AHCI + Intel e1000)
sampai login. Lihat [Status](#status-dan-roadmap).

## Terminal macOS bergaya Fluxa

Untuk admin yang mengelola server Fluxa OS dari Mac: profil Terminal.app **"Fluxa"** (palet brand yang sama
dengan konsol Fluxa OS), prompt zsh Fluxa, dan shuriken + detail Mac (`flux fetch`) saat membuka tab.

```bash
extras/macos/install.sh     # backup ~/.zshrc, impor profil "Fluxa", jadikan default
extras/macos/uninstall.sh   # kembalikan profil sebelumnya dan hapus blok fluxa dari ~/.zshrc
```

Di Terminal.app, setiap tab baru terbuka sebagai **tmux** dengan panel atas berisi animasi Nova galaxy yang
**berputar tanpa henti** (`flux banner --pane`, ±5% satu core) dan shell di panel bawah. `Ctrl-b g` menyembunyikan
atau menampilkan panel galaksi; `exit` menutup tab. Tanpa panel: `FLUXA_TMUX=0` di `~/.zshrc` sebelum blok fluxa.

`flux` memilih mode warna otomatis: truecolor bila terminal mengumumkannya (iTerm2, VS Code, Ghostty, ...),
16 warna di Terminal.app dan konsol Linux (palet profil Fluxa membuatnya tetap warna brand), 256 warna
selain itu. Paksa dengan `FLUX_COLOR=truecolor|256|16`.

## Bahasa Indonesia / English

Seluruh CLI `flux`, installer, layar sambutan, dan pesan kesalahan tersedia dalam **Bahasa Indonesia** dan
**English**.

| Cara | Berlaku untuk |
|---|---|
| Installer: layar pertama **Bahasa / Language** | Installer dan bahasa sistem terpasang (`/etc/flux/lang`) |
| `flux lang en` / `flux lang id` | Pengguna saat ini (`~/.config/flux/lang`) |
| `sudo flux lang --system en` | Seluruh sistem |
| `FLUX_LANG=en flux audit` | Satu perintah saja |
| `flux install --lang en` atau `language: en` di config | Instalasi tanpa ditanya |

Bila belum diatur, bahasa mengikuti `LANG` (`id_*` = Indonesia, lainnya English); bawaan Indonesia.

## Ciri khas: server yang menjelaskan dirinya sendiri

Admin server menghabiskan waktu untuk tiga pertanyaan: *sehat atau tidak?*, *kenapa begini?*, dan
*apa yang berubah?* Fluxa OS menjawab masing-masing dengan satu perintah, tanpa daemon tambahan.

```text
$ flux
╭─ FLUXA · srv-api-01 ─────────────────────────────────────────────╮
│ Sehat 88/100                                                     │
│                                                                  │
│ Keamanan  █████████░  91  nilai A, 1 saran  → flux audit          │
│ Jejak     ██████████ 100  RAM 141 MB, 17 layanan                  │
│ Jaringan  ██████████ 100  DNS 12 ms, gateway 0.4 ms               │
│ Disk      ██████████ 100  31% terpakai                            │
│ Perubahan 3 dalam 24 jam  → flux history                          │
╰──────────────────────────────────────────────────────────────────╯
```
*(Contoh tampilan. Angka di atas ilustrasi, bukan hasil pengukuran.)*

| Perintah | Menjawab |
|---|---|
| `flux` | Kartu kesehatan: keamanan, jejak RAM/layanan, jaringan, disk, dan perubahan terbaru |
| `flux why :5432` | Siapa yang membuka port ini → proses → layanan systemd → paket → terbuka ke mana → firewall mengizinkan? |
| `flux why nginx` | Kenapa layanan ini jalan, siapa yang mengaktifkan, config dan override mana, RAM, port |
| `flux why ram` | RAM per layanan, dan mana yang **penting** atau **aman dimatikan** |
| `flux history` | Timeline perubahan: berkas `/etc` (snapshot git), paket APT, dan boot |
| `sudo flux undo <id>` | Kembalikan berkas `/etc` dari perubahan itu (izin dan pemilik berkas dipertahankan; undo bisa di-undo) |
| `sudo flux harden --apply` | Terapkan saran audit dengan aman: tidak pernah mengunci admin keluar; `--rollback` tersedia |

**Khas Indonesia:** `flux mirror` menguji mirror APT Indonesia dan memverifikasi isi `Release` (bukan sekadar
HTTP 200: domain mirror yang sudah jadi domain parkir terdeteksi), lalu `--apply` memakai yang tercepat.
`flux net check --id` menguji koneksi ke titik acuan jaringan Indonesia. Zona waktu bawaan WIB/WITA/WIT.

**Identitas visual:** logo shuriken Fluxa digambar sebagai teks berwarna (dari geometri yang sama dengan logo
di situs): sisi depan tiap bilah cyan, sisi bayangan ungu, sehingga tampak berputar. Logo ini tampil di layar
login TTY, MOTD SSH, `flux banner`, `flux fetch`, `neofetch`, dan installer, bersama **Fluxa OS v1.0.0 “Nova”**.
Saat pertama login di sesi live, di layar pertama installer, dan lewat `flux banner`, logo tampil sebagai
animasi **Nova galaxy**: kilatan nova, cincin cahaya mengembang, lalu shuriken berputar dan berhenti di tengah
galaksi spiral yang berkelip (`flux banner --loop` untuk terus berputar; `FLUX_NO_ANIM=1` untuk mematikan).
Konsol TTY memakai palet warna brand (cyan `#06C4F9`, ungu `#8F7BFF`, latar `#03040B`).

```text
$ flux fetch                 (juga: neofetch, memakai logo yang sama)
            ██               eddy@fluxa
           ████              ──────────
          ▄████▄             OS        Fluxa OS v1.0.0 “Nova” x86_64
          ▀████▀             Basis     Ubuntu 24.04 LTS (noble)
     ▄▄███▄▀██▀▄███▄▄        Kernel    6.8.0-generic
  ██████████████████████     Uptime    2 jam 13 menit
     ▀▀███▀▄██▄▀███▀▀        Paket     812 (dpkg)
          ▄████▄             CPU       ... (2 core)
          ▀████▀             Memori    142 / 1987 MB (7%)
           ████              Kesehatan 88/100  (rincian: flux)
            ██               Situs     os.fluxa.co.id · fluxa.co.id
```
*(Di terminal, logo dan label berwarna. Angka di atas ilustrasi.)*

## Yang membuat Fluxa OS berbeda

Fluxa OS bukan Ubuntu yang ditambah paket. Fluxa OS adalah distro CLI dengan alat dan perilaku bawaan sendiri:

| | Fluxa OS | Ubuntu Server standar |
|---|---|---|
| Fokus | Server DevOps, jaringan, programmer | Serba guna |
| `snap` | Tidak ada | Terpasang |
| Memori | zram (zstd) + earlyoom; Docker menyala hanya saat dipakai; `flux perf` mengukur jejaknya | Tidak diatur khusus |
| Jaringan | BBR + tuning server, toolkit diagnostik lengkap | Bawaan kernel; tool tambahan dipasang manual |
| Tools | git, docker, tmux, tshark, mtr, iperf3, dan lainnya sudah ada | Dipasang manual |
| Audit keamanan | `flux audit`: skor 0-100 + saran; `flux harden` menerapkannya (bisa rollback) | Tidak ada perintah setara |
| Penelusuran | `flux why` port/layanan/RAM sampai ke paket dan firewall | Tidak ada perintah setara |
| Catatan perubahan | `flux history` + `flux undo` untuk `/etc`, paket, boot | Tidak ada bawaan (etckeeper terpisah) |
| Dashboard jaringan | `flux net watch`: live di terminal | Tidak ada perintah setara |
| Shell | Berwarna: prompt, `ls`, `man`, tmux, MOTD | Polos |

Kolom Ubuntu menggambarkan instalasi *server* standar; bagian yang saya tulis "Tidak ada perintah setara"
berarti tidak ada **satu perintah bawaan** yang melakukannya (tool pihak ketiga seperti `lynis` atau `btop` ada).

### `flux audit`: skor keamanan server

Satu perintah, hanya membaca (tidak mengubah apa pun), memberi skor **0-100** dan saran konkret:

```text
  Skor  82/100  nilai B
  [ OK ] Firewall (ufw)                  aktif
  [WARN] Login SSH dengan password       PasswordAuthentication yes
         → Pasang kunci SSH lalu set 'PasswordAuthentication no'
```

Memeriksa: login root dan password SSH, firewall, fail2ban, update keamanan otomatis, hardening jaringan
kernel, akun tanpa password, `sudo NOPASSWD`, port yang terbuka ke semua interface, dan status reboot.
`flux audit --json` untuk pipeline; `flux audit --min 80` mengembalikan exit code 1 bila skor lebih rendah (cocok untuk CI/cron).

### `flux net watch`: dashboard jaringan live

Kecepatan masuk/keluar per interface dengan grafik sparkline, plus jumlah koneksi TCP (ESTABLISHED, LISTEN,
TIME_WAIT, SYN_RECV). Membaca `/proc` langsung, tanpa dependensi dan hampir tanpa beban.

## Daftar isi

- [Unduh dan instal](#unduh-dan-instal)
- [Yang membuat Fluxa OS berbeda](#yang-membuat-fluxa-os-berbeda)
- [Kenapa Fluxa OS](#kenapa-fluxa-os)
- [Fitur utama](#fitur-utama)
- [Tampilan berwarna](#tampilan-berwarna)
- [Ringan: besar di disk, kecil saat berjalan](#ringan-besar-di-disk-kecil-saat-berjalan)
- [Tools bawaan](#tools-bawaan)
- [Perintah `flux`](#perintah-flux)
- [Tuning sistem bawaan](#tuning-sistem-bawaan)
- [Keamanan](#keamanan)
- [Build ISO](#build-iso)
- [Rilis lewat GitHub Actions](#rilis-lewat-github-actions)
- [Struktur proyek](#struktur-proyek)
- [Kustomisasi](#kustomisasi)
- [Status dan roadmap](#status-dan-roadmap)
- [Hak cipta](#hak-cipta)

## Kenapa Fluxa OS

Server dan mesin kerja engineer jarang butuh desktop. Yang dibutuhkan: shell yang enak dibaca,
toolchain yang siap pakai, dan alat diagnostik jaringan di tempat yang tepat saat insiden terjadi.

| Masalah umum | Jawaban Fluxa OS |
|---|---|
| Setelah install server, harus memasang 30 tool satu per satu | Toolchain dev, DevOps, dan jaringan sudah ada |
| Terminal polos, sulit membedakan error dari output biasa | Prompt, `ls`, `grep`, `man`, `ip`, `diff`, dan tmux semuanya berwarna |
| Distro server terasa berat | Tanpa GUI, tanpa snap, tanpa paket *Recommends*, swap terkompresi (zram) |
| Cek cepat jaringan butuh banyak perintah | `flux net check`, `flux net ports`, `flux net top` |

## Fitur utama

- **CLI-only**: tidak ada desktop environment, tidak ada display server.
- **Berbasis Ubuntu 24.04 LTS (noble)**: repositori apt Ubuntu, kernel `generic`, dukungan jangka panjang.
- **Berwarna di mana-mana**: logo gradasi, prompt, MOTD, output `flux`, tmux, `man`, `ls`.
- **Perintah `flux`** sendiri: `audit`, `doctor`, `info`, `net` (`ports`, `check`, `watch`, `top`), `update`, `banner` (opsi `--json` untuk skrip dan CI).
- **Installer sendiri** (`flux-install`): TUI berwarna, 7 langkah, aman dengan konfirmasi dan `--dry-run`.
- **Toolkit jaringan lengkap**: dari `ss` dan `mtr` sampai `tshark` dan `iperf3`.
- **Siap container**: Docker dan Compose v2 terpasang, user `fluxa` sudah masuk grup `docker`.
- **Dapat dibuat ulang**: seluruh ISO dibangun dari repo ini lewat `make iso` atau GitHub Actions.

## Tampilan berwarna

Palet Fluxa OS mengikuti brand Fluxa: cyan (`#06C4F9`) dan ungu (`#8F7BFF`) di atas biru gelap (`#03040B`),
hijau untuk sukses, kuning untuk peringatan, dan merah untuk gagal.

| Komponen | Warna |
|---|---|
| Logo dan `flux banner` | Gradasi truecolor cyan ke ungu (brand Fluxa) (animasi reveal per baris) |
| Prompt | `user` cyan, `host` magenta, path kuning, cabang git abu-abu, panah **hijau** bila perintah terakhir sukses dan **merah** bila gagal |
| `flux doctor`, `flux net` | `OK` hijau, `MISS` / `FAIL` merah, spinner saat menunggu |
| `flux net ports` | Port yang terbuka ke semua interface (`0.0.0.0`, `[::]`) **kuning**, yang hanya lokal **hijau** |
| `ls`, `grep`, `diff`, `ip`, `dmesg` | Warna otomatis lewat alias |
| `man`, `less` | Judul cyan, teks tebal magenta, pencarian kuning |
| `tmux` | Status bar berwarna dengan hostname, jam, dan load average |
| zsh | Auto-suggestion (abu-abu) dan syntax highlighting |

**Menghormati standar warna:**

- `NO_COLOR=1` mematikan semua warna ([no-color.org](https://no-color.org)).
- `FORCE_COLOR=1` memaksa warna walau output bukan terminal.
- Otomatis polos saat output dipipe atau dialihkan ke file, jadi aman untuk skrip dan CI.

## Ringan: besar di disk, kecil saat berjalan

Fluxa OS sengaja membawa toolkit lengkap, jadi **ISO dan instalasinya besar**. Itu pilihan sadar: semua tool
sudah ada tanpa perlu internet. Yang kami jaga ringan adalah **jejak saat dipakai**: RAM idle, jumlah layanan
yang berjalan, dan waktu boot. Paket yang terpasang tetapi tidak berjalan tidak memakan RAM.

Prinsip: **tool tersedia, layanan hanya menyala bila dibutuhkan.**

- **Docker menyala sesuai kebutuhan.** `docker.io` menarik `containerd`; bila dibiarkan aktif sejak boot keduanya
  memakan RAM walau tidak dipakai. Fluxa OS memakai *socket activation*: `dockerd` baru berjalan saat perintah
  `docker` pertama dipakai. Profil **DevOps** membuatnya selalu aktif (agar container auto-start), profil
  **Jaringan** mematikannya sama sekali.
- `ubuntu-minimal`, bukan `ubuntu-standard`, dan `APT::Install-Recommends "false"`.
- `snapd`, `lxd-installer`, dan `ubuntu-advantage-tools` dihapus; `motd-news` dimatikan.
- **zram** (zstd) menggantikan swap di disk, **earlyoom** mencegah server membeku saat kehabisan memori.
- Log systemd-journald dibatasi 200 MB.
- **Daemon opsional dimatikan** di sistem terpasang: `networkd-dispatcher` (±26 MB) dan
  `unattended-upgrades` (±27 MB; pemasang-saat-shutdown, update otomatis tetap berjalan lewat timer
  `apt-daily-upgrade`). `fail2ban` (±40 MB) digantikan `ufw limit` pada port SSH (rate-limit di kernel, 0 MB).
  Angka ± dari pengukuran sesi live; `flux why ram` menunjukkan angka di mesin Anda.
- `flux history` tidak memakai daemon: timer per jam (oneshot) dan hook APT.
- Tidak ada GUI, tidak ada browser, tidak ada paket multimedia.

**Ukur sendiri, jangan percaya klaim:**

```bash
flux perf            # RAM terpakai, layanan berjalan, waktu boot, proses terberat
flux perf --json     # untuk dibandingkan di CI atau antar-versi
flux perf --check    # exit 1 bila RAM idle > 150 MB atau layanan > 25
flux why ram         # siapa yang memakan RAM, dan mana yang aman dimatikan
```

Target server kosong (idle): RAM terpakai **< 150 MB**, layanan berjalan **< 25**. Angka resmi akan dipublikasikan
setelah build pertama diukur di VM; sampai saat itu ini target, bukan hasil pengukuran.

## Tools bawaan

<details open>
<summary><b>Shell dan terminal</b></summary>

`zsh` (+ autosuggestions, syntax-highlighting), `tmux`, `fzf`, `ripgrep`, `fd`, `bat`, `jq`, `htop`, `ncdu`, `tree`, `neovim`, `less`
</details>

<details open>
<summary><b>Programmer</b></summary>

`git`, `build-essential`, `make`, `python3` (+ `pip`, `venv`), `golang-go`, `nodejs`
</details>

<details open>
<summary><b>DevOps dan container</b></summary>

`docker.io`, `docker-compose-v2`, `rsync`, `chrony` (sinkronisasi waktu), `ufw` (firewall), `fail2ban`, `zip` / `unzip`
</details>

<details open>
<summary><b>Monitoring dan diagnostik jaringan</b></summary>

| Kebutuhan | Tool |
|---|---|
| Bandwidth realtime | `nload`, `iftop`, `vnstat` (riwayat) |
| Bandwidth per proses | `nethogs` |
| Koneksi dan port | `ss` / `ip` (`iproute2`), `lsof`, `net-tools` |
| Jalur dan latensi | `mtr`, `traceroute`, `ping` |
| Tangkap paket | `tcpdump`, `tshark`, `iptraf-ng` |
| Uji throughput | `iperf3` |
| Pemindaian | `nmap`, `arp-scan` |
| DNS dan whois | `dig` / `nslookup` (`dnsutils`), `whois` |
| Antarmuka | `ethtool` |
| Utilitas | `netcat-openbsd`, `sysstat` (`iostat`, `sar`) |
</details>

> `kubectl` dan `terraform` **belum** ikut karena tidak ada di repositori Ubuntu.
> Pemasang tool tambahan (`flux get`) ada di [roadmap](#status-dan-roadmap). `flux doctor` menandainya `OPSI` (tidak membuat `--strict` gagal).

Gunakan `nmap`, `arp-scan`, dan `tcpdump` hanya pada jaringan yang Anda miliki atau yang izinnya Anda pegang.

## Perintah `flux`

```text
flux | flux status [--json] kartu kesehatan server
flux why <:port|layanan|ram|pid:N> [--json]
                           telusuri penyebab sampai ke proses, unit, paket, firewall
flux history [list|diff <berkas>|snapshot] [--since 1d|12h|kemarin] [--json]
                           timeline perubahan /etc, paket APT, boot
flux undo <id> [berkas ...] [--dry-run]
                           kembalikan perubahan /etc (butuh root)
flux harden [--apply [--yes]] [--rollback] [--json]
                           terapkan saran audit dengan aman
flux get [kubectl|helm|terraform] [--version V] [--remove] [--list]
                           pasang tool dari sumber resmi, checksum/GPG diverifikasi
flux mirror [--apply] [--json]
                           uji mirror APT Indonesia, pakai yang tercepat
flux fetch [--json]        detail sistem ala neofetch dengan logo shuriken
flux banner [--static|--loop]
                           animasi Nova galaxy: shuriken berputar dikelilingi galaksi spiral
flux lang [id|en] [--system]
                           bahasa: Bahasa Indonesia atau English
flux version | --version   versi Fluxa OS
flux info [--json]         ringkasan sistem (kernel, arch, CPU, disk)
flux perf [--json] [--check]
                           jejak sistem; --check exit 1 bila melebihi anggaran (CI)
flux doctor [--json] [--strict]
                           cek toolchain dev/devops/jaringan
flux audit [--json] [--min N]
                           skor keamanan server 0-100 + saran perbaikan
flux welcome               layar sambutan
flux install [--dry-run] [--firmware auto|bios|uefi] [--config berkas.yaml]
                           installer ke disk, butuh root (sama dengan flux-install)
flux net ports [--json]    port yang sedang listen
flux net check [host[:port] ...] [--json] [--timeout S] [--id]
                           cek DNS + koneksi TCP + latensi (--id: titik acuan Indonesia)
flux net dns [nama] [--server IP]
                           bandingkan kecepatan resolver (sistem, Cloudflare, Google, Quad9)
flux net path <host>       jalur per hop: kehilangan paket & latensi (mtr)
flux net bench <host-iperf3|URL>
                           uji throughput
flux net watch [--interval S] [--once]
                           dashboard jaringan live (sparkline + status TCP)
flux net top [bandwidth|process|connections|packets]
                           buka monitor interaktif
flux update [--dry-run]    update sistem (apt), butuh root (--dry-run tidak)
```

Tab-completion untuk `flux` aktif di bash dan zsh (termasuk nama layanan untuk `flux why`). Perintah yang butuh
root memberi pesan jelas bila dijalankan tanpa `sudo`. Semua keluaran berwarna di terminal dan otomatis polos
saat di-pipe, di CI, atau dengan `NO_COLOR=1`; hampir semua perintah punya `--json`.

CLI `flux` dikemas sebagai paket `flux_<versi>_all.deb` (`make deb`), jadi bisa diperbarui tanpa ISO baru.

**Contoh:**

```bash
# Apakah server ini sehat untuk deploy?
flux doctor --strict && echo "siap"       # exit 1 bila ada tool wajib yang hilang

# Cek konektivitas ke dependensi aplikasi
flux net check db.internal:5432 api.example.com:443

# Siapa yang membuka port ke dunia?
flux net ports

# Hasil dalam JSON untuk pipeline
flux net ports --json | jq '.[] | select(.address=="0.0.0.0")'

# Siapa yang menghabiskan bandwidth?
sudo flux net top process
```

`flux net check` tanpa argumen mengecek `1.1.1.1:443`, `8.8.8.8:53`, dan `fluxa.co.id:443`.
Exit code `0` bila semua berhasil, `1` bila ada yang gagal, cocok untuk health check dan cron.

## Tuning sistem bawaan

Berkas `/etc/sysctl.d/99-flux.conf`:

| Parameter | Nilai | Tujuan |
|---|---|---|
| `net.ipv4.tcp_congestion_control` | `bbr` | Throughput lebih baik di jaringan lossy / WAN |
| `net.core.default_qdisc` | `fq` | Pasangan BBR |
| `net.core.somaxconn` | `4096` | Antrian koneksi lebih panjang untuk server |
| `net.ipv4.tcp_fastopen` | `3` | Mempercepat koneksi berulang |
| `net.ipv4.tcp_syncookies` | `1` | Perlindungan SYN flood |
| `vm.swappiness` | `20` | Lebih jarang swap |
| `fs.inotify.max_user_watches` | `524288` | Editor dan file watcher besar |

zram: `zstd`, 40% dari RAM (`/etc/default/zramswap`). Modul `tcp_bbr` dimuat saat boot.

## Keamanan

- **Tidak ada akun dengan password bawaan di sistem terpasang.** Akun dibuat installer (password min. 8 karakter),
  `root` dikunci, dan `machine-id` serta kunci SSH host dibuat baru untuk setiap instalasi.
- **Sesi live** memakai user `fluxa` tanpa password (seperti live ISO pada umumnya). Jangan membuka SSH ke jaringan
  tidak tepercaya saat menjalankan sesi live.
- `ufw`, `fail2ban`, dan `openssh-server` terpasang dan diaktifkan.
  Installer dapat mengaktifkan `ufw` dengan SSH diizinkan. Cek kapan saja dengan `flux audit`.
- Fluxa OS tidak mengirim telemetri apa pun.

## Build ISO

Butuh Docker. Build dilakukan di dalam container Ubuntu 24.04 memakai `live-build`.

```bash
git clone https://github.com/eddyyucca/FluxaOS.git
cd FluxaOS
make test      # tes CLI
make iso       # hasil: out/fluxa-os-<versi>-amd64.iso (+ .sha256)
```

- Di Mac Apple Silicon, build berjalan lewat emulasi amd64 dan **lambat** (bisa lebih dari 1 jam).
  Di mesin Linux x86_64 atau GitHub Actions jauh lebih cepat.
- `make shell` membuka shell di container builder untuk debugging.
- Coba ISO di VM (QEMU, VirtualBox, UTM) sebelum dipasang ke perangkat nyata.

Verifikasi hasil unduhan:

```bash
sha256sum -c fluxa-os-<versi>-amd64.iso.sha256
```

## Rilis lewat GitHub Actions

Workflow [`build.yml`](.github/workflows/build.yml):

| Pemicu | Yang berjalan |
|---|---|
| Push ke `main` dan Pull Request | Tes CLI + shellcheck |
| Tag `v*` | Tes, build ISO, lalu buat GitHub Release otomatis |
| Manual (*Run workflow*) | Tes + build ISO sebagai artifact |

```bash
git tag v0.1.0 && git push origin v0.1.0
```

## Struktur proyek

```text
FluxaOS/
├── assets/                  animasi SVG untuk README
├── build/                   Dockerfile + build.sh (live-build)
├── cli/
│   ├── bin/flux             entrypoint
│   ├── flux/cli.py          perintah (doctor, info, net, update, banner)
│   ├── flux/ui.py, tui.py   warna, gradasi, spinner, komponen TUI
│   ├── flux/installer.py    installer Fluxa OS (flux install / flux-install)
│   ├── flux/audit.py        flux audit
│   ├── flux/netwatch.py     flux net watch
│   ├── flux/perf.py         flux perf
│   └── tests/               unit test
├── tests/smoke.sh           uji setiap perintah flux di rootfs Docker (make smoke)
├── tests/boot_test.py       uji boot ISO di QEMU (CI)
├── config/
│   ├── package-lists/       daftar paket (flux.list.chroot)
│   ├── hooks/               skrip setup di dalam image (*.chroot)
│   └── includes.chroot/     file yang disalin ke / (os-release, zsh, tmux, sysctl, MOTD ...)
├── tools/gen_assets.py      pembuat animasi SVG
├── .github/workflows/       CI/CD
├── Makefile
└── VERSION
```

## Kustomisasi

| Ingin mengubah | Edit |
|---|---|
| Paket terpasang | `config/package-lists/flux.list.chroot` |
| Prompt, alias, warna | `config/includes.chroot/etc/flux/shell-common.sh`, `etc/zsh/zshrc`, `etc/profile.d/flux.sh` |
| Tema tmux | `config/includes.chroot/etc/tmux.conf` |
| Tuning kernel | `config/includes.chroot/etc/sysctl.d/99-flux.conf` |
| Langkah setup image | `config/hooks/0100-flux-setup.chroot` |
| Versi rilis | `VERSION` |
| Animasi README | `tools/gen_assets.py`, lalu `python3 tools/gen_assets.py` |

Mengembangkan CLI tanpa membangun ISO:

```bash
PYTHONPATH=cli python3 cli/bin/flux doctor
NO_COLOR=1 PYTHONPATH=cli python3 cli/bin/flux info
make test     # unit test (cepat, tanpa Docker)
make smoke    # jalankan SETIAP perintah flux di Ubuntu 24.04 + paket Fluxa OS (Docker, tanpa ISO)
make install-test    # installer SUNGGUHAN ke disk virtual BIOS + UEFI, lalu periksa hasilnya (Docker)
make boot-installed  # boot disk hasil install-test di QEMU sampai login (perangkat ala VirtualBox)
make deb      # paket out/flux_<versi>_all.deb
```

## Status dan roadmap

Analisis lengkap, prioritas, dan keputusan terbuka ada di **[docs/ROADMAP.md](docs/ROADMAP.md)**.

**Versi 1.0.0 “Nova”.** Yang terbukti dan yang belum dipisahkan dengan jelas:

| Terbukti | Belum terbukti |
|---|---|
| ISO dibangun dari repo ini dan **boot di QEMU (BIOS)** sampai login (CI) | Boot ISO di UEFI, perangkat fisik, dan USB (tes CI sudah disiapkan, jalan saat ISO dibangun) |
| **72 unit test** lulus (`make test`), termasuk dua bahasa, installer, history/undo, harden | Instalasi dari ISO lalu reboot (tes `install_e2e.py` disiapkan, jalan saat ISO dibangun) |
| **Smoke test**: setiap perintah `flux` dijalankan sungguhan di Ubuntu 24.04 + paket Fluxa OS (`make smoke`), termasuk unduhan `flux get`, mirror, hook APT, harden + rollback | Jejak RAM sistem **terpasang** (yang diukur baru sesi live) |
| **Instalasi sungguhan ke disk** (BIOS 27/27, UEFI 28/28 pemeriksaan) lalu **boot sampai login** di QEMU dengan perangkat ala VirtualBox (SATA/AHCI + e1000): login dalam ±11 detik, 0 unit systemd gagal, ufw aktif dengan LIMIT SSH, RAM terpakai ±259 MB (CI `install-test`, setiap push) | Instalasi langsung di VirtualBox/perangkat fisik oleh manusia |

**Pengukuran pertama** (`flux perf` di dalam ISO live, QEMU + KVM, RAM 2 GB; dibuat oleh `tests/boot_test.py`):

| Metrik | Hasil | Target idle | Catatan |
|---|---|---|---|
| Waktu boot (systemd) | 5,9 detik | - | VM dengan KVM |
| Layanan berjalan | 16 | < 25 | Lolos |
| RAM terpakai | 327 MB | < 150 MB | **Belum memenuhi target**, lihat di bawah |

RAM 327 MB diukur pada **sesi live**, yang menyimpan lapisan tulis di RAM dan menjalankan `udev-worker`
sementara saat boot, sehingga bukan angka sistem terpasang. Tetapi data ini sudah menunjukkan kandidat
penghematan nyata: `fail2ban` (±40 MB), `unattended-upgrades` (±27 MB), dan `networkd-dispatcher` (±26 MB)
semuanya daemon Python. Pengoptimalan ini ada di [rencana](docs/ROADMAP.md); angka sistem terpasang akan
diukur setelah tes instalasi E2E ada.

- [x] Kerangka build ISO (live-build di Docker)
- [x] Perintah `flux`: `doctor`, `info`, `net` (ports, check, watch, top), `audit`, `update`, `banner`
- [x] Installer TUI (`flux install` / `flux-install`) dengan `--dry-run` dan konfirmasi ketik-nama-disk
- [x] Tampilan berwarna: CLI, prompt, MOTD, tmux
- [x] CI: tes, shellcheck, build, dan rilis otomatis
- [x] ISO boot di QEMU (BIOS), dibuktikan otomatis di CI
- [ ] Uji installer end-to-end di VM, lalu di mesin nyata 
- [ ] Ukur jejak runtime (`flux perf`) di VM, lalu publikasikan
- [x] Dukungan UEFI di installer (GPT + ESP) dan ISO hybrid BIOS+UEFI
- [ ] Uji boot UEFI (OVMF) dan instalasi UEFI di CI
- [ ] Pilihan partisi manual / LVM / enkripsi disk
- [ ] Halaman unduhan di os.fluxa.co.id
- [ ] `flux get <tool>` (kubectl, terraform, dan lainnya dari sumber resmi)
- [ ] Image cloud (cloud-init) dan WSL
- [ ] Repositori paket APT milik Fluxa
- [ ] Dukungan ARM64
- [ ] Penulisan ulang CLI ke Go (satu binary statis)

## Hak cipta

<p align="center">
  <a href="https://fluxa.co.id"><img src="assets/fluxa-badge.svg" alt="Dibuat oleh Fluxa Tritama Indonesia" width="360"></a>
</p>

© 2026 **Fluxa Tritama Indonesia** ([fluxa.co.id](https://fluxa.co.id)). Fluxa OS (codename Nova), termasuk perintah `flux`,
konfigurasi, tampilan, dan animasinya, adalah karya orisinal Fluxa.

Kode, konfigurasi, dan dokumentasi Fluxa OS dirilis **gratis** di bawah [Lisensi MIT](LICENSE):
bebas dipakai, diubah, dan didistribusikan (termasuk komersial) selama pemberitahuan hak cipta disertakan.

Fluxa OS dibangun di atas Ubuntu 24.04 LTS. Paket-paket Ubuntu dan perangkat lunak pihak ketiga
yang disertakan tetap berada di bawah lisensi masing-masing (lihat `/usr/share/doc/<paket>/copyright`
di dalam sistem). "Ubuntu" adalah merek dagang Canonical Ltd.; Fluxa OS adalah proyek independen dan
tidak berafiliasi dengan atau didukung oleh Canonical.

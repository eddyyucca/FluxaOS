#!/usr/bin/env python3
"""Membuat config/includes.chroot/etc/issue: layar login TTY Fluxa OS (shuriken + logo + info).

Memakai 16 warna dasar (konsol Linux tidak mendukung truecolor). Palet konsol diganti ke warna brand
oleh flux-console-palette.service (/etc/flux/vtrgb), jadi "cyan" = #06C4F9 dan "magenta" = #8F7BFF.
Escape agetty: \\n hostname, \\l tty, \\4 alamat IPv4. @VERSION@ diganti oleh build.sh.
Jalankan ulang: python3 tools/gen_issue.py
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cli"))
from flux import ui  # noqa: E402

E = "\033"
art = ui.shuriken(26, color=True, ansi16=True, unicode=True)
logo = [f"{E}[1;{'36' if i < 3 else '35'}m{line}{E}[0m" for i, line in enumerate(ui.LOGO)]
text = logo + [
    "",
    f"{E}[1;36mFluxa OS v@VERSION@{E}[0m {E}[1;35m“Nova”{E}[0m",
    f"{E}[35mCreated By Fluxa Tritama Indonesia{E}[0m",
    f"{E}[34mos.fluxa.co.id{E}[0m  ·  {E}[34mfluxa.co.id{E}[0m",
]
lines = ui.side_by_side(art, text)
info = f"  {E}[90mhost{E}[0m \\n  {E}[90mtty{E}[0m \\l  {E}[90mip{E}[0m {E}[36m\\4{E}[0m"
out = "\n" + "\n".join("  " + l.rstrip() for l in lines) + "\n\n" + info + "\n\n"
assert "\\" not in "".join(lines), "karakter backslash akan ditafsirkan agetty"
(ROOT / "config/includes.chroot/etc/issue").write_text(out, encoding="utf-8")
# /etc/issue.net (login SSH sebelum autentikasi, bila dipakai): teks polos tanpa escape
(ROOT / "config/includes.chroot/etc/issue.net").write_text(
    "Fluxa OS v@VERSION@ \"Nova\" - Created By Fluxa Tritama Indonesia - os.fluxa.co.id\n", encoding="utf-8")
# Logo shuriken untuk neofetch (alias di /etc/flux/shell-common.sh)
nf = ROOT / "config/includes.chroot/usr/share/flux/neofetch.txt"
nf.parent.mkdir(parents=True, exist_ok=True)
nf.write_text("\n".join(ui.shuriken_neofetch(26)) + "\n", encoding="utf-8")
print("config/includes.chroot/etc/issue dan usr/share/flux/neofetch.txt dibuat")

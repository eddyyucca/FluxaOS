"""Tampilan terminal Fluxa OS: warna ANSI, gradasi, banner, dan spinner.

Menghormati NO_COLOR, FORCE_COLOR, dan otomatis mati bila output bukan TTY
(aman untuk pipe, CI, dan skrip). Tanpa dependensi eksternal.
"""
import functools
import os
import re
import sys
import threading
import time

STYLES = {
    "bold": "1", "dim": "2",
    # Palet brand Fluxa: cyan #06C4F9, ungu #8F7BFF ("magenta" = ungu brand)
    "red": "38;5;203", "green": "38;2;61;220;151", "yellow": "38;2;255;181;71",
    "blue": "38;5;75", "magenta": "38;2;143;123;255", "cyan": "38;2;6;196;249",
    "gray": "38;5;244", "orange": "38;5;209",
}

LOGO = [
    "███████ ██      ██    ██ ██   ██  █████ ",
    "██      ██      ██    ██  ██ ██  ██   ██",
    "█████   ██      ██    ██   ███   ███████",
    "██      ██      ██    ██  ██ ██  ██   ██",
    "██      ███████  ██████  ██   ██ ██   ██",
]
# Huruf blok 5 baris (gaya sama dengan LOGO) untuk tulisan besar "FLUXA OS"
BIG_FONT = {
    "F": ["███████", "██     ", "█████  ", "██     ", "██     "],
    "L": ["██     ", "██     ", "██     ", "██     ", "███████"],
    "U": ["██    ██", "██    ██", "██    ██", "██    ██", " ██████ "],
    "X": ["██   ██", " ██ ██ ", "  ███  ", " ██ ██ ", "██   ██"],
    "A": [" █████ ", "██   ██", "███████", "██   ██", "██   ██"],
    "O": [" ██████ ", "██    ██", "██    ██", "██    ██", " ██████ "],
    "S": [" ███████", "██      ", " ██████ ", "      ██", "███████ "],
    " ": ["  ", "  ", "  ", "  ", "  "],
}


def big_text(word, gap=1):
    """Tulisan blok besar 5 baris dari BIG_FONT."""
    rows = ["", "", "", "", ""]
    for i, ch in enumerate(word.upper()):
        glyph = BIG_FONT[ch]
        for r in range(5):
            rows[r] += glyph[r] + (" " * gap if i < len(word) - 1 else "")
    return rows


# Logo ASCII murni untuk terminal tanpa dukungan Unicode (LANG=C / TERM=linux tanpa font Unicode)
LOGO_ASCII = [
    "#######  ##      ##    ## ##   ##  ##### ",
    "##       ##      ##    ##  ## ##  ##   ##",
    "#####    ##      ##    ##   ###   #######",
    "##       ##      ##    ##  ## ##  ##   ##",
    "##       #######  ######  ##   ## ##   ##",
]
GRADIENT = ((6, 196, 249), (143, 123, 255))  # cyan -> ungu (brand Fluxa)


def enabled(stream=None):
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return stream.isatty() and os.environ.get("TERM") != "dumb"


# Palet 16 warna Fluxa (sama dengan /etc/flux/vtrgb dan profil Terminal.app "Fluxa").
# Pada mode 16 warna, warna truecolor dipetakan ke yang terdekat di palet ini -> brand tetap tepat.
PALETTE16 = [(0x03, 0x04, 0x0B), (0xFF, 0x5C, 0x72), (0x3D, 0xDC, 0x97), (0xFF, 0xB5, 0x47), (0x3D, 0x7B, 0xFF),
             (0x8F, 0x7B, 0xFF), (0x06, 0xC4, 0xF9), (0xC8, 0xD3, 0xE6), (0x5A, 0x64, 0x78), (0xFF, 0x80, 0x95),
             (0x6B, 0xF0, 0xB5), (0xFF, 0xD2, 0x7A), (0x6F, 0xA0, 0xFF), (0xB3, 0xA6, 0xFF), (0x5E, 0xD9, 0xFF),
             (0xFF, 0xFF, 0xFF)]
TRUECOLOR_TERMS = ("iTerm.app", "WezTerm", "vscode", "ghostty", "Hyper", "Tabby", "WarpTerminal", "rio")


def color_mode():
    """'truecolor', '256', atau '16'. FLUX_COLOR=truecolor|256|16 untuk memaksa."""
    forced = os.environ.get("FLUX_COLOR", "").lower()
    if forced in ("truecolor", "256", "16"):
        return forced
    if os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        return "truecolor"
    prog = os.environ.get("TERM_PROGRAM", "")
    if prog in TRUECOLOR_TERMS or os.environ.get("KITTY_WINDOW_ID") or os.environ.get("WT_SESSION"):
        return "truecolor"
    term = os.environ.get("TERM", "")
    if prog == "Apple_Terminal" or term in ("linux", "vt100", "vt220") or "256" not in term:
        return "16"          # Terminal.app tidak mendukung truecolor; konsol Linux 16 warna
    return "256"


@functools.lru_cache(maxsize=4096)
def _nearest16(rgb):
    i = min(range(16), key=lambda k: sum((a - b) ** 2 for a, b in zip(rgb, PALETTE16[k])))
    return i


@functools.lru_cache(maxsize=4096)
def _nearest256(rgb):
    def q(v):
        return 0 if v < 48 else 1 if v < 115 else (v - 35) // 40
    r, g, b = (q(v) for v in rgb)
    return 16 + 36 * r + 6 * g + b


_TC = re.compile(r"(38|48);2;(\d+);(\d+);(\d+)")


def downgrade(s, mode=None):
    """Ubah kode SGR truecolor (38;2;r;g;b / 48;2;...) sesuai kemampuan terminal."""
    mode = mode or color_mode()
    if mode == "truecolor" or "\033[" not in s:
        return s

    def sub(m):
        rgb = tuple(int(x) for x in m.group(2, 3, 4))
        if mode == "256":
            return f"{m.group(1)};5;{_nearest256(rgb)}"
        i = _nearest16(rgb)
        base = 30 if m.group(1) == "38" else 40
        return str(base + i if i < 8 else base + 60 + i - 8)
    return _TC.sub(sub, s)


def paint(text, *styles):
    if not enabled():
        return str(text)
    codes = ";".join(STYLES[s] for s in styles)
    return downgrade(f"\033[{codes}m{text}\033[0m")


def gradient(text, start=GRADIENT[0], end=GRADIENT[1]):
    if not enabled():
        return text
    n = max(len(text) - 1, 1)
    out = []
    for i, ch in enumerate(text):
        r, g, b = (round(s + (e - s) * i / n) for s, e in zip(start, end))
        out.append(f"\033[1;38;2;{r};{g};{b}m{ch}")
    return downgrade("".join(out) + "\033[0m")


def badge(ok):
    return paint(" OK ", "bold", "green") if ok else paint("MISS", "bold", "red")


# ---------- Shuriken: logo Fluxa OS dalam teks ----------
# Geometri sama dengan logo SVG di situs (symbol #mark): 4 bilah, masing-masing 2 sisi.
# Sisi "depan" (searah putaran) cyan, sisi "bayangan" ungu -> kesan berputar. Pusat putih.
_BLADES = [  # (titik ujung, titik sisi kiri, titik sisi kanan) relatif pusat (0,0), y ke bawah
    ((0, -100), (-24, -34), (24, -34)),     # atas
    ((96, 0), (32, -24.5), (32, 24.5)),     # kanan
    ((0, 100), (24, 34), (-24, 34)),        # bawah
    ((-96, 0), (-32.5, 24.5), (-32.5, -24.5)),  # kiri
]
SHURIKEN_FRONT = (6, 196, 249)     # cyan brand
SHURIKEN_SHADE = (143, 123, 255)   # ungu brand
SHURIKEN_CORE = (235, 240, 255)


def _in_tri(px, py, a, b, c):
    def s(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1, d2, d3 = s((px, py), a, b), s((px, py), b, c), s((px, py), c, a)
    neg = d1 < 0 or d2 < 0 or d3 < 0
    pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (neg and pos)


def shuriken_pixel(x, y):
    """Warna 'piksel' pada koordinat logo (-100..100) atau None (latar)."""
    if x * x + y * y < 9 ** 2:
        return SHURIKEN_CORE
    for tip, left, right in _BLADES:
        if _in_tri(x, y, (0, 0), left, tip):
            return SHURIKEN_FRONT
        if _in_tri(x, y, (0, 0), tip, right):
            return SHURIKEN_SHADE
    return None


ANSI16 = {SHURIKEN_FRONT: ("36", "46"), SHURIKEN_SHADE: ("35", "45"), SHURIKEN_CORE: ("97", "107")}


def _fg(rgb, ansi16):
    return ANSI16[rgb][0] if ansi16 else "38;2;" + ";".join(map(str, rgb))


def _bg(rgb, ansi16):
    return ANSI16[rgb][1] if ansi16 else "48;2;" + ";".join(map(str, rgb))


def shuriken(cols=26, color=None, ansi16=False, unicode=None):
    """Shuriken sebagai daftar baris teks. Tinggi = cols/2 baris (dua piksel per karakter: ▀ ▄).
    ansi16=True memakai 16 warna dasar (konsol Linux / /etc/issue) alih-alih truecolor."""
    color = enabled() if color is None else color
    rows = cols // 2
    uni = unicode_ok() if unicode is None else unicode
    out = []
    span = 204.0
    for r in range(rows):
        line = []
        for c in range(cols):
            x = (c + 0.5) / cols * span - span / 2
            top = shuriken_pixel(x, (2 * r + 0.5) / (2 * rows) * span - span / 2)
            bot = shuriken_pixel(x, (2 * r + 1.5) / (2 * rows) * span - span / 2)
            if not uni:
                ch = " " if not (top or bot) else ("#" if (top or bot) == SHURIKEN_FRONT else
                                                   "+" if (top or bot) == SHURIKEN_SHADE else "@")
                line.append(ch if not color or ch == " " else f"\033[1;{_fg(top or bot, ansi16)}m{ch}\033[0m")
                continue
            if not top and not bot:
                line.append(" ")
            elif not color:
                line.append("█" if top and bot else "▀" if top else "▄")
            elif top and bot and top == bot:
                line.append(f"\033[{_fg(top, ansi16)}m█\033[0m")
            elif top and bot:
                line.append(f"\033[{_fg(top, ansi16)};{_bg(bot, ansi16)}m▀\033[0m")
            elif top:
                line.append(f"\033[{_fg(top, ansi16)}m▀\033[0m")
            else:
                line.append(f"\033[{_fg(bot, ansi16)}m▄\033[0m")
        out.append(downgrade("".join(line)) if color and not ansi16 else "".join(line))
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out


def side_by_side(left, right, gap=3, left_width=None):
    import re as _re
    vis = lambda t: len(_re.sub(r"\x1b\[[0-9;]*m", "", t))  # noqa: E731
    w = left_width or max((vis(l) for l in left), default=0)
    if len(left) >= len(right):            # yang lebih pendek diletakkan di tengah secara vertikal
        right = [""] * ((len(left) - len(right)) // 2) + right
    else:
        left = [""] * ((len(right) - len(left)) // 2) + left
    n = max(len(left), len(right))
    left = left + [""] * (n - len(left))
    right = right + [""] * (n - len(right))
    return [l + " " * (w - vis(l) + gap) + r for l, r in zip(left, right)]


def unicode_ok():
    enc = (getattr(sys.stdout, "encoding", "") or "").lower()
    return "utf" in enc


def logo_lines(big=False):
    """Logo dengan gradasi (cyan -> ungu): ciri khas visual Fluxa OS. big=True: tulisan "FLUXA OS"."""
    if big:
        art = big_text("FLUXA OS")
        if not unicode_ok():
            art = [l.replace("█", "#") for l in art]
    else:
        art = LOGO if unicode_ok() else LOGO_ASCII
    return [gradient(line) for line in art]


BIG_LOGO_WIDTH = len(big_text("FLUXA OS")[0])


def version_label(version):
    """'1.0.0' -> 'Fluxa OS v1.0.0 “Nova”'"""
    v = f"v{version}" if version[:1].isdigit() else version
    return f"Fluxa OS {v} “Nova”"


def banner_text(version, vendor, site, download="https://os.fluxa.co.id", big=None):
    """Logo FLUXA (atau "FLUXA OS" besar bila muat) + versi/codename + situs (bagian kanan banner)."""
    if big is None:
        big = width_cols() >= 34 + 3 + BIG_LOGO_WIDTH + 2
    return logo_lines(big) + [
        "",
        paint(version_label(version).rsplit(" ", 1)[0], "bold", "cyan") + paint(" “Nova”", "bold", "magenta"),
        paint(f"Created By {vendor}", "magenta"),
        paint(download.replace("https://", ""), "blue") + paint("  ·  ", "gray") + paint(site.replace("https://", ""), "blue"),
    ]


def banner(version, vendor, site, download="https://os.fluxa.co.id", compact=False):
    """Identitas Fluxa OS: shuriken + logo FLUXA + versi/codename. compact=True tanpa shuriken."""
    text = logo_lines() + [
        "",
        paint(version_label(version).rsplit(" ", 1)[0], "bold", "cyan") + paint(" “Nova”", "bold", "magenta"),
        paint(f"Created By {vendor}", "magenta"),
        paint(download.replace("https://", ""), "blue") + paint("  ·  ", "gray") + paint(site.replace("https://", ""), "blue"),
    ]
    if compact or width_cols() < 72:
        return "\n".join(text)
    return "\n".join(side_by_side(shuriken(26), text))


def width_cols():
    import shutil as _sh
    return _sh.get_terminal_size((80, 24)).columns


def animate(text, delay=0.06):
    """Cetak teks baris demi baris (efek reveal). Tanpa animasi bila bukan TTY."""
    for line in text.split("\n"):
        print(line)
        if enabled():
            sys.stdout.flush()
            time.sleep(delay)


class Spinner:
    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def __init__(self, label):
        self.label, self._stop, self._t = label, threading.Event(), None

    def __enter__(self):
        if enabled():
            self._t = threading.Thread(target=self._spin, daemon=True)
            self._t.start()
        return self

    def _spin(self):
        i = 0
        while not self._stop.is_set():
            frame = paint(self.FRAMES[i % len(self.FRAMES)], "cyan")
            sys.stdout.write(f"\r{frame} {self.label}")
            sys.stdout.flush()
            i += 1
            time.sleep(0.08)

    def __exit__(self, *exc):
        self._stop.set()
        if self._t:
            self._t.join()
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()


def shuriken_neofetch(cols=26):
    """Shuriken untuk `neofetch --ascii`: ${c1}=sisi depan (cyan), ${c2}=bayangan (ungu), ${c3}=pusat."""
    tag = {SHURIKEN_FRONT: "${c1}", SHURIKEN_SHADE: "${c2}", SHURIKEN_CORE: "${c3}"}
    rows, span, out = cols // 2, 204.0, []
    for r in range(rows):
        line, cur = [], None
        for c in range(cols):
            x = (c + 0.5) / cols * span - span / 2
            top = shuriken_pixel(x, (2 * r + 0.5) / (2 * rows) * span - span / 2)
            bot = shuriken_pixel(x, (2 * r + 1.5) / (2 * rows) * span - span / 2)
            col = top or bot
            ch = " " if not col else ("█" if top and bot else "▀" if top else "▄")
            if col and col != cur:
                line.append(tag[col])
                cur = col
            line.append(ch)
        out.append("".join(line))
    while out and not out[0].strip(" ${}c123"):
        out.pop(0)
    while out and not out[-1].strip(" ${}c123"):
        out.pop()
    return out

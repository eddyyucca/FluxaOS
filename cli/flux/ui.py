"""Tampilan terminal Fluxa OS: warna ANSI, gradasi, banner, dan spinner.

Menghormati NO_COLOR, FORCE_COLOR, dan otomatis mati bila output bukan TTY
(aman untuk pipe, CI, dan skrip). Tanpa dependensi eksternal.
"""
import os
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


def paint(text, *styles):
    if not enabled():
        return str(text)
    codes = ";".join(STYLES[s] for s in styles)
    return f"\033[{codes}m{text}\033[0m"


def gradient(text, start=GRADIENT[0], end=GRADIENT[1]):
    if not enabled():
        return text
    n = max(len(text) - 1, 1)
    out = []
    for i, ch in enumerate(text):
        r, g, b = (round(s + (e - s) * i / n) for s, e in zip(start, end))
        out.append(f"\033[1;38;2;{r};{g};{b}m{ch}")
    return "".join(out) + "\033[0m"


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
        out.append("".join(line))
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


def logo_lines():
    """Logo dengan gradasi per baris (cyan -> ungu): ciri khas visual Fluxa OS."""
    art = LOGO if unicode_ok() else LOGO_ASCII
    return [gradient(line) for line in art]


def version_label(version):
    """'1.0.0' -> 'Fluxa OS v1.0.0 “Nova”'"""
    v = f"v{version}" if version[:1].isdigit() else version
    return f"Fluxa OS {v} “Nova”"


def banner(version, vendor, site, download="https://os.fluxa.co.id", compact=False):
    """Identitas Fluxa OS: shuriken + logo FLUXA + versi/codename. compact=True tanpa shuriken."""
    text = logo_lines() + [
        "",
        paint(version_label(version).rsplit(" ", 1)[0], "bold", "cyan") + paint(" “Nova”", "bold", "magenta"),
        paint(f"by {vendor}", "magenta"),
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

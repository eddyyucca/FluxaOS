"""Animasi "Nova galaxy" untuk logo shuriken Fluxa OS.

Urutan: kilatan nova di pusat -> cincin cahaya mengembang -> shuriken berputar dan melambat sampai diam
pada posisi logo, dikelilingi bintang yang membentuk dua lengan spiral galaksi (rotasi diferensial:
bintang dekat pusat berputar lebih cepat) dan berkelip.

Digambar dengan karakter setengah blok (2 "piksel" per karakter). Hanya dianimasikan di TTY; selain itu
(pipe, CI, MOTD) langsung frame akhir. Tanpa dependensi. Ctrl-C aman (kursor dikembalikan).
"""
import math
import os
import random
import sys
import time

from . import ui

WHITE = (235, 240, 255)
STAR_COLORS = [(235, 240, 255), (6, 196, 249), (143, 123, 255), (179, 166, 255), (94, 217, 255)]


def _ease_out(t):
    return 1 - (1 - min(max(t, 0.0), 1.0)) ** 3


class Galaxy:
    SHURIKEN_SCALE = 0.62

    def __init__(self, cols=34, rows=17, seed=7, stars=72):
        self.cols, self.rows = cols, rows
        self.h = rows * 2                       # piksel vertikal (setengah blok) untuk shuriken & nova
        rnd = random.Random(seed)
        self.stars = []
        for i in range(stars):
            arm = i % 2
            r = 0.56 + rnd.random() * 0.44                       # di luar shuriken sampai tepi kanvas
            base = arm * math.pi + 3.0 * math.log(r / 0.56 + 1e-6) + rnd.gauss(0, 0.32)
            self.stars.append({"r": r, "a": base, "c": rnd.choice(STAR_COLORS), "tw": rnd.random() * 6.28,
                               "bright": rnd.random()})

    def _unit(self, px, py):
        return (px + 0.5) / self.cols * 2 - 1, (py + 0.5) / self.h * 2 - 1

    def stars_at(self, t, p):
        """Bintang sebagai karakter: {(baris, kolom): (glyph, warna)}. Dua lengan spiral, rotasi diferensial."""
        cells = {}
        reach = 0.56 + _ease_out((p - 0.1) / 0.55) * 0.44
        for s in self.stars:
            if s["r"] > reach:
                continue
            ang = s["a"] + t * (0.55 / (s["r"] + 0.25))
            x, y = s["r"] * math.cos(ang), s["r"] * math.sin(ang)
            col, row = int((x + 1) / 2 * self.cols), int((y + 1) / 2 * self.rows)
            if not (0 <= col < self.cols and 0 <= row < self.rows):
                continue
            tw = 0.5 + 0.5 * math.sin(t * 4 + s["tw"])
            level = s["bright"] * 0.6 + tw * 0.4
            glyph = "✦" if level > 0.78 else "•" if level > 0.5 else "·"
            c = tuple(int(v * (0.45 + 0.55 * level)) for v in s["c"])
            cells[(row, col)] = (glyph, c)
        return cells

    def frame(self, t, duration):
        """(grid piksel shuriken/nova [h][cols], bintang {(baris,kolom): (glyph, warna)}) pada waktu t."""
        p = t / duration if duration else 1.0
        grid = [[None] * self.cols for _ in range(self.h)]

        # Nova: cincin cahaya mengembang & memudar (0..40% durasi)
        if p < 0.4:
            rad = _ease_out(p / 0.4) * 1.1
            fade = 1 - p / 0.4
            col = tuple(int(a * fade + b * (1 - fade)) for a, b in zip(WHITE, ui.SHURIKEN_SHADE))
            for py in range(self.h):
                for px in range(self.cols):
                    x, y = self._unit(px, py)
                    if abs(math.hypot(x, y) - rad) < 0.05:
                        grid[py][px] = col

        # Shuriken: tumbuh dari titik nova, berputar cepat lalu melambat sampai diam di sudut 0
        grow = _ease_out(p / 0.35)
        spin = (1 - _ease_out(p / 0.9)) * 6 * math.pi
        scale = max(grow, 0.02) * self.SHURIKEN_SCALE
        cos_a, sin_a = math.cos(-spin), math.sin(-spin)
        for py in range(self.h):
            for px in range(self.cols):
                x, y = self._unit(px, py)
                if x * x + y * y > (scale * 1.02) ** 2:
                    continue
                rx, ry = x * cos_a - y * sin_a, x * sin_a + y * cos_a
                c = ui.shuriken_pixel(rx / scale * 100, ry / scale * 100)
                if c:
                    grid[py][px] = c

        # Kilatan inti nova di awal
        if p < 0.12:
            cx, cy = self.cols // 2, self.h // 2
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    grid[cy + dy][cx + dx] = WHITE
        return grid, self.stars_at(t, p)

    def render(self, frame):
        grid, stars = frame
        out = []
        for r in range(self.rows):
            top_row, bot_row = grid[2 * r], grid[2 * r + 1]
            line = []
            for c, (top, bot) in enumerate(zip(top_row, bot_row)):
                if top and bot:
                    line.append(f"\033[38;2;{top[0]};{top[1]};{top[2]};48;2;{bot[0]};{bot[1]};{bot[2]}m▀\033[0m")
                elif top:
                    line.append(f"\033[38;2;{top[0]};{top[1]};{top[2]}m▀\033[0m")
                elif bot:
                    line.append(f"\033[38;2;{bot[0]};{bot[1]};{bot[2]}m▄\033[0m")
                elif (r, c) in stars:
                    g, col = stars[(r, c)]
                    line.append(f"\033[38;2;{col[0]};{col[1]};{col[2]}m{g}\033[0m")
                else:
                    line.append(" ")
            out.append(ui.downgrade("".join(line)))
        return out


def strip_ansi(s):
    import re
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", s)


def can_animate(stream=None):
    stream = stream or sys.stdout
    return (ui.enabled(stream) and stream.isatty() and ui.unicode_ok()
            and not os.environ.get("FLUX_NO_ANIM") and os.environ.get("TERM") != "dumb")


def play(text_lines=(), duration=3.2, fps=24, loop=False, out=None):
    """Mainkan animasi di TTY. text_lines muncul di kanan setelah shuriken diam. Return baris frame akhir."""
    out = out or sys.stdout
    g = Galaxy()
    t0 = time.monotonic()
    drawn = 0
    try:
        out.write("\033[?25l")
        while True:
            t = time.monotonic() - t0
            done = not loop and t >= duration
            # loop: shuriken diam setelah `duration`, bintang terus berputar (t terus bertambah)
            grid = g.frame(duration if done else t, duration)
            art = g.render(grid)
            show_text = text_lines if (loop or t > duration * 0.75 or done) else []
            lines = ui.side_by_side(art, list(show_text), gap=3, left_width=g.cols) if show_text else art
            if drawn:
                out.write(f"\033[{drawn}A")
            out.write("".join(f"\r\033[K{l}\n" for l in lines))
            out.flush()
            drawn = len(lines)
            if done:
                return lines
            time.sleep(1 / fps)
    except KeyboardInterrupt:
        out.write("\n")
        return []
    finally:
        out.write("\033[?25h")
        out.flush()


def static(text_lines=()):
    """Frame akhir tanpa animasi (untuk non-TTY)."""
    g = Galaxy()
    art = g.render(g.frame(3.2, 3.2))
    return ui.side_by_side(art, list(text_lines), gap=3, left_width=g.cols) if text_lines else art

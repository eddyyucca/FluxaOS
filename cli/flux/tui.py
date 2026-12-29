"""Komponen TUI Fluxa OS (kotak, langkah, pilihan, progress). Tanpa dependensi."""
import getpass
import re
import shutil
import sys
import time

from . import ui
from .i18n import T

_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def width():
    return max(60, min(shutil.get_terminal_size((80, 24)).columns, 92))


def vlen(s):
    return len(_ANSI.sub("", s))


def pad(s, n):
    return s + " " * max(0, n - vlen(s))


def clear():
    if ui.enabled():
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()


def box(lines, title="", color="cyan"):
    w = width() - 2
    top = "╭─ " + title + " " if title else "╭"
    top = ui.paint(top, color, "bold") if title else ui.paint(top, color)
    top = top + ui.paint("─" * (w - vlen(top) - 1) + "╮", color)
    out = [top]
    for ln in lines:
        out.append(ui.paint("│ ", color) + pad(ln, w - 3) + ui.paint("│", color))
    out.append(ui.paint("╰" + "─" * (w - 2) + "╯", color))
    return "\n".join(out)


def header(version, step=None, total=None, title=""):
    clear()
    from . import VENDOR
    print(ui.gradient("  FLUXA OS") + ui.paint(f"  {version}", "gray") +
          ui.paint(f"   Created By {VENDOR}", "magenta"))
    if step:
        dots = " ".join(ui.paint("●", "cyan") if i <= step else ui.paint("○", "gray")
                        for i in range(1, total + 1))
        print(f"  {dots}  {ui.paint(T('Langkah', 'Step') + f' {step}/{total}', 'gray')}  "
              f"{ui.paint(title, 'bold')}")
    print()


def select(prompt, options, default=0):
    """options: list of (label, deskripsi). Return index."""
    for i, (label, desc) in enumerate(options, 1):
        mark = ui.paint("›", "magenta") if i - 1 == default else " "
        print(f" {mark} {ui.paint(str(i), 'cyan', 'bold')}) {ui.paint(label, 'bold')}"
              + (ui.paint(f"  {desc}", "gray") if desc else ""))
    while True:
        raw = input(f"\n{ui.paint(prompt, 'yellow')} [{default + 1}]: ").strip()
        if not raw:
            return default
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw) - 1
        print(ui.paint(T("  Pilihan tidak valid.", "  Invalid choice."), "red"))


def ask(prompt, default=None, validate=None, secret=False):
    """validate(value) -> pesan error (str) atau None bila valid."""
    while True:
        suffix = f" [{default}]" if default else ""
        label = f"{ui.paint(prompt, 'yellow')}{suffix}: "
        raw = getpass.getpass(label) if secret else input(label)
        val = raw.strip() if not secret else raw
        if not val and default is not None:
            val = default
        err = validate(val) if validate else None
        if not err:
            return val
        print(ui.paint(f"  {err}", "red"))


def confirm(prompt, default=True):
    hint = "Y/n" if default else "y/N"
    raw = input(f"{ui.paint(prompt, 'yellow')} [{hint}]: ").strip().lower()
    if not raw:
        return default
    return raw in ("y", "ya", "yes")


class Progress:
    """Progres instalasi: daftar tahap (✓ ● ○), bar gradasi, dan tips yang berganti.

    Di TTY digambar ulang di tempat; tanpa TTY (log, serial, CI) mencetak satu baris per tahap.
    """

    def __init__(self, label="", stages=None, tips=None, tip_every=7.0):
        self.label, self.pct = label, 0
        self.stages = list(stages or [])
        self.tips = list(tips or [])
        self.tip_every = tip_every
        self.t0 = time.monotonic()
        self.drawn = 0
        self.finished = False

    def _stage_index(self):
        for i, st in enumerate(self.stages):
            if self.label.startswith(st):
                return i
        return -1

    def _render(self):
        n = 30
        filled = round(n * self.pct / 100)
        bar = ui.gradient("█" * filled) + ui.paint("░" * (n - filled), "gray")
        out = [f"  {bar} {ui.paint(f'{self.pct:3d}%', 'bold')}", ""]
        cur = self._stage_index()
        for i, st in enumerate(self.stages):
            if self.finished or (cur >= 0 and i < cur):
                out.append(f"  {ui.paint('✓', 'green', 'bold')} {ui.paint(st, 'gray')}")
            elif i == cur:
                out.append(f"  {ui.paint('●', 'cyan', 'bold')} {ui.paint(self.label, 'bold')}")
            else:
                out.append(f"  {ui.paint('○', 'gray')} {ui.paint(st, 'gray')}")
        if self.tips and not self.finished:
            tip = self.tips[int((time.monotonic() - self.t0) / self.tip_every) % len(self.tips)]
            out += ["", "  " + ui.paint("◆ Tips  ", "magenta", "bold") + ui.paint(tip, "gray")]
        return out

    def update(self, pct, label=None):
        self.pct = max(0, min(100, int(pct)))
        changed = label and label != self.label
        if label:
            self.label = label
        if not ui.enabled():
            if changed:            # log baris per tahap untuk serial/CI/berkas log
                print(f"  [{self.pct:3d}%] {self.label}", flush=True)
            return
        lines = self._render()
        if self.drawn:
            sys.stdout.write(f"\033[{self.drawn}A")
        sys.stdout.write("".join(f"\r\033[K{l}\n" for l in lines))
        if self.drawn > len(lines):          # bersihkan sisa baris lama (mis. tips hilang)
            sys.stdout.write("\033[J")
        self.drawn = len(lines)
        sys.stdout.flush()

    def done(self, label=None):
        self.finished = True
        self.update(100, label)
        if not ui.enabled() and label:
            pass


def typewrite(text, delay=0.012):
    for ch in text:
        sys.stdout.write(ch)
        if ui.enabled():
            sys.stdout.flush()
            time.sleep(delay)
    sys.stdout.write("\n")

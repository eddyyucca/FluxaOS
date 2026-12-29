#!/usr/bin/env python3
"""Membuat profil Terminal.app "Fluxa" (palet warna brand Fluxa OS) sebagai berkas .terminal.

Format arsip warna/font meniru profil bawaan Terminal (NSKeyedArchiver: NSColor NSRGB, NSFont).
Pemakaian: python3 fluxa_terminal.py <keluaran.terminal>
"""
import plistlib
import sys

NORMAL = ["03040B", "FF5C72", "3DDC97", "FFB547", "3D7BFF", "8F7BFF", "06C4F9", "C8D3E6"]
BRIGHT = ["5A6478", "FF8095", "6BF0B5", "FFD27A", "6FA0FF", "B3A6FF", "5ED9FF", "FFFFFF"]
NAMES = ["Black", "Red", "Green", "Yellow", "Blue", "Magenta", "Cyan", "White"]


def archive(root, extra_objects, classname):
    objs = ["$null", root] + extra_objects + [{"$classname": classname, "$classes": [classname, "NSObject"]}]
    root["$class"] = plistlib.UID(len(objs) - 1)
    return plistlib.dumps({"$version": 100000, "$archiver": "NSKeyedArchiver",
                           "$top": {"root": plistlib.UID(1)}, "$objects": objs}, fmt=plistlib.FMT_BINARY)


def color(hexrgb, alpha=1.0):
    r, g, b = (int(hexrgb[i:i + 2], 16) / 255 for i in (0, 2, 4))
    rgb = f"{r:.10g} {g:.10g} {b:.10g} {alpha:.10g}".encode() + b"\x00"
    return archive({"NSRGB": rgb, "NSColorSpace": 1}, [], "NSColor")


def font(name="SFMonoTerminal-Regular", size=13.0):
    return archive({"NSSize": float(size), "NSfFlags": 16, "NSName": plistlib.UID(2)}, [name], "NSFont")


def profile():
    p = {
        "name": "Fluxa", "type": "Window Settings", "ProfileCurrentVersion": 2.09,
        "BackgroundColor": color("03040B", 0.97), "TextColor": color("C8D3E6"), "TextBoldColor": color("FFFFFF"),
        "CursorColor": color("06C4F9"), "SelectionColor": color("8F7BFF", 0.45),
        "Font": font(), "FontAntialias": True, "UseBrightBold": True,
        "CursorType": 1, "CursorBlink": True, "columnCount": 120, "rowCount": 44,
        "BackgroundBlur": 0.0, "useOptionAsMetaKey": False, "shellExitAction": 1,
    }
    for i, n in enumerate(NAMES):
        p[f"ANSI{n}Color"] = color(NORMAL[i])
        p[f"ANSIBright{n}Color"] = color(BRIGHT[i])
    return p


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "Fluxa.terminal"
    with open(out, "wb") as f:
        plistlib.dump(profile(), f)
    print(out)

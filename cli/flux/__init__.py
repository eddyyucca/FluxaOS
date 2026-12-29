__version__ = "@VERSION@"
if "@" in __version__:  # belum di-render oleh build-deb.sh (mode pengembangan): baca VERSION repo
    try:
        import os as _os
        with open(_os.path.join(_os.path.dirname(__file__), "..", "..", "VERSION")) as _f:
            __version__ = _f.read().strip() + "-dev"
    except OSError:
        __version__ = "dev"
PRODUCT = "Fluxa OS"
CODENAME = "Nova"
VENDOR = "Fluxa Tritama Indonesia"
SITE = "https://fluxa.co.id"          # situs resmi Fluxa Tritama Indonesia
DOWNLOAD = "https://os.fluxa.co.id"   # situs unduhan Nova

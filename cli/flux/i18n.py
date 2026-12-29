"""Bahasa Fluxa OS: Indonesia (id) dan English (en).

Urutan penentuan bahasa (yang pertama ditemukan menang):
  1. variabel lingkungan FLUX_LANG=id|en          (sementara, mis. FLUX_LANG=en flux audit)
  2. ~/.config/flux/lang                           (per pengguna: flux lang en)
  3. /etc/flux/lang                                (seluruh sistem: sudo flux lang --system en; diisi installer)
  4. LC_ALL / LC_MESSAGES / LANG                   (id_* -> id, selain itu en)
  5. bawaan: id

Pemakaian di kode: T("teks Indonesia", "English text"). Kedua teks ditulis berdampingan agar terjemahan
tidak pernah tertinggal dari kodenya.
"""
import os

LANGS = {"id": "Bahasa Indonesia", "en": "English"}
SYSTEM_FILE = os.environ.get("FLUX_SYSTEM_LANG_FILE", "/etc/flux/lang")
_cache = None


def user_file():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "flux", "lang")


def _read(path):
    try:
        with open(path) as f:
            v = f.read().strip().lower()
            return v if v in LANGS else None
    except OSError:
        return None


def detect():
    """Return (bahasa, sumber)."""
    v = os.environ.get("FLUX_LANG", "").strip().lower()
    if v in LANGS:
        return v, "FLUX_LANG"
    for path, src in ((user_file(), "user"), (SYSTEM_FILE, "system")):
        v = _read(path)
        if v:
            return v, src
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        loc = os.environ.get(var, "")
        if loc and loc not in ("C", "POSIX") and not loc.startswith(("C.", "POSIX")):
            return ("id" if loc.lower().startswith(("id", "in_")) else "en"), var
    return "id", "default"


def lang():
    global _cache
    if _cache is None:
        _cache = detect()[0]
    return _cache


def set_lang(value):
    """Ganti bahasa proses ini (mis. installer setelah pengguna memilih)."""
    global _cache
    if value not in LANGS:
        raise ValueError(value)
    _cache = value
    os.environ["FLUX_LANG"] = value


def reset():
    global _cache
    _cache = None


def T(id_text, en_text):
    return en_text if lang() == "en" else id_text


def save(value, system=False):
    if value not in LANGS:
        raise ValueError(value)
    path = SYSTEM_FILE if system else user_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(value + "\n")
    if system:
        os.chmod(path, 0o644)
    return path

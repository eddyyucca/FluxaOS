"""flux get - pasang tool DevOps yang tidak ada di arsip Ubuntu, langsung dari sumber resmi.

Setiap unduhan diverifikasi: checksum SHA-256 resmi (kubectl, helm) dan, untuk terraform,
tanda tangan GPG HashiCorp atas berkas SHA256SUMS (fingerprint kunci dipatok di bawah).
Dipasang ke /usr/local/bin. Tidak ada skrip `curl | sh`.
"""
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

from .i18n import T

BIN_DIR = os.environ.get("FLUX_GET_BIN", "/usr/local/bin")
HASHICORP_KEY_URL = "https://www.hashicorp.com/.well-known/pgp-key.txt"
HASHICORP_FPR = "C874011F0AB405110D02105534365D9472D7468F"


class GetError(Exception):
    pass


def arch():
    m = platform.machine().lower()
    return {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(m) or m


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "flux-get"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception as e:  # noqa: BLE001
        raise GetError(T(f"gagal mengunduh {url}: ", f"download failed {url}: ") + str(getattr(e, "reason", e)))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def verify(data, expected, name):
    got = sha256(data)
    if got != expected.lower():
        raise GetError(T(f"checksum {name} TIDAK cocok (harap {expected[:16]}…, dapat {got[:16]}…). Dibatalkan.",
                         f"checksum of {name} does NOT match (expected {expected[:16]}…, got {got[:16]}…). Aborted."))


# ---------- resep per tool ----------

def kubectl(version=None):
    v = version or fetch("https://dl.k8s.io/release/stable.txt").decode().strip()
    v = v if v.startswith("v") else "v" + v
    base = f"https://dl.k8s.io/release/{v}/bin/linux/{arch()}/kubectl"
    data = fetch(base, timeout=300)
    verify(data, fetch(base + ".sha256").decode().split()[0], "kubectl")
    return v, {"kubectl": data}


def helm(version=None):
    v = version or fetch("https://get.helm.sh/helm-latest-version").decode().strip()
    v = v if v.startswith("v") else "v" + v
    name = f"helm-{v}-linux-{arch()}.tar.gz"
    data = fetch(f"https://get.helm.sh/{name}", timeout=300)
    verify(data, fetch(f"https://get.helm.sh/{name}.sha256sum").decode().split()[0], "helm")
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        member = t.getmember(f"linux-{arch()}/helm")
        return v, {"helm": t.extractfile(member).read()}


def gpg_verify(data, sig, key):
    if not shutil.which("gpg"):
        raise GetError(T("gpg tidak terpasang (sudo apt install gnupg)", "gpg is not installed (sudo apt install gnupg)"))
    with tempfile.TemporaryDirectory() as home:
        os.chmod(home, 0o700)
        env = dict(os.environ, GNUPGHOME=home)
        paths = {}
        for n, content in (("key.asc", key), ("SUMS", data), ("SUMS.sig", sig)):
            paths[n] = os.path.join(home, n)
            with open(paths[n], "wb") as f:
                f.write(content)
        subprocess.run(["gpg", "--batch", "-q", "--import", paths["key.asc"]], env=env, capture_output=True)
        r = subprocess.run(["gpg", "--batch", "--status-fd", "1", "--verify", paths["SUMS.sig"], paths["SUMS"]],
                           env=env, capture_output=True, text=True)
        m = re.search(r"^\[GNUPG:\] VALIDSIG (\w+) .* (\w+)$", r.stdout, re.M)
        if r.returncode != 0 or not m or HASHICORP_FPR not in (m.group(1), m.group(2)):
            raise GetError(T("tanda tangan GPG HashiCorp tidak valid. Dibatalkan.", "invalid HashiCorp GPG signature. Aborted."))


def terraform(version=None):
    if version:
        v = version.lstrip("v")
    else:
        v = json.loads(fetch("https://checkpoint-api.hashicorp.com/v1/check/terraform"))["current_version"]
    base = f"https://releases.hashicorp.com/terraform/{v}"
    sums = fetch(f"{base}/terraform_{v}_SHA256SUMS")
    gpg_verify(sums, fetch(f"{base}/terraform_{v}_SHA256SUMS.sig"), fetch(HASHICORP_KEY_URL))
    name = f"terraform_{v}_linux_{arch()}.zip"
    m = re.search(rf"^([0-9a-f]{{64}})\s+{re.escape(name)}$", sums.decode(), re.M)
    if not m:
        raise GetError(T(f"{name} tidak ada di SHA256SUMS", f"{name} is not listed in SHA256SUMS"))
    data = fetch(f"{base}/{name}", timeout=300)
    verify(data, m.group(1), "terraform")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "v" + v, {"terraform": z.read("terraform")}


TOOLS = {
    "kubectl": (kubectl, "Kubernetes CLI · dl.k8s.io · SHA-256"),
    "helm": (helm, "paket Kubernetes · get.helm.sh · SHA-256"),
    "terraform": (terraform, "infrastructure as code · releases.hashicorp.com · GPG + SHA-256"),
}


def installed_version(name):
    path = os.path.join(BIN_DIR, name)
    if not os.path.exists(path):
        return None
    cmd = {"kubectl": [path, "version", "--client"], "helm": [path, "version", "--short"],
           "terraform": [path, "version"]}[name]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return "?"
    m = re.search(r"v?\d+\.\d+\.\d+", out)
    return m.group(0) if m else "?"


def install(name, version=None):
    if name not in TOOLS:
        raise GetError(T(f"tool tidak dikenal: {name}. Tersedia: ", f"unknown tool: {name}. Available: ") + ", ".join(TOOLS))
    if not os.access(BIN_DIR, os.W_OK):
        raise GetError(T(f"butuh root untuk menulis {BIN_DIR}: sudo flux get {name}", f"requires root to write {BIN_DIR}: sudo flux get {name}"))
    v, files = TOOLS[name][0](version)
    for fname, data in files.items():
        dst = os.path.join(BIN_DIR, fname)
        tmp = dst + ".flux-new"
        with open(tmp, "wb") as f:
            f.write(data)
        os.chmod(tmp, 0o755)
        os.replace(tmp, dst)               # atomik: tidak pernah setengah tertulis
    return v


def remove(name):
    if name not in TOOLS:
        raise GetError(T(f"tool tidak dikenal: {name}", f"unknown tool: {name}"))
    path = os.path.join(BIN_DIR, name)
    if not os.path.exists(path):
        return False
    os.remove(path)
    return True

#!/bin/bash
# Membangun paket flux_<versi>_all.deb (CLI flux Fluxa OS). Butuh dpkg-deb (Ubuntu/Debian).
# Pemakaian: packaging/build-deb.sh [direktori-keluaran]   (atau: make deb, lewat Docker)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$ROOT/out}
VERSION=$(cat "$ROOT/VERSION")
PKG=$(mktemp -d)
trap 'rm -rf "$PKG"' EXIT

install -d "$PKG/DEBIAN" "$PKG/usr/lib/flux" "$PKG/usr/bin" \
  "$PKG/usr/share/bash-completion/completions" "$PKG/usr/lib/systemd/system" "$PKG/etc/apt/apt.conf.d" \
  "$PKG/usr/share/doc/flux"
cp -a "$ROOT/cli/flux" "$PKG/usr/lib/flux/"
find "$PKG/usr/lib/flux" -name __pycache__ -prune -exec rm -rf {} +
sed -i "s/@VERSION@/$VERSION/" "$PKG/usr/lib/flux/flux/__init__.py"

for cmd in flux:cli flux-install:installer; do
  name=${cmd%%:*} mod=${cmd##*:}
  cat > "$PKG/usr/bin/$name" <<PY
#!/usr/bin/python3
import sys
sys.path.insert(0, "/usr/lib/flux")
from flux.$mod import main
sys.exit(main())
PY
  chmod 755 "$PKG/usr/bin/$name"
done

install -m 644 "$ROOT/packaging/files/flux.bash-completion" "$PKG/usr/share/bash-completion/completions/flux"
install -m 644 "$ROOT/packaging/files/flux-snapshot.service" "$ROOT/packaging/files/flux-snapshot.timer" \
  "$PKG/usr/lib/systemd/system/"
install -m 644 "$ROOT/packaging/files/80flux-history" "$PKG/etc/apt/apt.conf.d/80flux-history"
install -m 644 "$ROOT/LICENSE" "$PKG/usr/share/doc/flux/copyright"

cat > "$PKG/DEBIAN/control" <<CTRL
Package: flux
Version: $VERSION
Architecture: all
Maintainer: Fluxa Tritama Indonesia <https://fluxa.co.id>
Depends: python3 (>= 3.10), git, iproute2
Recommends: ufw, mtr-tiny, iperf3, gnupg, openssl, iputils-ping
Section: admin
Priority: optional
Homepage: https://os.fluxa.co.id
Description: Fluxa OS "Nova" - CLI flux untuk server, DevOps dan jaringan
 Kartu kesehatan server, flux why (telusuri port/layanan/RAM), flux history
 dan undo (catatan perubahan /etc), audit dan harden keamanan, diagnostik
 jaringan, mirror APT Indonesia, dan installer Fluxa OS.
CTRL
echo "/etc/apt/apt.conf.d/80flux-history" > "$PKG/DEBIAN/conffiles"

cat > "$PKG/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
if [ "$1" = configure ] && [ -d /run/systemd/system ]; then
  systemctl daemon-reload >/dev/null 2>&1 || true
fi
if [ "$1" = configure ]; then
  systemctl enable flux-snapshot.timer >/dev/null 2>&1 || true
  [ -d /run/systemd/system ] && systemctl start flux-snapshot.timer >/dev/null 2>&1 || true
fi
exit 0
SH
cat > "$PKG/DEBIAN/prerm" <<'SH'
#!/bin/sh
set -e
if [ "$1" = remove ]; then
  systemctl disable --now flux-snapshot.timer >/dev/null 2>&1 || true
fi
exit 0
SH
cat > "$PKG/DEBIAN/postrm" <<'SH'
#!/bin/sh
set -e
# Catatan perubahan /etc hanya dihapus saat purge
[ "$1" = purge ] && rm -rf /var/lib/flux
exit 0
SH
chmod 755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/prerm" "$PKG/DEBIAN/postrm"

mkdir -p "$OUT"
dpkg-deb --root-owner-group --build "$PKG" "$OUT/flux_${VERSION}_all.deb" >/dev/null
echo "$OUT/flux_${VERSION}_all.deb"

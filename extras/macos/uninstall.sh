#!/bin/bash
# Kembalikan Terminal macOS: profil default sebelumnya + hapus blok fluxa dari ~/.zshrc.
set -euo pipefail
PREVF="$HOME/Library/Application Support/Fluxa/previous-profile"
PREV=$(cat "$PREVF" 2>/dev/null || echo "Basic")
osascript -e "tell application \"Terminal\"
  set default settings to settings set \"$PREV\"
  set startup settings to settings set \"$PREV\"
end tell"
python3 - "$HOME/.zshrc" <<'PY'
import re, sys
p = sys.argv[1]
t = open(p).read()
open(p, "w").write(re.sub(r"\n*# >>> fluxa >>>.*?# <<< fluxa <<<\n?", "\n", t, flags=re.S).rstrip("\n") + "\n")
PY
echo "Profil default dikembalikan ke '$PREV'; blok fluxa dihapus dari ~/.zshrc."
echo "Profil 'Fluxa' masih ada di Terminal > Settings > Profiles (hapus manual bila mau)."

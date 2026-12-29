#!/bin/bash
# Pasang tampilan Fluxa di Terminal macOS: profil warna "Fluxa" (default) + prompt zsh + shuriken.
# Aman diulang. Backup: ~/.zshrc.fluxa-backup-<waktu>. Kembalikan: extras/macos/uninstall.sh
set -euo pipefail
DIR=$(cd "$(dirname "$0")" && pwd)
STAMP=$(date +%Y%m%d-%H%M%S)

# 0. tmux untuk panel animasi tanpa henti (opsional; tanpa tmux, animasi berhenti saat tombol ditekan)
command -v tmux >/dev/null || { command -v brew >/dev/null && brew install tmux; } || true

# 1. Profil Terminal.app
PROFILE="$HOME/Library/Application Support/Fluxa/Fluxa.terminal"
mkdir -p "$(dirname "$PROFILE")"
python3 "$DIR/fluxa_terminal.py" "$PROFILE" >/dev/null
PREV=$(osascript -e 'tell application "Terminal" to get name of default settings' 2>/dev/null || echo "Basic")
[ "$PREV" = Fluxa ] || echo "$PREV" > "$HOME/Library/Application Support/Fluxa/previous-profile"
# Profil lama bernama Fluxa diganti dengan versi terbaru
osascript -e 'tell application "Terminal" to if (exists settings set "Fluxa") then delete settings set "Fluxa"' >/dev/null 2>&1 || true
open "$PROFILE"                                   # Terminal mengimpor profil (bisa membuka satu jendela)
for _ in $(seq 1 20); do
  osascript -e 'tell application "Terminal" to exists settings set "Fluxa"' 2>/dev/null | grep -q true && break
  sleep 0.5
done
# Lewat AppleScript (bukan `defaults write`, yang ditimpa Terminal yang sedang berjalan)
osascript -e 'tell application "Terminal"
  set default settings to settings set "Fluxa"
  set startup settings to settings set "Fluxa"
end tell'
PREV=$(cat "$HOME/Library/Application Support/Fluxa/previous-profile" 2>/dev/null || echo Basic)

# 2. ~/.zshrc: satu blok bertanda (diganti bila sudah ada)
touch "$HOME/.zshrc"
cp "$HOME/.zshrc" "$HOME/.zshrc.fluxa-backup-$STAMP"
python3 - "$HOME/.zshrc" "$DIR/fluxa.zsh" <<'PY'
import re, sys
path, src = sys.argv[1], sys.argv[2]
text = open(path).read()
block = f"# >>> fluxa >>>\n[ -r \"{src}\" ] && source \"{src}\"\n# <<< fluxa <<<\n"
text = re.sub(r"# >>> fluxa >>>.*?# <<< fluxa <<<\n?", "", text, flags=re.S)
open(path, "w").write(text.rstrip("\n") + "\n\n" + block)
PY
echo "Selesai. Profil 'Fluxa' jadi default (sebelumnya: $PREV); ~/.zshrc dibackup ke ~/.zshrc.fluxa-backup-$STAMP"
echo "Buka tab/jendela Terminal baru untuk melihat hasilnya."

# Fluxa OS untuk Terminal macOS: prompt + shuriken saat membuka tab.
# Dimuat dari ~/.zshrc oleh extras/macos/install.sh. Hapus: extras/macos/uninstall.sh
[[ -o interactive ]] || return 0

FLUXA_HOME=${FLUXA_HOME:-$HOME/nova}
export FLUX_LANG=${FLUX_LANG:-id}          # bahasa flux: id atau en

# Warna ls/grep (BSD ls di macOS)
export CLICOLOR=1 LSCOLORS=ExGxFxdaCxDaDahbadacec
alias ls='ls -h' ll='ls -lAh' la='ls -A' grep='grep --color=auto'

# Cabang git (ringan, tanpa plugin)
__fluxa_git() {
  local b
  b=$(git symbolic-ref --short -q HEAD 2>/dev/null || git rev-parse --short HEAD 2>/dev/null) || return
  print -n " ($b)"
}

# Prompt Fluxa: user@host folder (git) lalu ❯ hijau/merah. Warna 16 = palet profil "Fluxa" (cyan, ungu, kuning).
setopt PROMPT_SUBST
PROMPT='%B%F{cyan}%n%f%b%F{8}@%f%F{magenta}%m%f %F{yellow}%~%f%F{8}$(__fluxa_git)%f
%(?.%F{green}.%F{red})❯%f '
RPROMPT='%F{8}%*%f'

# Panel atas tmux: animasi Nova galaxy TANPA HENTI + FLUXA OS + detail lengkap Mac (diperbarui tiap 5 detik),
# shell di panel bawah. Hanya di Terminal.app,
# bukan di dalam tmux/SSH. Matikan dengan FLUXA_TMUX=0 (di ~/.zshrc sebelum blok fluxa).
if [[ ${FLUXA_TMUX:-1} == 1 && -z ${TMUX:-} && -z ${SSH_CONNECTION:-} && ${TERM_PROGRAM:-} == Apple_Terminal ]] \
   && command -v tmux >/dev/null && [[ -t 1 && -r $FLUXA_HOME/cli/bin/flux ]]; then
  __fluxa_sess="fluxa-$$"
  tmux -f "$FLUXA_HOME/extras/macos/tmux.conf" new-session -d -s "$__fluxa_sess" -x "${COLUMNS:-110}" -y "${LINES:-32}" \
    -e FLUXA_FETCH_DONE=1 -e FLUX_COLOR=16 -e FLUX_LANG="$FLUX_LANG" -e FLUXA_OUTER_TERM="$TERM_PROGRAM" \; \
    split-window -v -b -l 22 -t "$__fluxa_sess" \
      "FLUX_COLOR=16 FLUX_LANG=$FLUX_LANG FLUXA_OUTER_TERM=$TERM_PROGRAM exec python3 '$FLUXA_HOME/cli/bin/flux' fetch --pane" \; \
    select-pane -t "$__fluxa_sess:.{bottom}" \
  && exec tmux attach-session -t "$__fluxa_sess"
fi

# Animasi Nova galaxy + detail Mac saat membuka tab/jendela (sekali per sesi, bukan di subshell).
# Animasi berjalan terus sampai tombol apa saja ditekan.
# FLUXA_ANIM=0 di ~/.zshrc (sebelum blok fluxa) untuk shuriken statis tanpa animasi.
if [[ -z ${FLUXA_FETCH_DONE:-} && -t 1 && -r $FLUXA_HOME/cli/bin/flux ]]; then
  export FLUXA_FETCH_DONE=1
  if [[ ${FLUXA_ANIM:-1} == 1 ]]; then
    # Galaksi berjalan terus sampai tombol apa saja ditekan, lalu prompt muncul
    python3 "$FLUXA_HOME/cli/bin/flux" fetch --anim --until-key 2>/dev/null
  else
    python3 "$FLUXA_HOME/cli/bin/flux" fetch 2>/dev/null
  fi
  print
fi

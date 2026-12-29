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

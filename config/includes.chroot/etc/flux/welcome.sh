# shellcheck shell=sh
# Sambutan Fluxa OS: sesi live menawarkan instalasi; sistem terpasang menyapa sekali saat login pertama.
case $- in *i*) ;; *) return 0 2>/dev/null ;; esac
[ -t 1 ] || return 0 2>/dev/null
[ -n "${FLUX_WELCOME_DONE:-}" ] && return 0 2>/dev/null
export FLUX_WELCOME_DONE=1
command -v flux >/dev/null 2>&1 || return 0 2>/dev/null
if grep -q 'boot=casper' /proc/cmdline 2>/dev/null; then
  flux welcome --live
elif [ -n "${HOME:-}" ] && [ ! -e "$HOME/.flux-welcomed" ]; then
  flux welcome && : > "$HOME/.flux-welcomed"
fi

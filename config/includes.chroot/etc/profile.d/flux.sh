# shellcheck shell=bash
# Fluxa OS - dimuat untuk bash (login lewat /etc/profile, non-login lewat /etc/bash.bashrc).
# Shell lain (sh/dash) dilewati: isinya memakai sintaks bash. zsh memuat /etc/zsh/zshrc.
[ -n "${BASH_VERSION:-}" ] || return 0
case $- in *i*) ;; *) return 0 ;; esac
[ -n "${__FLUX_PROFILE:-}" ] && return 0
__FLUX_PROFILE=1

[ -r /etc/flux/shell-common.sh ] && . /etc/flux/shell-common.sh
[ -r /usr/share/bash-completion/completions/flux ] && . /usr/share/bash-completion/completions/flux
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  __flux_ps1() {
    local rc=$?
    local arrow=$'\[\e[38;5;82m\]'; [ $rc -ne 0 ] && arrow=$'\[\e[38;5;203m\]'
    local user=$'\[\e[1;38;5;45m\]'; [ "$(id -u)" -eq 0 ] && user=$'\[\e[1;38;5;203m\]'
    PS1="${user}\u\[\e[0m\]@\[\e[38;5;105m\]\h\[\e[0m\] \[\e[38;5;220m\]\w\[\e[38;5;244m\]\$(__flux_git)\[\e[0m\]\n${arrow}❯\[\e[0m\] "
  }
  PROMPT_COMMAND=__flux_ps1
fi
[ -r /etc/flux/welcome.sh ] && . /etc/flux/welcome.sh

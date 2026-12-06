#!/bin/bash
# licensed-auth.sh [--prompt] FILE [plain|netrc]: writes the login of walnut.nanobyte.dev's
# password-protected licensed suite to FILE, a new file of mode 600 (FILE must not exist yet):
# "user:password" (apt-repo/walnut-repo.py's WALNUT_APT_AUTH_FILE), or with "netrc" a curl netrc line.
# The user is WALNUT_LICENSED_USER in config.local.mk. The password comes from tools/secret.sh
# WALNUT_LICENSED_PASS: config.local.mk, a file only you can read, or WALNUT_SECRET_CMD (its header has
# the details). Only the maintainer, who publishes the licensed suite, has this login.
# --prompt (make publish): when stdin is a terminal, what is missing is asked for. Without it nothing is
# ever asked (make game-data, which stops without a login unless REGEN=1).
# Nothing is printed: the caller deletes FILE when done. Exit 3 when there is no login; FILE is then not
# created.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
prompt=''
if [ "${1:-}" = --prompt ]; then prompt=--prompt; shift; fi
usage() { echo "usage: $0 [--prompt] FILE [plain|netrc]" >&2; exit 2; }
[ $# -ge 1 ] && [ $# -le 2 ] || usage
out=$1 form=${2:-plain}
case $form in plain|netrc) ;; *) usage ;; esac
user=$("$here/../tools/config-get.sh" WALNUT_LICENSED_USER)
if [ -z "$user" ] && [ -n "$prompt" ] && [ -t 0 ]; then
	read -r -p "The licensed suite's user name: " user || user=''
fi
[ -n "$user" ] || { echo "!! no login for the licensed suite: set WALNUT_LICENSED_USER and its password in config.local.mk (tools/secret.sh WALNUT_LICENSED_PASS)" >&2; exit 3; }
rc=0
pass=$("$here/../tools/secret.sh" ${prompt:+"$prompt"} WALNUT_LICENSED_PASS) || rc=$?
[ "$rc" = 0 ] || exit "$rc"	# 3: no password (secret.sh said so); 2: a refused file
umask 077
set -o noclobber	# a new file only: never one that exists already, with its own mode
case $form in
plain) printf '%s:%s\n' "$user" "$pass" > "$out" ;;
netrc) printf 'machine walnut.nanobyte.dev login %s password %s\n' "$user" "$pass" > "$out" ;;
esac

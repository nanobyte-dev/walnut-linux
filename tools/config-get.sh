#!/bin/bash
# config-get.sh VAR...: prints each setting from config.mk (with config.local.mk, the developer's
# LAN), one per line, for the scripts the Makefile doesn't start. A variable set in the
# environment wins.
# make prints the value itself ($(info) in an empty recipe), so it never goes on a shell's command line,
# where other users could see it: some of these settings are secrets (tools/secret.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
for v in "$@"; do
	[[ $v =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || { echo "config-get.sh: $v is not a variable name" >&2; exit 2; }
	if [ -n "${!v:-}" ]; then
		printf '%s\n' "${!v}"	# printf: a value such as -n or -e is printed as it is
	else
		make -s --no-print-directory -f config.mk --eval "config-get-print: ; @\$(info \$($v))" config-get-print
	fi
done

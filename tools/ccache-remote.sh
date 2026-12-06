#!/bin/bash
# ccache-remote.sh CMD...: runs CMD (a build in a docker container) with ccache's remote storage, the
# shared cache at walnut.nanobyte.dev/ccache, when its login is set (tools/secret.sh WALNUT_CCACHE_AUTH,
# user:password: config.local.mk, a file only you can read or WALNUT_SECRET_CMD; in CI the secret in the
# environment); otherwise just runs CMD, and never asks for anything: the shared cache only saves build time,
# and builds work the same without it. Starts tools/ccache-relay.py on the docker bridge's address for the
# duration, the login on its stdin, and exports CCACHE_REMOTE_STORAGE for the container (Makefile DEB_ENV
# passes it on; tools/deb-build.sh hands it to ccache). The login is not in CMD's environment nor on any
# command line. The build containers mount the whole work tree, though, so a login written as a value in
# config.local.mk can be read inside them: keep it in a file outside the tree (WALNUT_CCACHE_AUTH_FILE)
# or behind WALNUT_SECRET_CMD. Every build machine then reuses what any other compiled from the same sources
# with the same compiler.
# ccache-remote.sh --for PKG CMD...: the same rule as CI's: only a package whose tier in
# github-ci/packages.toml is trusted gets the shared cache (it writes it); an external one (an upstream
# tarball or repository), one with no entry or no readable list, builds without it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
if [ "${1:-}" = --for ]; then
	pkg=$2; shift 2
	tier=$(python3 -I -c '
import sys, tomllib
try:
	print(tomllib.load(open(sys.argv[1], "rb"))["package"][sys.argv[2]]["tier"])
except Exception:
	print("unknown")' "$here/../github-ci/packages.toml" "$pkg" 2>/dev/null || echo unknown)
	[ "$tier" = trusted ] || { echo "-- ccache: $pkg is $tier, not trusted: no shared cache" >&2; unset WALNUT_CCACHE_AUTH; exec "$@"; }
fi
# the login is looked up only for a trusted build, and leaves the environment before CMD runs
rc=0
auth=$("$here/secret.sh" --quiet WALNUT_CCACHE_AUTH) || rc=$?
unset WALNUT_CCACHE_AUTH
case $rc in
0) ;;
3) exec "$@" ;;
*) echo "!! ccache-remote: the shared cache's login was refused (above); fix it or remove it from config.local.mk" >&2; exit 1 ;;
esac
addr=$(ip -4 -o addr show docker0 2>/dev/null | awk '{print $4}' | cut -d/ -f1) || addr=''
[ -n "$addr" ] || { echo "-- ccache-remote: no docker0 address, building without the shared cache" >&2; exec "$@"; }
# the relay's port file in a directory of our own (mode 700): nobody else can put a port file there first
portdir=$(mktemp -d)
portfile=$portdir/port relay=''
trap '[ -z "$relay" ] || kill "$relay" 2>/dev/null || true; rm -rf "$portdir"' EXIT
python3 "$here/ccache-relay.py" "$addr" "$portfile" <<< "$auth" &
relay=$!
unset auth
for _ in $(seq 50); do [ -s "$portfile" ] && break; sleep 0.1; done
port=$(cat "$portfile" 2>/dev/null) || port=''
[[ $port =~ ^[0-9]+$ ]] || { echo "!! ccache-relay didn't start" >&2; exit 1; }
export CCACHE_REMOTE_STORAGE="http://$addr:$port/ccache|layout=subdirs"
echo "-- ccache: shared cache through $CCACHE_REMOTE_STORAGE"
"$@"

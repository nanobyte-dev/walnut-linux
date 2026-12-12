#!/bin/sh
# disk-check.sh: stops a heavy build when the filesystem holding build/ has less than 10% free
# (/home is shared and nearly full; `make du` shows usage, `make clean-ephemeral` reclaims space)
# It also makes the folders the package builds write into, here as the user who runs make: the build containers
# run as root and would otherwise make them (and leave them) root-owned, so a contributor couldn't delete or
# rebuild them without sudo (tools/deb-fetch.sh and tools/lib/chroot.sh hand over the rest).
set -eu
mkdir -p build build/debs build/chroot build/src build/ccache build/apt-cache build/sources
used=$(df --output=pcent build | tail -1 | tr -dc 0-9)
if [ "$used" -gt 90 ]; then
	echo "!! build/ is on a filesystem $used% full (less than 10% free): stopping."
	echo "   make du   shows what uses space; make clean-ephemeral reclaims it."
	exit 1
fi

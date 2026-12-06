#!/bin/sh
# Reproduce graph exception 0x106 (docs/RSX.md): LXQt on an Xorg started as root with libdrm
# dumping X's pushes (~/pb-x.txt), xeglgears dragged 400 times (~/drag.py). Wedges the GPU.
# Run as the desktop user over SSH: rsx-x.sh starts X as root, with HOME set to this user's home.
RSX_X_ENV="NOUVEAU_LIBDRM_DEBUG=1 NOUVEAU_LIBDRM_OUT=$HOME/pb-x.txt HOME=$HOME" \
	exec /usr/lib/ps3/bin/rsx-x.sh 900 sh -c 'unset NOUVEAU_LIBDRM_DEBUG NOUVEAU_LIBDRM_OUT
	/usr/local/bin/ps3-session > "$HOME/lxqt-root.log" 2>&1 &
	until xwininfo -name pcmanfm-desktop0 >/dev/null 2>&1; do sleep 2; done
	xeglgears > "$HOME/xg-root.out" 2>&1 &
	sleep 15
	python3 "$HOME/drag.py" 400 > "$HOME/drag.log" 2>&1
	sleep 30'

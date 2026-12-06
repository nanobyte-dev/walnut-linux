#!/bin/bash
# Xorg (modesetting + glamor) on ps3rsx with our Mesa, running one client.
# Usage (as the desktop user, over SSH): rsx-x.sh [seconds] [client args...]   default: 30 glxgears -info
# Runs Xorg as root with RSX_X_ENV (the setuid wrapper would drop the environment).
# Log: /var/log/Xorg.1.log; client output on stdout. RSX_X_ENV="VAR=value ..." adds environment.
secs=${1:-30}; shift
[ $# -gt 0 ] || set -- glxgears -info
lsmod | grep -q '^ps3rsx' || sudo modprobe ps3rsx
exec sudo -E env PATH="$PATH" ${RSX_X_ENV} \
	timeout "$secs" xinit /usr/bin/env "$@" -- /usr/lib/xorg/Xorg :1 vt7 -nolisten tcp </dev/null

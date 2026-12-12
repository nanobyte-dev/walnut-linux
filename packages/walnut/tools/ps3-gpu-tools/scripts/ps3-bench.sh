#!/bin/bash
# ps3-bench.sh: measurements from a quiet PS3 (run as the desktop user over SSH; uses sudo).
#   ps3-bench.sh quiet                     stop the desktop, drop caches, empty the swaps
#   ps3-bench.sh run LABEL -- cmd...       quiet, then cmd with memory/VRAM samples every 0.5 s
#   ps3-bench.sh x LABEL -- cmd...         the same, cmd as the only client of a bare X on vt1
#   ps3-bench.sh snap LABEL                one full snapshot into the current run directory
#   ps3-bench.sh session LABEL -- cmd...   a played session (bench/harness/session.sh): cmd in the live
#                                          desktop, recorded like x; no quiet, no bare X server, no bench
#                                          lock, no screen, no interference detector (the player's input
#                                          is the point), no time limit (BENCH_TIMEOUT=0); the thermal
#                                          watchdog and the temperature limit stay
#   ps3-bench.sh desktop                   end of the session: desktop back, game config restored
# BENCH_ROOT_HELPER=PATH (walnut-rate's walnut-rate-helper; session mode only): no sudo of its own. The
# sampler runs as the player and the three things a session reads as root come through `sudo -n PATH`:
# the kernel log (dmesg-follow), the RSX memory census for the samples (mm-follow, one census for each
# line it is sent) and for the snapshots (mm); the profilers, the stall recorder and the wakers stay off.
# Results: /var/tmp/ps3-bench/<UTC stamp>-<label>/ (BENCH_OUT: another directory; out.log with $EPOCHREALTIME stamps, samples,
# snapshots); written to /dev/shm while the command runs, so the USB disk stays out of it.
# The first quiet of a session takes the bench lock (no deploys meanwhile); desktop releases it.
# Every quiet also pauses the systemd timers of periodic jobs (BENCH_TIMERS: apt-daily, apt-daily-
# upgrade, man-db, e2scrub_all, fstrim, logrotate, dpkg-db-backup) and waits for a job they started
# (stopping the harmless ones after 120 s): they stay paused for the whole session and come back at
# desktop (a session never ended gets them back at the next boot: stop is not disable). Not after
# each run: apt-daily's timer is Persistent, so starting it again would fire the missed run into the
# next measurement. bench.txt and result get timers_paused=.
# Games and their config files are the business of bench (its client.sh backs up and
# restores what each game rewrites).
# A watchdog stops the command on a "PS3 Thermal Alert". With the kernel's temperature sensors
# (hwmon ps3_sm, CONFIG_PS3_SYS_MANAGER_HWMON, docs/THERMAL.md) the sampler also reads them every
# second into temps (time, then millidegrees per zone, "-" when unreadable; the first line names the
# zones) and stops the command when one reaches BENCH_TEMP_MAX (degrees C, default 80; SYSCON's own
# shutdown is around 85-90) or raises its alarm; bench.txt gets temp_max= (the hottest reading per
# zone) and temp_stop=1 for a stopped run. Without the sensors nothing of this happens.
# BENCH_TIMEOUT (default 600 s) bounds every command (x: whole seconds, m, h or d, the X client's limit;
# xinit gets 60 s more, below). BENCH_HUD=1: per-second fps from the Gallium
# HUD into the run directory. BENCH_NOVSWAP=1: VRAM swap off for the run (the first run of anything
# that might wedge the GPU); desktop turns it back on. BENCH_STALLS=1: ps3-stallrec records the
# game's main thread and the memory and disk counters every BENCH_STALLS_MS (default 10) ms into
# stalls.rec, for bench/analysis/stalls.py (why frames stall, docs/STALLS.md). BENCH_PERF=1: perf
# record (call graphs, BENCH_PERF_HZ samples a second, default 499) of the game's threads, Xorg and
# kswapd0, started disabled once client.sh's .pid appears and switched on and off by client.sh over
# the measured window through the fifo $BENCH_PERF_CTL; perf.data goes to the disk, not /dev/shm,
# and into the run directory at the end (docs/PROFILING.md; bench/harness/perf-post.sh reads it).
# BENCH_PERF_ALL=1 adds a system-wide perf without call graphs (perf-sys.data). BENCH_PERF_LOAD=1:
# a second perf record (perf-load.data, call graphs) of the start-up: client.sh holds the game at a
# gate until this perf has attached to it (its pid in $D/.launch.pid), switches it on through the
# fifo $BENCH_PERF_LOAD_CTL and lets the game exec; off where the measured window starts (exec,
# loading screens and the warm-up: docs/PROFILING.md "Start-up profiling"). The command sees the
# run directory as $BENCH_DIR.
# The A/B switches of docs/STALLS.md "The recorder removes stalls" (ps3-waker: ps3-gpu-tools 0.399+):
# BENCH_STALLS_CPU=LIST pins the recorder (taskset), BENCH_STALLS_NOWRITE=1 samples without writing
# (stallrec-nowrite.rec, trailer only). BENCH_WAKER=MS: ps3-waker alongside, BENCH_WAKER_MODE sleep
# (default: a bare periodic sleep, no reads) or kick (a cross-CPU wakeup to each CPU of
# BENCH_WAKER_CPU every MS), BENCH_WAKER_CPU=LIST pins the sleeper / picks the kicked CPUs (waker.txt).
# BENCH_PROBE=1: pinned SCHED_FIFO sleepers time how late each CPU's timers fire, every
# BENCH_PROBE_MS (default 20) on BENCH_PROBE_CPU (default all), into probe.txt. bench.txt gets
# harness= (these switches with BENCH_STALLS and BENCH_PERF as one tag; report.py shows it with the
# variant).
# Interference (docs/STALLS.md "Interference", on unless BENCH_INTF=0): ps3-intfwatch (ps3-gpu-tools
# 0.453+) runs as root from just before the command to its end and logs into interference.log what
# disturbs a run: key presses, controller and mouse buttons, sticks moved beyond their jitter,
# deliberate mouse motion (a bump is only recorded), VT switches other than the run's X server's own,
# input or USB devices connected or gone, SSH logins and commands in login sessions, older login
# processes that worked meanwhile. tools/bench-cam.sh's watcher and the bench's own evemu keyboards
# are exempt (recorded). bench.txt gets interfered=0|1 and interference=<summary>, the result a loud
# line; report.py and matrix.py leave interfered runs out.
# The TV (BENCH_VT, default 8; 0: off): quiet switches to that text console with a "benchmark running,
# don't touch" screen instead of the last frame of the stopped desktop; the run's X server takes vt1
# and gives it back at its end; desktop switches to vt1 again. BENCH_WHAT names the run on the screen
# (run.sh: game and variant; default the label).
{
set -u
LOCK=/dev/shm/ps3-bench.lock
OUT=${BENCH_OUT:-/var/tmp/ps3-bench}	# the results (session.sh reads the same variable; tests)
RH=${BENCH_ROOT_HELPER:-}	# the root helper (the top), or empty: plain sudo

die() { echo "!! $*" >&2; exit 1; }
kb() { awk -v k="$1:" '$1 == k { print $2 }' /proc/meminfo; }
mmfile() { sudo sh -c 'ls /sys/kernel/debug/dri/*/ps3rsx_mm 2>/dev/null | head -1'; }
if [ -n "$RH" ]; then
	[ "${1:-}" = session ] || die "BENCH_ROOT_HELPER: session mode only"
	case $RH in /*) [ -x "$RH" ] || die "BENCH_ROOT_HELPER=$RH: not a program" ;; *) die "BENCH_ROOT_HELPER: an absolute path" ;; esac
	BENCH_STALLS=0 BENCH_PERF=0 BENCH_PERF_LOAD=0 BENCH_WAKER= BENCH_PROBE=0	# their own sudo: not here
fi

session_start() {
	[ -e $LOCK ] && return
	{ echo "started $(date -u +%FT%TZ) by $$"; uname -r
	  echo "SPEs: $(ls -d /sys/devices/system/spu/spu[0-9]* 2>/dev/null | wc -l)"; } > $LOCK
	mkdir -p $OUT
	echo ">> bench session: $(tr '\n' ' ' < $LOCK)"
}

stop_desktop() {
	if systemctl is-active -q getty@tty1 || pidof Xorg >/dev/null; then
		echo '>> stopping the desktop'
		sudo systemctl stop getty@tty1
		for s in $(loginctl list-sessions --no-legend | awk '$4=="tty1" || $5=="tty1" {print $1}'); do
			sudo loginctl terminate-session "$s"
		done
	fi
	for i in $(seq 15); do pidof Xorg xinit >/dev/null || break; sleep 1; done
	if pidof xinit Xorg >/dev/null; then
		sudo pkill -TERM -x xinit; sleep 3
		sudo pkill -KILL -x xinit; sudo pkill -KILL -x Xorg; sleep 1
	fi
	pidof Xorg xinit >/dev/null && die "X still running"
	if [ -e /tmp/.X0-lock ]; then	# a lock left by an unclean stop: xinit :0 would refuse
		p=$(tr -d ' ' < /tmp/.X0-lock)
		kill -0 "$p" 2>/dev/null || sudo rm -f /tmp/.X0-lock /tmp/.X11-unix/X0
	fi
	systemctl is-active -q getty@tty1 && die "getty@tty1 came back"
}

drop_caches() { sync; echo 3 | sudo tee /proc/sys/vm/drop_caches >/dev/null; }

# The bench console (BENCH_VT, see the top): a text VT with no getty (logind starts autovt gettys on
# tty1-6 only) that tells whoever looks at the TV what is going on. Never fails a run.
BENCH_VT=${BENCH_VT:-8}
banner() {
	cat <<'EOF'
  ########    ##########  ##      ##    ########  ##      ##  ##      ##    ######    ########    ##      ##
  ##      ##  ##          ####    ##  ##          ##      ##  ####  ####  ##      ##  ##      ##  ##    ##
  ########    ########    ##  ##  ##  ##          ##########  ##  ##  ##  ##########  ########    ######
  ##      ##  ##          ##    ####  ##          ##      ##  ##      ##  ##      ##  ##    ##    ##    ##
  ########    ##########  ##      ##    ########  ##      ##  ##      ##  ##      ##  ##      ##  ##      ##

  ########    ##      ##  ##      ##  ##      ##  ##########  ##      ##    ########
  ##      ##  ##      ##  ####    ##  ####    ##      ##      ####    ##  ##
  ########    ##      ##  ##  ##  ##  ##  ##  ##      ##      ##  ##  ##  ##    ####
  ##    ##    ##      ##  ##    ####  ##    ####      ##      ##    ####  ##      ##
  ##      ##    ######    ##      ##  ##      ##  ##########  ##      ##    ######
EOF
}
bench_screen() {	# bench_screen LINE...: the screen, then that VT shown (chvt waits for the switch)
	[ "$BENCH_VT" = 0 ] && return 0
	{ printf '\033c\033[?25l\n\n\n'; banner; printf '\n\n'; printf '  %s\n\n' "$@"; } |
		sudo -n timeout 5 tee "/dev/tty$BENCH_VT" >/dev/null 2>&1 &&
		sudo -n timeout 10 chvt "$BENCH_VT" 2>/dev/null
	return 0
}
screen_run() {	# screen_run [LINE...]: the screen of a run (BENCH_WHAT, the start, run.sh's BENCH_PROGRESS), with LINEs below
	bench_screen ${BENCH_PROGRESS:+"$BENCH_PROGRESS."} \
		"PS3 benchmark running: ${BENCH_WHAT:-${label:-a measurement}}, started $(date '+%H:%M')." \
		"The desktop comes back when it ends. Please don't touch the controller, keyboard or mouse:" \
		"any input makes the run invalid." "$@"
}

# Swap off and on again, one device at a time; restored explicitly: ps3vswap0 with a full discard
# (frees its stale VRAM slots), never by restarting ps3-vswap/ps3-swap (backing set, partition
# held exclusively: the restart fails and leaves no swap)
empty_swaps() {
	local used zram need avail dev prio devs=() cycled=0
	used=$(( $(kb SwapTotal) - $(kb SwapFree) ))
	if [ "$used" -lt 8192 ]; then echo ">> swap: ${used} kB used, left as is"; return; fi
	cat /sys/block/ps3vswap0/stats 2>/dev/null | sed 's/^/   vswap before: /'
	# active swaps, zram first (its pages are in RAM already), then VRAM, then the rest
	while read -r dev prio; do devs+=("$dev:$prio"); done < <(awk 'NR>1 {
		o = $1 ~ /zram/ ? 0 : $1 ~ /ps3vswap/ ? 1 : 2; print o, $1, $5 }' /proc/swaps | sort -n | cut -d' ' -f2-)
	for d in "${devs[@]}"; do
		dev=${d%:*}
		used=$(( $(kb SwapTotal) - $(kb SwapFree) ))
		zram=$(( $(awk '{print $3}' /sys/block/zram0/mm_stat 2>/dev/null || echo 0) / 1024 ))
		need=$(( used - zram )); avail=$(kb MemAvailable)
		[ $need -gt $(( avail - 49152 )) ] && die "swapoff $dev: ${need} kB to bring back, ${avail} kB available"
		echo ">> swapoff $dev (${used} kB swapped)"
		sudo timeout -s INT 180 swapoff "$dev" || die "swapoff $dev failed or timed out (the kernel keeps it on)"
	done
	w0=$(vswap_writes)
	for d in "${devs[@]}"; do
		dev=${d%:*}; prio=${d#*:}
		case $dev in
		*ps3vswap*) sudo swapon -p "$prio" --discard "$dev" && cycled=1 ;;
		*) sudo swapon -p "$prio" "$dev" ;;
		esac || die "swapon $dev failed"
	done
	cat /sys/block/ps3vswap0/stats 2>/dev/null | sed 's/^/   vswap after: /'
	# Only when the VRAM swap was one of the swaps just cycled: a swapoff doesn't discard, so a device
	# left off (BENCH_NOVSWAP) keeps its old slots counted until vswap_on's swapon --discard
	if [ "$cycled" = 1 ]; then
		# Allowed to stay: the swap header (page 0), which a discard never covers, and the pages
		# the kernel swapped out again right after the swapon (memory is tight once swapoff has
		# brought everything back), which the writes counter shows
		awk -v w0="$w0" '/pages in VRAM/ { p = $4 } $1 == "writes" && $2 == "VRAM" { w = $3 }
			END { exit p - (w - w0) > 1 }' /sys/block/ps3vswap0/stats ||
			die "VRAM swap still holds pages after the discard"
	fi
}

vswap_writes() {	# the VRAM swap's page writes so far (0 without the device)
	awk '$1 == "writes" && $2 == "VRAM" { w = $3 } END { print w + 0 }' /sys/block/ps3vswap0/stats 2>/dev/null ||
		echo 0
}

vswap_on() {	# the VRAM swap back on if it has its backing but is off
	if [ -e /sys/block/ps3vswap0/backing ] && [ -n "$(cat /sys/block/ps3vswap0/backing)" ] &&
	   ! grep -q '^/dev/ps3vswap0 ' /proc/swaps; then
		sudo swapon -p 300 --discard /dev/ps3vswap0 && echo '>> VRAM swap on again'
	fi
}

# Periodic jobs paused for the session (see the top); the list of what was paused in $TIMERS
TIMERS=/dev/shm/ps3-bench.timers
BENCH_TIMERS=${BENCH_TIMERS-apt-daily.timer apt-daily-upgrade.timer man-db.timer e2scrub_all.timer fstrim.timer logrotate.timer dpkg-db-backup.timer}
STOPPABLE=" apt-daily.service man-db.service logrotate.service fstrim.service dpkg-db-backup.service "
running() { case $(systemctl is-active "$1" 2>/dev/null) in active|activating|deactivating|reloading) return 0 ;; esac; return 1; }
pause_timers() {
	local t s i paused=
	for t in $BENCH_TIMERS; do
		systemctl is-active -q "$t" || continue
		sudo systemctl stop "$t" && echo "$t" >> $TIMERS && paused="$paused $t"
	done
	[ -n "$paused" ] && echo ">> timers paused for the session:$paused"
	[ -e $TIMERS ] && sort -u -o $TIMERS $TIMERS
	for t in $BENCH_TIMERS; do	# a job one of them started, still running
		s=${t%.timer}.service
		running "$s" || continue
		echo ">> $s is running: waiting for it (120 s at most)"
		for i in $(seq 120); do running "$s" || break; sleep 1; done
		running "$s" || continue
		case $STOPPABLE in
		*" $s "*) echo ">> stopping $s"; sudo systemctl stop "$s" ;;
		*) die "$s still running after 120 s (not one to interrupt): try again later" ;;
		esac
	done
}
resume_timers() {
	[ -s $TIMERS ] || { rm -f $TIMERS; return 0; }
	sudo systemctl start $(cat $TIMERS) && echo ">> timers back: $(tr '\n' ' ' < $TIMERS)"
	rm -f $TIMERS
}

quiet() {
	session_start
	pause_timers
	stop_desktop
	screen_run
	drop_caches
	empty_swaps
	vswap_on	# a BENCH_NOVSWAP run earlier left it off
	if [ "${BENCH_NOVSWAP:-0}" = 1 ] && grep -q '^/dev/ps3vswap0 ' /proc/swaps; then
		echo '>> VRAM swap off for this run'
		sudo timeout -s INT 180 swapoff /dev/ps3vswap0 || die "swapoff /dev/ps3vswap0 failed"
	fi
	drop_caches
	echo ">> quiet: MemAvailable $(kb MemAvailable) kB, swap used $(( $(kb SwapTotal) - $(kb SwapFree) )) kB"
}

snap() {	# snap LABEL: everything, into $D/snap-LABEL.txt
	local f=$D/snap-$1.txt m=
	[ -n "$RH" ] || m=$(mmfile)
	{ echo "== $1 $(date -u +%FT%T.%NZ) $EPOCHREALTIME"
	  grep -E '^(MemTotal|MemAvailable|MemFree|Cached|Shmem|SwapTotal|SwapFree|VmallocUsed):' /proc/meminfo
	  cat /proc/swaps
	  grep -E '^pswp(in|out) ' /proc/vmstat
	  echo "user.slice memory.current $(cat /sys/fs/cgroup/user.slice/memory.current 2>/dev/null)"
	  [ -e /sys/block/ps3vswap0/stats ] && cat /sys/block/ps3vswap0/stats
	  if [ -n "$RH" ]; then sudo -n "$RH" mm < /dev/null 2> /dev/null
	  elif [ -n "$m" ]; then sudo cat "$m"; fi; } > "$f"
}

# The temperature sensors (docs/THERMAL.md): the hwmon directory named ps3_sm, or nothing
temp_hwmon() {
	local h
	for h in /sys/class/hwmon/hwmon*; do
		[ "$(cat "$h/name" 2>/dev/null)" = ps3_sm ] && { echo "$h"; return; }
	done
}

# The hottest reading per zone in $D/temps, as zone:degrees (cell:71.5 rsx:66.0), or nothing
temp_max() {
	[ -s "$D/temps" ] && awk 'NR == 1 { n = split(substr($0, 3), z, ","); next }
		{ for (i = 2; i <= NF && i <= n + 1; i++) if ($i ~ /^-?[0-9]+$/ && (!((i) in m) || $i > m[i])) m[i] = $i }
		END { for (i = 2; i <= n + 1; i++) if (i in m) {
			k = tolower(z[i - 1]); sub(/ be$/, "", k); gsub(/[^a-z0-9]/, "", k)
			printf "%s%s:%.1f", o++ ? " " : "", k, m[i] / 1000 } }' "$D/temps"
}

# The sampler and the thermal watchdog: one root shell, stopped by $D/stop. One line per 0.5 s:
# time, MemAvailable, SwapFree, pswpin, pswpout, GART backed (KiB), vswap in VRAM / on disk /
# written back, then each ps3rsx client as comm:VRAM:GART (KiB). With the sensors, every second a
# line into temps (each read is one System Manager request; the driver caches a value for 1 s).
# With BENCH_ROOT_HELPER (the top) the same shell runs as the player: the kernel log comes from the
# helper's dmesg-follow, which ends when this shell's pipe to it (fd 8) closes, and the census from its
# mm-follow (a coprocess: one line asks, one census comes back, into $D/.mm), which ends with the shell
# too; the job is the player's, so the watchdog's kill needs no root; /dev/console isn't written.
start_sampler() {	# start_sampler JOBPID
	local h tmax z f
	h=$(temp_hwmon)
	tmax=$(( ${BENCH_TEMP_MAX:-80} * 1000 ))
	if [ -n "$h" ]; then	# the zones' names first: # Cell BE,RSX
		z=
		for f in "$h"/temp*_input; do z="$z${z:+,}$(cat "${f%_input}_label" 2>/dev/null || echo "${f##*/}")"; done
		echo "# $z" > "$D/temps"
	fi
	local as=(sudo env) m=
	if [ -n "$RH" ]; then as=(env); else m=$(mmfile); fi
	"${as[@]}" D="$D" M="$m" J="$1" H="$h" TMAX="$tmax" RH="$RH" bash -c '
		if [ -n "$RH" ]; then
			coproc MMF { exec sudo -n "$RH" mm-follow 2> /dev/null; }
			exec 8> >([ -n "${MMF[1]:-}" ] && eval "exec ${MMF[0]}<&- ${MMF[1]}>&-"
				exec sudo -n "$RH" dmesg-follow > "$D/dmesg.log" 2>&1)
			M=$D/.mm; : > "$M"; con=/dev/null
		else
			con=/dev/console
			dmesg -W > "$D/dmesg.log" 2>&1 & w=$!
			trap "kill $w 2>/dev/null" EXIT
		fi
		n=0
		while [ ! -e "$D/stop" ]; do
			if grep -qi "thermal alert" "$D/dmesg.log"; then
				echo "THERMAL ALERT at $EPOCHREALTIME: stopping the job" | tee "$D/THERMAL" > "$con"
				kill -TERM -- -"$J" 2>/dev/null; sleep 5; kill -KILL -- -"$J" 2>/dev/null
				break
			fi
			if [ -n "$RH" ] && [ -n "${MMF[1]:-}" ] && echo >&"${MMF[1]}" 2> /dev/null; then
				while IFS= read -r -t 2 l <&"${MMF[0]}"; do [ "$l" = "#end" ] && break; printf "%s\n" "$l"; done > "$M"
			fi
			if [ -n "$H" ] && [ $((n++ % 2)) = 0 ]; then
				l=$EPOCHREALTIME hot=
				for f in "$H"/temp*_input; do
					v=$(cat "$f" 2>/dev/null) || v=-
					case $v in ""|*[!0-9-]*) v=- ;; *) [ "$v" -ge "$TMAX" ] && hot="$hot ${f##*/}=$v" ;; esac
					[ "$(cat "${f%_input}_alarm" 2>/dev/null)" = 1 ] && hot="$hot ${f##*/}:alarm"
					l="$l $v"
				done
				echo "$l" >> "$D/temps"
				if [ -n "$hot" ]; then
					echo "TEMPERATURE LIMIT ($((TMAX / 1000)) C) at $EPOCHREALTIME:$hot: stopping the job" |
						tee "$D/TEMPLIMIT" > "$con"
					kill -TERM -- -"$J" 2>/dev/null; sleep 5; kill -KILL -- -"$J" 2>/dev/null
					break
				fi
			fi
			awk -v t="$EPOCHREALTIME" '\''
				FILENAME == "/proc/meminfo" && $1 == "MemAvailable:" { a = $2 }
				FILENAME == "/proc/meminfo" && $1 == "SwapFree:" { s = $2 }
				FILENAME == "/proc/vmstat" && $1 == "pswpin" { pi = $2 }
				FILENAME == "/proc/vmstat" && $1 == "pswpout" { po = $2 }
				FILENAME != "/proc/meminfo" && FILENAME != "/proc/vmstat" {
					if (/^GART backed by memory:/) g = $5
					else if (/^swap: /) { vv = $2; vd = $6; vw = $9 }
					else if (/ handles, VRAM /) { c = c " " $1 ":" $5 ":" $8 }
				}
				END { printf "%s %s %s %s %s %s %s %s %s |%s\n", t, a, s, pi, po, g, vv, vd, vw, c }
			'\'' /proc/meminfo /proc/vmstat ${M:+"$M"} >> "$D/samples"
			sleep 0.5
		done' &
	SAMPLER=$!
}

# The stall recorder (BENCH_STALLS=1): one root process, the game found through client.sh's .pid,
# frames through the HUD's frame time dump, stopped by $D/stop like the sampler
STALLREC=
start_stallrec() {
	[ "${BENCH_STALLS:-0}" = 1 ] || return 0
	if ! command -v ps3-stallrec >/dev/null; then
		echo '!! BENCH_STALLS=1 but no ps3-stallrec (ps3-gpu-tools): recording nothing' >&2
		return 0
	fi
	local o=$D/stalls.rec w= pin=()
	# no-write mode: the reads without the record (a file stalls.py doesn't take for one)
	[ "${BENCH_STALLS_NOWRITE:-0}" = 1 ] && { o=$D/stallrec-nowrite.rec; w=-W; }
	[ -n "${BENCH_STALLS_CPU:-}" ] && pin=(taskset -c "$BENCH_STALLS_CPU")
	# the disks under root and under the VRAM swap's backing (the SSD root: ps3db below
	# /dev/mapper/ps3root and ps3swap), which the recorder doesn't add by itself (it knows sda)
	local dk=() x
	for x in $(lsblk -nlso NAME,TYPE "$(findmnt -no SOURCE /)" "$(cat /sys/block/ps3vswap0/backing 2>/dev/null)" \
			2>/dev/null | awk '$2 == "disk" { print $1 }' | sort -u); do
		[ "$x" = sda ] || dk+=(-d "$x")
	done
	sudo "${pin[@]}" ps3-stallrec -o "$o" $w -i "${BENCH_STALLS_MS:-10}" -p "$D/.pid" \
		-f "$D/hud/frametime_(ms)" -s "$D/stop" -x Xorg -x kswapd0 "${dk[@]}" 2> "$D/stallrec.err" &
	STALLREC=$!
}

# The interference detector (BENCH_INTF, the top; docs/STALLS.md "Interference"): root, started
# before the command (it sees the X server take its VT), stopped by $D/stop like the sampler. The
# harness is this script ($$: its descendants and process group; its ancestors' new children are not)
# and whatever carries BENCH_DIR=$D in its environment.
INTF=
start_intf() {
	[ "${BENCH_INTF:-1}" = 0 ] && return 0
	if ! command -v ps3-intfwatch >/dev/null; then
		echo '!! no ps3-intfwatch (ps3-gpu-tools 0.453+): interference not watched' >&2
		return 0
	fi
	local o=(-o "$D/interference.log" -s "$D/stop" -P $$ -e "BENCH_DIR=$D" -g "$D/.pid") i
	[ -n "${XVT:-}" ] && o+=(-x "$XVT")
	[ "$BENCH_VT" != 0 ] && o+=(-H "$BENCH_VT")
	sudo ps3-intfwatch "${o[@]}" 2> "$D/intf.err" &
	INTF=$!
	for i in $(seq 50); do grep -q ' ready$' "$D/interference.log" 2>/dev/null && break; sleep 0.1; done
}
# its summary into bench.txt and the result; prints the loud line
INTF_SUM=
intf_result() {
	local f=$D/interference.log i s
	INTF_SUM=
	[ -s "$f" ] || return 0
	i=$(sed -n 's/^# interfered=//p' "$f" | tail -1)
	s=$(sed -n 's/^# interference: //p' "$f" | tail -1)
	[ -n "$i" ] || { i=1; s="the detector didn't finish (no summary in interference.log)"; }
	if [ -e "$D/bench.txt" ]; then
		echo "interfered=$i" >> "$D/bench.txt"
		echo "interference=$s" >> "$D/bench.txt"
	fi
	[ "$i" = 1 ] && INTF_SUM=$s
	return 0
}

# ps3-waker (BENCH_WAKER=MS, BENCH_PROBE=1): periodic wakeups and nothing else, or how late each
# CPU's timers fire; root (nice -10 like the recorder, SCHED_FIFO for the probe), stopped by $D/stop
WAKER= PROBE=
start_waker() {
	if [ -n "${BENCH_WAKER:-}${BENCH_PROBE:-}" ] && ! command -v ps3-waker >/dev/null; then
		echo '!! BENCH_WAKER/BENCH_PROBE set but no ps3-waker (ps3-gpu-tools 0.399+): nothing started' >&2
		return 0
	fi
	if [ -n "${BENCH_WAKER:-}" ] && [ "$BENCH_WAKER" != 0 ]; then
		sudo ps3-waker -m "${BENCH_WAKER_MODE:-sleep}" -i "$BENCH_WAKER" \
			${BENCH_WAKER_CPU:+-c "$BENCH_WAKER_CPU"} -s "$D/stop" -o "$D/waker.txt" 2> "$D/waker.err" &
		WAKER=$!
	fi
	if [ "${BENCH_PROBE:-0}" = 1 ]; then
		sudo ps3-waker -m probe -i "${BENCH_PROBE_MS:-20}" ${BENCH_PROBE_CPU:+-c "$BENCH_PROBE_CPU"} \
			-s "$D/stop" -o "$D/probe.txt" 2> "$D/probe.err" &
		PROBE=$!
	fi
}
# the switches as one tag (bench.txt harness=, report.py's variant column); empty: none of them
harness() {
	local t=() nw=
	[ "${BENCH_STALLS_NOWRITE:-0}" = 1 ] && nw=nw
	[ "${BENCH_STALLS:-0}" = 1 ] && t+=("rec${BENCH_STALLS_MS:-10}${BENCH_STALLS_CPU:+c$BENCH_STALLS_CPU}$nw")
	[ -n "${BENCH_WAKER:-}" ] && [ "$BENCH_WAKER" != 0 ] &&
		t+=("wk${BENCH_WAKER_MODE:-sleep}${BENCH_WAKER}${BENCH_WAKER_CPU:+c$BENCH_WAKER_CPU}")
	[ "${BENCH_PROBE:-0}" = 1 ] && t+=("probe${BENCH_PROBE_MS:-20}${BENCH_PROBE_CPU:+c$BENCH_PROBE_CPU}")
	[ "${BENCH_PERF:-0}" = 1 ] && t+=(perf)
	[ "${BENCH_PERF_LOAD:-0}" = 1 ] && t+=(perfload)
	local IFS=+
	echo "${t[*]}" | tr , _
}

# The profiler (BENCH_PERF=1, docs/PROFILING.md). perf.data is ~20 MB a run: written to the disk
# ($OUT/.perf-<run>, moved into the run directory at the end), not to /dev/shm where it would be
# RAM the game doesn't get. cpu-clock: perf_events has no driver for the Cell PMU. Call graphs by
# frame pointer: on ppc64 that is the ABI's stack back chain, there in every frame whatever the
# compiler flags, so no dwarf stack copies (8 KiB a sample). --buildid-mmap: the build ids come
# with the mmap events, no pass over the file at the end. The control fifos are made here, before
# the job starts, and exported for client.sh: it writes enable/disable at the window's ends.
PERFJOB= PERFLOADJOB= PD=
prep_perf() {
	unset BENCH_PERF_CTL BENCH_PERF_LOAD_CTL
	[ "${BENCH_PERF:-0}" = 1 ] || [ "${BENCH_PERF_LOAD:-0}" = 1 ] || return 0
	if ! command -v perf >/dev/null; then
		echo '!! BENCH_PERF=1 or BENCH_PERF_LOAD=1 but no perf (linux-perf): profiling nothing' >&2
		return 0
	fi
	PD=$OUT/.perf-${D##*/}
	mkdir -p "$PD"
	if [ "${BENCH_PERF:-0}" = 1 ]; then
		mkfifo "$D/.perf.ctl" "$D/.perf.ack"
		BENCH_PERF_CTL="$D/.perf.ctl:$D/.perf.ack"
		if [ "${BENCH_PERF_ALL:-0}" = 1 ]; then
			mkfifo "$D/.perfsys.ctl" "$D/.perfsys.ack"
			BENCH_PERF_CTL="$BENCH_PERF_CTL $D/.perfsys.ctl:$D/.perfsys.ack"
		fi
		export BENCH_PERF_CTL
	fi
	if [ "${BENCH_PERF_LOAD:-0}" = 1 ]; then
		mkfifo "$D/.perfload.ctl" "$D/.perfload.ack"
		export BENCH_PERF_LOAD_CTL="$D/.perfload.ctl:$D/.perfload.ack"
	fi
}
# The start-up profile (BENCH_PERF_LOAD=1): perf attaches to client.sh's gate process (a bash that
# waits on a fifo, then execs the game: same pid, and inherit follows whatever it forks), Xorg and
# kswapd0, started disabled; client.sh writes enable, waits for the ack, opens the gate, and writes
# disable at the window's start. Attached before the exec, perf gets the exec's comm and every mmap
# of the load (no perf.track trick needed). Its CPU time: .perfload.pid.
start_perf_load() {
	[ -n "$PD" ] && [ -n "${BENCH_PERF_LOAD_CTL:-}" ] || return 0
	sudo env D="$D" PD="$PD" HZ="${BENCH_PERF_HZ:-499}" bash -c '
		mkfifo "$D/.perfload.tick"; exec 9<> "$D/.perfload.tick"; rm -f "$D/.perfload.tick"
		for i in $(seq 2400); do [ -s "$D/.launch.pid" ] && break; [ -e "$D/stop" ] && exit 0; read -r -t 0.1 -u 9; done
		read -r p < "$D/.launch.pid" 2>/dev/null && [ -n "$p" ] || exit 0
		x=$(pidof -s Xorg); k=$(pgrep -x kswapd0 | head -1)
		echo "game=$p xorg=$x kswapd0=$k hz=$HZ launch=1" > "$D/perf-load.targets"
		perf record -q -e cpu-clock -F "$HZ" -g -k mono -N --buildid-mmap -D -1 \
			--control "fifo:$D/.perfload.ctl,$D/.perfload.ack" --proc-map-timeout=20000 \
			-p "$p${x:+,$x}${k:+,$k}" -o "$PD/perf-load.data" 2> "$D/perf-load.err" &
		r=$!
		echo "$r" > "$D/.perfload.pid"
		while kill -0 $r 2>/dev/null; do	# kswapd0 never exits: stopped by the stop file
			[ -e "$D/stop" ] && kill -INT $r 2>/dev/null
			read -r -t 0.5 -u 9
		done
		wait $r' &
	PERFLOADJOB=$!
}
start_perf() {
	start_perf_load
	[ -n "$PD" ] && [ "${BENCH_PERF:-0}" = 1 ] || return 0
	sudo env D="$D" PD="$PD" HZ="${BENCH_PERF_HZ:-499}" ALL="${BENCH_PERF_ALL:-0}" bash -c '
		# the tick: a read timing out on a fifo nobody writes (no sleep forked every 0.25 s)
		mkfifo "$D/.perf.tick"; exec 9<> "$D/.perf.tick"; rm -f "$D/.perf.tick"
		for i in $(seq 2400); do [ -s "$D/.pid" ] && break; [ -e "$D/stop" ] && exit 0; read -r -t 0.25 -u 9; done
		read -r p < "$D/.pid" 2>/dev/null && [ -n "$p" ] || exit 0
		x=$(pidof -s Xorg); k=$(pgrep -x kswapd0 | head -1)
		readlink -f "/proc/$p/exe" > "$D/perf.exe"
		echo "game=$p xorg=$x kswapd0=$k hz=$HZ" > "$D/perf.targets"
		s=
		if [ "$ALL" = 1 ]; then	# no -g: system-wide call graphs hung the PS3 once (docs/PERF.md)
			perf record -q -e cpu-clock -F "$HZ" -a -k mono -N --buildid-mmap -D -1 \
				--control "fifo:$D/.perfsys.ctl,$D/.perfsys.ack" -o "$PD/perf-sys.data" 2> "$D/perf-sys.err" &
			s=$!
		fi
		perf record -q -e cpu-clock -F "$HZ" -g -k mono -N --buildid-mmap -D -1 \
			--control "fifo:$D/.perf.ctl,$D/.perf.ack" --proc-map-timeout=20000 \
			-p "$p${x:+,$x}${k:+,$k}" -o "$PD/perf.data" 2> "$D/perf.err" &
		r=$!
		echo "$r $s" > "$D/.perf.pid"	# client.sh reads their CPU time over the window
		# the mmaps of the load: -D -1 on running processes records none while disabled (perf keeps
		# its tracking event off until an exec that never comes, and "enable dummy:u" through the
		# fifo did not bring them either: perf 7.2.9), so libraries dlopened during the load were
		# [unknown]. So everything on, then cpu-clock off at once: the tracking event stays on,
		# the samples wait for client.sh. perf reads the fifo once it has the running processes
		# maps; the acks are read here, long before client.sh sends anything. perf.track: ok or not.
		exec 5<> "$D/.perf.ctl" 6<> "$D/.perf.ack"
		printf "enable\ndisable cpu-clock\n" >&5
		t=ok
		read -r -t 30 -u 6 a || t="no ack for enable"
		read -r -t 5 -u 6 a || { [ "$t" = ok ] && t=; t="${t:+$t; }no ack for disable cpu-clock"; }
		echo "$t" > "$D/perf.track"
		exec 5>&- 6>&-
		while kill -0 $r 2>/dev/null; do	# kswapd0 never exits: stopped by the stop file
			[ -e "$D/stop" ] && kill -INT $r $s 2>/dev/null
			read -r -t 0.5 -u 9
		done
		wait $r $s' &
	PERFJOB=$!
}

stop_sampler() {
	touch "$D/stop"; wait "$SAMPLER" 2>/dev/null
	if [ -n "$PERFJOB" ]; then	# perf writes its last buffers on SIGINT
		for i in $(seq 240); do kill -0 "$PERFJOB" 2>/dev/null || break; sleep 0.25; done
		kill "$PERFJOB" 2>/dev/null; wait "$PERFJOB" 2>/dev/null; PERFJOB=
	fi
	if [ -n "$PERFLOADJOB" ]; then
		for i in $(seq 240); do kill -0 "$PERFLOADJOB" 2>/dev/null || break; sleep 0.25; done
		kill "$PERFLOADJOB" 2>/dev/null; wait "$PERFLOADJOB" 2>/dev/null; PERFLOADJOB=
	fi
	if [ -n "$STALLREC" ]; then	# it looks at the stop file every 10 samples
		for i in $(seq 30); do kill -0 "$STALLREC" 2>/dev/null || break; sleep 0.1; done
		kill "$STALLREC" 2>/dev/null; wait "$STALLREC" 2>/dev/null; STALLREC=
	fi
	if [ -n "$INTF" ]; then	# it looks at the stop file every 250 ms, then writes its summary
		for i in $(seq 50); do kill -0 "$INTF" 2>/dev/null || break; sleep 0.1; done
		sudo kill "$INTF" 2>/dev/null; wait "$INTF" 2>/dev/null; INTF=
	fi
	for p in $WAKER $PROBE; do	# they look at the stop file every 100 ms
		for i in $(seq 30); do kill -0 "$p" 2>/dev/null || break; sleep 0.1; done
		kill "$p" 2>/dev/null; wait "$p" 2>/dev/null
	done
	WAKER= PROBE=
	rm -f "$D/stop" "$D/.mm"
}

# run_job LABEL cmd...: the command in its own process group, output stamped line by line
run_job() {
	local label=$1 rc t0 t1 h tm; shift
	D=/dev/shm/ps3-bench-$(date -u +%Y%m%dT%H%M%SZ)-$label
	mkdir -p "$D"
	printf '%q ' "$@" > "$D/cmd"; echo >> "$D/cmd"
	export BENCH_DIR=$D	# for the command: a place for its own output
	prep_perf
	if [ "${BENCH_HUD:-0}" = 1 ]; then	# per-second fps from the Gallium HUD, into $D/hud/fps
		mkdir -p "$D/hud"
		export GALLIUM_HUD=fps GALLIUM_HUD_VISIBLE=false GALLIUM_HUD_PERIOD=1 GALLIUM_HUD_DUMP_DIR=$D/hud
	fi
	snap pre
	start_intf
	t0=$EPOCHREALTIME
	# setsid: not a group leader here, so it execs, and bash's $$ is the new process group
	setsid bash -c 'echo $$ > "$BENCH_DIR/pgid"; exec timeout "$0" "$@"' "${JOB_TIMEOUT:-${BENCH_TIMEOUT:-600}}" "$@" \
		< "${JOB_IN:-/dev/null}" 2>&1 | while IFS= read -r l; do printf '%s %s\n' "$EPOCHREALTIME" "$l"; done > "$D/out.log" &
	local pipe=$!
	for i in 1 2 3 4 5 6 7 8 9 10; do [ -s "$D/pgid" ] && break; sleep 0.1; done
	start_sampler "$(cat "$D/pgid" 2>/dev/null || echo 0)"
	start_stallrec
	start_waker
	start_perf
	wait $pipe; rc=$?
	t1=$EPOCHREALTIME
	stop_sampler
	snap post
	intf_result
	h=$(harness)
	[ -n "$h" ] && [ -e "$D/bench.txt" ] && echo "harness=$h" >> "$D/bench.txt"
	tm=$(temp_max)
	if [ -e "$D/bench.txt" ]; then
		[ -n "$tm" ] && echo "temp_max=$tm" >> "$D/bench.txt"
		[ -e "$D/TEMPLIMIT" ] && echo "temp_stop=1" >> "$D/bench.txt"
	fi
	if [ -s $TIMERS ]; then	# which periodic jobs were kept out of this run
		[ -e "$D/bench.txt" ] && echo "timers_paused=$(tr '\n' ' ' < $TIMERS)" >> "$D/bench.txt"
		cp $TIMERS "$D/timers-paused"
	fi
	for x in "$HOME/.local/share/xorg/Xorg.0.log" /var/log/Xorg.0.log; do	# the bare X's log
		[ "$x" -nt "$D/cmd" ] && cp "$x" "$D/" && break
	done
	{ echo "rc $rc wall $(awk -v a="$t0" -v b="$t1" 'BEGIN { printf "%.2f", b - a }') s"
	  # the client's CPU time, and bench's summary (bench: key=value)
	  grep -h -a -E '^[0-9.]+ (client|bench): ' "$D/out.log" | cut -d' ' -f2-
	  # fps per second after loading: the game's load time from bench, else 12 s
	  skip=$(awk -F= '$1 == "load" && $2 != "" { s = int($2) + 1 } $1 == "hud_skip" && !s { s = $2 }
		END { print s ? s : 12 }' "$D/bench.txt" 2>/dev/null || echo 12)
	  [ -s "$D/hud/fps" ] && awk -v s="$skip" 'NR>s{print int($1)}' "$D/hud/fps" | sort -n |
		awk '{a[NR]=$1} END{if (NR) printf "hud fps: median %d p10 %d min %d (%d s)\n", a[int(NR/2)+1], a[int(NR/10)+1], a[1], NR}'
	  awk 'NR==1{m=$2} $2<m{m=$2} END{if (NR) printf "min MemAvailable %d kB\n", m}' "$D/samples" 2>/dev/null
	  [ -s "$D/timers-paused" ] && echo "timers paused: $(tr '\n' ' ' < "$D/timers-paused")"
	  [ -n "$h" ] && echo "harness: $h"
	  [ -n "$tm" ] && echo "temps max: $tm (C; limit ${BENCH_TEMP_MAX:-80})"
	  # the interference detector's verdict (docs/STALLS.md "Interference")
	  if [ -n "$INTF_SUM" ]; then
		echo "!! INTERFERENCE: $INTF_SUM. THIS RUN IS INVALID (interference.log)"
	  elif [ -s "$D/interference.log" ]; then
		echo "interference: none ($(grep -c '^# device .* watched ' "$D/interference.log") input devices watched; recorded: $(sed -n 's/^# info: //p' "$D/interference.log" | tail -1))"
	  fi
	  # the stall recorder's own cost (its trailer)
	  for f in "$D/stalls.rec" "$D/stallrec-nowrite.rec"; do
		[ -s "$f" ] && awk '$1 == "#" && $2 == "end" { for (i = 3; i <= NF; i++) { split($i, kv, "="); v[kv[1]] = kv[2] }
			s = v["t"] / 1e6; c = (v["self_user_us"] + v["self_sys_us"]) / 1e6
			printf "stallrec: %d samples, own CPU %.2f s (%.2f%% of a thread), late %d, largest gap %d ms\n",
				v["samples"], c, s ? 100 * c / s : 0, v["late"], v["maxgap_us"] / 1000 }' "$f"
	  done
	  # ps3-waker: what it did and its cost; the probe: each CPU's late timers
	  [ -s "$D/waker.txt" ] && awk '$1 == "sleep" || $1 == "kick" { l = l (l ? "; " : "") $0 }
		$1 == "#" && $2 == "end" { for (i = 3; i <= NF; i++) { split($i, kv, "="); v[kv[1]] = kv[2] }
			c = (v["self_user_us"] + v["self_sys_us"]) / 1e6 }
		END { printf "waker: %s; own CPU %.2f s (%.2f%% of a thread)\n", l, c, v["t"] ? 100 * c / v["t"] : 0 }' "$D/waker.txt"
	  [ -s "$D/probe.txt" ] && awk '$1 == "cpu" { print "probe: " $0 }' "$D/probe.txt"
	  # perf's own CPU over the window (client.sh's perf_cpu=) and its file
	  [ -e "$D/perf.targets" ] && awk -F= -v t="$(cat "$D/perf.track" 2>/dev/null)" '$1 == "perf_win" { w = $2 } $1 == "perf_cpu" { c = $2 }
		END { printf "perf: window %s, perf itself %s s of CPU in it, load mmaps tracked: %s\n", w ? w : "never enabled",
			c ? c : "?", t ? t : "?" }' "$D/bench.txt"
	  # the start-up profile (client.sh's perf_load_*)
	  [ -e "$D/perf-load.targets" ] && awk -F= '$1 == "perf_load_win" { w = $2 } $1 == "perf_load_cpu" { c = $2 }
		$1 == "perf_load_ack" { a = $2 } $1 == "load_end" { l = $2 }
		END { printf "perf-load: exec to the window %s (load end %s), perf itself %s s of CPU, ack %s\n",
			w ? w : "never enabled", l ? l : "?", c ? c : "?", a ? a : "?" }' "$D/bench.txt"
	} > "$D/result"
	[ -e "$D/THERMAL" ] && echo "!! THERMAL ALERT: the job was stopped. Let the PS3 cool down." >&2
	[ -e "$D/TEMPLIMIT" ] && echo "!! $(cat "$D/TEMPLIMIT") Let the PS3 cool down." >&2
	if [ -n "$INTF_SUM" ]; then
		echo "!! INTERFERENCE: $INTF_SUM: this run doesn't count" >&2
		screen_run "The last run was disturbed ($INTF_SUM) and doesn't count."
	fi
	mkdir -p $OUT; mv "$D" $OUT/; D=$OUT/${D##*/}
	if [ -n "$PD" ]; then	# the profile from the disk into the run directory, readable by us
		sudo chown -R "$(id -u):$(id -g)" "$PD"
		mv "$PD"/* "$D/" 2>/dev/null; rmdir "$PD"; PD=
	fi
	sed 's/^/>> /' "$D/result"; echo ">> $D"
}

case ${1:-} in
quiet) quiet ;;
snap) [ -n "${D:-}" ] || die "snap: set D to a run directory"; snap "${2:?label}" ;;
run|x)
	mode=$1; label=${2:?label}; shift 2; [ "${1:-}" = -- ] && shift
	[ $# -gt 0 ] || die "no command"
	lim=${BENCH_TIMEOUT:-600}
	if [ "$mode" = x ]; then	# in seconds here, since xinit's limit adds to it: 10m (as timeout takes it) is 600
		[[ $lim =~ ^([0-9]+)([smhd]?)$ ]] || die "BENCH_TIMEOUT=$lim: whole seconds (or m, h, d) in x mode"
		lim=$(( 10#${BASH_REMATCH[1]} ))
		case ${BASH_REMATCH[2]} in m) lim=$(( lim * 60 )) ;; h) lim=$(( lim * 3600 )) ;; d) lim=$(( lim * 86400 )) ;; esac
	fi
	quiet
	# JOB_IN: the job's stdin (default /dev/null), JOB_TIMEOUT its limit (default BENCH_TIMEOUT): never the
	# caller's environment's
	XVT= JOB_IN= JOB_TIMEOUT=
	if [ "$mode" = x ]; then
		XVT=1	# the detector expects this X server's switch to vt1 and back
		# ps3-desktop's Xwrapper.config allows console users only: Xorg.wrap starts the server only
		# if its stdin, stdout or stderr is a VT, and ours come from SSH. As the desktop's startx from
		# the tty1 login has it, the server's stdin is vt1's tty: ours while getty@tty1 is stopped
		# (quiet), and the getty takes it back when the desktop starts. No configuration is changed.
		sudo chown "$(id -u)" /dev/tty1 || die "can't take /dev/tty1 for the X server"
		JOB_IN=/dev/tty1
		# xinit runs a client only if its path starts with / (else it starts xterm): /bin/bash,
		# which also reports the client's own CPU time. The client's stdin is /dev/null as before
		# (ioquake3 and others act differently on a terminal).
		# The time limit is the client's, inside xinit (timeout --foreground: TERM to the client alone,
		# its process group left as xinit made it): client.sh stops its game and exits, and only then
		# does xinit end the X server, whose switch back to the bench console the detector expects once
		# the game is gone. A limit on xinit made it end the client and the server at once, and the
		# server's switch came while the game was still being stopped: the detector counted it (the
		# SuperTuxKart smoke of 2026-12-12, "VT switch 1->8 at 362 s"). xinit itself gets 60 s more,
		# for a client that doesn't end.
		set -- xinit /bin/bash -c 'exec < /dev/null; l=$1; shift
			TIMEFORMAT="client: real %R s, user %U s, sys %S s"; time timeout --foreground "$l" "$@"' \
			client "$lim" "$@" -- :0 vt1 -nolisten tcp
		[ "$lim" = 0 ] || JOB_TIMEOUT=$(( 10#$lim + 60 ))
	fi
	run_job "$label" "$@"
	;;
session)
	label=${2:?label}; shift 2; [ "${1:-}" = -- ] && shift
	[ $# -gt 0 ] || die "no command"
	BENCH_VT=0 BENCH_INTF=0 XVT= JOB_IN= JOB_TIMEOUT=	# nothing to tell the TV, nothing to detect; stdin /dev/null
	BENCH_TIMEOUT=${BENCH_TIMEOUT:-0}	# timeout 0: no limit, the player ends it
	run_job "$label" "$@"
	;;
desktop)
	vswap_on
	resume_timers
	rm -f $LOCK
	# vt1's tty back to root if an x run had it: before the switch to vt1 (logind may start its
	# autologin getty there, and login gives the tty to the user), never under a running getty@tty1
	# (a live desktop's tty is the user's by right); getty@tty1 resets it as well
	systemctl is-active -q getty@tty1 || [ "$(stat -c %u /dev/tty1)" != "$(id -u)" ] || sudo chown root /dev/tty1
	if [ "$BENCH_VT" != 0 ]; then	# off the bench console, which is freed
		sudo -n timeout 10 chvt 1 2>/dev/null
		sudo -n deallocvt "$BENCH_VT" 2>/dev/null
	fi
	sudo systemctl start getty@tty1
	echo '>> desktop started, bench session over'
	;;
*) sed -n '2,/^[^#]/s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
exit
}

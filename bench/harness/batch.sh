#!/bin/bash
# batch.sh PLAN: runs a list of bench runs on the PS3 one after another, unattended, each with a hard time
# limit, then brings the desktop back and says on the TV how the batch ended. Quick start:
#   make bench-push                                        on the PC: the harness to /var/tmp/bench on the PS3
#   nohup setsid /var/tmp/bench/harness/batch.sh PLAN > batch.log 2>&1 < /dev/null &
#                                                          on the PS3 over SSH, then log out at once
#   make bench-pull                                        on the PC once the TV says the batch ended
# Copy batch-example.plan (beside this script) to start a plan of your own. While a batch runs nobody
# logs in to the PS3 (an SSH login makes a run invalid: docs/RULES.md "No commands on the PS3 during a
# run"); the TV shows "Test K of N" for each run.
#
# A plan has one run per line; blank lines and everything after # are ignored. A line is
#   [timeout=DURATION] [NAME=VALUE...] smoke GAME [VARIANT]
#   [timeout=DURATION] [NAME=VALUE...] bench GAME [VARIANT]
# smoke and bench are run.sh's (bench with one round: one run). NAME=VALUE pairs are run.sh's switches
# for this run (STALLS=1, PERF=1, SHOTS=auto, ENVS=MALLOC=arena2, BENCH_TIMEOUT=600 ...), given to run.sh as
# its environment. Only the switches in SWITCHES below are taken (the ones run.sh's header documents); any
# other name stops the plan, so a plan can't set PATH, LD_PRELOAD, BASH_ENV or the like. The words are split
# at spaces and no shell reads the line, but a plan is still as trusted as a script: its switches load
# libraries into the games (ENVS=LDPATH=...) and set module parameters through sudo (ENVS=PS3RSX_...).
# timeout= is the run's hard limit (s, m or h: 90s, 20m, 1h; default BATCH_TIMEOUT, 20m): ps3-bench.sh
# stops a game itself after BENCH_TIMEOUT (360 s for smoke, 600 s for bench), so the hard limit only
# catches a harness that hangs, and must be at least 5 minutes above a BENCH_TIMEOUT= on the line.
# The whole plan is checked first (commands, game names, variants, limits): a bad line stops the batch
# before anything runs.
#
# A run that fails (run.sh's exit status) is noted and the batch goes on. The batch stops at a run that
# hits its hard limit, at a thermal alert or the temperature limit (the run directory's THERMAL or
# TEMPLIMIT), at a new graph exception in the kernel log (the GPU stopped), and when it gets a signal
# (kill, Ctrl-C). At the end, whatever the reason:
#   - a summary (each run's result, time and directory) is printed and written to
#     /var/tmp/ps3-bench/batch-<stamp>-<name>.txt, which make bench-pull brings to the PC;
#   - the desktop comes back (ps3-bench.sh desktop), except after a graph exception: then only a reboot helps;
#   - the desktop stays in front, with a window (xmessage, until OK) that says "finished" or "stopped:
#     <reason>", the counts and where the results are. Only when the desktop can't show it does the bench
#     console (tty8, as during the runs, without their BENCHMARK RUNNING banner) say it instead, and
#     what to do: after a graph exception, when X isn't up a minute after the desktop's start, or when
#     the window can't be shown.
# Env: BATCH_NAME (default the plan's file name), BATCH_TIMEOUT (20m), BATCH_SCREEN=0 (no end notice at all;
# the desktop stays in front), BENCH_OUT (the results directory, /var/tmp/ps3-bench), BENCH_VT (ps3-bench.sh's).
# Exit status: 0 finished, every run done; 1 finished with failed runs, or stopped; 2 a bad plan.
set -u
here=$(cd "$(dirname "$0")" && pwd)
# shellcheck disable=SC2034 # games.sh reads BENCH
BENCH=${here%/*}
. "$here/games.sh"
PLAN=${1:-}
[ $# = 1 ] || { sed -n '2,/^[^#]/s/^# \{0,1\}//p' "$0"; exit 2; }
[ -f "$PLAN" ] || { echo "!! no plan file $PLAN" >&2; exit 2; }
NAME=${BATCH_NAME:-$(basename "${PLAN%.*}")}
OUT=${BENCH_OUT:-/var/tmp/ps3-bench}
DEFAULT_LIMIT=${BATCH_TIMEOUT:-20m}
# the NAME=VALUE switches a plan may give run.sh (its header, and its environment loop; smoke.inc's SMOKE_SECS;
# ps3-bench.sh's BENCH_TIMEOUT, BENCH_TEMP_MAX, BENCH_PROCS)
SWITCHES="STALLS STALLS_MS STALLS_CPU STALLS_NOWRITE PERF PERF_HZ PERF_ALL PERF_SYMS PERF_LOAD PERF_LOAD_WAIT MEM SHOTS ENVS ROTATE RERUN_INTERFERED NOVSWAP SMOKE_SECS SOUND_AT BENCH_TIMEOUT BENCH_TEMP_MAX BENCH_PROCS WAKER WAKER_MODE WAKER_CPU PROBE PROBE_MS PROBE_CPU MALLOC MALLOC_TRIM_S GAMEPREFETCH GAMEPREFETCH_MB GAMEPREFETCH_RESERVE_MB GAMEPREFETCH_IO SHADERCACHE SHADERCACHE_ROOT LDSTATS GAMEDATA SWAP DUMPON DUMPON_RE DUMPON_MAX"

secs() {	# secs DURATION: seconds of 90s, 20m, 1h, or nothing
	[[ $1 =~ ^([0-9]+)([smh])$ ]] || return 1
	case ${BASH_REMATCH[2]} in s) echo "${BASH_REMATCH[1]}" ;; m) echo $(( BASH_REMATCH[1] * 60 )) ;; h) echo $(( BASH_REMATCH[1] * 3600 )) ;; esac
}

# --- the plan, checked whole before anything runs
R_LINE=() R_LIMIT=() R_ENV=() R_ARGS=() bad=0 n=0
plan_error() { echo "!! $PLAN line $n: $*" >&2; bad=1; }
secs "$DEFAULT_LIMIT" >/dev/null || { echo "!! BATCH_TIMEOUT=$DEFAULT_LIMIT: give s, m or h (20m)" >&2; exit 2; }
while IFS= read -r line || [ -n "$line" ]; do
	n=$((n + 1))
	text=${line%%#*}
	read -r -a w <<< "$text"
	[ ${#w[@]} -gt 0 ] || continue
	shown="${w[*]}"
	limit=$DEFAULT_LIMIT env_words=() bt=''
	while [ ${#w[@]} -gt 0 ] && [[ ${w[0]} == *=* ]]; do
		case ${w[0]} in
		timeout=*) limit=${w[0]#timeout=} ;;
		*)	[[ ${w[0]} =~ ^[A-Z][A-Z0-9_]*= ]] || { plan_error "${w[0]} is not NAME=VALUE (NAME in capitals)"; continue 2; }
			[[ " $SWITCHES " == *" ${w[0]%%=*} "* ]] ||
				{ plan_error "${w[0]%%=*} is not one of run.sh's switches a plan may set: $SWITCHES"; continue 2; }
			[[ ${w[0]} == BENCH_TIMEOUT=* ]] && bt=${w[0]#BENCH_TIMEOUT=}
			env_words+=("${w[0]}") ;;
		esac
		w=("${w[@]:1}")
	done
	lim_s=$(secs "$limit") || { plan_error "timeout=$limit: give s, m or h (90s, 20m, 1h)"; continue; }
	cmd=${w[0]:-} game=${w[1]:-} variant=${w[2]:-base}
	case $cmd in
	smoke|bench) ;;
	'') plan_error "no command (smoke or bench) after the switches"; continue ;;
	*) plan_error "$cmd: a plan runs smoke or bench, one run a line (run.sh's suite and session aren't single runs)"; continue ;;
	esac
	[ ${#w[@]} -le 3 ] || { plan_error "too many words after $cmd: GAME [VARIANT] (one variant, one run)"; continue; }
	[ -n "$game" ] || { plan_error "$cmd needs a GAME"; continue; }
	[[ $variant =~ ^[a-z0-9_]+$ ]] || { plan_error "$variant is not a variant name"; continue; }
	id=$(bench_id "$game") || { plan_error "no game $game (run.sh list)"; continue; }
	if [ "$variant" != base ] && ! grep -q "^variant_$variant()" "$(bench_recipe "$id")"; then
		plan_error "$game has no variant $variant (run.sh list)"; continue
	fi
	if [ -n "$bt" ]; then
		[[ $bt =~ ^[0-9]+$ ]] || { plan_error "BENCH_TIMEOUT=$bt is not a number of seconds"; continue; }
		[ $(( bt + 300 )) -le "$lim_s" ] || { plan_error "timeout=$limit is less than 5 minutes above BENCH_TIMEOUT=$bt"; continue; }
	fi
	R_LINE+=("$shown")
	R_LIMIT+=("$limit")
	R_ENV+=("${env_words[*]}")
	if [ "$cmd" = smoke ]; then R_ARGS+=("smoke $game $variant"); else R_ARGS+=("bench $game $variant 1"); fi
done < "$PLAN"
[ "$bad" = 0 ] || { echo "!! the plan has errors: nothing was run" >&2; exit 2; }
total=${#R_LINE[@]}
[ "$total" -gt 0 ] || { echo "!! $PLAN has no runs" >&2; exit 2; }

# --- the runs
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
SUMMARY=$OUT/batch-$STAMP-$NAME.txt
TMPD=$(mktemp -d)	# private (mode 700): the run's output, the summary and run.sh's "Test K of N" counter
export BATCH_NAME=$NAME BATCH_TOTAL=$total BATCH_POS_FILE=$TMPD/pos
RESULT=() DIRS=() TIMES=() stop='' child='' started=0 gpu_stopped=0
gpu_errors() { sudo -n dmesg 2>/dev/null | grep -c -e 'graph exception' -e 'GPU stopped'; }
if ! sudo -n dmesg >/dev/null 2>&1; then
	echo "-- batch: no sudo -n dmesg here: graph exceptions aren't watched" >&2
	gpu_errors() { echo 0; }
fi
gpu_before=$(gpu_errors)

on_signal() {	# the batch is ended from outside: the run in progress is stopped (timeout passes TERM on), then the end
	stop="ended by a signal ($1)"
	[ -z "$child" ] || kill -TERM "$child" 2>/dev/null
}
trap 'on_signal TERM' TERM
trap 'on_signal INT' INT
trap 'on_signal HUP' HUP

# The end notice (the top). On the desktop: a window until OK, xmessage as ps3-desktop's ps3-power has it,
# on the desktop's display (DISPLAY :0 and ~/.Xauthority, as tools/gamedb/rate starts walnut-rate on the
# TV); in a session of its own, so it outlives the batch. False when it can't be shown: no xmessage, X
# refusing the connection (three tries, BATCH_NOTICE_RETRY s apart: X answers a while after it starts), or
# no window within 10 s (xwininfo, which comes with xmessage in x11-utils)
notice_desktop() {	# notice_desktop LINE...
	command -v xmessage >/dev/null || return 1
	local title="Walnut: batch $NAME" text p i n
	text=$(printf '%s\n' "$@")
	for i in 1 2 3; do
		[ "$i" = 1 ] || sleep "${BATCH_NOTICE_RETRY:-5}"
		DISPLAY=:0 XAUTHORITY=$HOME/.Xauthority setsid xmessage -center -title "$title" -buttons OK:0 -default OK \
			"$text" < /dev/null > /dev/null 2>&1 &
		p=$!
		for n in $(seq 20); do
			sleep 0.5
			if ! kill -0 "$p" 2>/dev/null; then
				wait "$p" && return 0	# OK pressed already
				continue 2	# no display: again
			fi
			if command -v xwininfo >/dev/null; then
				DISPLAY=:0 XAUTHORITY=$HOME/.Xauthority xwininfo -name "$title" >/dev/null 2>&1 && return 0
			elif [ "$n" -ge 6 ]; then
				return 0	# no xwininfo: still up after 3 s
			fi
		done
		kill "$p" 2>/dev/null; wait "$p" 2>/dev/null	# up without a window
	done
	return 1
}
# On the bench console (BENCH_VT, tty8): these lines, switched to. Written here, not through ps3-bench.sh,
# whose run screen says BENCHMARK RUNNING
notice_console() {	# notice_console LINE...
	local vt=${BENCH_VT:-8}
	[ "$vt" != 0 ] || return 0
	{ printf '\033c\033[?25l\n\n\n'; printf '  %s\n\n' "$@"; } | sudo -n timeout 5 tee "/dev/tty$vt" >/dev/null 2>&1 &&
		sudo -n timeout 10 chvt "$vt" 2>/dev/null
	return 0
}

finish() {
	trap - EXIT TERM INT HUP
	local i done_n=0 fail_n=0 left=0 head when
	for i in "${!R_LINE[@]}"; do
		case ${RESULT[i]:-not run} in done) done_n=$((done_n + 1)) ;; "not run") left=$((left + 1)) ;; *) fail_n=$((fail_n + 1)) ;; esac
	done
	when=$(date '+%H:%M')
	if [ -n "$stop" ]; then head="Batch $NAME stopped at $when: $stop."
	else head="Batch $NAME finished at $when: $total runs, $done_n done, $fail_n failed."; fi
	mkdir -p "$OUT"
	{
		echo "$head"
		echo "plan: $PLAN; $total runs: $done_n done, $fail_n failed or stopped, $left not run"
		for i in "${!R_LINE[@]}"; do
			printf '%2d/%d  %-28s %6s  %s%s\n' $((i + 1)) "$total" "${RESULT[i]:-not run}" "${TIMES[i]:-}" "${R_LINE[i]}" \
				"${DIRS[i]:+  ${DIRS[i]}}"
		done
	} > "$TMPD/summary"
	cp "$TMPD/summary" "$SUMMARY" 2>/dev/null || SUMMARY=''
	echo; cat "$TMPD/summary"
	[ -z "$SUMMARY" ] || echo ">> summary: $SUMMARY"
	rm -rf "$TMPD"
	if [ "$gpu_stopped" != 1 ] && [ "$started" = 1 ]; then
		ps3-bench.sh desktop
		# the desktop's X takes the screen (vt1) a few seconds after it starts: the notice comes after that
		for _ in $(seq "${BATCH_X_WAIT:-60}"); do pidof Xorg >/dev/null && break; sleep 1; done
		sleep "${BATCH_X_SETTLE:-10}"
	fi
	local sum="Summary: $SUMMARY."
	[ -n "$SUMMARY" ] || sum="The summary is in the log."
	local lines=("$head" "Results: $OUT; on the PC, make bench-pull. $sum")
	if [ "${BATCH_SCREEN:-1}" = 0 ]; then
		echo ">> no end notice (BATCH_SCREEN=0)"
	elif [ "$gpu_stopped" = 1 ]; then
		notice_console "${lines[@]}" "The GPU stopped, so the desktop wasn't started again: reboot the PS3."
		echo ">> the end notice: on the bench console (the GPU stopped)"
	elif ! pidof Xorg >/dev/null; then
		notice_console "${lines[@]}" "The desktop didn't come back: Ctrl+Alt+F1 shows its console (X's log: ~/.xsession.log)."
		echo ">> the end notice: on the bench console (no X server)"
	elif notice_desktop "${lines[@]}"; then
		echo ">> the end notice: a window on the desktop"
	else
		notice_console "${lines[@]}" "The desktop is running: press Ctrl+Alt+F1 to go back to it."
		echo ">> the end notice: on the bench console (no window on the desktop)"
	fi
	[ -z "$stop" ] && [ "$fail_n" = 0 ]
	exit $?
}
trap finish EXIT

for i in "${!R_LINE[@]}"; do
	[ -z "$stop" ] || break
	k=$((i + 1))
	read -r -a args <<< "${R_ARGS[i]}"
	read -r -a envs <<< "${R_ENV[i]}"
	echo ">> batch $NAME: run $k of $total, at most ${R_LIMIT[i]}: ${R_LINE[i]}"
	started=1 t0=$SECONDS
	timeout -k 60s "${R_LIMIT[i]}" env ${envs[@]+"${envs[@]}"} "$here/run.sh" "${args[@]}" > "$TMPD/run.out" 2>&1 &
	child=$!
	while :; do	# a signal interrupts wait: wait again until the run has ended
		rc=0; wait "$child" || rc=$?
		kill -0 "$child" 2>/dev/null || break
	done
	child=''
	cat "$TMPD/run.out"
	TIMES[i]=$(printf '%d:%02d' $(( (SECONDS - t0) / 60 )) $(( (SECONDS - t0) % 60 )))
	# the run directory: the last ">> /path" line that is a directory (ps3-bench.sh's own last line)
	d=$(sed -n 's/^>> \(\/[^ ]*\)$/\1/p' "$TMPD/run.out" | while read -r p; do [ -d "$p" ] && echo "$p"; done | tail -1)
	DIRS[i]=$d
	if [ -n "$stop" ]; then
		RESULT[i]="stopped"
	elif [ "$rc" = 124 ] || [ "$rc" = 137 ]; then
		RESULT[i]="timed out"; stop="run $k of $total ($(cut -d' ' -f1-3 <<< "${R_ARGS[i]}")) hit its limit of ${R_LIMIT[i]}"
	elif [ "$rc" != 0 ]; then
		RESULT[i]="failed (exit $rc)"
	else
		RESULT[i]="done"
	fi
	if [ -n "$d" ] && [ -e "$d/THERMAL" ]; then
		RESULT[i]="thermal alert"; stop="a thermal alert in run $k: let the PS3 cool down"
	elif [ -n "$d" ] && [ -e "$d/TEMPLIMIT" ]; then
		RESULT[i]="temperature limit"; stop="the temperature limit in run $k: let the PS3 cool down"
	fi
	if [ "$(gpu_errors)" -gt "$gpu_before" ]; then
		RESULT[i]="GPU stopped"; stop="the GPU stopped in run $k (a graph exception in dmesg)"; gpu_stopped=1
	fi
	echo ">> batch $NAME: run $k of $total: ${RESULT[i]} after ${TIMES[i]}"
done
exit

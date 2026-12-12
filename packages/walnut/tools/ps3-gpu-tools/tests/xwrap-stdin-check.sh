#!/bin/bash
# xwrap-stdin-check.sh: ps3-bench.sh's x mode under ps3-desktop's console-only Xwrapper.config (Xorg.wrap
# starts the server only if its stdin, stdout or stderr is a VT). Runs the script's own x-mode block and
# its desktop step's tty lines with quiet, sudo, run_job, stat and die stubbed: x takes vt1's tty
# (chown to the caller) and gives it to the job as stdin, the client's stdin is /dev/null again, run_job
# reads JOB_IN, and desktop gives the tty back to root before the getty only when an x run had it.
# Also x mode's time limit: BENCH_TIMEOUT is the client's (inside xinit), xinit's 60 s more; the client's
# own command line run with a 1 s limit and a stand-in client that takes 1 s to stop its game on SIGTERM
# ends only after that stop, so xinit (which ends the X server once its client is gone) can't switch the
# VT back while the game still runs; BENCH_TIMEOUT=0 is no limit, 10m is 600 s, a fraction refused.
here=$(cd "$(dirname "$0")/.." && pwd)
S=$here/scripts/ps3-bench.sh
W=$(mktemp -d); trap 'rm -rf "${W:?}"' EXIT
fail=0
ok() { echo "ok: $*"; }
bad() { echo "FAIL: $*"; fail=1; }
# the x branch of the case statement, from its "run|x)" line to its ";;"
sed -n '/^run|x)$/,/^\t;;$/p' "$S" | sed '1d;$d' > "$W/x.sh"
grep -q xinit "$W/x.sh" || { bad "the x branch isn't where this test expects it"; exit 1; }
cat > "$W/run.sh" <<'EOS'
quiet() { echo "quiet" >> "$LOG"; }
sudo() { echo "sudo $*" >> "$LOG"; }
die() { echo "die $*" >> "$LOG"; exit 1; }
run_job() { shift; echo "job_in=${JOB_IN:-}" >> "$LOG"; echo "job_timeout=${JOB_TIMEOUT:-}" >> "$LOG"; printf '%s\0' "$@" > "$ARGS"; }
set -- x lbl -- "${CLIENT:-/usr/games/fake}" arg
EOS
cat "$W/x.sh" >> "$W/run.sh"
LOG=$W/log ARGS=$W/args bash "$W/run.sh"
mapfile -d '' -t A < "$W/args"
grep -qx "sudo chown $(id -u) /dev/tty1" "$W/log" && ok "x takes vt1's tty for the caller" || bad "no chown of /dev/tty1"
[ "$(grep -n quiet "$W/log" | cut -d: -f1)" -lt "$(grep -n 'chown' "$W/log" | cut -d: -f1)" ] 2>/dev/null &&
	ok "after quiet (getty@tty1 stopped)" || bad "the chown comes before quiet"
grep -qx "job_in=/dev/tty1" "$W/log" && ok "the job's stdin is /dev/tty1" || bad "the job's stdin isn't the tty"
[ "${A[0]}" = xinit ] && ok "xinit starts the server" || bad "the job isn't xinit"
[[ ${A[3]} == 'exec < /dev/null; '* ]] && ok "the client's stdin is /dev/null again" || bad "the client keeps the tty as stdin"
grep -q 'exec timeout "$0" "$@"'"'"' "${JOB_TIMEOUT:-${BENCH_TIMEOUT:-600}}" "$@" \\$' "$S" && grep -q '< "${JOB_IN:-/dev/null}" 2>&1' "$S" &&
	ok "run_job reads JOB_IN (default /dev/null) and JOB_TIMEOUT (default BENCH_TIMEOUT)" || bad "run_job ignores JOB_IN or JOB_TIMEOUT"
# the time limit: the client's (600 s by default), xinit's 60 s more
[ "${A[5]}" = 600 ] && [[ ${A[3]} == *'time timeout --foreground "$l" "$@"' ]] && grep -qx "job_timeout=660" "$W/log" &&
	ok "x: the client's limit BENCH_TIMEOUT (600), xinit's 660" || bad "x: limits ${A[5]} / $(grep job_timeout "$W/log")"
: > "$W/log"; BENCH_TIMEOUT=0 LOG=$W/log ARGS=$W/args bash "$W/run.sh"; mapfile -d '' -t A < "$W/args"
[ "${A[5]}" = 0 ] && grep -qx "job_timeout=" "$W/log" && ok "x: BENCH_TIMEOUT=0 is no limit for either" ||
	bad "x: BENCH_TIMEOUT=0 gave ${A[5]} / $(grep job_timeout "$W/log")"
: > "$W/log"; BENCH_TIMEOUT=10m LOG=$W/log ARGS=$W/args bash "$W/run.sh"; mapfile -d '' -t A < "$W/args"
[ "${A[5]}" = 600 ] && grep -qx "job_timeout=660" "$W/log" && ok "x: BENCH_TIMEOUT=10m is 600 s, xinit's 660" ||
	bad "x: BENCH_TIMEOUT=10m gave ${A[5]} / $(grep job_timeout "$W/log")"
: > "$W/log"; rm -f "$W/args"; BENCH_TIMEOUT=1.5 LOG=$W/log ARGS=$W/args bash "$W/run.sh"
grep -q '^die BENCH_TIMEOUT=1.5' "$W/log" && ! grep -q '^quiet' "$W/log" && ok "x: BENCH_TIMEOUT=1.5 refused before quiet" ||
	bad "x: BENCH_TIMEOUT=1.5: $(tr '\n' ' ' < "$W/log")"
# the client's command line (bash -c ... client LIMIT CMD, as xinit runs it) with a 1 s limit: the stand-in
# client takes 1 s to stop its game on SIGTERM; the command line ends only after that, so xinit's end of
# the X server (and the server's VT switch) comes after the game is gone
cat > "$W/client" <<'EOS'
#!/bin/bash
trap 'echo "TERM $EPOCHREALTIME" >> "$CLOG"; sleep 1; echo "game stopped $EPOCHREALTIME" >> "$CLOG"; exit 1' TERM HUP
echo "start $EPOCHREALTIME" >> "$CLOG"
while :; do sleep 0.1; done
EOS
chmod +x "$W/client"
: > "$W/log"; BENCH_TIMEOUT=1 CLIENT=$W/client LOG=$W/log ARGS=$W/args bash "$W/run.sh"; mapfile -d '' -t A < "$W/args"
n=0; for x in "${A[@]}"; do [ "$x" = -- ] && break; n=$((n + 1)); done
grep -qx "job_timeout=61" "$W/log" && ok "x: BENCH_TIMEOUT=1: xinit's limit 61" || bad "x: $(grep job_timeout "$W/log")"
: > "$W/clog"
t0=$EPOCHREALTIME
CLOG=$W/clog timeout 20 "${A[@]:1:n-1}" < /dev/null > "$W/cout" 2>&1; rc=$?
echo "client line ended $EPOCHREALTIME" >> "$W/clog"
grep -q '^TERM ' "$W/clog" && ok "x: the client gets SIGTERM at its limit" || bad "x: no SIGTERM to the client ($(cat "$W/clog"))"
[ "$(sed -n 's/ [0-9.]*$//p' "$W/clog" | tr '\n' ,)" = "start,TERM,game stopped,client line ended," ] &&
	ok "x: the client's line ends only after the client stopped its game" || bad "x: order $(tr '\n' ' ' < "$W/clog")"
el=$(awk -v a="$t0" -v b="$(sed -n 's/^TERM //p' "$W/clog")" 'BEGIN { printf "%.1f", b - a }')
awk -v e="$el" 'BEGIN { exit !(e >= 0.9 && e < 3) }' && ok "x: SIGTERM after the 1 s limit (${el} s)" || bad "x: SIGTERM after ${el} s"
[ "$rc" = 124 ] && grep -q '^client: real ' "$W/cout" && ok "x: the client's line says it timed out (124) and keeps its CPU line" ||
	bad "x: client line rc $rc, output $(tr '\n' ' ' < "$W/cout")"
# the desktop step: its line that gives vt1's tty back (systemctl, stat and sudo stubbed)
sed -n '/^desktop)$/,/^\t;;$/p' "$S" > "$W/desktop.txt"
grep -E 'chown root /dev/tty1' "$W/desktop.txt" > "$W/d.sh"
[ -s "$W/d.sh" ] || { bad "the desktop step doesn't give the tty back"; exit 1; }
[ "$(grep -n 'chown root /dev/tty1' "$W/desktop.txt" | cut -d: -f1)" -lt "$(grep -n 'chvt 1' "$W/desktop.txt" | cut -d: -f1)" ] &&
	ok "desktop: the tty back before the switch to vt1" || bad "desktop: the tty back only after chvt 1 (autovt's login may own it by then)"
for c in "mine inactive" "root inactive" "mine active"; do
	set -- $c; : > "$W/log"
	u=$(id -u); [ $1 = root ] && u=0
	G=$2 U=$u LOG=$W/log bash -c 'sudo() { echo "sudo $*" >> "$LOG"; }; stat() { echo "$U"; }
		systemctl() { [ "$G" = active ]; }; '"$(cat "$W/d.sh")"
	case $c in
	"mine inactive") grep -qx 'sudo chown root /dev/tty1' "$W/log" && ok "desktop: our tty back to root" || bad "desktop left the tty ours" ;;
	"root inactive") ! grep -q chown "$W/log" && ok "desktop: a root tty left alone" || bad "desktop chowned a tty that wasn't ours" ;;
	"mine active") ! grep -q chown "$W/log" && ok "desktop: a live desktop's tty left alone" || bad "desktop took a live session's tty" ;;
	esac
done
# JOB_IN starts empty in run/x and session mode, so a caller's environment can't set the job's stdin
grep -q '^	XVT= JOB_IN=' "$S" && grep -q 'BENCH_INTF=0 XVT= JOB_IN=' "$S" && ok "JOB_IN cleared in run/x and session" || bad "JOB_IN can come from the environment"
exit $fail

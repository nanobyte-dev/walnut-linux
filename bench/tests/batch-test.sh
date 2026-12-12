#!/bin/bash
# batch-test.sh: bench/harness/batch.sh against stand-ins, no PS3. run.sh is a stand-in whose fake games pass,
# fail, hang past their hard limit, raise a thermal alert or log a graph exception; sudo, ps3-bench.sh, pidof,
# xmessage and xwininfo are stand-ins first in PATH, so nothing reaches a real console, tty, X display or
# kernel log. Checks: a failed run is noted and the batch goes on, a run over its limit stops it, the summary
# and the end notice say how it ended, the desktop comes back (not after a GPU stop) and stays in front with
# the notice in a window on it; the bench console (never with the BENCHMARK RUNNING banner) only after a GPU
# stop, without an X server, or when the window can't be shown; BATCH_SCREEN=0 shows nothing; a bad plan runs
# nothing (a switch outside the list included), a signal ends it at once, the "Test K of N" counter is in a
# private directory, and the real run.sh reads that counter as digits only.
set -u
repo=$(cd "$(dirname "$0")/../.." && pwd)
. "$repo/tools/lib/t.sh"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
H=$T/bench/harness
mkdir -p "$H" "$T/bin" "$T/recipes"
cp "$repo/bench/harness/batch.sh" "$repo/bench/harness/games.sh" "$H/"
for g in passgame failgame hanggame hotgame wedgegame; do printf 'variant_fast() { :; }\n' > "$T/recipes/$g.sh"; done
cat > "$H/run.sh" <<'X'
#!/bin/bash
echo "run.sh $* total=$BATCH_TOTAL name=$BATCH_NAME stalls=${STALLS:-} shots=${SHOTS:-}" >> "$CALLS"
echo "pos=$BATCH_POS_FILE $(stat -c '%a %u' "${BATCH_POS_FILE%/*}")" >> "$CALLS"
d=$BENCH_OUT/$(date +%s%N)-$2; mkdir -p "$d"; echo ">> $d"
case $2 in
failgame) exit 1 ;;
hanggame) echo $$ > "$HANGPID"; sleep 30 ;;
hotgame) touch "$d/THERMAL" ;;
wedgegame) echo "ps3rsx: graph exception 0x106" >> "$DMESG" ;;
esac
exit 0
X
cat > "$T/bin/sudo" <<'X'
#!/bin/sh
[ "$1" = -n ] && shift
case "$*" in
dmesg) cat "$DMESG" ;;
*tee*) cat > "$FALLBACK"; echo "sudo $*" >> "$CALLS" ;;
*) echo "sudo $*" >> "$CALLS" ;;
esac
X
cat > "$T/bin/ps3-bench.sh" <<'X'
#!/bin/sh
echo "ps3-bench.sh $*" >> "$CALLS"
[ "$1" != x ] || echo "progress=$BENCH_PROGRESS" >> "$CALLS"
exit 0
X
# pidof Xorg: the desktop's X runs, unless NO_XORG
printf '#!/bin/sh\n[ -z "${NO_XORG:-}" ] || exit 1\necho 4242\n' > "$T/bin/pidof"
# xmessage: its window "maps" (the file MAPPED, which xwininfo looks for) and stays 3 s; NO_X: it can't open the display
cat > "$T/bin/xmessage" <<'X'
#!/bin/sh
echo "xmessage DISPLAY=$DISPLAY XAUTHORITY=$XAUTHORITY $*" | tr '\n' '|' >> "$CALLS"; echo >> "$CALLS"	# one line
[ -z "${NO_X:-}" ] || { echo "Error: Can't open display: $DISPLAY" >&2; exit 1; }
for a; do last=$a; done
printf '%s\n' "$last" > "$SCREEN"
touch "$MAPPED"; sleep 3; exit 0
X
printf '#!/bin/sh\n[ -e "$MAPPED" ]\n' > "$T/bin/xwininfo"
chmod +x "$H/run.sh" "$T/bin/"*

export PATH="$T/bin:$PATH" BENCH_RECIPES=$T/recipes BATCH_X_SETTLE=0 BATCH_X_WAIT=1 BATCH_NOTICE_RETRY=0
export CALLS=$T/calls DMESG=$T/dmesg SCREEN=$T/screen FALLBACK=$T/fallback BATCH_POS_FILE=$T/pos HANGPID=$T/hang.pid
export MAPPED=$T/mapped
fresh() { rm -rf "$T/out" "$CALLS" "$SCREEN" "$FALLBACK" "$HANGPID" "$MAPPED"; : > "$DMESG"; : > "$CALLS"; export BENCH_OUT=$T/out; }
batch() { bash "$H/batch.sh" "$@" > "$T/log" 2>&1; }
has() { grep -qF -- "$2" "$1"; }

# a failure goes on, a run over its limit stops the batch; the switches reach run.sh as they are written
fresh
echo stale > "$T/pos"
cat > "$T/a.plan" <<'X'
# comment line
smoke passgame
STALLS=1 SHOTS=$(touch) bench passgame fast   # a comment after a run
smoke failgame

timeout=2s smoke hanggame
smoke passgame
X
expect 1 "stopped batch exits 1" batch "$T/a.plan"
pos=$(sed -n 's/^pos=\([^ ]*\) .*/\1/p' "$CALLS" | head -1)
ok "the batch counter isn't a file from outside" test -n "$pos" -a "$pos" != "$T/pos"
ok "it is in a directory only this user can write" test "$(sed -n 's/^pos=[^ ]* //p' "$CALLS" | sort -u)" = "700 $(id -u)"
ok "which is gone after the batch" test ! -e "${pos%/*}"
ok "every run is told the batch's size and name" has "$CALLS" "run.sh smoke passgame base total=5 name=a"
ok "bench runs one round" has "$CALLS" "run.sh bench passgame fast 1 total=5"
ok "switches go to run.sh as written, no shell" has "$CALLS" 'stalls=1 shots=$(touch)'
ok "the batch goes on after a failed run" has "$CALLS" "run.sh smoke hanggame"
ok "nothing runs after the hard limit" test "$(grep -c 'run.sh smoke passgame' "$CALLS")" = 1
S=$(ls "$T"/out/batch-*-a.txt 2>/dev/null | head -1)
ok "the summary is written beside the runs" test -s "$S"
ok "the summary says it stopped, and why" has "$S" "Batch a stopped at"
ok "the summary names the run over its limit" has "$S" "run 4 of 5 (smoke hanggame base) hit its limit of 2s"
ok "the summary lists each result" sh -c "grep -q ' 3/5  failed (exit 1) ' '$S' && grep -q ' 4/5  timed out ' '$S' && grep -q ' 5/5  not run ' '$S'"
ok "the summary has each run's directory" grep -q "$T/out/.*-passgame" "$S"
ok "the desktop comes back" has "$CALLS" "ps3-bench.sh desktop"
ok "then the end notice, in a window on the desktop" sh -c "tail -2 '$CALLS' | head -1 | grep -q 'ps3-bench.sh desktop' && tail -1 '$CALLS' | grep -q '^xmessage '"
ok "the notice says stopped, and why" sh -c "grep -q 'Batch a stopped at' '$SCREEN' && grep -q 'hit its limit of 2s' '$SCREEN'"
no "the desktop stays in front: no switch to the bench console" grep -q 'chvt' "$CALLS"

# every run done: finished, exit 0; the window on the desktop, the bench console left alone
fresh
printf 'smoke passgame\nbench passgame\n' > "$T/b.plan"
expect 0 "a batch whose runs all pass exits 0" batch "$T/b.plan"
ok "the notice says finished" has "$SCREEN" "Batch b finished at"
ok "with the counts" has "$SCREEN" "2 runs, 2 done, 0 failed"
ok "and where the results and the summary are" sh -c "grep -q 'Results: $T/out; on the PC, make bench-pull. Summary: $T/out/batch-' '$SCREEN'"
ok "on the desktop's display, with the desktop user's X cookie" has "$CALLS" "xmessage DISPLAY=:0 XAUTHORITY=$HOME/.Xauthority -center"
ok "a window that stays until OK" sh -c "grep '^xmessage ' '$CALLS' | grep -q -- '-buttons OK:0' && ! grep '^xmessage ' '$CALLS' | grep -q -- '-timeout'"
no "nothing written to the bench console" test -e "$FALLBACK"
no "no switch to it" grep -q 'chvt' "$CALLS"
no "nothing says BENCHMARK RUNNING" grep -rqi 'BENCHMARK RUNNING' "$CALLS" "$SCREEN" "$T/log"
no "ps3-bench.sh's run screen isn't used for the end" grep -q 'ps3-bench.sh screen' "$CALLS"
ok "the log says where the notice went" has "$T/log" ">> the end notice: a window on the desktop"
BATCH_NAME=named expect 0 "BATCH_NAME names the batch" batch "$T/b.plan"
ok "named in the summary file" sh -c "ls '$T'/out/batch-*-named.txt >/dev/null"

# a bad plan runs nothing
fresh
cat > "$T/c.plan" <<'X'
suite base
smoke nogame
smoke passgame nosuchvariant
timeout=5 smoke passgame
BENCH_TIMEOUT=600 timeout=10m smoke passgame
lower=1 smoke passgame
smoke passgame fast extra
BASH_ENV=/tmp/x smoke passgame
STALLS=1 LD_PRELOAD=/tmp/x.so smoke passgame
PATH=/tmp smoke passgame
BENCH_RECIPES=/tmp smoke passgame
smoke passgame
X
expect 2 "a bad plan exits 2" batch "$T/c.plan"
ok "nothing ran, nothing was shown" test ! -s "$CALLS"
for want in "line 1: suite" "line 2: no game nogame" "line 3: passgame has no variant" "line 4: timeout=5" \
	"line 5: timeout=10m is less than 5 minutes above BENCH_TIMEOUT=600" "line 6: lower=1" "line 7: too many words" \
	"line 8: BASH_ENV is not one of run.sh's switches" "line 9: LD_PRELOAD is not" "line 10: PATH is not" \
	"line 11: BENCH_RECIPES is not"; do
	ok "the plan check says: $want" has "$T/log" "$want"
done
no "a correct line isn't reported" grep -q "line 12" "$T/log"
# every switch a plan may set is one the harness documents or reads (run.sh, smoke.inc, ps3-bench.sh)
sw=$(sed -n 's/^SWITCHES="\(.*\)"$/\1/p' "$repo/bench/harness/batch.sh")
missing=$(for s in $sw; do grep -qw -- "$s" "$repo/bench/harness/run.sh" "$repo/bench/lib/smoke.inc" \
	"$repo/packages/walnut/tools/ps3-gpu-tools/scripts/ps3-bench.sh" || echo "$s"; done)
ok "the plan's switches are the harness's own (unknown: ${missing:-none})" test -n "$sw" -a -z "$missing"
expect 2 "no plan file" batch "$T/none.plan"
expect 2 "no arguments: the help" batch

# a thermal alert stops it; a graph exception stops it and leaves the desktop down
fresh
printf 'smoke hotgame\nsmoke passgame\n' > "$T/d.plan"
expect 1 "a thermal alert stops the batch" batch "$T/d.plan"
ok "the reason is in the notice" has "$SCREEN" "a thermal alert in run 1"
ok "the next run didn't start" test "$(grep -c '^run.sh' "$CALLS")" = 1
fresh
echo "an old graph exception from before the batch" > "$DMESG"
printf 'smoke passgame\nsmoke wedgegame\nsmoke passgame\n' > "$T/e.plan"
expect 1 "a new graph exception stops the batch" batch "$T/e.plan"
ok "an exception from before the batch doesn't count" test "$(grep -c '^run.sh' "$CALLS")" = 2
ok "the bench console says the GPU stopped" has "$FALLBACK" "the GPU stopped in run 2"
ok "and asks for a reboot" has "$FALLBACK" "reboot the PS3"
ok "it is written to tty8 and switched to" sh -c "grep -q 'sudo timeout 5 tee /dev/tty8' '$CALLS' && grep -q 'sudo timeout 10 chvt 8' '$CALLS'"
no "without the BENCHMARK RUNNING banner" grep -qi 'BENCHMARK RUNNING\|########' "$FALLBACK"
no "no desktop after a GPU stop" has "$CALLS" "ps3-bench.sh desktop"
no "and no window" grep -q '^xmessage' "$CALLS"

# no X server after the desktop's start: the bench console says so
fresh
NO_XORG=1 expect 0 "a batch whose desktop doesn't come back" batch "$T/b.plan"
ok "the bench console has the notice" has "$FALLBACK" "Batch b finished at"
ok "and says the desktop didn't come back" has "$FALLBACK" "The desktop didn't come back"
no "no window tried without X" grep -q '^xmessage' "$CALLS"

# the window can't be shown (X refuses it): tried three times, then the bench console with the way back
fresh
NO_X=1 expect 0 "a batch whose window can't be shown" batch "$T/b.plan"
ok "the window tried three times" test "$(grep -c '^xmessage' "$CALLS")" = 3
ok "then the bench console has the notice" has "$FALLBACK" "Batch b finished at"
ok "and the way back to the desktop" has "$FALLBACK" "Ctrl+Alt+F1"
ok "switched to" has "$CALLS" "sudo timeout 10 chvt 8"
fresh
BATCH_SCREEN=0 expect 0 "BATCH_SCREEN=0" batch "$T/b.plan"
ok "the desktop comes back all the same" has "$CALLS" "ps3-bench.sh desktop"
no "no window" grep -q '^xmessage' "$CALLS"
no "nothing on the bench console" sh -c "test -e '$FALLBACK' || grep -q chvt '$CALLS'"

# a signal ends the batch at once: the run in progress is stopped, the rest doesn't run
fresh
printf 'timeout=1m smoke hanggame\nsmoke passgame\n' > "$T/f.plan"
bash "$H/batch.sh" "$T/f.plan" > "$T/log" 2>&1 &
pid=$!
for _ in $(seq 50); do grep -q hanggame "$CALLS" 2>/dev/null && break; sleep 0.1; done
t0=$SECONDS
kill -TERM "$pid"
rc=0; wait "$pid" || rc=$?
ok "a signal ends it with exit 1" test "$rc" = 1
ok "within seconds, not at the run's limit" test $((SECONDS - t0)) -lt 15
ok "the notice says it was ended by a signal" has "$SCREEN" "stopped at"
ok "the reason is the signal" has "$SCREEN" "ended by a signal (TERM)"
ok "the next run didn't start" test "$(grep -c '^run.sh' "$CALLS")" = 1
no "the hanging run was stopped too" kill -0 "$(cat "$HANGPID")"

# the real run.sh's "Test K of N" counter: digits from a regular file of this user's, nothing in it evaluated
R=$T/real/bench/harness
mkdir -p "$R"
cp "$repo/bench/harness/run.sh" "$repo/bench/harness/games.sh" "$repo/bench/harness/ssd-arm.sh" "$R/"
progress() {	# progress: the "Test K of N" run.sh passed to ps3-bench.sh, with $T/counter as the counter
	: > "$CALLS"
	BATCH_TOTAL=9 BATCH_POS_FILE=$T/counter BENCH_SSDARM_STATE=$T bash "$R/run.sh" smoke passgame > "$T/log" 2>&1
	sed -n 's/^progress=//p' "$CALLS" | tail -1
}
fresh
printf '5\n' > "$T/counter"
ok "run.sh counts on from the counter" test "$(progress)" = "Test 6 of 9"
ok "and writes it back" test "$(cat "$T/counter")" = 6
printf '%s\n' "a[\$(touch $T/pwned)]" > "$T/counter"
ok "a counter that isn't digits counts as 0" test "$(progress)" = "Test 1 of 9"
no "and nothing in it ran" test -e "$T/pwned"
rm -f "$T/counter"
printf '7\n' > "$T/target"
ln -s "$T/target" "$T/counter"
ok "a symlink isn't read" test "$(progress)" = "Test 1 of 9"
ok "nor written through" test "$(cat "$T/target")" = 7

done_tests

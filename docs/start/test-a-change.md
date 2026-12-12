# Test a change on the PS3

This page is for a contributor whose change runs on the console: a package, the kernel, the driver, Mesa.
Such a change isn't done until it has run there. Walnut is judged on smoothness, and a PC or a VM shows none
of the stalls that matter (they come from swap, the page cache and one in-order PowerPC core), so tests and
benchmarks run on the PS3. You start with the change built and installed
([change-a-package.md](change-a-package.md)) and [dev-setup.md](dev-setup.md) done; you end with results to
put in your pull request. Terms (smoke run, batch, same-boot A/B, stall, 1% low) are in the
[glossary](../GLOSSARY.md), and the rules with their reasons in [RULES.md](../RULES.md#measuring).

## What keeps a run valid

A run that breaks one of these is thrown away, so check them before you start:

- Nobody is playing on the console, and you hold the lease with `PS3_LEASE` exported in your shell
  ([dev-setup.md](dev-setup.md#the-lease-one-driver-at-a-time)).
- Nothing new happens on the console while a benchmark runs. The interference detector (`ps3-intfwatch`)
  marks the run invalid for a new SSH login (every connection opens one, even an `ssh` that only runs
  `true`, and so do `make bench-pull`, `make bench-push`, `make deploy` and `tools/ps3 doctor`), a new
  command in a login session, an older login's program that uses a second of CPU or more, any key, button
  or deliberate mouse move, a switch to another text console, or a device plugged in or out. The SSH
  command that started the run is no problem: the detector counts the run's ancestors (`run.sh` and the
  SSH session's shell above it) as the harness, though not anything else they start during the run. So
  start a run with one command and wait on the PC until it ends.
- The picture reached the screen. A black screen makes a run invalid, numbers and all. Look at the
  screenshots the harness takes, and for a driver or Mesa change have a person watch the TV during the
  first run of each arm (`xwd` shows what X drew, not what reached the screen).
- A change is measured against its own baseline in the same boot, never against a number from another boot:
  the same build of ClassiCube once gave 50.1 fps on one boot and 46.5 on another with nothing changed.
- Every benchmark run skips a 60 s warm-up and measures at least 120 s; the harness does this for you.
- Stalls come first (a stall is a frame over 100 ms), then the median fps. A change that raises fps and
  adds hitches is a regression.

Before a test that can wedge the GPU, run `sync` on the PS3 so your files survive. `make listen` on the PC
shows the kernel's last words only if the PS3's kernel sends them over the network: the published image's
boot menu has no `netconsole=` argument, so a stock install doesn't.

## Put the harness on the console

`make bench-push` copies the harness and every game's benchmark recipe to `/var/tmp/bench` on the PS3,
replacing what was there. Do it again after you change the harness or a recipe.
[games/SUITE.md](../games/SUITE.md) explains how a game runs under the harness, and `./run.sh list` on the
PS3 names the games and their variants.

## A smoke run: does it start and look right

A smoke run is one launch of a game, 360 s at most. Do one first, on two or three games your change
affects. From the PC, in one command:

```bash
tools/ps3 ssh 'cd /var/tmp/bench/harness && ./run.sh smoke neverball; ps3-bench.sh desktop'
```

`run.sh` stops the desktop, runs the game, and prints the result, the kernel's and the game's errors and the
screenshot check; the sound you judge by ear at the TV. `ps3-bench.sh desktop` brings the desktop back,
because the bench session ends only when it runs. A game that stops at its menu needs someone at the
controller and more time: `SMOKE_SECS=300 BENCH_TIMEOUT=420` in front of `./run.sh`. A smoke run keeps no
numbers, so that input is fine there, though `run.sh` will warn that the run was disturbed. The header of
`bench/harness/run.sh` lists every switch (`STALLS=1` records stalls, `PERF=1` profiles, `MEM=1` records
memory, `SHOTS=auto` takes screenshots).

## A batch: many runs, unattended

`batch.sh` runs a plan, a list of runs, one after another, each with a hard time limit. Then it brings the
desktop back and shows on it, in a window that stays until you press OK, how it ended: "finished" or
"stopped: the reason", and where the results are. A plan has one run per
line, such as `STALLS=1 bench neverball base`. `bench/harness/batch-example.plan` is a working one, three
smoke runs and a small A B B A: copy it to `build/tmp/`, change the lines, and send it to the PS3, outside
`/var/tmp/bench`, which `make bench-push` replaces.

Start the batch with the one command shown at the end of this page, exactly as written: `nohup setsid`
and the three redirections let the SSH command return at once and log out while the batch goes on, as
the header of `batch.sh` asks. Then wait on the PC: the TV shows "Test K of N" for each
run, and says when the batch has ended. The whole plan is checked before anything runs, so a typo stops it
at the start. The header of `batch.sh` lists the line format, the switches a plan may set, the limits and
what stops a batch.

## A same-boot A/B

To know whether your change costs anything, run the build without the change (A) and with it (B) in one
boot, in the order A B B A, at least two runs each; the two A runs show how far the boot drifts by itself.
For a game variant, a driver switch or a module parameter, write the runs in a plan as in the example. For
a ps3rsx or Mesa change you make an arm of each build (an arm is one side of the comparison, installed so
the batch can switch to it), and `tools/rsx-ab/` runs them:
[AB-TESTING.md](../AB-TESTING.md) has every command and the report. A change is a regression when a B arm's
steady fps is more than 3% below the lower A arm, or its stalls, 1% low or load time are worse than every A
arm by more than the A arms' spread. A flag resting on one or two runs is rerun with more before it decides
anything. A driver or Mesa change needs such an A/B, plus the smoke runs of the games it affects, before it
counts as proven ([RULES.md](../RULES.md#proven-on-the-ps3-for-a-contributor)).

## Get the results and look at them

On the PC, once the TV says the run or the batch has ended, `make bench-pull` copies the run directories
into `build/bench` and turns the screenshots into PNGs. For each run it makes a sheet, `shots-vs-pc.png`,
with the PS3's screenshot next to the PC's reference of the same game; `make bench-ref GAME=neverball` makes
the reference when there is none, and `make bench-shots` makes the sheets again and lists the ones nobody
has reviewed. Open the sheets and look for missing text or HUD, black or untextured surfaces, wrong colours:
judged by eye, not by an image score. The numbers come from `bench/analysis/report.py` (the stall tables
from `stalls.py`), an A/B's verdict from `tools/rsx-ab/abba-report.py`.

## Write it down

Every test is queued under "Scheduled" in [TESTS.md](../TESTS.md) when it is built or proposed, and moves to
the test log in [log/tests/](../log/README.md) with its results when it has run. You add your test's line
to TESTS.md in your pull request, or ask the maintainer to. Results that become part
of the project go into GameDB's records ([games/SUITE.md](../games/SUITE.md#the-results)). Put the report's
output, the smoke results and who watched the TV in your pull request. Results from an SSD are labelled as
such: a stock PS3 has a 2.5" hard disk, so its load times and disk stalls are worse. Release the lease when
you're done, and tell the console's owner if you changed anything on it.

## The commands in one place

On the PC, with the lease taken:

```bash
make bench-push                                   # the harness to /var/tmp/bench on the PS3
tools/ps3 ssh 'cd /var/tmp/bench/harness && ./run.sh smoke neverball; ps3-bench.sh desktop'
cp bench/harness/batch-example.plan build/tmp/my.plan
tools/ps3 ssh 'cat > /var/tmp/my.plan' < build/tmp/my.plan
tools/ps3 ssh 'nohup setsid /var/tmp/bench/harness/batch.sh /var/tmp/my.plan > batch.log 2>&1 < /dev/null &'
make bench-pull                                   # only after the TV says the batch has ended
make bench-shots                                  # the PS3-next-to-PC sheets, and which aren't reviewed
python3 bench/analysis/report.py build/bench/<run dirs>
tools/ps3 unlock
```

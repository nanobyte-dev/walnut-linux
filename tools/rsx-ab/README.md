# tools/rsx-ab: same-boot A/B tests of a driver or Mesa change

These scripts measure a change to ps3rsx (the RSX's kernel driver) or to Mesa against the build without
it, in one boot of the PS3, and decide whether the change made anything worse. The method, and why it is
done this way, is in [docs/AB-TESTING.md](../../docs/AB-TESTING.md); the rules it follows are in
[docs/RULES.md, "Measuring"](../../docs/RULES.md#measuring).

An arm is one build under test. Arm A is the build players have today, arm B is yours. The arms run in the
order A B B A, each through the same games and desktop cases of the bench harness, and the report compares
each B run with the two A runs.

## The scripts

| Script | Runs on | What it does |
|---|---|---|
| `arms-prep.sh B.deb [C.deb [D.deb]]` | PC | Makes the ps3rsx arms from module packages: A is walnut-stable's `ps3rsx-modules-<release>` for the same kernel (its signature and checksum checked), B your build, C and D optional extra builds. Writes `build/tmp/rsx-ab/arms/`. Installs nothing |
| `mesa-arms-prep.sh B_DEBS [A_DEBS]` | PC | Makes the Mesa arms: two Mesa builds unpacked side by side in `build/tmp/rsx-ab/mesa/{A,B}`, each a `lib/` and `dri/` directory. A is walnut-stable's Mesa unless you give a directory of debs. Installs nothing |
| `abba-batch.sh` | PS3 | The batch: switches to each arm in turn (A B B A by default), runs every case once per arm through `bench/harness/run.sh`, logs each switch, then brings the desktop back. Stops at a failed arm switch and at a graph exception |
| `rsx-arm.sh ARM [PARAM=VALUE...]` | PS3 | Loads a ps3rsx arm: stops the desktop, empties the VRAM swap, unloads ps3rsx, puts the arm's module in place and loads it with those module parameters. Logs every switch to `/var/tmp/ps3-bench/rsx-arms.log`. `unload`, `status` and `counters` are for use by hand |
| `mesa-arm.sh select ARM \| env ARM \| check-run ARM DIR \| status` | PS3 | Chooses a Mesa arm for the next runs: checks its files by hash, logs the switch like rsx-arm.sh, and prints the variables that make the games load that arm's libraries. After each run it checks that the run loaded only the arm's Mesa |
| `desktop-cases.sh mpv\|xloop LABEL` | PS3 | The two desktop cases, measured like a game: mpv playing a video in a loop (dropped and delayed frames), and `xloop.py`, a loop of window resizes and pixmap copies on X (per-step milliseconds) |
| `xloop.py [STEPS]` | PS3 | The X loop itself, on a running X |
| `abba-report.py ARMS_LOG RUN_DIR...` | PC | Reads the results after `make bench-pull`: a table per case with a column per arm, and a verdict per metric. Exits 1 when any metric shows a significant regression |
| `test_rsx_ab.sh` | PC | The host test of abba-batch.sh and the mpv counter, with stand-ins for the PS3 (`make test ONLY=rsx-ab`) |

Each script's header has its details and switches.

## How they fit together

1. On the PC, build your change (`make ps3rsx-modules`, or `make mesa-deb`) and make the arms with
   `arms-prep.sh` or `mesa-arms-prep.sh`.
2. Copy the harness (`make bench-push`), these scripts and the arms to the PS3, into `/var/tmp/rsx-ab/`.
3. On the PS3, start `abba-batch.sh` in the background and log out. Nobody logs in while it runs.
4. When the desktop is back, on the PC: `make bench-pull`, then `abba-report.py` on the arms log and the
   batch's run directories.

docs/AB-TESTING.md walks through each step with the exact commands.

## What the A/B covers

- A ps3rsx A/B switches the kernel module within the boot, so everything that draws (the games, X and
  the desktop cases) uses the arm under test.
- A Mesa A/B covers the client programs only. X is started through the setuid `Xorg.wrap`, which ignores
  the library path, so the X server, and with it the `xloop` case, always runs the Mesa that is installed.
  To compare the X server too, install the Mesa under test as the system's and A/B by package instead.
- rsx-arm.sh refuses to switch after a GPU recovery in the same boot, and abba-batch.sh stops at a graph
  exception. Unloading the module after a recovery frees the faulted GPU context, an untested path, and
  freeing such a context once shut the console down (SYSCON, 3 beeps;
  [docs/RSX.md](../../docs/RSX.md)). So the boot ends there: reboot before the next batch.

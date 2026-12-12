# The game suite: how it is run

**In short:** `bench/` runs the games on the PS3 the same way every time and turns the runs into
comparable rows. One command does a first launch (`smoke`), a measured A/B comparison (`bench`), a round over every
suite game (`suite`) or a played, rated session (`session`). Each game is a recipe file in its GameDB
bundle (`gamedb/games/<id>/benchmark/recipe.sh`). This page is for anyone who runs the games on the
PS3, adds a game to the suite or collects a played session.

Last updated: 2026-12-06.

Results go into the benchmark records in gamedb
([gamedb/benchmarks/README.md](../../gamedb/benchmarks/README.md)). What the numbers say per game is in
[README.md](README.md); the stall recorder, the profiles and the memory snapshots have their own docs
([STALLS.md](../STALLS.md), [PROFILING.md](../PROFILING.md), [MEMORY.md](../MEMORY.md)).

## What is in bench

Four folders: `harness/` runs the games and records the runs and sessions (on the PS3), `lib/` is what
the recipes share (`$BENCH_LIB`), `analysis/` reads the runs (on the PC, some of it on the PS3 too:
run.sh's summary, perf-post.sh's profiles), `tests/` checks all of it without the PS3. `dumpana.sh` (in
`analysis/`) is in [LOG-FINDINGS.md](LOG-FINDINGS.md).

| Path (in `bench/`) | What |
|---|---|
| `harness/run.sh` | the runner, on the PS3 as the desktop user over SSH: `smoke`, `bench`, `suite`, `list`, `session` |
| `harness/session.sh`, `session-form.py` | a played session ([below](#played-sessions)) and its end-of-session form |
| `harness/freshhome.py`, `inputlog.py`, `geom.py` | around a session: the game on fresh defaults (the player's directories set aside and back), the input devices, the window and the pointer |
| `harness/client.sh` | one game run from a recipe (the X client `ps3-bench.sh x` starts) |
| `harness/games.sh`, `games.py` | where a game's recipe is: `gamedb/games/<id>/benchmark/` here, `games/<id>/` in the PS3's copy; old recipe names (below) |
| `harness/playdef.py`, `gamedata.py` | a game's data: its played test (`rating/test.toml`) as shell assignments for session.sh and client.sh; its analysis rules (`benchmark/analysis.toml`) for report.py, logscan.py, matrix.py and interference-scan.py |
| `harness/proccheck.py`, `allowed-processes.txt` | the process check of every run: what may run beside a benchmark ("Process check" below) |
| `harness/cleancheck.py` | the clean-system check before a played session (`walnut-rate check`) and the watch during one (`BENCH_WATCH=1`): windows, SSH logins, busy or unexpected processes ([below](#played-sessions)) |
| `harness/xruns.py`, `launcher.py` | the audible dropouts of a run's sound (`ps3-xrunlog`'s log); a game's menu launchers, for session.sh |
| `harness/perf-post.sh`; `analysis/perfprof.py`, `memprof.py`, `loadprof.py` | the CPU profile of the window, the memory snapshots, the start-up profile |
| `harness/ssd-arm.sh` | the SSD arms `GAMEDATA=ssd`, `SWAP=ssd` ([GAMEOS-HDD.md](../GAMEOS-HDD.md)) |
| `harness/gamemode-check.sh` | game mode on the desktop: memory idle, in game mode and after ([DESKTOP.md](../DESKTOP.md#game-mode)) |
| `lib/smoke.inc`, `openal.inc`, `keyboard.evemu` | pieces the recipes share (`$BENCH_LIB`): the smoke recipes' header, OpenAL Soft's variants, a keyboard's description for the virtual keyboard |
| `lib/xkeys.py` | keys through XTEST, for games that ignore the virtual keyboard |
| `analysis/report.py` | one line per run, then the median per game and variant, then each variant against the first as ratios; `--stalls`, `--perf`, `--mem`, `--load`, `--include-interfered` |
| `analysis/matrix.py` | puts runs into the benchmark records: a batch per tested configuration in gamedb/benchmarks/batches.toml, each game's numbers in its `benchmark/results/<batch>.toml`; `--csv DIR` (`make bench-matrix`) the CSV matrices, one per metric |
| `analysis/benchrecords.py` | reads and writes those records (gamedb/benchmarks/README.md; gamedb/benchmarks/interfered.txt lists runs left out) |
| `analysis/stalls.py`, `passsplit.py` | why frames stall, from `ps3-stallrec`'s record, and who had the CPU in the stall frames (the main thread, the game's other threads, Xorg, kswapd0); the stalls of a looped demo split into reload and play |
| `analysis/stallperf.py` | a run with `STALLS=1` and `PERF=1`: each thread's CPU seconds inside the stall frames and outside, and the main thread's functions there (perf samples on the recorder's clock); tells a main thread that waited for the CPU from one that worked ([STALLS.md](../STALLS.md#what-the-recorder-found-in-a-game-luanti)) |
| `analysis/shots.py` | the screenshots ([below](#screenshots)): `cost` (what a capture cost in frames), `convert` (xwd to PNG), `sheet` and `post` (the PS3 \| PC sheet), `pending` (sheets nobody reviewed) |
| `analysis/logscan.py` | the errors and warnings in the runs' logs, grouped by game and message, with a new-since flag ([LOG-FINDINGS.md](LOG-FINDINGS.md)) |
| `analysis/interference-scan.py`, `tests/intfcheck.py` | the retro-scan for runs before the interference detector; its selftest part |
| `analysis/oal-perf.sh` | OpenAL Soft's mixing split from a profiled run ([SPU-AUDIO.md](../SPU-AUDIO.md)) |
| `analysis/hotpaths/` | perf.data symbolised and ranked on the PC ([HOTPATHS.md](../HOTPATHS.md)) |
| `tests/selftest.py` | the harness without the PS3: client.sh, report.py and matrix.py with a fake game and made-up runs, and every recipe and variant sourced (`make test ONLY=bench-selftest`) |
| `tests/test_launcher.py` | launcher.py and session.sh's choice of a menu launcher, with made-up menu entries and a fake dpkg (`make test ONLY=bench-launcher`) |

A game's own part is in its bundle, `gamedb/games/<id>/benchmark/` ([gamedb/README.md](../../gamedb/README.md#gamesbenchmark)):
`recipe.sh` (the variables are listed there), `assets/` (demos, replays, saves, maps and mods, e.g.
OpenArena's `openarena-bench.dm_71`, [X-Moto](../../gamedb/games/xmoto/)'s `xmoto-credits.rpl`, ETR's `etr-race.evemu`),
`assets-src/` (how built assets are made: [ClassiCube](../../gamedb/games/classicube/)'s timedemo plugin `ccbench.c`, which
`make classicube-bench` builds into `assets/classicube-bench.so`; [OpenTTD](../../gamedb/games/openttd/)'s save generator), `lib/`
([Hedgewars](../../gamedb/games/hedgewars/)' `hwdrive.py`), `analysis.toml` (what the analysis tools need: the old recipe names, the reload rule, the log rules, the interference pattern) and `legacy/` (OpenArena's step 0
scripts). A game is named by its gamedb id. Two recipes were renamed when they moved there
(2026-10-26): `sauerbraten` is now `bananabread` ([BananaBread](../../gamedb/games/bananabread/) on Debian's cube2) and
`sauerbraten-edition` is now `sauerbraten`. Runs from before then keep their old names in bench.txt
and their directory names; the tools read those through each bundle's `analysis.toml` (`[legacy]
recipe_names`), and `run.sh` still takes `sauerbraten-edition`.

`make bench-push` copies `bench` to `/var/tmp/bench` on the PS3 (the same folders: `harness/`, `lib/`,
`analysis/`, `tests/`), every game's benchmark (`recipe.sh`,
`analysis.toml`, `lib/`, `assets/`) into `/var/tmp/bench/games/<id>/` (unpacked beside the old copy
and swapped in with a rename, so a run in progress keeps its files). `make bench-pull` fetches the
run directories from `/var/tmp/ps3-bench` into `build/bench/`; `PERFDATA=1` adds perf.data (about
20 MB a run), perf-load.data and perf-syms.tar. It also turns the runs' screenshots into PNGs and
makes their PS3 | PC sheets ([Screenshots](#screenshots)). `gamedb/games/openarena/benchmark/legacy/`
keeps step 0's scripts (`step0.sh`, `step0-report.py`, `oa-*.sh`).

## run.sh

    run.sh smoke GAME [VARIANT]        a first launch: VRAM swap off (NOVSWAP=0 keeps it), 360 s at
                                       most; prints the result and the kernel's and game's errors
    run.sh bench GAME "VARIANTS" [N]   N rounds (default 3), the variants interleaved in each round
    run.sh suite "VARIANTS" [N]        the same over every recipe with SUITE=1, games interleaved
                                       (a game without the variant runs base once per round)
    run.sh list                        recipes and their variants

Variant `base` is the recipe as written. Every run goes through `ps3-bench.sh x`, which stops the
desktop, empties the swaps, samples the system, runs the thermal watchdog, and starts a bare X with
`client.sh` and the recipe. Results land in `/var/tmp/ps3-bench/<stamp>-<game>-<variant>/`. End a
session with `ps3-bench.sh desktop`.

**`ENVS="TOKEN..."`** runs every variant once per token in each round, the tokens interleaved; a
token is `-` (nothing) or `NAME=VALUE` pairs joined by `+`. `ROTATE=1` rotates the tokens each round
against order bias. What a token can set:

- harness switches (the `BENCH_` prefix is added): `STALLS=1` the stall recorder; `PERF=1` a CPU
  profile of the window (`PERF_HZ`, default 499; `PERF_ALL=1` adds a system-wide record); `MEM=1`
  memory snapshots at the window's start, middle and end; `PERF_LOAD=1` a profile of the start-up
  instead, with the disk, VM and game counters and ld.so's statistics (`LDSTATS=0` without);
  `WAKER=MS` with `WAKER_MODE=sleep|kick` and `WAKER_CPU=LIST`, `PROBE=1` (ps3-waker);
  `STALLS_MS`, `STALLS_CPU`, `STALLS_NOWRITE=1`. See [STALLS.md](../STALLS.md) and
  [PROFILING.md](../PROFILING.md); profiled runs are for profiles, not for fps.
- `MALLOC=arena1|arena2|mmap|trim|tune` glibc malloc presets for the game, `MALLOC_TRIM_S` the trim
  period ([MEMORY.md](../MEMORY.md)).
- `GAMEPREFETCH=fetch|learn|on` (`GAMEPREFETCH_MB`, `_RESERVE_MB`, `_IO`): the game's own files read
  at its start; one `learn` run first ([STALLS.md, "Game prefetch"](../STALLS.md#game-prefetch)). Measured no gain,
  so off by default.
- `SHADERCACHE=cold|warm|off`: Mesa's disk shader cache for the run (the user's own cache untouched).
- `GAMEDATA=ssd`, `SWAP=ssd`: the recipe's `DATA_DIRS` bound from the SSD copy, the VRAM swap's spill
  on the SSD; `ssd-arm.sh` puts each arm in place before the run's quiet and resets to USB at the end.
- `SHOTS="30 90"`, `SHOTS=auto|off`: screenshots at those seconds after the recipe's game state
  ([Screenshots](#screenshots)); on (`auto`) for smoke runs, off for bench and suite runs unless given.
- `NV30_X=V`: a Mesa driver switch for the game; `PS3RSX_NAME=V`: a ps3rsx module parameter, written
  for that run and put back (`sudo -n`).
- Library switches ([SPU-AUDIO.md](../SPU-AUDIO.md), [PROFILING.md, "Load-time decoders and
  linking"](../PROFILING.md#load-time-decoders-and-linking)): `OAL=b16` or `OAL=b16,lin` OpenAL Soft's
  settings by `openal.inc`'s names on any variant of any game; `FLUIDFX=off|norev|nocho|cho1|on`
  FluidSynth's reverb and chorus whatever the game asks for; zlib-ng's `libz.so.1` in front (package
  `libz-ng-compat`) by default as in `ps3-game`, `ZLIB=stock` without it (bench.txt `zlib=`); `LDPATH=DIR` a directory in front of the game's `LD_LIBRARY_PATH` (copies of
  the libraries a package of ours replaced, for a same-boot A/B against the old version); `BINDNOW=1` (`LD_BIND_NOW`); `JSIMD=none|altivec` libjpeg-turbo's SIMD; `RTPRIO=N` the game's real-time priority limit (`0` keeps OpenAL's mixer off SCHED_RR; [SPU-AUDIO.md, "Real-time mixer"](../SPU-AUDIO.md#real-time-mixer)); `NICELIM=N` its nice limit (`40` lets SDL's audio thread take the nice -20 it asks for); `SDLRT=1` SDL's `SDL_THREAD_FORCE_REALTIME_TIME_CRITICAL` (asks RTKit, which Walnut lacks: no effect); `RTTHREAD=GLOB` SCHED_RR (`RTTHREAD_PRIO`, default 1) set from outside at `SOUND_AT` on the game's threads of that name, never its main thread, within the `RTPRIO` limit (`SDLAudio*`; `etr` for miniaudio's unnamed worker); `RTAUDIO=1` the shipped real-time audio, ps3-desktop's `ps3-rt-audio watch` on the game from its start as game mode runs it (`rtaudio=` in bench.txt: `name/tid:rr|refused|demoted`; Walnut's limits.d gives the game a limit of 10, so `RTPRIO=0` is the arm without, which also keeps OpenAL's mixer off SCHED_RR). Every run's bench.txt has `nicelim=` and `sched=` (the game's threads off SCHED_OTHER nice 0 at `SOUND_AT`; all of them in threads.tsv), `rtthread=` what the chrt did.
  A switch the installed library can't honour stops the run.

report.py shows each run's switches after its variant (`base@rec10`, `base@wkkick10`,
`base@translate_lut0`, `base@mtune`, `base@oalb16`, `base@fxoff`, `base@zng`, `base@gpffetch`, `base@sccold`, `base@gdssd+swssd`,
`base@rsx_name<V>`, `base@rtprio10+rtthread`, `base@nicelim40`, `base@shot` for a run with a screenshot inside its window), so they never group
with plain runs.

**Interference.** `ps3-bench.sh`'s detector (`ps3-intfwatch`) flags a run somebody disturbed: input,
a VT switch, a device, an SSH login or command. run.sh warns after it, report.py marks it and leaves
it out of the medians, matrix.py skips it; `RERUN_INTERFERED=1` runs it once more at once (both
directories stay; the clean one counts).

**Process check.** A benchmark next to a browser or a compile measures the wrong thing, so client.sh
(every bench and session run) takes one `ps -eo pid,ppid,rss,pcpu,stat,comm,args` (arguments cut at
200 characters) at the start (before the game), at `SOUND_AT` and at the end, into
`processes-start.txt`, `processes-mid.txt` and `processes-end.txt` in the run directory (`BENCH_PROCS=0`:
none). `harness/proccheck.py` compares them with `harness/allowed-processes.txt`, the standard Walnut
desktop (Xorg, openbox, tint2, pcmanfm --desktop, nm-applet, pnmixer, lxpolkit, dunst, gvfs/udisks
helpers, systemd, dbus, sshd, the shells and tools the harness uses, `ps3-*`); kernel threads and
everything the run itself started (the game under test and its helpers, the harness's ancestors) are
always fine. Unexpected: a process on the file's `!` list whatever it uses (badwolf, WebKit*, netsurf,
firefox, chrom*, a second `ps3-game`, wine, scummvm, apt, dpkg, a compiler or make), or any other process off
the list using more than 2% CPU (ps's pcpu is the share since the process started, so it catches
long-running load, not a burst) or 20 MB RSS. bench.txt gets `procs=ok|unexpected|none` (`none`: no
snapshot or no python3) and, when something was found, `unexpected=<names>`; `processes-check.txt` has the
reasons (snapshot, pid, command), and the run log a `!! UNEXPECTED PROCESSES` line (run.sh repeats it).
report.py shows the names as `unx=` and counts such a run as `intf=1` (`!INTERFERED`, out of the medians,
matrix.py skips it, `import-run.py` refuses it, `--include-interfered` keeps it). A new desktop helper
that is part of the standard session goes on the allowlist; selftest.py checks a clean list, a browser,
a compiler and an unknown big process.

**The picture's size.** At `SOUND_AT` (15 s by default, before the warm-up ends) client.sh also records
the game's window and the screen (`geom.py`, at nice 19; `GEOM=0` turns it off): bench.txt
`geom=1920x1080+0+0 fs=1 screen=1920x1080` and a row in `geometry.tsv`. A run whose window isn't the
whole screen measured something else and doesn't count. (A player config left at `r_mode 3` ran
OpenArena at 640x480 in a window on 2026-10-28; its recipe now sets `r_mode -2` and `r_fullscreen 1`
itself.)

## Recipes

A recipe is sourced bash, variables and functions only. `client.sh <game> <variant>` sources it and
calls `variant_<variant>` if it exists. The full list is in
[gamedb/README.md](../../gamedb/README.md#gamesbenchmark); the ones that shape a run:

- `CMD=(...)`, `ENV=(...)`, `SUITE=1`, `COMM` (the process name for ps3rsx's per-client VRAM and the
  peak RSS), `BACKUP=(...)` (config files the game rewrites, restored after every run),
  `DATA_DIRS=(...)`, `setup()`, `during()` (in the background while the game runs), `parse()`
  (extra `key=value` lines into bench.txt).
- How the result is read: `FPS_RE`, `MAXMS_RE`, `LOAD_RE` (the last matching line), `LOAD_MARK` (a
  line whose time is the load time), `STEADY_RE`, `RESULT_FILE`, `HUD=1` (the Gallium HUD's fps per
  second and every frame's time), `HUD_SKIP`.
- `NEEDS=(cmd...)`: the commands `during()` calls (`evemu-device`, ...). client.sh checks them before it touches anything and stops the run (exit 2, no bench.txt, a `!!` line naming the tool) when one is missing, so a run never sits at a menu for lack of a tool. ps3-gpu-tools Depends on evemu-tools.
- How it ends: `END_RE` (stop after this line), `DURATION` (a safety cap, default 270 s),
  `WINDOW_STOP=1` (stop 2 s after the window), `PASSES=1` (the game repeats its demo; see below).
- `WM` (default `openbox`: SDL fullscreen windows never show without a window manager), `GAMEMODE=1`
  (start through `ps3-game` as the desktop does; default 0, the game gets `PS3_GAME_MODE=off`),
  `SOUND_AT` (when the sound card state is read, default 15 s).
- The screenshots: `SHOT_POINTS`, `SHOT_FROM`, `SHOT_RE`, `SHOT_STATIC`, `shot_mark` in `during()`, and
  the PC reference's `REF_PKGS`, `REF_IMAGE`, `REF_ENV` ([Screenshots](#screenshots)).

**The steady state** (the user, 2026-10-17). Every run leaves out a warm-up (`WARMUP`, 60 s after the
load ends) and measures at least `MEASURE` (120) s after it. The load ends at the `LOAD_MARK` line,
the first `LOAD_RE` line, or else the HUD's first frame. A game that repeats its demo (`PASSES=1`)
prints one line per pass; a pass counts when it starts at least 0.9 x `WARMUP` after the load, and
the game is stopped once the counted passes cover 0.95 x `MEASURE`. `fps`, `maxms`, `load` are then
the first pass's, as the run was before. A game can mark its own window with `WIN_ON_RE` and
`WIN_OFF_RE` ([BananaBread](../../gamedb/games/bananabread/) (Debian's cube2) leaves its demo reload out that way). Each recipe's header says which way
it works and what isn't identical between runs. bench.txt gets `warmup`, `measure`, `load_end`,
`hud_t1`, `window`, `passes`, `measured` and `pass<N>` lines for report.py. This replaced the first
harness's 90 s cap and its 12 s HUD skip.

## Per game: command, end, result

Every recipe with `SUITE=1`, from the recipes themselves (`gamedb/games/<id>/benchmark/recipe.sh`; each
header says how its warm-up and window work and what is not identical between runs). How each game is
started, parsed and what its variants do is in its technical notes.

<!-- gamedb:suite-recipes docs/games -->
| Game | Command | Ends | Result read from | Variants |
|---|---|---|---|---|
| [Armagetron Advanced](../../gamedb/games/armagetronad/technical.md) | `/usr/games/armagetronad` | the window (`WINDOW_STOP`) | the Gallium HUD | [6](../../gamedb/games/armagetronad/benchmark/recipe.sh) |
| [BananaBread](../../gamedb/games/bananabread/technical.md) | set in `setup()` | the game quits | the game's steady line (`STEADY_RE`) | [42](../../gamedb/games/bananabread/benchmark/recipe.sh) |
| [ClassiCube](../../gamedb/games/classicube/technical.md) | `/usr/games/classicube "$CC_DIR/maps/bench.cw"` | passes (the game repeats its demo) | the game's own line (`FPS_RE`) | [24](../../gamedb/games/classicube/benchmark/recipe.sh) |
| [dsda-doom](../../gamedb/games/dsda-doom/technical.md) | set in `setup()` | passes (the game repeats its demo) | the game's own line (`FPS_RE`) | [21](../../gamedb/games/dsda-doom/benchmark/recipe.sh) |
| [Extreme Tux Racer](../../gamedb/games/etr/technical.md) | `/usr/games/etr` | the window (`WINDOW_STOP`) | the Gallium HUD | [13](../../gamedb/games/etr/benchmark/recipe.sh) |
| [Luanti](../../gamedb/games/luanti/technical.md) | `/usr/games/luanti --go --world "$LU_WORLD" --config "$LU_CONF"` | its own last line (`END_RE`) | the Gallium HUD | [57](../../gamedb/games/luanti/benchmark/recipe.sh) |
| [Neverball](../../gamedb/games/neverball/technical.md) | `/usr/games/neverball --replay /usr/share/games/neverball/gui/demo1.nbr` | passes (the game repeats its demo) | the game's own line (`FPS_RE`) | [7](../../gamedb/games/neverball/benchmark/recipe.sh) |
| [OpenArena](../../gamedb/games/openarena/technical.md) | set in `setup()` | passes (the game repeats its demo) | the game's own line (`FPS_RE`) | [53](../../gamedb/games/openarena/benchmark/recipe.sh) |
| [OpenTTD](../../gamedb/games/openttd/technical.md) | set in `setup()` | the window (`WINDOW_STOP`) | the Gallium HUD | [20](../../gamedb/games/openttd/benchmark/recipe.sh) |
| [QuakeSpasm](../../gamedb/games/quakespasm/technical.md) | set in `setup()` | passes (the game repeats its demo) | the game's own line (`FPS_RE`) | [3](../../gamedb/games/quakespasm/benchmark/recipe.sh) |
| [X-Moto](../../gamedb/games/xmoto/technical.md) | `/usr/games/xmoto --nowww -fs -res 1920x1080 --replay credits --timedemo --benchmark` | passes (the game repeats its demo) | the game's own line (`FPS_RE`) | [10](../../gamedb/games/xmoto/benchmark/recipe.sh) |
| [Yamagi Quake II](../../gamedb/games/yquake2/technical.md) | set in `setup()` | passes (the game repeats its demo) | the game's own line (`FPS_RE`) | [13](../../gamedb/games/yquake2/benchmark/recipe.sh) |
<!-- /gamedb:suite-recipes -->

The GPU timers of any game's own profiler are garbage on the RSX: nv30's TIMESTAMP and TIME_ELAPSED
queries return a pixel count.

## Smoke runs

Games outside the suite get one launch each to see whether they start and play: no numbers kept, no
repeats, not part of `run.sh suite` (decided with the user on 2026-10-17). A smoke recipe sources
`"$BENCH_LIB/smoke.inc"`: `SUITE=0`, a 120 s `DURATION` that `SMOKE_SECS=N` overrides (`run.sh smoke` caps a
run at 360 s; `BENCH_TIMEOUT=N` raises that), a short HUD window for the report only (10 s after the load,
then 90 s), and `vblank_mode=0`. setup() writes the game's config (restored after the run) and starts it in
the closest thing to play its command line allows. `smoke_keys` types keys into a virtual keyboard (evemu)
once the game's window is up, `smoke_xkeys` through XTEST (`bench/lib/xkeys.py`) where SDL ignored the virtual
keyboard. `run.sh smoke` runs with the VRAM swap off unless `NOVSWAP=0`, and prints the result, the picture
check and the game's and kernel's errors.

Before a smoke session: the games installed on the PS3 (`df -h /` first; Debian ports games with `sudo apt
install`, the Doom ports with `--no-install-recommends`; packages of ours with `make deploy PKGS="..."` from
the PC, which serves the local builds and installs them with `-t walnut-deploy`, then `dpkg -l` shows the
`+ps3` version), then `make bench-push`. Run as the desktop user on the PS3 from `/var/tmp/bench/harness`, in the safe order:
software renderers first, the heaviest last, since a graph exception ends the session. Menu games need time
at the controller: `SMOKE_SECS=300 BENCH_TIMEOUT=420 ./run.sh smoke GAME`. End the session with
`ps3-bench.sh desktop`. What each game's smoke showed is in its technical notes (the draft bundles with
`status = "tried"`).

## A session on the PS3

The console's rules are in [CONSOLE.md](../CONSOLE.md#a-session): webMAN's fan on SYSCON (or at
least 60%) before the boot flag goes to OtherOS, the user boots through Petitboot, and the flag goes
back to GameOS at the end. For bench runs:

- Check first that nobody is using the PS3. No deploys and no commands on it during a run (they
  are interference: disk, swap-ins); `ps3-bench.sh` holds a lock in `/dev/shm` (a reboot clears it).
- Long batches start under `nohup` or `systemd-run --user`, so a dropped SSH connection doesn't end
  them. The picture check is the screenshots ([below](#screenshots)): look at each run's sheet before
  trusting it. On the maintainer's own PC, `tools/bench-cam.sh` also photographs the TV 30 s and 60 s into every
  run over one SSH connection, for the TV itself (the HDMI output, a frozen console), and
  `tools/bench-audio.sh` records the sound clips. They need the maintainer's webcam: a contributor
  skips them. (The first watcher opened an SSH connection every 5 s and slowed the runs it watched:
  load average 5 at idle. Those runs of 2026-10-17 13:05-14:50 UTC were discarded.)
- A graph exception ends the session: only a console reboot clears the RSX, and the user goes back
  through Petitboot. Within a session the riskiest game goes last. After a wedge, don't run
  `ps3-bench.sh desktop` (it starts X on the wedged RSX). Each game's config backups are on disk
  (`/var/tmp/ps3-bench/backup/<game>`) and its next run restores them first.
- Compare load times only with the shader cache in the same state.
- `perf` on the PS3 needs `--proc-map-timeout=20000`, or it starts sampling before it has read a big
  process's maps and files most samples as `[unknown]` (77% of [OpenArena](../../gamedb/games/openarena/)'s once).
- After the batch: `make bench-pull` (PNGs and sheets), the sheets reviewed (`make bench-shots` lists
  the open ones), `report.py`, then a batch in the records.

## Played sessions

The graded test of [GAMEDB.md](../GAMEDB.md#how-a-game-is-tested): a person plays the game for
about ten minutes, started the way the desktop menu starts it. Smoke and bench runs stop the
desktop, empty the swaps and switch vsync off; a session does none of that.

**Start one** with `walnut-rate` (the package of the same name: anyone with a Walnut PS3 can run one, and ours
run through it too), either from a PC with a clone of the repository, over SSH as the desktop's user:

```
tools/gamedb/rate start GAME [LAUNCHER] [--close]   # the check over SSH (its findings on the PC), then the session
                                                    # on the PS3's desktop (systemd-run --user), and it logs out
tools/gamedb/rate fetch [RUN] [--nick NAME]         # once the game is over: the folder exported on the PS3, copied,
                                                    # checked and committed on a branch session-<game>-<id>
```

or on the PS3, from a terminal of the desktop:

```
walnut-rate list                    # the games with a played test: installed, medal, sessions so far
walnut-rate check [--close] [GAME]  # is the console clean (and GAME installed, with a test)? names what to close
walnut-rate play GAME [LAUNCHER]    # the check, the session, the form on the terminal, a summary
walnut-rate export RUN DIR          # the folder as DIR/submissions/<game>/<id>/ (a USB stick), for a browser's upload
walnut-rate status                  # the sessions on this console: play time, form, disturbed, exported
```

Our PC-driven flow is unchanged: `make bench-push` puts the same harness in `/var/tmp/bench`, and
`/var/tmp/bench/harness/session.sh GAME [LAUNCHER]` (or `run.sh session GAME ...`, or `tools/play-test.sh`
below) starts a session the old way, over SSH too (one command, then hands off), without the check and the watch.

**walnut-rate** (`packages/walnut/apps/walnut-rate`) installs the harness at `/usr/lib/walnut-rate/bench`, the
same files `make bench-push` copies (`harness/`, `lib/`, every game's recipe, played test and `data.txt`; built
from the repository by `make walnut-rate-bench`, no second copy). `play` runs `session.sh` with:

- `BENCH_ROOT_HELPER=/usr/lib/walnut-rate/walnut-rate-helper`: ps3-bench.sh's session mode then uses no sudo of its
  own. A session reads three things as root, all through that helper (sudoers: group sudo, no password, its path
  only; `python3 -I`, a fixed argv of four actions, read-only, its output only to its own stdout): the kernel log
  (`dmesg-follow`: dmesg -W, for dmesg.log and the thermal watchdog), the RSX memory census for the samples
  (`mm-follow`: one census for each line the sampler sends) and for the snapshots (`mm`). The sampler runs as the
  player; the stall recorder, perf and the wakers (their own sudo) stay off in this mode.
- `BENCH_WATCH=1`: the watch below. `SESSION_FORM=0` and `SESSION_RUN_FILE`: walnut-rate asks the form itself, on
  the terminal (`session-form.py --terminal`, no Tk), once the desktop is back, writes the check's record into
  the run (`clean-check.txt`) and prints a summary (play time, how it ended, screenshots, dropouts, disturbed or
  not). The player's own `BENCH_*`/`SESSION_*` variables are dropped.
- `--from-pc` (what `tools/gamedb/rate start` runs, as the systemd user unit `walnut-rate-play`, with `DISPLAY` and
  `XAUTHORITY` set): there is no terminal, so walnut-rate first waits up to 30 s for the SSH login that started it
  to end, then runs its own check; a refusal, and at the end the summary, show in a large-type window on the TV
  (Tk, or xmessage without it), and the form is session-form.py's Tk window. A master connection the PC keeps
  open (`ControlPersist`) is a login too: `rate` connects with `-o ControlPath=none -o ControlMaster=no`, refuses
  to start while `ssh -O check` finds one, and the check's SSH finding says how to close one (`ssh -O exit`).

**The clean-system check** (`harness/cleancheck.py`, before every `walnut-rate play`; `walnut-rate check` alone):
refuses, naming each thing, while any of these is true. Processes: allowed-processes.txt's rules (a name on its
`!` list however idle; anything off the list over 2% CPU or 20 MB), plus any process outside the harness that used
more than 20% of a CPU over a 1.5 s sample. Windows: every client in `_NET_CLIENT_LIST` (xprop) except the desktop's
furniture (desktop, dock and notification types: PCManFM's desktop, tint2) and the terminal running walnut-rate
(the nearest ancestor with a window); a window is named by its class, never its title ("close Firefox-esr (pid 950,
302 MB)"). An SSH login (one's own is only a warning). Swap in use over 256 MB, the load average over 2.0, a
temperature over 70 C, less than 820 MB free for the run, another session or bench run, game mode on, no desktop,
running as root, the harness or the helper missing. `--close` asks: a window gets WM_DELETE_WINDOW (what its close
button sends), a program of the player's that isn't on the list SIGTERM once its window had the chance; never
SIGKILL, never a process on the list; then it looks again. The thresholds are a first guess, checked on the PS3
(TESTS.md).

**The watch** (`cleancheck.py watch`, started by client.sh at nice 19 when `BENCH_WATCH=1`): every 10 s
(`WATCH_EVERY`) the same rules on the windows, the processes and the SSH logins, with the game's descendants and
ps3-game.slice exempt; a login that was there at the start doesn't count. Each thing it sees is a line of
`watch.log`; any line makes bench.txt `interfered=1` with `interference=watch: <what>` (`watch=on`, and
`interfered=0` when clean), so report.py counts the run as disturbed and import-run.py refuses it, like any
interfered run. A window that names no process is a note only.

**Play it on the PC alongside.** `tools/play-pc.sh GAME [LAUNCHER]` starts the same game and launcher on
the PC, from Debian at the PS3's snapshot (the game's Walnut Games `packages`), in a container on the
desktop's X server with Mesa's llvmpipe held to GL 2.1 (the RSX's rendering path) and sound through
the desktop's PulseAudio/PipeWire. The player plays both side by side: the PC is the reference for the
picture and behaviour, only the PS3 is measured. The game's PC home stays in `build/pc-play/GAME`.
`PLAY_PC_LIST=1` lists the launchers. A game we build ourselves (not in Debian, or patched) plays from
its recipe's `REF_IMAGE`, our amd64 build of its package (`tools/ref-image.sh PKG` after `make PKG-src`).
Licensed data comes from the game's data `.deb` in build/, or from the player's folder with
`PLAY_PC_DATA_DIR=<folder>` (mounted at the recipe's `REF_DATA_DIR`), e.g. Diablo's DIABDAT.MPQ.

**Both sides from one command.** `tools/play-test.sh start GAME [LAUNCHER]` starts the PS3 session
(first: it counts the load) and the PC copy; `PC=0` for the PS3 only. `play-test.sh stop GAME` ends a
false start (the run stays on the PS3, unimported), `play-test.sh check` says whether the PS3 is idle
with the harness and the dropout logger in place, and `play-test.sh collect GAME` pulls the runs and
lists the game's sessions (end, play time, launcher, sound dropouts, the form's answers, imported or
new).

**Pick the launcher.** A game can have several menu entries ([OpenArena](../../gamedb/games/openarena/): `openarena-gl1.desktop`
"OpenArena (GL 1.2)" and `openarena-gl2.desktop` "OpenArena (GL 2.0)"). `LAUNCHER` is an entry's file
name or its Name; the session starts exactly that entry's `Exec` (field codes cut out, no shell), so
the game gets the arguments the menu gives it. The game's played test, `rating/test.toml` in its bundle
([gamedb/README.md](../../gamedb/README.md#ratingtesttoml), read through `playdef.py`), supplies the process,
the play mark, the directories set aside, the environment and the HUD; the recipe's base the recording
settings. The launchers are found as the Walnut Games app finds them
(`launcher.py`): the menu entries the game's packages ship (`dpkg -L`) and any shown entry that runs
one of their programs. Without `LAUNCHER` the session takes the game's only launcher, or the first of
several (shipped entries by file name) and prints the list; an unknown `LAUNCHER` prints the choices
and exits 2. A game with no menu entry runs its test's `command` (else the recipe's). A session takes
no recipe variant: the launchers took their place. `SESSION_DRY=1` shows the launcher and its command
without starting anything.
`bench.txt` records `launcher=` (the Name) and `launcher_file=`; `import-run.py` writes the Name as
`launcher` in `result.toml` (`--launcher NAME` for a run that recorded none). Each launcher is rated
on its own: play every launcher of a game.

`make bench-push` puts the scripts there; the harness needs a `ps3-gpu-tools` with
`ps3-bench.sh session`. `run.sh list` names the games. A game without a menu launcher needs a playable
`command` in its test.toml (OpenArena's and [X-Moto](../../gamedb/games/xmoto/)'s are there); a timedemo or autoplay recipe without one
would run its bench command. The script moves into `ps3-game.slice`
(game mode freezes the terminal) and logs to `~/.cache/ps3-session/`. Nothing else is needed from
the terminal: play, then quit the game from its menu. There is no time limit. Don't use the PS3
for anything else meanwhile, and no SSH: a login is interference for what is measured.

**Marking a screenshot.** To show a glitch (or anything) during play: press **Alt+F12** on the keyboard,
or **Select and Start together** on the gamepad (within 0.3 s). The session takes a full-resolution
screenshot at that moment, the same capture as the timed ones (`shots/mark-<t>s.xwd`, `<t>` the seconds
after the start; bench.txt `shot_mark=<t>s:<file>:<capture ms>`), at least 2 s apart, at most 30 a
session (`BENCH_MARK_MAX`). There is no overlay on the game; a sound is possible by pointing
`SHOT_MARK_SOUND` at a wav file (off by default). A capture costs a stall (it reads video memory), so
the sound dropouts within -0.5 s to +2 s of it are counted as the recorder's, like a timed shot's.
Nothing is grabbed: **the game gets the keys too**, so a game that uses Alt+F12 or Select+Start itself
will see them (rare; the shot is taken anyway). Nothing on Walnut binds Alt+F12 (the Openbox keys, tint2
and the rest were checked on 2026-10-26; Print Screen stays the desktop's own scrot). The marked shots
are the player's evidence: `import-run.py` always publishes them in the game's gallery before the
representative timed ones (four pictures in all, more only when the marks alone exceed it: all of them up
to six, `ps3-mark-<t>s.jpg`), and `review.py` puts them first on the review sheet as "Player's shot"
with a line in REVIEW.md.

**What runs.** The game goes through `ps3-game` (game mode, the VRAM swap on, vsync as shipped, the
desktop's window manager), recorded by `ps3-bench.sh session` with `client.sh` (`BENCH_SESSION=1`):

| Recorded | Where |
|---|---|
| Gallium HUD frame times and fps (GL games) | `hud/`; `window=` is the play, for report.py |
| memory, swap and VRAM samples every 0.5 s; temperatures; dmesg; the pre/post snapshots | `samples`, `temps`, `dmesg.log`, `snap-*.txt` |
| sound: `underruns`, `oal_wedge`, `oal_wait`, `oal_xrun`, `snd_stall`, `snd_restarts`, `sound` (the card at 15 s) | `bench.txt` |
| sound dropouts, measured ([below](#sound-dropouts)): `xrunlog`, `xruns_logged`, `xruns_audible`, `xrun_gap_ms_total`, ... | `bench.txt`, `xruns.tsv`, `xruns.log` |
| a screenshot about every minute (xwd at nice 19; `SESSION_SHOT_EVERY`, at most `SESSION_SHOT_MAX`=40, 8 MB each), and the player's own on Alt+F12 or pad Select+Start (`mark-<t>s`) | `shots/`, `shot=`, `shot_mark=` |
| the game's window and the screen at each screenshot (`geom.py`: xwininfo and xprop from x11-utils, by the game's pid and its children; Display, [GAMEDB.md](../GAMEDB.md#how-a-game-is-rated)), and the X pointer: visible over the window or not (XFixes' cursor image through ctypes, libXfixes comes with Mesa; its theme name); a recipe may log `render_res=WxH` in bench.txt (recorded only) | `shots/geometry.tsv` (`at_s x y w h fullscreen screen_w screen_h by cursor cursor_name`) |
| the input devices (`inputlog.py`, started by client.sh at nice 19, as the player: the pads through logind's uaccess, keyboards and mice with the `input` group; a class it can't read is named in its header and its items stay untested): each device present or added with its class (pad, keyboard, mouse, motion, other), which ones the game or its children opened (`/proc/<pid>/fd` every 2 s, `jsN` counted as its `eventN`), every press at the kernel's timestamp (`key` rows: the level load ends at the play mark), presses and axis moves per class per 10 s. Read-only, never grabs. It records presses and times, never which key, with one exception: the two screenshot chords ([Marking a screenshot](#played-sessions)). For those it holds the state of Alt, F12, Select and Start (nothing else) and writes only a `mark` row with the chord's time, never a code; it also appends the time to `.mark-req`, which client.sh turns into a shot. `BENCH_INPUTLOG=0` leaves it out (and the marking with it) | `input.tsv`, `input.err` |
| the game on fresh defaults (`freshhome.py`, from session.sh): its test's `home` directories (a game without a test.toml: the top directories of its recipe's `BACKUP` files) renamed to `<dir>.walnut-aside-<stamp>` before the game, the player's own renamed back after it; the session's fresh ones to the run directory up to 5 MB, else renamed to `<dir>.walnut-fresh-<stamp>`; never a delete, never a write over anything. The plan is written first (`~/.cache/ps3-session/freshhome/`), so a session cut short is put back at the next session's start, with a warning. `SESSION_FRESH=0` keeps the player's settings | `fresh-home/`; bench.txt `fresh_home`, `fresh_home_new`, `recovered`, `fresh_home_warn` |
| the desktop's return after the quit (session.sh watches `ps3-desktop.slice`'s `cgroup.freeze` once a second, builtins only): seconds from the game's end to the thaw; 0 when game mode never froze it | bench.txt `desktop_back_s`, or `desktop_stuck=1` |
| peak RSS, game output, package versions (and the game's data packages with their edition: `data:` lines, games.sh `bench_data_versions`) | `hwm`, `game.log`, `versions` |
| how it ended | `ended`, `ended_why`, `rc` |
| the player's answers | `session.toml` |

The thermal watchdog and the 80 C limit still stop the game; the interference detector and the
bench screen are off (the player's input is the point); under walnut-rate the watch looks for other programs
instead (above).

`bench.txt` has the usual fields plus `kind=session`, `play_from` (`mark`, `load` or `start`),
`play_start`, `play_seconds`, `vsync=shipped`, `gamemode=1`. The play starts at the test's
`play_mark` (the first gameplay frame), else at its load mark; without either `play_from=start` and
`play_seconds` is the whole run, an upper bound. `ended` is `quit` (exit code 0), `error` (another
code), `crash` (a signal, or a segfault of the game in `dmesg.log`), `oom` (the kernel killed it),
`closed` (SIGTERM or SIGKILL, Ctrl+Alt+Esc), `killed` (the harness stopped it: thermal alert,
temperature limit).

**Settings: none changed.** The game runs on its shipped defaults (freshhome.py, above) and the
player changes no setting; a game that can't be played without changing one goes in the notes.

**The form.** When the game exits and the desktop is back, a Tk dialog (Walnut colours, large type
for the TV, one screen) asks only what the recorder can't measure, one tap each, under a minute:
sound effects heard (yes, partly, no) and music heard (yes, no, no music in this game), both without
a default; then, with defaults, visual glitches (didn't notice any, minor, broken), the gamepad in
the menus (worked, partly, didn't, didn't try), the gamepad in play (seamless, needed setup, didn't
work, didn't try), the keyboard and mouse (worked, something didn't, didn't use), menus and modes
you opened (worked, something didn't), saving and loading (worked, didn't, didn't try); and a notes
box. A pad turned on mid-game and extra pads are never asked (one player, one DualShock 3 that can't
easily be turned off): not tested unless it happens in a session. Save writes `session.toml` (`form_version = 2`,
`sound`, `music`, `glitches`, `pad_menus`, `pad_play`, `keyboard_mouse`, `menus_modes`, `saves_load`,
the derived `controls`, `notes`, `saved`, `form`); Skip or closing the window writes nothing. `form_version = 2` files the session under rules 2.0; a
`session.toml` of the first form (sound, music, controls, notes) imports under 1.0 as before. The
notes are read with the numbers when the session is imported: what didn't work, a glitch in one
level, a sound problem become known issues and the reviewer's `broken:` lines. Needs `python3-tk`
on the PS3 (without it, or without a display, the form asks on the terminal, Enter taking the
default). `SESSION_FORM=0` leaves it out; `python3 -I session-form.py RUN_DIR GAME VARIANT` asks later.

**The review**, by the agent that imports the run, after `make bench-pull`:
`python3 -I tools/gamedb/review.py build/bench/<run>` writes into the run directory `shots-vs-pc.png`
(the PS3 screenshots next to the PC reference where one exists), `review-text.png` (1:1 crops of the
corners and the middle of two screenshots, each with a pixel ruler: ticks every 2 px, 10, 18 and 30 px
marked) and `REVIEW.md`, a fixed questionnaire with every answer `?` (an existing REVIEW.md is kept: the
template goes to `REVIEW.template.md`). The agent looks at the pictures and answers every line, never
by pixel metrics; import-run.py refuses a questionnaire with an answer left `?` or missing:

| Question | Answers |
|---|---|
| `verdict:` | `ok`, `wrong` (needs a defect), `unclear`, then words |
| `stretched:` stretched or squashed, circles and characters out of proportion (bars are fine) | `no`, or `yes: where`; the measured black bars are printed above it as a hint |
| `text_px:` the smallest menu or HUD text, in px at 1080p, off the ruler | `N: where`, or `none` |
| `pointer:` a mouse pointer over the game | `visible` or `hidden`: prefilled with the measurement, confirm or override |
| `garbage:`, `missing:`, `colours:`, `flicker:`, `lighting:`, `softer:` one line per defect category | `no`, or `pc: where` (the PC reference shows it too) or `ps3: where` (PS3/Walnut only); repeat a line for another place |
| `broken:` anything broken on screen or in the notes | `none`, or `<item> <pc\|ps3>: <what>`, a line each |

Optional lines: `check: <item> yes|partly|no|na` for an item the reviewer could tell (`online`), and
`defect: <category> <pc|ps3>: <what>`. The items are `pad_play`, `pad_setup`, `pad_menus`,
`pad_hotplug`, `pad_players`, `no_keyboard`, `keyboard_mouse`, `menus_modes`, `saves_load`, `online`
([GAMEDB.md](../GAMEDB.md#how-a-game-is-rated)).

**Collect** with `make bench-pull` (the screenshots become PNGs); the run directory is
`/var/tmp/ps3-bench/ps3-bench-<stamp>-session-GAME-VARIANT/`, and `tools/gamedb/import-run.py` reads it.
A tester's session comes as a pull request instead (below), whose folder written out gives the same run directory.

**A submission** is one folder, `submissions/<game>/<id>/` (`<id>`: the session's date and six random letters or
digits, `2026-10-30-k3f9q2`, kept in the run's `walnut-rate.log` so the same run always gets the same folder),
added by a pull request to nanobyte-dev/walnut-linux that touches nothing else (the user, 2026-10-30: GitHub
rather than a receiver of ours, which would have been a security problem and a source of false reports). Plain
files a reviewer can read on GitHub, no tar: the run directory as import-run.py reads it (bench.txt, versions,
cmd, result, samples, temps, out.log, game.log, dmesg.log, input.tsv, input.err, xruns.*, the snapshots, the X
log, shots/geometry.tsv, hud/, fresh-home/'s small text files), session.toml (the form), `clean-check.txt`,
`watch.log`, `processes-check.txt`, the screenshots as JPEG (`shots/<name>.jpg` at evidence.py's quality, full size,
made smaller until they fit 15 MB together), and `submitter.toml` (`nickname`, empty for "a tester"; `publish =
true`, the tester's yes; walnut-rate's version, when, the run, the game, the id; no contact: a pull request is
public). Every text file is scrubbed on the PS3 before it is written, with `tools/gamedb/evidence.py`'s own
scrub (packaged as `/usr/lib/walnut-rate/evidence.py`) fed the console's identity: the player's login and full
name, the host name, every address `ip addr` lists, plus the generic MAC, LAN and `/home/<user>` patterns; a name
that is a word of the logs themselves (bench.txt's keys, package names, `walnut`, `ps3`, `game`) is left as it is
and said so. In fresh-home/, the games' own settings, a saved online login is blanked (SuperTuxKart's token, online
name and user number, a private server's password; BZFlag's password and callsign; the name Luanti and Quake engines
log in with), and a console's typed history and a world's logins (`auth.txt`) are left out (evidence.py
`fresh_scrub`); the submission check refuses a folder where one is left. What the scrub left (evidence.py's leftovers) stops it, and so does the submission check below,
which walnut-rate runs on the folder it made (`/usr/lib/walnut-rate/submission_check.py`). The file list with
sizes comes first, then the question; the tester is told that the files are public on GitHub, kept there even
after the pull request is closed, with their GitHub account name on it. The raw files of our own sessions stay
in the private repository; a tester's are public in their pull request by their choice.

**Sending it in.** The console never talks to GitHub (Debian has no ppc64 build of gh, and the PS3 needs no
GitHub login). The documented path runs on a PC, in a clone of the tester's fork: `tools/gamedb/rate fetch [RUN]
[--nick NAME] [--noreply ADDRESS] [--host USER@ADDRESS]` asks first whether the game is over (it connects only on
a yes: a login during play spoils the session), then shows the consent and asks for it and a nickname, and runs
`walnut-rate export RUN DIR --nick ... --publish yes --yes --from-pc` on the PS3 into a fresh `mktemp -d`, so the
scrub uses the PS3's own user name, host name and addresses. Every argument sent over SSH is `shlex.quote`d into a
fixed script that `sh -s` reads. The login hands nothing of the PC's to the console, whatever the tester's SSH
settings say (`-a -x`, `ClearAllForwardings`, no tunnel or local command), offers only the key given
(`IdentitiesOnly`), trusts only the host key in `build/ps3_known_hosts` (no system-wide file, no
`KnownHostsCommand`, never updated from what the console offers), and what the console prints is shown with its
control characters written out. The folder comes back as a tar stream that `rate` unpacks itself into a new, empty
directory under `build/tmp/`: only plain files and folders, all under one `submissions/<game>/<id>/`, none outside
it, never a link, at most submission_check.py's file count and sizes. `submission_check.py folder` checks it before
anything else reads it; then `rate` scrubs this PC's own names (its user, full name, host name and addresses, and
the PS3's user and address as the PC knows them) out of the text files and checks again. A folder without
session.toml (the form wasn't saved on the TV) gets the form on the PC (`tools/gamedb/author session DIR`). The
commit goes on a new branch `session-<game>-<id>`, made from upstream's or origin's `main` in a temporary `git
worktree` (the tester's own checkout, index and branch stay as they are; git's hooks run as for any commit), as
`LOGIN <noreply address>` (`--noreply`, or the address typed at the question) or, after showing them and a yes, git's
`user.name` and `user.email`. That identity is set outright for author and committer (git's `author.*` and
`committer.*` settings and `GIT_AUTHOR_*`/`GIT_COMMITTER_*` in the environment can't change it), the time in UTC,
and read back from the commit before the branch is made. The PC-side scrub runs again after a form answered on the
PC. The fetched folder never gets a folder the console names without a file in it, nor a name git reads as its
own (`.gitattributes`, `.gitignore`...): the check refuses those anywhere in a submission. `rate` never pushes: it prints `git push <fork remote> <branch>` and what the two checks
on the pull request mean. It needs only Python 3.11, git, ssh and the key (docs/DEV-SETUP.md), never passwordless
sudo. Without git, `walnut-rate export RUN DIR` writes `DIR/submissions/<game>/<id>/` to a USB stick and prints the
steps for a web browser: a fork of nanobyte-dev/walnut-linux, "Add file -> Upload files" with the stick's
`submissions` folder dragged onto it (the folders are kept; at most 100 files at once, a session has about 20), a
new branch and the pull request. The help page ([website/gamedb/content/help.md](../../website/gamedb/content/help.md))
is the tester's guide to both.

**The check** (`tools/gamedb/submission_check.py`, stdlib): `.github/workflows/validate-submission.yml` runs it on
every pull request that touches `submissions/` (`pull_request`, never `pull_request_target`: no secrets, contents
read). The checker comes from the base branch (a sparse checkout of tools/gamedb); the pull request's merge commit
is fetched into an empty git directory (`refs/pull/N/merge`, depth 2, blobs only as read) and read as data from
git's object store: nothing of it is checked out or run, `python3 -I`. Refused: any change outside one
`submissions/<game>/<id>/` (a second folder, a second game, another file, a change to an existing one), a game
without a played test, links, submodules and executable files, a name the export doesn't write, a file over 20 MB,
the screenshots over 15 MB, the folder over 40 MB, a `.jpg` that isn't a JPEG, NUL in a text file, a submitter.toml
that isn't well formed or lacks `publish = true`, a bench.txt that isn't a played session of the folder's game,
and what the scrub should have taken out: home paths, MAC and LAN addresses, a host or user name where the logs
carry one (Xorg's `Current Operating System: Linux NAME`, uname's `Linux NAME 6.12`, `user@host:`). It comments and
labels nothing: it passes or fails. A first-time contributor's run waits for "Approve and run" on GitHub.

**Reviewing one** on the PC, `tools/gamedb/submissions.py` (gh logged in as the maintainer): `list` shows the open
pull requests that add a submission (author, game and id, files, what the check said); `show PR` fetches the merge
commit the same way into `build/tmp/submissions/pr-<N>/git`, runs the same check, and writes the checked files out
as the run directory `build/tmp/submissions/pr-<N>/<run>/` (once per head commit: a review made there stays until
the pull request changes). Then the review as for ours: the PC reference if the game has none (`make bench-ref`),
`tools/gamedb/review.py` on that run and its questions answered by looking. `accept PR [--yes] [--session NAME]
[--launcher NAME]` fetches and checks again (refused when it changed since show), runs import-run.py with `source =
"submitted"` and the nickname as `tester` (raw/import.toml keeps both and `submission =
"nanobyte-dev/walnut-linux#N submissions/<game>/<id>"`, so reimport.py derives the same record), commits that session
folder alone with the pull request's number in the message, then asks before commenting on the pull request and
closing it (`--yes`: without asking). It is never merged: the bundle's raw files don't go into main. `reject PR
"reason" [--yes]` comments the reason and closes it, asked first. An accepted session counts like ours (catalog.py
`SUBMITTED_COUNTS`) and its page says who played it ("Played by" the nickname, or "a tester").

**What is kept.** build/bench is ephemeral; the import keeps the session's evidence in gamedb
(`rating/sessions/<run>/`, [gamedb/README.md](../../gamedb/README.md#gamesrating)), enough to derive the
record again without the run (`tools/gamedb/reimport.py`): every screenshot (`shots/`, JPEG at 800x450,
the timed ones and the player's marks; the gallery is the four the record lists), the PC reference the
sheet had (`shots/pc/`), the form as the player saved it (`form.toml`, the run's session.toml), the review
as written (`review.md`), and in `raw/` the harness's files: the frame times (`hud/`), `bench.txt`,
`versions`, `samples`, `result`, `temps`, `out.log` and `game.log`, `dmesg.log` (the run's part only),
`input.tsv`, `xruns.tsv`, `xruns.log`, the memory snapshots, the X log, `shots/geometry.tsv`, and the game's
fresh settings (`fresh-home/`, text files up to 64 KB). raw/ is scrubbed (home directories, MAC and LAN
addresses, the console's and this PC's user and host names) and each file xz-compressed; it stays in the
private repository (the public copy strips it). Left out: the sheets (`shots-vs-pc.png`, `review-text.png`,
made again by review.py), `pgid`, and the fresh settings' binary or large files (raw/import.toml names
them). It costs about 0.35 MB of Git LFS a session beyond the gallery (the first 25 sessions, 2026-10-26:
5.8 MB of screenshots and 2.5 MB of raw/), and the record can always be derived again from it.

### Scripted runs

The benchmark harness (demos, recipes, `make bench-*`) measures game and GPU-driver optimizations: A/B runs
in the same boot, regressions, profiling. Its runs, and any unattended soak, are not played sessions and never feed
a rating (no hours, no checklist answers, no frame-rate numbers): a rating comes only from someone playing on
a PS3 ([GAMEDB.md](../GAMEDB.md)). Their captures may serve the reviewer as reference material.

## Sound dropouts

Every harness run (benchmarks and played sessions) measures the moments the game's sound output
ran dry. Counting ALSA's "underrun occurred" lines told nothing about what was heard: an [X-Moto](../../gamedb/games/xmoto/)
session counted 92 in six minutes while the player heard clean sound and music. What decides it is
how long the output stayed dry (a couple of ms is inaudible, tens of ms is a click or a chop) and
whether sound was playing around it.

**How sound flows on Walnut.** No sound server: PulseAudio was removed for memory, and PipeWire
isn't running (SDL tries its PipeWire backend first, hence the `pw.conf ... client.conf` lines in
`game.log`, then falls back to ALSA). Games reach ALSA through SDL or OpenAL Soft, both of which load
`libasound.so.2` with `dlopen` and fetch every function with `dlsym` on that handle, so an
`LD_PRELOAD` of `snd_pcm_*` never sees their calls (and interposing `dlsym` itself breaks the
`RTLD_NEXT`/`RTLD_DEFAULT` lookups of every other library, which glibc resolves by the caller). They open
`default`, which alsa-lib's `PS3.conf` makes `plug` -> `softvol` -> `dmix:CARD=PS3,FORMAT=S16` at
48 kHz -> `snd_ps3`. dmix keeps the card running with its stop threshold at the boundary, so the
card itself never underruns: the underruns are the game's own dmix client running dry, which is
why the kernel's `xrun_debug` can't see them.

**The measurement.** `ps3-xrunlog.so` (ps3-gpu-tools, `/usr/lib/ps3/lib`) is an ALSA filter plugin
(extplug) put in front of `default` for the game only. `client.sh` gives the game
`ALSA_CONFIG_PATH=/usr/share/alsa/alsa.conf:/usr/lib/ps3/lib/ps3-xrunlog.conf` and
`PS3_XRUNLOG=$D/xruns.log`; the conf's hook runs after alsa.conf's own loader (conf.d, asound.conf,
the user's `~/.asoundrc`), renames whatever `pcm.default` they made to `pcm.ps3xrun_orig` and puts the
plugin in front of it. No file of the user's is written or read differently. The plugin copies the
samples through unchanged with no buffer of its own, so the game's buffer, periods and timing stay
the slave's; per chunk it reads the queued frames (`snd_pcm_delay`) to know when the written sound
runs out, and keeps the loudness of the last 20 ms written. A dropout starts when the stream is
prepared again after frames were written (SDL's recover, OpenAL's silent one, or a restart of the
stream, which sounds the same), or when a chunk arrives after the queue already ran out without an
xrun. It ends when the restarted stream runs. `xruns.log` gets a line each: the dry moment
(`CLOCK_MONOTONIC` and `CLOCK_REALTIME`), `gap_ms`, `before_db` and `after_db` (RMS of the 20 ms written
before and after, dB relative to full scale; `-inf` digital silence, `nan` unknown), `via`, `resumed`.
The cost is one copy and one delay query per chunk.

**Audible.** `xruns.py` (run by `client.sh` at the end) applies the rule: a gap of 20 ms or more
with either side at -50 dBFS or louder (when neither side's loudness is known, the gap alone). It
writes `bench.txt`'s `xrunlog=on` (or `unused`: the game never played through `default`),
`xruns_logged`, `xruns_audible`, `xrun_gap_ms_total`, `xrun_gap_ms_max`, `xrun_audible_ms`, `xrun_rule`,
and `xruns.tsv`, one row per dropout (`at_s` after the run's `t0`, gap, loudness, audible). `xrunlog=off`:
`XRUNLOG=0` (an ENVS token, `BENCH_XRUNLOG=0`); `missing`: the plugin isn't installed. The old counts
(`underruns`, `oal_xrun`) stay for comparison. `import-run.py` scores the sound's cleanliness from
`xruns_audible` plus OpenAL's waits a minute when `xrunlog=on` ([GAMEDB.md](../GAMEDB.md)).

**Check it on the PS3.** `ps3-xrun-test` (ps3-gpu-tools) plays a quiet tone (-40 dBFS) through
`default` with the harness's setup and stops writing on purpose: after the queue runs out plus 10,
40 and 150 ms, and 60 ms with silence on both sides. It prints what the log says next to what it made
and exits 0 when every gap came out within max(6 ms, 20%) with the right loudness. `-m` writes as
OpenAL does (mmap, silent recover), the default as SDL does. On the PC, `selftest.py` runs it
against a pretend card (`packages/walnut/tools/ps3-gpu-tools/tests/xrun-pacer.c`) that plays nothing.

## Screenshots

The picture check is a screenshot sheet. The PS3
captures its own screen during a run, the PC runs the same recipe and captures its own at the same
point of the game, and a sheet puts the two side by side. The judge is a person or an agent looking at
the sheet: missing textures, a dark or flat 3D view, text that isn't drawn, wrong colours. It is not a
pixel comparison: the two runs are at different moments (the PS3 loads about 10x slower, physics and
AI aren't deterministic), so only a black or one-colour screen is flagged by itself. Menus and title
screens (`SHOT_STATIC=1`, the recipes' `menu` variants) are the place where a closer look is fair.

**On the PS3.** client.sh runs `xwd -root` (x11-apps, installed) at nice 19 and the idle I/O class, as
a background job, at each shot point. `SHOTS` (run.sh, an ENVS token too) is a list of whole seconds,
`auto` (the recipe's `SHOT_POINTS`, default `30 90`) or `off`; smoke runs take `auto`, bench and suite
runs none unless `SHOTS` is given. The points count from a game state, not from the start:

- `SHOT_FROM=load` (default): the load's end as the window has it (`LOAD_MARK`, `LOAD_RE`, else the
  HUD's first frame; for many smoke recipes the first frame is a loading screen, so they name a line);
- `SHOT_RE=regex`: the first game output line matching it ([Warzone 2100](../../gamedb/games/warzone2100/): `Started writing replay file`,
  the match's start);
- `SHOT_FROM=mark`: when the recipe's `during()` calls `shot_mark`, after its keys ([Endless Sky](../../gamedb/games/endless-sky/)'s
  flight, [SuperTux](../../gamedb/games/supertux/), [OpenTyrian](../../gamedb/games/opentyrian/), UQM, [ScummVM](../../gamedb/games/scummvm/), Crawl, [Simutrans](../../gamedb/games/simutrans/)); a variant whose `during()` ends without
  it (no keys) falls back to the load's end (`shot_ref=load-nomark`);
- `SHOT_FROM=start`: the client's start.

A raw capture is 8.3 MB at 1920x1080. It goes to `/var/tmp/ps3-bench/.shots-<run>` on the disk while
the run directory is in `/dev/shm` (RAM is scarce), and run.sh moves it into the run's `shots/`
afterwards. bench.txt gets `shots=`, `shot_ref=<from>:<s after t0>`, per shot
`shot=<p>s:shots/shot-<p>s.xwd:<ms>` (the capture's wall time) and `shot_t=<p>s:<s after t0>:<n0>:<n1>`
(the HUD frame-time file's line counts before and after the capture: the frames it touched), and
`shot_skipped=` for points the run never reached. The capture is client.sh's child with `BENCH_DIR` in
its environment, so the interference detector counts it as the run's own.

**What a capture costs** is not measured yet (docs/TESTS.md, Next). `xwd -root` makes the X server copy
the whole front buffer out of VRAM, and that is Xorg's time, not the nice'd xwd's. Until it is known,
a bench run with `SHOTS` and a capture inside the window is tagged `@shot` (report.py) and kept apart
from plain runs; report.py's `shot_n`, `shot_ms`, `shot_win`, `shot_frame` columns and
`python3 bench/analysis/shots.py cost <run dir>` (the capture's wall time, the frames it touched, the longest of them
against the 120 frames before) give the numbers.

**On the PC.** `make bench-ref GAME=warzone2100 [VARIANT=base] [SHOTS="30 90"]` (`tools/bench-ref.sh`)
runs the recipe through the same client.sh in an amd64 container (`build-containers/Dockerfile.benchref`, Debian
sid from the PS3's snapshot) under Xvfb 1920x1080, with llvmpipe forced to the RSX's GL 2.1 and GLSL
1.20 (`MESA_GL_VERSION_OVERRIDE=2.1`, `MESA_GLSL_VERSION_OVERRIDE=120`; the extension list is
llvmpipe's own), no sound device, and the same shot points after the same game state. The recipe says
where the game comes from: `REF_PKGS` (Debian packages, for the games we take from Debian: [OpenArena](../../gamedb/games/openarena/),
[SuperTuxKart](../../gamedb/games/supertuxkart/)) or `REF_IMAGE` (a local image with our amd64 build of a game we patch: Warzone 2100's
`wz-amd64-view`); `REF_ENV` adds NAME=VALUE for the PC run. Output: `build/bench-ref/<game>-<variant>/`
(the run directory) and `build/bench-ref/<game>-<variant>-<s>s.png`; an older reference moves to
`build/bench-ref/old/` first. The container is `shot-ref-<game>-<pid>`, removed at the end.

**The sheet.** `make bench-pull` leaves out captures it already has as PNGs, converts the new `.xwd`
files to PNG (the `.xwd` is removed once the PNG reads back at the same size) and runs `shots.py post`:
each run with screenshots gets `<run>/shots-vs-pc.png`, one row per shot point, PS3 left and PC right
(800x450 each, 1608 px wide), labelled with the game, variant, shot point, capture time and both
sides' builds (Mesa, the game, the kernel), and a `shotsheet:` line in its `result` (the sheet, the
reference it compares against, `PS3 BLACK at 30s` when a side is black or one colour). Without a
reference the PC side says so and names the `bench-ref` command. `make bench-shots` remakes the sheets
whose shots or reference changed and lists the ones without a `REVIEW.md`: the reviewer writes that
file next to the sheet, first line `verdict: ok|wrong|unclear [words]`, and report.py shows it as
`review=`.

## The results

Every batch of runs becomes records in gamedb: the batch in `gamedb/benchmarks/batches.toml` (its title,
date, runs, stack, observations), each game's numbers in `gamedb/games/<id>/benchmark/results/<batch>.toml`
(a value is the median over the batch's runs of that game-variant).
[gamedb/benchmarks/README.md](../../gamedb/benchmarks/README.md) explains every metric and the caveats
(batches 1-10 had nothing on screen; times in observations are UTC, the PS3's local time is UTC+3;
perf-recording batches are slower). To add a batch:

    make bench-pull
    python3 bench/analysis/matrix.py "Mesa ps3.290 + ps3rsx 0.249" --name 2026-10-27-mesa-290 \
        --obs "what the batch shows" build/bench/ps3-bench-20261027T*-armagetronad-*

`--replace` drops the batch's old values first; `--hud GAME[,GAME]` takes the HUD median as the fps
value. Then fix the observations in batches.toml (plain sentences with names and numbers, caveats, the
commit or version the batch proves) and commit `gamedb/benchmarks/batches.toml` and the new
`gamedb/games/*/benchmark/results/` files. `make bench-matrix` writes the CSV matrices (one per metric,
a row per batch, a column per game-variant) into build/bench-matrix/ for a spreadsheet. docs/TESTS.md
names the results commit of every batch.

## Adding a game

Every game went through the same steps:

1. **Get it**: a Debian main package (the PS3 installs it from live debian-ports), our package (a
   debsrc directory like `packages/patched/graphics/mesa/`: `make <pkg>-work`, `-patches`, `-deb`), or a
   data deb. Recommends are never installed (the image's apt config skips them), so every package a
   game needs goes into its Depends by name.
2. **Before the session**: the packages built, `make deploy` (a Debian package one of ours newly
   depends on is installed from Debian first), `make bench-push`, `df /` on the PS3.
3. **Smoke**: `run.sh smoke <game> [variant]` (VRAM swap off, the first launch of anything that might
   wedge the GPU). Check the picture, the sound state in bench.txt and the errors run.sh prints. Each
   recipe's setup writes the game's config first: 1920x1080 fullscreen, first-run dialogs off. Record
   the first failure only, in one class: GL version or extension refused, shader compile or link,
   validator reject, graph exception, out of memory, wrong colours (big-endian). Silent failures
   count: grep stderr for `nouveau`, watch for a sudden slowdown.
4. **Fix**: a driver bug as a Mesa patch or in ps3rsx (new validator rejects and graph exceptions go
   into [RSX.md](../RSX.md) with a reproducer in `packages/walnut/tools/ps3-gpu-tools/mesa-tests`), a game bug in the game's
   own debsrc package. Then smoke again.
5. **Bench**: a recipe and its asset, then `run.sh bench <game> base 3` as the baseline.
6. **Done** when the picture and sound are right, no kernel errors, the recipe gives numbers, the
   baseline is in the matrices, and the light games reach about 60 fps at 1920x1080 (the user,
   2026-10-17: "aim is 60 or close to"). Correct but slow is "runs, needs performance work": a perf
   profile of the game process says where the time goes before any fix.

Then the game joins the suite once it runs with its sound: `suite = "free"` (or `"licensed"`) in its
gamedb `build.toml`. That installs nothing: players install games from Walnut Games.

## Packages

No game metapackages since 2026-10-28 (docs/PACKAGING.md "No game metapackages"): `ps3-games`,
`ps3-games-free` and `ps3-games-licensed` are built no more, and a fresh image has no games. The
`ps3-games` source (`packages/walnut/system/ps3-games/`) builds `ps3-games-integration`: our launchers, the
games' config files, diversions and the migrate-home list (each game's `desktop/`). On the dev PS3 a game
deploys by name, e.g. `make game-deploy GAME=supertuxkart`; licensed data comes from the licensed suite
one package at a time, for personal use only.

## Disk and download

Sizes computed on 2026-10-16 against the image of that day ([OpenArena](../../gamedb/games/openarena/) and [ClassiCube](../../gamedb/games/classicube/) in it),
before anything ran:

| Set | New packages | Download | Installed |
|---|---|---|---|
| The suite without [SuperTuxKart](../../gamedb/games/supertuxkart/) | 56 | 298 MB | 649 MB |
| SuperTuxKart (its data 752 MB, Noto fonts) | +12 | +678 MB | +839 MB |
| The whole suite | 67 | 976 MB | 1.49 GB |
| Reserves (ETR, Armagetron, [SuperTux](../../gamedb/games/supertux/), [Teeworlds](../../gamedb/games/teeworlds/)) | 44 | 228 MB | 377 MB |

The biggest items: supertuxkart-data 752 MB, cube2-data 260 MB, neverball data 108 MB (Neverputt
26 MB more), xmoto-data 62 MB, freedoom 57 MB. The first smoke set was about 1.5 GB to download and
2 GB installed (TORCS and [Red Eclipse](../../gamedb/games/redeclipse/)'s data 1.5 GB of it); Nexuiz Classic about 800 MB.

## Stage 0: how the suite started

On 2026-10-16 the runner replaced `gamedb/games/openarena/benchmark/legacy/step0.sh`: `run.sh`, `client.sh`, `report.py`
(from step0-report.py), recipes and assets; config backups on disk, ALSA underrun counting, a 90 s
cap at the time. The first two recipes were OpenArena (tc0, tc1, gl2min, gl2) and [ClassiCube](../../gamedb/games/classicube/) (a
saved map, 60 s, HUD fps; later the ccbench timedemo). Games ran directly, with `GAMEMODE=1` as a
variant, because game mode changes memory and timing. It was accepted when both recipes gave
numbers with the picture on screen; matching step 0 was dropped as a criterion because step 0 ran
with nothing on screen. Two display bugs had to go first, both found because the screen stayed
black: SDL's fullscreen window needs a window manager (client.sh starts a bare Openbox, fa723f9), and
ps3rsx muted the video for every X started after another had quit (a1f1b91). Validation on ps3rsx
0.219, Mesa 26.2.4-1+ps3.186, libspeq0 0.210:

| Recipe | Runs | Load | fps | HUD median / p10 | Peak RSS | Peak VRAM |
|---|---|---|---|---|---|---|
| openarena tc1 | 3 | 10.8 s [10.6-11.9] | 42.2 [40.9-46.4] | 47 / 6-28 | 83 MB | 37-40 MB |
| classicube (60 s, saved map) | 2 | | | 50.5 / 44 | 51 MB | 61 MB |

Older versions and the dated history: [archive/GAME-SUITE.md](../archive/GAME-SUITE.md) ("Design:
bench/", "Per game"), [archive/GAME-PLAN.md](../archive/GAME-PLAN.md) ("Stage 0", "Every stage
has the same shape", "Sessions").

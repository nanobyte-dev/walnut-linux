# The docs

Everything we know about running Linux on our PS3, sorted by how sure it is: measured facts at the
top level, research (read or reasoned, not measured on our console) in `research/`, untried ideas
in `backlog/`, games in `games/`, and the superseded originals in `archive/`. Start with
[PLAN.md](PLAN.md) for where things stand, then [games/README.md](games/README.md) for how each
game plays. The project's rules, safety rules first, are in [RULES.md](RULES.md); the repo
layout and the build commands are in [LAYOUT.md](LAYOUT.md). The words and IDs used everywhere are
in the [glossary](GLOSSARY.md).

New to the project? [start/](start/README.md) walks you through it one task at a time: installing
Walnut, reporting a problem, setting up a PC and a PS3 for development, changing a package,
testing a change, adding a game, and how changes are reviewed and published.

## How these docs are written

These rules hold for every page outside `archive/` and `log/`, which are history and stay as they
were written. When you change a page, bring the part you touch up to them.

- **A reference page says how things are now.** When something changes, rewrite the passage to
  the new state instead of adding a dated note under it. Anything dated (a test that ran, a
  decision on a given day, what a measurement showed then) goes to the log: the test history in
  `log/tests/`, a game's story in its GameDB bundle's `investigations/`, and the reasons for a
  change in its commit message. Research notes and one-time reports are studies of one day, and the
  index below says when each was done.
- **A long reference page starts with a summary.** Under the title, at most ten lines say what the
  page covers and its main facts or steps, so you can tell whether to read on. Under the summary, a
  `Last updated:` line gives the date of the last change to what the page says. A commit that only
  rewrites links or wording doesn't move it; checking the page against the code and finding it
  still right does.
- **Full sentences**, not notes or shorthand. A reader new to the project should not have to
  guess what a fragment means.
- **Every ID is explained** where it first appears on a page, or is in the
  [glossary](GLOSSARY.md): a patch number (local/0009), a plan item (PLAN 2.6), a decision (D3),
  a batch name. When you add a term that more than one page uses, add it to the glossary too.
- **Short table cells.** No cell over about 300 characters; longer text becomes a paragraph or a
  list under the table.
- **Commands in code blocks**, complete enough to copy and run.
- **"The maintainer"** is the person who runs the project. "The user" means whoever uses Walnut.

## The rules, the plan and the test log

| Doc | What it is for |
|---|---|
| [RULES.md](RULES.md) | The rules everyone follows, each with its reason: PS3 safety, measuring, packaging, design, commits and the repository |
| [AGENTS.md](../AGENTS.md) | What an AI agent working here follows on top of RULES.md: git, the shell, the PS3, security review |
| [PLAN.md](PLAN.md) | The goal, where we are, the maintainer's open decisions (D1-D14) and the five stages of work with their item numbers |
| [TESTS.md](TESTS.md) | The queue of PS3 tests still to run, and what each needs |
| [log/](log/README.md) | The test log: every batch that ran on the PS3, one file per month, with its verdict and results commit |
| [GLOSSARY.md](GLOSSARY.md) | The terms and IDs used across the docs |
| [AB-TESTING.md](AB-TESTING.md) | How to A/B a driver or Mesa change on the PS3: the two arms, the same-boot A B B A batch, reading abba-report.py's verdict, what counts as a regression |
| [VALIDATION.md](VALIDATION.md) | The stability patches: the fix ladder (each fix one rung at a time, the tests at every rung; host, then the PS3's Mesa and kernel sessions) and the safety steps of every session |

## Measured facts (top level)

| Doc | What it is for |
|---|---|
| [CONSOLE.md](CONSOLE.md) | Our console (model, firmware, disks, webcam), how a session runs and its gotchas, the backups we hold, recovery, the kernel's OS-area write |
| [RSX.md](RSX.md) | What the GPU does when driven from Linux: contexts, fences, copy speeds, what wedges it |
| [DRIVER.md](DRIVER.md) | How ps3rsx and our Mesa patches are built: validator, context switch, KMS, GART, VRAM swap |
| [MESA-METHODS.md](MESA-METHODS.md) | Audit of every method Mesa nv30 sends against what the RSX knows; the validator's allowlist came from it |
| [RSX-PROGRAMS.md](RSX-PROGRAMS.md) | The FIFO words of the first triangle and textured quad, with their derivations |
| [STALLS.md](STALLS.md) | Why frames stall: the stall recorder, the lost-decrementer bug and its fix, game prefetch, the interference detector |
| [PROFILING.md](PROFILING.md) | CPU and memory profiles of the games (`PERF=1`, `MEM=1`, `PERF_LOAD=1`), start-up profiles, shader caches, load-time decoders and linking (zlib-ng, libpng, libjpeg-turbo, ld.so) |
| [HOTPATHS.md](HOTPATHS.md) | The graphics stack's CPU hot paths ranked across the games, and the Mesa/ps3rsx patches that came from them |
| [MEMORY.md](MEMORY.md) | The console's RAM budget, where each game's memory goes, the cuts made and measured |
| [KERNEL-MEMORY.md](KERNEL-MEMORY.md) | What the kernel's RAM is, the release kernel's config cuts, ps3fb's console frame (local/0043) |
| [SPU.md](SPU.md) | libspeq and what runs on the SPEs: texture compression, fluidsynth, skinning |
| [SPU-AUDIO.md](SPU-AUDIO.md) | Sound on the SPEs: fluidsynth's voice DSP, why OpenAL Soft's mixer stayed on the PPE, and the PPE side made cheaper (OpenAL, Vorbis, fluidsynth's effects) |
| [SPU-GCC.md](SPU-GCC.md) | Our port of GCC's SPU backend to GCC 16.2 |
| [THERMAL.md](THERMAL.md) | Temperatures through the System Manager, the fan policy driver, the PS3 checks still to run |
| [DESKTOP.md](DESKTOP.md) | The Openbox desktop and game mode |
| [GAMEOS-HDD.md](GAMEOS-HDD.md) | GameOS's disk read-only from Linux, the SSD disk image (Phase A and B), the kernel write guard (local/0045) |
| [OTHEROS-PATCHES.md](OTHEROS-PATCHES.md) | Survey of PS3 kernel patches outside our tree: what we carry, what we ported, the maintainer's decisions |
| [PACKAGING.md](PACKAGING.md) | The base system and toolchain, how our software becomes Debian packages, the apt repository, deploys |
| [GAMEDB.md](GAMEDB.md) | Walnut Games: the games database (walnut.nanobyte.dev/gamedb/) and the launcher app, how games are tested, scored and given medals |
| [PACKAGING.md#game-data](PACKAGING.md#game-data) | Game data import: `walnut-data import`, the app's "Add game files...", the helper and its manifest (the app side in [GAMEDB.md](GAMEDB.md), the `[data_setup]` keys in [gamedb/README.md](../gamedb/README.md)) |
| [REVIEWING.md](REVIEWING.md) | How a maintainer reviews a pull request on GitHub: the diff, CI, a stranger's code, proof on a PS3, the repository's rules |
| [GAMEDB-REVIEW.md](GAMEDB-REVIEW.md) | The maintainer's guide to reviewing a GameDB session: what to look at, when to accept, scores and medals, taking a session down |
| [SECURITY-REVIEW.md](SECURITY-REVIEW.md) | The checklist a reviewer uses for a change to the kernel, drivers, Mesa, root code, installer, CI or the server (generic; findings about open holes stay private) |
| [CONTRIBUTING](../CONTRIBUTING.md), [SECURITY](../SECURITY.md), [CODE_OF_CONDUCT](../CODE_OF_CONDUCT.md) | How to send a change or a GameDB session and the terms, how to report a vulnerability privately, and the Contributor Covenant |
| [WALNUT-SERVER.md](WALNUT-SERVER.md) | walnut.nanobyte.dev's containers, and why concurrent uploads, publishes and ccache writes can't break anything |
| [release/ALPHA.md](release/ALPHA.md) | Walnut 0.1-alpha, the first public release: plan, milestones M0-M9, the review's blockers, cuts, verification |
| [release/TESTING-0.1.md](release/TESTING-0.1.md) | Testing the nightlies before 0.1.0: feedback from the PS3 and what was done about each |
| [BEFORE-YOU-START.md](BEFORE-YOU-START.md) | Getting a PS3 ready for Walnut: model and firmware check, the flash backup and its check, CFW and OtherOS++ (guides linked, nothing hosted), the Petitboot file and its checksum, webMAN's FTP and fan settings, switching between GameOS and Walnut, what to have |
| [INSTALL.md](INSTALL.md) | Installing Walnut on a PS3 for players: the risks, the short list of what to have first (linking BEFORE-YOU-START.md), the internal disk image or a USB disk, the first-boot wizard, first steps with the pad and Walnut Games, updates, returning to GameOS, recovery and uninstalling |
| [DEV-SETUP.md](DEV-SETUP.md) | Connecting a PC to a PS3 for development, by hand: SSH, the key, the host key, passwordless sudo (what each grants and how to undo it), the optional walnut-dev package, tools/ps3 doctor |
| [IMAGE-DIFF.md](IMAGE-DIFF.md) | A one-time report (2026-10-16): a fresh image compared with the live PS3, and what a reimage would have lost |

## Games

| Doc | What it is for |
|---|---|
| [games/README.md](games/README.md) | Every suite game at a glance (generated from the summary batch); how to read the numbers; what holds for every game; the driver and library bugs the games found (generated from their investigations) |
| [games/SUITE.md](games/SUITE.md) | How the benchmark suite runs: `bench/`, recipes, the protocol, the results |
| [games/LOG-FINDINGS.md](games/LOG-FINDINGS.md) | What the game logs say: the errors and warnings that hold across games, ranked, with causes and fixes; `bench/analysis/logscan.py` |
| [gamedb/README.md](../gamedb/README.md) | GameDB, the games database: everything about one game lives in its bundle; the schema of every file there, the tools that read it, what is generated from it, and how a game appears outside it (a generated block, a `gamedb:` reference or link, frozen history) |
| [gamedb/games/](../gamedb/games/) | Each game's own notes, in its GameDB bundle: `technical.md` (packages and patches, settings, how it performs, known problems, what was tried; [the site's technical pages](https://walnut.nanobyte.dev/gamedb/technical/) for the published games), `investigations/` (the dated stories: bugs found and fixed, measurement campaigns), `todo.toml` (its open work: sessions, benchmarks, packaging, fixes) |
| [gamedb/engines/](../gamedb/engines/) | The shared engines ([Cube 2](../gamedb/engines/cube2/), [ioquake3](../gamedb/engines/ioquake3/), [DarkPlaces](../gamedb/engines/darkplaces/)): the same, for an engine several games run on |
| [gamedb/benchmarks/README.md](../gamedb/benchmarks/README.md) | The benchmark results as records: every batch once in `batches.toml`, each game's numbers in its bundle, cited as `gamedb:batch/<name>` |

## Backlog: what we haven't tried

| Doc | What it is for |
|---|---|
| [backlog/README.md](backlog/README.md) | Everything untried or built but unmeasured, ranked in one list; what was rejected and why |
| [backlog/graphics.md](backlog/graphics.md) | Mesa, ps3rsx, GPU features, game-side batching, RSX probes |
| [backlog/memory.md](backlog/memory.md) | RAM and VRAM cuts not made yet |
| [backlog/smoothness.md](backlog/smoothness.md) | Stalls, loads, the disk, measurement tools |
| [backlog/spu.md](backlog/spu.md) | SPU work not done |
| [backlog/games.md](backlog/games.md) | Per-game items: repeats, defaults to decide, engine patches |
| [backlog/platform.md](backlog/platform.md) | Desktop, input, network, power, display, storage, release work |
| [backlog/hardware.md](backlog/hardware.md) | Backups not yet taken, lv1 probes, recovery hardware; what is out of scope under the safety rules |

## Research (read or reasoned, not measured here)

| Doc | What it is for |
|---|---|
| [research/RESEARCH.md](research/RESEARCH.md) | The first background notes (2026-10-13): Linux on the PS3, the RSX, prior work |
| [research/HARDWARE-LEVERAGE.md](research/HARDWARE-LEVERAGE.md) | Which techniques could relieve the PS3's limits, and what became of each |
| [research/RSX-SPU-FEASIBILITY.md](research/RSX-SPU-FEASIBILITY.md) | CPU writes to VRAM, SPU DMA into VRAM, kernel M2MF copies, NV40 features, from the handbooks and source |
| [research/SPU-OFFLOAD.md](research/SPU-OFFLOAD.md) | What in our stack could run on the SPEs, prior art, what was rejected |
| [research/OPENAL-SPU-MIXER.md](research/OPENAL-SPU-MIXER.md) | The design of an SPU mixer for OpenAL Soft, never built |
| [research/FLASH-SYSCON.md](research/FLASH-SYSCON.md) | What writing flash, the SYSCON or lv1 would unlock, the risks, how we'd recover; nothing tried |
| [research/HDD-REGION.md](research/HDD-REGION.md) | A reformatted Linux region on the internal disk: researched, not taken |
| [research/EMULATORS.md](research/EMULATORS.md) | MAME, RetroArch cores and standalone emulators on ppc64 (2026-10-19); parked behind games new on the PS3 |
| [research/DARLING-PPC.md](research/DARLING-PPC.md) | A PowerPC port of Darling for Mac OS X games (2026-10-19): not worth it, the game-facing frameworks are stubs even on x86 |
| [research/CLASSIC-MACOS.md](research/CLASSIC-MACOS.md) | SheepShaver's native PowerPC mode and Basilisk II on the PS3 (2026-10-19); waits for the maintainer's ROM and Mac OS CD |
| [research/BROWSERS.md](research/BROWSERS.md) | A browser with JavaScript on ppc64 big-endian (2026-10-28): Firefox, Chromium, WebKitGTK (run-time tuning measured: 351 to 241 MB on the PC, a rebuild buys little), WPE, NetSurf with a DOM-relayout prototype (patch in research/netsurf-relayout/), the GameOS browser; the Badwolf shell we package; on the PS3 Debian's WebKitGTK 2.52 aborts on nearly every page (big-endian CompactVariant, WebKit bug 300442) and 2.54 has no big-endian build: the choices wait for the maintainer |
| [research/gl3-census/G-driver.md](research/gl3-census/G-driver.md) | Part G of the GL 3 census: a driver-level GL 3.x subset in Mesa nv30, its feature table and the verdict (2026-10-19): not now |

The surveys of game candidates are GameDB's, in gamedb/research/; each game they name has a bundle
(a draft when it is only a candidate) whose technical.md cites them:

| Survey | What it is for |
|---|---|
| [game-candidates.md](../gamedb/research/game-candidates.md) | How the suite's games were picked (2026-10-16) |
| [game-reeval.md](../gamedb/research/game-reeval.md) | Games first ruled out for non-GL3 reasons, measured and costed again (2026-10-19): [DDNet](../gamedb/games/ddnet/), [OpenTyrian](../gamedb/games/opentyrian/), UQM, [Hedgewars](../gamedb/games/hedgewars/), [OpenRCT2](../gamedb/games/openrct2/), 0 A.D., Java/.NET games and the Reddit list |
| [gl3-census.md](../gamedb/research/gl3-census.md) | Open-source games that need GL 3+, and what it takes to run each on the RSX (2026-10-19), with parts A-F per game |
| [pc-classics.md](../gamedb/research/pc-classics.md) | Windows PC games of 1990-2010 with open engines, decompilations or source releases (2026-10-20): state, renderer, big-endian prior art, console ports, PS3 effort; the shortlist; every alternative project per game with its popularity |

Endless Sky's memory and renderer study (2026-10-19) is the game's investigation: [gamedb/games/endless-sky/investigations/](../gamedb/games/endless-sky/investigations/2026-10-19-memory-and-renderer.md).

## Elsewhere in docs/

- [upstream/](upstream/README.md): drafts of upstream bug reports and patches ([Teeworlds](../gamedb/games/teeworlds/), Yamagi, Mesa, two kernel patches), none sent.
- [archive/](archive/): the originals these docs were rewritten from on 2026-10-19, unchanged except for a first line naming their successor. Every dated number and decision of 2026-10-13 to 10-19 is there. [archive/RELEASE-CANDIDATES-2026-10-19.md](archive/RELEASE-CANDIDATES-2026-10-19.md) is the 2026-10-18 release plan for the retired LAN repository (its checks and the version record), superseded on 2026-10-26. [archive/PLAN-TESTS-STALE-2026-11-16.md](archive/PLAN-TESTS-STALE-2026-11-16.md) holds the PLAN.md and TESTS.md entries removed on 2026-11-16 (done or superseded).
- `glxinfo-nv47.txt`: glxinfo of Mesa nv30 on the RSX. `dumps/`: GPU exception dumps from the LXQt days.

## Where the old docs went

Some code comments and package files still cite the names from before 2026-10-19 (we leave them
until those packages change anyway, since any commit there bumps the package's `+ps3.N`). Each old
file is in `archive/` under its old name, and its first line names its successor.

| Old name | Now |
|---|---|
| `GAME-PLAN.md` | [games/README.md](games/README.md) and the per-game files |
| `GAME-SUITE.md` | [games/SUITE.md](games/SUITE.md), [gamedb/research/game-candidates.md](../gamedb/research/game-candidates.md) |
| `IDEAS.md` | [backlog/README.md](backlog/README.md) (its "#N" numbers are mapped there) |
| `DRIVER-PLAN.md` | [DRIVER.md](DRIVER.md) |
| `DESKTOP-PLAN.md`, `PERF.md` | [DESKTOP.md](DESKTOP.md) |
| `SPU-OFFLOAD-PLAN.md` | [SPU.md](SPU.md) |
| `SPU-OFFLOAD.md`, `SPU-OFFLOAD-SURVEY.md` | [research/SPU-OFFLOAD.md](research/SPU-OFFLOAD.md); the measured parts in [SPU.md](SPU.md) |
| `HARDWARE-LEVERAGE.md`, `RSX-SPU-FEASIBILITY.md`, `RESEARCH.md` | the same names in [research/](research/) |
| `FLASH-SYSCON.md` | [research/FLASH-SYSCON.md](research/FLASH-SYSCON.md); this console's facts, backups and the OS-area write in [CONSOLE.md](CONSOLE.md) |
| The OpenAL mixer design in `SPU-AUDIO.md` | [research/OPENAL-SPU-MIXER.md](research/OPENAL-SPU-MIXER.md) |
| The Linux-region research in `GAMEOS-HDD.md` | [research/HDD-REGION.md](research/HDD-REGION.md) |

## Glossary

The terms and IDs used across these docs are in [GLOSSARY.md](GLOSSARY.md).

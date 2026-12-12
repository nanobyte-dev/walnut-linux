# Glossary

The words and IDs used across Walnut's docs, grouped by subject. When a page uses a term that isn't
here, it explains it where it first appears. If you meet one that is explained nowhere, that's a bug
in the docs: [report it](start/report-a-problem.md).

## The console and its firmware

- **GameOS, XMB**: Sony's own operating system and its menu. It stays the default boot OS ([RULES.md](RULES.md#gameos-stays-the-default-boot-os)).
- **CFW, Evilnat**: custom firmware, a modified PS3 system software that runs unsigned code. Walnut is tested on Evilnat 4.92 ([BEFORE-YOU-START.md](BEFORE-YOU-START.md)).
- **OtherOS++**: the custom-firmware feature that boots a second OS with GameOS-level access to the hardware, including the RSX.
- **Petitboot**: the boot loader OtherOS++ starts. It reads `kboot.conf` and starts our kernel with kexec. The OtherOS boot flag, set from the XMB, is the only way into it.
- **OtherOS boot flag**: the setting that makes the next start of the console go to Petitboot instead of GameOS. It lasts one start: after a shutdown or reboot the console is back in GameOS.
- **kboot.conf**: Petitboot's menu file, on dev_hdd1. The installer writes Walnut's entry there.
- **xai_plugin**: a GameOS plugin whose XMB items install the Petitboot file and set the OtherOS boot flag.
- **webMAN**: webMAN MOD, a GameOS plugin with a web interface (http://192.0.2.76/ stands for your PS3's address in these docs), an FTP server and fan control. The installer copies Walnut to the PS3 through its FTP server. Its fan control stops when Linux boots.
- **lv1**: the PS3's hypervisor. Linux runs as a guest (an **LPAR**, logical partition) and reaches the hardware through lv1 hypercalls.
- **SYSCON**: the system controller chip (power, fan, thermal sensors). Writes to it are forbidden apart from the fan policy ([RULES.md](RULES.md#fan-policy-from-linux-and-no-other-syscon-writes)).
- **System Manager**: the lv1 service Linux talks to for power, temperatures and the fan policy (`ps3-sys-manager.c`).
- **NOR, NAND**: the two kinds of flash chip a PS3 can have for its firmware. The maintainer's console, a CECH-20xx Slim, has a 16 MB NOR flash; a dump of it is kept privately, never in the repository.
- **CECH-xxxx**: Sony's model numbers. The letters or digits after `CECH-` tell the console family and its kind of flash ([BEFORE-YOU-START.md](BEFORE-YOU-START.md) has the table).
- **dev_hdd0, dev_hdd1**: GameOS's names for its disk regions: dev_hdd0 is the big UFS2 file system (games, saves), dev_hdd1 a 2 GB FAT32 cache.
- **ps3da, ps3db, ps3dc, ps3dd**: the internal disk's regions as Linux block devices: ps3da the whole disk, ps3db dev_hdd0, ps3dc dev_hdd1, ps3dd an OtherOS region if one is created. The maintainer's console has an SSD in place of the stock hard disk.

## The processors and memory

- **Cell, PPE, SPE/SPU**: the Cell processor has one PowerPC core (the **PPE**, two hardware threads, in-order) and SPEs, vector cores with 256 KB of local store each. Linux sees 6 SPEs. **SPU** is the SPE's processor; the docs use the words interchangeably.
- **XDR**: the 256 MB of main RAM. About 217-222 MB reach Linux.
- **RSX**: the GPU, an NVIDIA G70/NV47 derivative (GeForce 7 family). **NV47** is the chip ID Mesa sees.
- **VRAM**: the RSX's 256 MB of GDDR3. The PPE writes it at about 124 MB/s and reads it at 10 MB/s, so data comes back only through the GPU's copy engine.
- **decrementer**: the PowerPC timer interrupt. An idle PPE thread lost its decrementer on the way into `lv1_pause` and could sleep up to 1.4 s (fixed by local/0009, [STALLS.md](STALLS.md)).

## The graphics stack

- **ps3rsx**: our DRM kernel driver for the RSX. It registers as "nouveau" so stock Mesa and libdrm work.
- **nv30**: Mesa's Gallium driver for NV30/NV40-class GPUs, which drives the RSX. We carry patches on it (`packages/patched/graphics/mesa/patches/`).
- **ps3fb**: the kernel's PS3 framebuffer driver; it owns the console and allocates the GPU context ps3rsx uses.
- **FIFO, push buffer**: the command stream the CPU writes and the RSX reads.
- **validator**: the part of ps3rsx that checks every command a client submits, so a client cannot wedge the GPU or reach memory it doesn't own.
- **wedge, graph exception**: a GPU error that stops the RSX until the console is rebooted.
- **M2MF**: "memory to memory format", the RSX's copy engine (VRAM to XDR about 600 MB/s, XDR to VRAM about 2 GB/s).
- **GART**: XDR mapped for the GPU. Ours grows on demand in 1 MiB chunks from **CMA** (the kernel's contiguous memory allocator; `ps3rsx_cma=64M`).
- **KMS**: kernel mode setting; ps3rsx has a minimal KMS so Xorg's modesetting driver runs on it.
- **glamor**: Xorg's 2D acceleration through OpenGL.
- **u_vbuf**: Mesa's helper that converts vertex formats the GPU can't fetch, on the CPU, per draw.
- **DXT1, DXT5 (S3TC)**: compressed texture formats the RSX samples natively, 4-8x smaller than RGBA8.
- **vswap, ps3vswap**: our swap device that keeps swapped pages in spare VRAM (up to about 96 MB) with the disk's swap partition behind it.

## Walnut and its tools

- **Walnut**: this project's Linux system for the PS3: Debian for 64-bit big-endian PowerPC (`ppc64`) with our kernel, driver, Mesa and desktop. Its version is in the repository's `VERSION` file; 0.1.0 is the first release.
- **the image, walnut.img**: the disk image the installer copies to GameOS's disk (`/dev_hdd0/linux/walnut.img` by default), which Walnut boots from. It can go on a USB disk instead.
- **walnut-install**: the installer, run on a PC with Python 3.8 or newer ([INSTALL.md](INSTALL.md)).
- **the first-boot wizard**: `walnut-firstboot`, the setup the first start of a new install runs on the TV: keyboard, user, password, computer name, time zone, clock and SSH.
- **Walnut Games**: the app on the PS3 that lists, installs and starts games (`walnut-games`), with each game's GameDB rating.
- **GameDB**: the games database: one folder per game in `gamedb/games/<id>/` (its **bundle**: notes, packages, benchmark recipe, sessions, open work), and the website built from it, https://walnut.nanobyte.dev/gamedb/ ([GAMEDB.md](GAMEDB.md)).
- **session**: one person playing one game on a PS3 while `walnut-rate` measures it, then filling in a short form; GameDB rates games from their sessions.
- **medal**: the overall grade GameDB gives a game from its sessions ([GAMEDB.md](GAMEDB.md)).
- **game mode**: what the desktop does while a game runs: the game and X stay resident, the desktop helpers freeze and their memory goes out, everything comes back afterwards. It starts by itself for fullscreen 3D programs ([DESKTOP.md](DESKTOP.md)).
- **libspeq**: our library for running jobs on the SPEs (DXT encoding, fluidsynth's voice DSP, skinning; [SPU.md](SPU.md)).
- **the kicker**: a stopgap that woke PPE thread 1 every 10 ms (`ps3-kick`, the bench's `WAKER=10`, rows tagged `wkkick10`) so the lost decrementer couldn't stall it. Not needed with local/0009.
- **Phase A, Phase B**: the SSD disk-image test drive. Phase A puts game data and the swap spill in an image file on dev_hdd0; Phase B boots the whole system from it ([GAMEOS-HDD.md](GAMEOS-HDD.md)).
- **the lease**: `tools/ps3 lock`, a file on the PC that says one person or agent is driving a PS3; the tools of the same account on the same PC wait for `tools/ps3 unlock` (or the lease's expiry). It knows nothing of other PCs or a plain `ssh`.
- **deploy**: `make deploy`, which installs the packages you built on your PC onto your PS3 through an SSH tunnel; `ONLY=1` installs just the ones you name ([PACKAGING.md](PACKAGING.md)).
- **walnut-private**: the maintainer's private repository, kept beside the public one, for what can't be public: licensed game data, private lists, security reviews. A contributor's clone doesn't have it and needs nothing from it; when a tool mentions it, it is telling you a file belongs there and not in the public repository.

## Measuring

- **smoke run**: `run.sh smoke GAME`, a first launch of a game with screenshots, to see that it starts, draws right and doesn't crash ([games/SUITE.md](games/SUITE.md)).
- **bench run**: `run.sh bench GAME VARIANTS N`, N measured rounds with the variants interleaved.
- **batch**: a list of runs that `batch.sh` runs one after another, unattended, each with a time limit.
- **recipe, variant**: a game's recipe (`gamedb/games/<id>/benchmark/recipe.sh`) tells the harness how to start and drive it; a variant is a named setting or switch the recipe applies (for example Neverball's `nomip`).
- **interference detector**: `ps3-intfwatch`, which runs beside every bench run and records anything that could disturb it (input, SSH logins, VT switches). A disturbed run is marked invalid.
- **stall**: a frame over 100 ms. "Gameplay stalls" leave out a demo's reload.
- **steady fps**: the median frame rate over the measured window.
- **warm-up, window**: every bench run skips the first 60 s after loading (warm-up) and measures at least 120 s after it (the window).
- **1% low**: 1000 divided by the 99th-percentile frame time, in fps.
- **same-boot A/B**: a change measured against its off-switch in the same PS3 session. Numbers from different boots are not compared. **A B B A** is the usual order of the runs ([AB-TESTING.md](AB-TESTING.md)).
- **arm**: one side of an A/B comparison, the build or setting it runs: arm A without the change, arm B with it. For a ps3rsx or Mesa change each arm is a build installed so the batch can switch between them.
- **fps.csv row N**, **row N**: the benchmark batch with `order = N` in gamedb/benchmarks/batches.toml (its numbers in each game's `benchmark/results/<batch>.toml`; [gamedb/benchmarks/README.md](../gamedb/benchmarks/README.md)). Row N of every CSV matrix `make bench-matrix` writes (until 2026-10-26 those CSV files were the records).

## Packages and versions

- **stable, testing, licensed**: the suites at walnut.nanobyte.dev. `stable` holds releases, published by hand by the maintainer; `testing` gets every push's CI build; `licensed` holds game data we may not redistribute (password-protected, built and published from the maintainer's PC). `ps3`, `ps3-dev` and `ps3-licensed` were the retired LAN repository's suites (until 2026-10-26).
- **`+ps3.N`, `0.N`**: version suffixes. A package we patch or repackage gets its original version plus `+ps3.N` (Debian's `<debver>+ps3.N`, or upstream's `<upver>-1+ps3.N`), our own packages `0.N` ([PACKAGING.md](PACKAGING.md#kinds-of-source-packages)). "Mesa .476" or "kernel .472" means `+ps3.476`, `+ps3.472`.
- **`~dev<stamp>`, `~local`**: a build from a tree with uncommitted changes is `N+1~dev<stamp>`, and only `make deploy` installs it; a clean build on your PC is `N~local`, just below the official `N`, so the next official build replaces it ([PACKAGING.md](PACKAGING.md)).
- **local/NNNN**: our kernel patches in `packages/patched/kernel/linux/patches/local/` (for example local/0009, the idle fix). A package's own patches are numbered the same way, `0001`, `0002`, in its `patches/` folder.

## IDs you'll see in the docs

- **PLAN N.M**: item M of stage N in [PLAN.md](PLAN.md) ("PLAN 2.6"). The numbers are stable: finished items stay in the table with their result.
- **D1-D14**: the open decisions listed in [PLAN.md](PLAN.md#open-decisions-for-the-user).
- **`gamedb:<id>`**: a reference to a game's or engine's bundle (`gamedb:neverball` is `gamedb/games/neverball/`); **`gamedb:batch/<name>`** names a benchmark batch in `gamedb/benchmarks/batches.toml`. `tools/doclinks.py` checks that each one resolves.
- **History MM-DD**: a row of the test log in [TESTS.md](TESTS.md), by its date.
- **rank N**: an item's place in the ranked backlog ([backlog/README.md](backlog/README.md)).

# A/B testing on the PS3

**In short:** This page is the procedure for proving that a driver or Mesa change does not slow the PS3 down
or make it less smooth. You need it if you send such a change.

- Build two arms: A without your change and B with it (a ps3rsx module, a Mesa build, or just a switch).
- Run them in one boot, interleaved as A B B A, with the batch script (about two hours for the default cases).
- Read the verdict of `tools/rsx-ab/abba-report.py`: a metric flagged significant holds the change.
- Attach the report to your pull request and note the batch in the test log.

Last updated: 2026-12-06.

An A/B test answers one question: does this change make anything slower or less smooth on the PS3? You run
the build without the change (arm A) and the build with it (arm B) in the same boot, in the order A B B A,
and read the verdict of `tools/rsx-ab/abba-report.py`. A driver or Mesa change from a contributor needs one
before it counts as proven on the PS3 ([RULES.md](RULES.md#proven-on-the-ps3-for-a-contributor)).

The rules this guide follows are in [RULES.md, "Measuring"](RULES.md#measuring), each with its reason.
This page is the procedure. The scripts are described one by one in
[tools/rsx-ab/README.md](../tools/rsx-ab/README.md).

## Before you start

- Your PC builds packages and reaches the PS3 over SSH, set up as [DEV-SETUP.md](DEV-SETUP.md) describes:
  `tools/ps3 doctor` passes.
- The PS3 runs Walnut, from the kernel your arms are built for, with the games of the cases installed
  (`run.sh list` on the PS3 names the games the harness knows).
- Nobody is playing on the console, and nobody will log in to it while the batch runs: a login makes
  the runs invalid ([RULES.md](RULES.md#no-commands-on-the-ps3-during-a-run)).
- Take the lease, so nobody else drives the console meanwhile, for long enough to cover the batch:

      export PS3_LEASE=$(tools/ps3 lock --for 240 --note "ps3rsx A/B")

- For a driver or Mesa change, a person watches the TV during the first run of each arm: the harness's
  screenshots show what X drew, not what reached the screen
  ([RULES.md](RULES.md#look-at-the-picture-of-every-run)). Start `make listen` on the PC as well, so the
  kernel's last words reach you if the GPU wedges.

## 1. Prepare the two arms

Pick the kind of A/B that matches your change.

### A ps3rsx change

Build your module package, then make the arms. Arm A is walnut-stable's build of the same package, for the
same kernel; `arms-prep.sh` downloads it and checks its signature and checksum.

    make linux-deb             # only if build/debs/linux has no kernel yet
    make ps3rsx-modules
    tools/rsx-ab/arms-prep.sh build/debs/ps3rsx-ps3/ps3rsx-modules-<release>_<version>_ppc64.deb

It writes `build/tmp/rsx-ab/arms/{A,B}/ps3rsx.ko` and `arms.txt`, which lists each arm's package, version
and checksum. Two more debs add arm C (the same source with a test switch, say) and arm D (a candidate fix).
Copy the scripts and the arms to the PS3, and the bench harness with them:

    tar -C tools -c rsx-ab | tools/ps3 ssh 'tar -C /var/tmp -x'
    tar -C build/tmp/rsx-ab -c arms | tools/ps3 ssh 'tar -C /var/tmp/rsx-ab -x'
    make bench-push

### A Mesa change

Build Mesa, then make the arms: arm B from your debs, arm A from walnut-stable's Mesa (or from a directory
of older debs given as the second argument).

    make mesa-deb
    tools/rsx-ab/mesa-arms-prep.sh build/debs/mesa
    tar -C tools -c rsx-ab | tools/ps3 ssh 'tar -C /var/tmp -x'
    tar -C build/tmp/rsx-ab -c mesa | tools/ps3 ssh 'tar -C /var/tmp/rsx-ab -x'
    make bench-push

Use tar as shown, not `scp -r`: scp turns the `dri/` links into copies, and the PS3 then refuses the arms.
A Mesa A/B covers the games and other clients only. The X server is started through the setuid
`Xorg.wrap`, which ignores the library path, so X (and the `xloop` case) runs the installed Mesa in both
arms. To compare the X server as well, install each build in turn and A/B by package, as below.

### A switch, a variant or a library

A change you can turn on and off without a new driver needs no arms: a game's variant, a driver switch
(`ENVS=NV30_<NAME>=V` on a plan line), a ps3rsx module parameter (`ENVS=PS3RSX_<name>=V`), a library in
front of the installed one (`ENVS=LDPATH=DIR`). Write the runs in A B B A order in a plan for
`bench/harness/batch.sh`, which runs them one after another with a hard time limit each;
`bench/harness/batch-example.plan` ends with such an A/B. run.sh's header explains the switches.

## 2. Run the arms in one boot, A B B A

The arms run in the same boot, interleaved, at least twice each. A PS3's numbers drift from boot to boot
and with uptime (memory fragmentation, what the swap holds): the same build gave 50.1 fps on one boot and
46.5 on the next. In A B B A, both arms see the same drift, and the two A runs show how much this boot
moves by itself. Every run skips a 60 s warm-up and measures at least 120 s, as the harness always does
([RULES.md](RULES.md#warm-up-and-window)).

Start the batch on the PS3, in the background, and let the SSH session end:

    tools/ps3 ssh 'nohup setsid /var/tmp/rsx-ab/abba-batch.sh > /var/tmp/rsx-ab/abba.log 2>&1 < /dev/null &'

For a Mesa A/B, put `MESA_AB=1` in front of `nohup`. Other settings go there the same way:

- `ARMS="A B B A B A A B"`: more runs per arm, when a first verdict rests on one or two runs.
- `CASES="neverball openarena"`: a subset of the cases. The default is `luanti neverball supertuxkart
  trigger-rally openarena mpv xloop`, the riskiest last within each arm. The `mpv` case plays
  `/var/tmp/browser-test/bbb-480p.mp4` (another video with `CLIP=`); leave it out if the PS3 has no video
  there.
- `EXTRA="C:test_clear_off=1"`: extra arms after the A B B A, with module parameters. They are shown in the
  report, not judged.
- `ARM_ENV_B="NV30_PS3_IDX_GART=1"`: a driver switch for one arm's runs.

The seven default cases in four arms take about two hours (some four minutes a run). The TV shows "Test K
of N" during each run. The batch stops early when an arm fails to load and at a graph exception (nothing is
reloaded after one: reboot the PS3 before the next batch). Otherwise the desktop comes back at the end, and
that is your signal that it is done.

## 3. Read the verdict

Fetch the results and run the report on the arms log and this batch's run directories:

    make bench-pull
    tools/rsx-ab/abba-report.py build/bench/rsx-arms.log build/bench/<date>T*

`make bench-pull` copies the PS3's `/var/tmp/ps3-bench` into `build/bench`: the arms log
(`rsx-arms.log`, one line per arm switch) and one directory per run, named `<UTC stamp>-<label>`. Give the
report only this batch's runs, by their date and time. The report assigns each run to the arm that was
loaded when it started, and numbers the arms in load order: A1 B1 B2 A2. An example of one case:

    neverball-base
                               A1          B1          B2          A2
      steady fps            58.41       57.93       58.12       58.77  ok (A/A noise 0.36)
      1% low                 41.2       40.85       41.02       41.66  ok (A/A noise 0.46)
      stall s                 0.0         0.0         0.0         0.0  ok (A/A noise 0.00)
      load s                11.62        11.8       11.71       11.55  ok (A/A noise 0.07)
      longest ms             88.1        92.4        90.0        86.7 (A/A noise 1.40)

How to read it:

- Each row is a metric, each column one run of an arm.
- **SIGNIFICANT** marks a regression; **ok** means none was found. The number in brackets is the A/A noise:
  how far the two A runs of this boot are apart. The example's B runs are a little lower than the A runs,
  but within what the boot itself moves by (steady fps: within 3%), so nothing is flagged.
- Steady fps is significant when a B run is more than 3% below the lower A run.
- Stall seconds, the 1% low, the load time, mpv's dropped frames, and the X loop's 99th-percentile and
  total step times are significant when a B run is worse than both A runs by more than the A/A noise.
- Rows without a verdict (the longest frame, the median step, mpv's delayed frames) are there to help you
  explain a result. They don't decide it.
- "needs both A arms" means one A run is missing (it failed, or was left out), so there is no noise to
  compare with and no verdict.
- Arms C and D, and arms loaded with parameters, are shown but never judged.
- A run the interference detector flagged (a key press, a login, a device plugged in) is listed as
  `interfered, left out` and doesn't count.

The last line sums it up: `no significant regression`, or `a significant regression: the change waits until
it's optimised`. The report then also exits 1, so a script can tell.

## 4. What counts as a regression, and why

[RULES.md](RULES.md#when-a-difference-counts-the-3-rule) defines it, and abba-report.py applies the same rule:
any significant metric holds the change until it is optimised. The reasons are in RULES.md too, in short:

- Smoothness comes before average fps. A change that raises fps but adds stalls is a regression
  ([RULES.md](RULES.md#smoothness-before-average-fps)), which is why stall time, the 1% low and the
  desktop's step times are judged against the boot's own noise, not against a fixed margin.
- Steady fps has a fixed 3% margin, because a few percent is within what a single boot wanders.
- A flag that rests on one or two runs is not a verdict yet: run the A/B again with more runs
  (`ARMS="A B B A B A A B"`) before it decides anything.
- A game whose fps flips between two modes with uptime needs a repeat in another time window before a
  change is blamed for a mode ([RULES.md](RULES.md#same-boot-ab)).
- A change that is correct but costs performance waits until a better design removes the cost, even a
  security or stability fix ([RULES.md](RULES.md#every-runtime-change-gets-a-measured-no-regression)).

Before you trust any number, look at each run's picture: the screenshots in each run's `shots/` (as PNGs
after `make bench-pull`) next to a PC reference. A run that showed a black screen or a menu instead of the
game is invalid, numbers and all.

## 5. Afterwards

- Release the lease: `tools/ps3 unlock`.
- Write the batch down in [TESTS.md](TESTS.md): queued under "Scheduled" before it ran, moved to the
  history with its results ([RULES.md](RULES.md#writing-it-down)).
- In your pull request, attach the report's output and `arms.txt` (or `mesa-arms.txt`), say who watched
  the TV during the first run of each arm, and add the smoke runs of the games the change affects
  (`run.sh smoke GAME`, or several in one plan for `bench/harness/batch.sh`).

# The rules

**In short:** These are the rules everyone working on Walnut follows, each with its reason. PS3 safety
comes first: nothing permanent beyond the install, GameOS as the default boot OS, the fan, the SYSCON, the
flash backup, unknown registers, recovery and sharing the console. Then come measuring (the PS3 only,
same-boot A/B, the 3% rule), packaging (versions, licensed data, publishing), design rules, commits and
the repository. Read the safety section before you touch a console, and look up the rest when a task
reaches that area.

Last updated: 2026-12-05.

They bind the maintainer, contributors, and any AI agent a contributor uses (agents also read
[AGENTS.md](../AGENTS.md), which adds a few rules of its own). Each rule comes with the reason for it, so
you can tell what it protects when a case isn't covered.

The PS3 safety rules come first because a mistake there can cost someone their console. The rest
keeps the measurements honest, the packages installable, and the history usable.

When a rule and your situation don't fit, or you can't tell whether a step can be undone, stop and ask
in the issue or pull request. Asking costs a day. A bricked console doesn't come back.

## PS3 safety

### Nothing permanent beyond installing Linux

The only lasting changes to a PS3 are the ones the install makes: OtherOS++ in the custom firmware,
Petitboot, and Walnut's own files (or a Linux region) on the console's disk ([INSTALL.md](INSTALL.md)).
Everything else we do must be undone by a reboot or by deleting files, and the console is never left in
a state it can't be recovered from.

Why: a PS3 is old hardware nobody makes any more, and part of its flash holds data only that one
console can decrypt. If that is damaged there is no spare to copy from.

### GameOS stays the default boot OS

The XMB (GameOS) is what the console boots unless someone chose otherwise for this session. Setting the
boot flag to OtherOS is the only way into Petitboot, so it is allowed, but the flag goes back to GameOS
at the end of every session. Every reboot from Walnut lands in GameOS by design.

Don't change the boot flag, reboot or power off somebody else's console unless they ask you to at that
moment. Never `kexec` a new kernel from a running Walnut: it powers the console off hard (a beep and a
flashing red light) instead of starting the new kernel. A new kernel goes in through Petitboot.

Why: GameOS is where the firmware tools, webMAN's fan setting and the console's own recovery live. A
console that boots GameOS by default still starts when a Linux kernel doesn't.

### The fan before Linux boots

Under Linux nothing runs a fan control loop: webMAN's loop is a GameOS plugin and stops when Linux
starts. Walnut's kernel puts the fan in SYSCON automatic mode early in its boot, but until then (in
Petitboot, and under any kernel without Walnut's fan driver: a test kernel, a rescue system, another
distribution) the fan keeps whatever GameOS left. So:

- Before setting the OtherOS flag, put webMAN's fan control in SYSCON (automatic) mode, or a fixed speed
  of at least 60%.
- Stay near the console while Linux runs. Stop at once on any "PS3 Thermal Alert".

Why: a fixed low speed left by webMAN stays fixed for as long as nothing resets it, and under load the
Cell and RSX overheat. SYSCON's automatic mode follows the temperature by itself; 60% fixed is safe even
at full load ([THERMAL.md](THERMAL.md#the-fan-driver-local0042) explains the number).

### Fan policy from Linux, and no other SYSCON writes

Linux may set the fan policy, within these limits:

- only through the System Manager's fan-policy service, and only at run time (nothing stored);
- SYSCON automatic mode at boot and on every way out of Linux: shutdown, reboot and panic;
- manual mode only as a fixed floor at or above the safe duty, never a control loop that needs the PPE
  to react in time;
- new fan code is tested in the safe direction first: full speed, then back to automatic.

Every other write to the SYSCON is forbidden, and so are writes to the NOR or NAND flash and to fuses
(eFuses), beyond what the documented OtherOS++ install does. Hardware modifications (soldering, a
flasher, a UART) only when the maintainer asks for one.

Why: the SYSCON holds the console's thermal settings, power sequencing and boot state. A wrong value can
leave the console unable to start or unable to cool itself, and fixing it needs soldered wires. A fan
loop on the PPE fails exactly when the system is too busy or has crashed, which is when the fan matters.
SYSCON's automatic mode on every exit path means Linux never depends on what GameOS or webMAN left set.

### Back up the flash before anything touches it

Before any step that could write to the NOR or NAND flash, take a dump of it and verify the dump: check
it with PyPS3checker and compare a second dump byte for byte. [CONSOLE.md](CONSOLE.md#backups-and-recovery)
describes the backups and how a dump is checked, and its
[pre-flight checklist](CONSOLE.md#pre-flight-checklist-for-any-persistent-write) lists everything that
comes before a persistent write. No persistent write is planned.

A flash dump never goes into git, Git LFS, an issue, a pull request or any upload. `backups/` is ignored
by git for this reason.

Why: the dump is the only way back for a damaged per-console region, and it contains that console's keys
and IDs.

### No reads of unknown device registers

On the PS3, read only hardware registers whose layout is documented, in [RSX.md](RSX.md) or a known
source, and reach the GPU through the documented lv1 GPU calls. Before an experiment with lv1 calls,
write down the worst case of each call and get the maintainer's OK. Treat freeing an lv1 GPU context
after a recovery done by direct register writes as able to shut the console down too.

Why: reading an undocumented register can fault or have side effects, and on the PS3 that ends in a
SYSCON shutdown (three beeps, a flashing red light); a scan of the RSX's device pages once did exactly
that.

### Recovery

| What happened | What to do |
|---|---|
| Three beeps, flashing red light, the console is off (a SYSCON shutdown) | Switch off the main power for a minute, then power on; it boots GameOS. Stop and report if it beeps again |
| A new kernel doesn't boot | Pick `walnut-prev` in Petitboot, or the safe entry ([INSTALL.md](INSTALL.md#recovery-via-petitboot)) |
| The GPU wedged (the picture froze, `dmesg` shows a graph exception) | Reboot; only a reboot clears it |
| The console was powered off hard | Before any repair, `fsck -n` on the unmounted file system, and report what it says |
| The flash is damaged | A hardware flasher and that console's own dump ([CONSOLE.md](CONSOLE.md#hardware-recovery-on-dyn-001)) |

### Sharing the console

- Nothing heavy on a PS3 while someone is playing on it: no installs, deploys or benchmarks. Check
  first, and ask when in doubt. With one PPE and about 220 MB of RAM, an `apt` unpack ruins a game.
- One person or agent drives the console at a time. Take the lease first (`tools/ps3 lock`, in
  [VALIDATION.md](VALIDATION.md#rules-for-every-ps3-session)); `make deploy` and `tools/play-test.sh`
  refuse while someone else holds it.
- Before a test that can wedge the GPU, start netconsole (`make listen`) and run `sync`, so the kernel's
  last words and your files survive.
- Every test batch has a hard time limit per run, and when it stops for any reason it says so on the
  PS3's screen. A batch nobody watches must not sit "running" for hours.

## Measuring

Smoothness and speed are what Walnut is judged on, so every measurement follows the same protocol.
[TESTS.md](TESTS.md) holds the queue and the log of every test; [games/SUITE.md](games/SUITE.md) shows
how the bench harness runs a game; `tools/rsx-ab/` runs a driver or Mesa A/B.

### Measure on the PS3

Profiles and benchmarks run on the PS3 through the bench harness (`STALLS=1`, `PERF=1`, `MEM=1`), never on
a PC or in a VM as a substitute. The PC is for building, for checking a patch's picture with llvmpipe,
and for reading code.

Why: a PC keeps textures in RAM, has many fast cores and plenty of memory. The stalls we hunt come from
swap, the page cache and a single in-order PPE, and only exist on the console.

### Same-boot A/B

A change is measured against its baseline in the same PS3 boot: the same build with the change switched
off, or the previous package reinstalled. Never against a number from another boot or from hours earlier.

- Give every change an off switch, so both arms run in one boot.
- Interleave the arms (A B B A, or longer), at least two runs each.
- A game whose fps has two modes (it flips between them with uptime) needs a repeat in another time
  window before a change is blamed for a mode.

Why: the same build of ClassiCube gave 50.1 fps on one boot and 46.5 on another with nothing changed.
Memory fragmentation, the swap's state and uptime all move the numbers.

### Warm-up and window

Every benchmark run skips the first 60 s after loading (the warm-up), then measures at least 120 s of play
(the window). Short demos loop to fill the window. The harness's `WARMUP` and `MEASURE` do this.

Report the steady median fps, the 1% low and the stalls over the window, not an average over the whole
demo, which mixes in loading and shader compiles.

### No commands on the PS3 during a run

While a benchmark runs, nobody logs in to the PS3: no `ssh`, no log scans, no installs, no status checks,
no "is it done yet" loops. Read results and install things only after the batch has ended. If something
must be checked mid-run, stop the batch and count the run as invalid.

Why: on a console with 256 MB of RAM and its swap on a slow disk, an SSH login costs CPU and memory and
pulls swapped pages back in. The harness's interference detector rejects runs with a login in them, and
the hours spent on them are lost.

### Look at the picture of every run

A run counts only if the game's picture reached the screen. A run with a black screen is invalid, numbers
included: fix the display first, then measure.

- The harness takes screenshots (`xwd`) outside the measured window; look at them next to a reference
  from the same game on a PC, and judge the big differences by eye: missing text or HUD, black or
  untextured surfaces, wrong colours. Align shots by what happens in the game, not by the clock. No pixel
  diffs or image scores.
- For a driver or Mesa change, a person watches the TV during the first run of each arm. `xwd` shows what
  X drew, not what reached the screen.
- Sound is judged by ear, by a person.
- A played session never changes the player's own game settings; whatever the game is set to is part of
  what is measured.

### Smoothness before average fps

Judge a change by its stalls first (a stall is a frame over 100 ms): stall seconds, the longest frame and
the 1% low. Then by the median fps. A change that raises fps but adds hitches is a regression.

The aim for light games (GL 1.x, 2D, Doom-class) is 60 fps or close at 1920x1080. A game well under that
"runs, needs performance work": profile it before calling it done.

Why: multi-second hitches make a game frustrating to play; 50 fps instead of 60 doesn't.

### When a difference counts: the 3% rule

`tools/rsx-ab/abba-report.py` decides whether a same-boot A/B shows a regression. A metric is significant
when:

- the steady fps of a B arm is more than 3% below the lower A arm; or
- for stall time, 1% low, load time, mpv's dropped frames and the X loop's step times: a B arm is worse than
  every A arm by more than the spread of the A arms (that boot's own noise).

A run the interference detector flagged is shown but left out. Any significant metric holds the change
until it is optimised. A flag that rests on one or two runs is rerun with more runs before it decides
anything.

### Every runtime change gets a measured no-regression

Nothing that runs on the console ships without a measurement that shows it costs no performance: the
kernel, the driver, Mesa, system packages, helpers, and config-only changes too. A plan says, for each
change, what is measured, how and when:

- games and the driver: a same-boot A/B as above;
- system and helper changes: boot time, free RAM, idle CPU and wake-ups, the helper's memory;
- server changes: publish latency; CI changes: build time.

A security or stability fix that costs performance is held until a better design removes the cost.

### Which games, and how far to go

- A new, untested optimisation runs on 2-3 games first; the rest of the suite follows once it holds up.
- A decision about defaults or memory for games rests on 5-10 games, not one. Say so when a result rests
  on fewer.
- Don't buy smoothness by cutting graphics quality hard (halving a view distance, say). Find and fix the
  stall's cause first; a drastic default change needs the maintainer's OK.
- Results from an SSD are labelled as such. A stock PS3 has a 2.5" hard disk, so load times and disk
  stalls measured on an SSD are better than most players will see.

### Writing it down

Every test is queued under "Scheduled" in [TESTS.md](TESTS.md) when it is built or proposed, and moves to
its history with the results commit when its batch runs. Nothing built is left unmeasured and forgotten.

### "Proven on the PS3" for a contributor

A kernel, driver or Mesa change from a contributor is proven when the pull request has:

- the smoke runs of the games the change affects;
- for a driver or Mesa change, a same-boot A/B with the batch runner, its results attached, and a person
  at the TV during each arm's first run.

## Packaging

[PACKAGING.md](PACKAGING.md) has the detail; these are the rules.

### Versions

- A package we patch or repackage keeps its original version plus `+ps3.N`: Debian's full version
  (`<debver>+ps3.N`), or upstream's with `-1` (`<upver>-1+ps3.N`). Never an epoch, a bumped Debian
  revision or a version number of our own.
- Our own code, under a name nobody else uses, is `0.N`.
- N is counted from main's commits, so it only grows.

Why: `+ps3.N` sorts just above Debian's same version and below Debian's next one, so a newer Debian
package still replaces ours when the base moves. An epoch would win over every future Debian version
for good.

A build outside CI is marked so it never collides with an official one
([PACKAGING.md, "Versions"](PACKAGING.md#kinds-of-source-packages)):

- a clean tree builds a free package as `N~local`, which sorts just below the official `N`, so the next
  official build replaces it. Three kinds stay plain `N`: licensed packages (built only by the maintainer),
  `BUILD=xcc` packages (built on a PC and handed to CI, which checks the version) and the kernel, whose ABI
  name carries the number;
- a tree with uncommitted changes builds `N+1~dev<stamp>`, which only `make deploy` installs and no suite
  ever takes.

### Licensed game data is never public

Game data we may not redistribute never goes into the public repository, a pull request, an issue, a CI
log or GitHub Actions. It is built only on the maintainer's machine and published to the
password-protected `licensed` suite. Players get their data from their own copy: Walnut Games (or
`walnut-data import`) turns it into a package on the console
([PACKAGING.md, "Game data"](PACKAGING.md#game-data)). The commit checks and the push guard refuse
known game data files.

Why: it isn't ours to give away, and a public repository can't take a file back out of its history.

### Free packages never depend on licensed ones

No free package has a `Depends` or `Recommends` on a licensed package; `Suggests` is fine
([the rule in PACKAGING.md](PACKAGING.md#the-rule-free-packages-never-depend-on-licensed-ones)).

Why: every free package must be installable and redistributable on its own, by anyone.

### Publishing

- Stable gets a package only after it is proven on the PS3 (smoke runs passed, picture and sound right,
  no wedges), with the maintainer's OK. Never a `~dev` version.
- A stable build is built fresh from its commit, never copied from testing.
- A published version's files never change; a fix gets a new version.
- Stable builds start only by hand. A push builds testing, and only for the package whose folder changed.
- Only the current Walnut release gets updates. Older releases are frozen: no backports; consoles move on
  with `apt full-upgrade`.

### Credit the OtherOS++ kernel patches

The kernel carries the OtherOS++ patch set, upstream fixes by their own authors, and our changes. In
anything public (the site, README files, release notes, articles), describe it that way and name the
authors as [OTHEROS-PATCHES.md](OTHEROS-PATCHES.md#where-the-patches-come-from) does. Never call the
whole set "our patches". Many patch headers say "From: PS3 Linux project", an import placeholder, not
the real author.

Why: Walnut stands on years of other people's work on Linux for the PS3.

## Design rules

These come from decisions the maintainer made for the whole project. Docs elsewhere cite them by name.

### Least new code

The aim is the existing nouveau and Mesa nv30 drivers running on the RSX, with as little new code as
possible. Mesa nv30 fixes meant for upstream are tested the way upstream wants them, on a stock x86
nouveau system with a GeForce 6 or 7 card (piglit, deqp, little-endian); game tests and benchmarks stay
on the PS3. Upstreaming a game's fix needs a concrete payoff (a project we follow at its head, a bug that
hits every platform, or a wide-reach project such as Mesa, the kernel or GCC); otherwise note the
candidate in one line in [upstream/README.md](upstream/README.md).

### Memory trims

Memory comes from game mode, not from taking away what a desktop user expects. System services keep
working; the wallpaper, applets and services in normal use stay. While a game runs, the rest gets out
of the way (unloaded, frozen, paused) and comes back afterwards, instead of being switched off for good.
Changes here are made carefully, and nothing risky ships untested.

Game mode turns on and off by itself: any fullscreen 3D program is detected and gets it, whatever
started it. `PS3_GAME_MODE=off` in a program's environment opts it out. [DESKTOP.md](DESKTOP.md) has
the design.

Why: the console has about 220 MB of RAM for Linux, and a game needs nearly all of it, but only while
it runs.

### Games, the desktop and tools

- A game we package starts fullscreen at the desktop's resolution and has a fixed controller scheme:
  controller N plays player N, keyboard and pad work at the same time, it is listed read-only in the
  game's controls menu, and nothing is written into the player's own config. When a game lacks this,
  our package gets a patch.
- Walnut is a keyboard-and-mouse desktop; the pad is for games. No setup flow may need only a pad.
- Walnut's own UI keeps its colours as named constants (Walnut Games: `walnut_palette.py`), never hex
  values in code. Text is white or light gray; yellow is only for links and the accent button.
- Tools for contributors assume nothing beyond the repository and a normal Linux PC: no particular
  password manager, no webcam. Secrets come from `config.local.mk`, a file, your own keyring or a
  prompt.
- No package opens root or adds a login for convenience (an SSH key, passwordless sudo). Those are manual
  steps a person takes knowingly.

### Docs describe the current state

When a doc changes, rewrite the passage to say how things are now; don't append "Update:" paragraphs
or dated corrections next to what they correct. Dated history goes to [archive/](archive/) or a short
History section at the end. In public docs the person who runs the project is "the maintainer".

## Commits

### Install the hooks after cloning

Run `make hooks` once in every new clone. It installs three git hooks, copied from main's last commit (a
pinned copy, so a branch or an uncommitted edit can't weaken them):

- **pre-commit** refuses a commit when a staged file also has unstaged changes, because the checks read
  the staged version and you would be testing something other than what you commit.
- **commit-msg** removes AI attribution lines from the message, then runs the commit checks that the
  staged files select: TOML, Python (ruff) and shell lint, private paths and private text, deleted
  records (sessions, results, patches), GameDB's schema, `.desktop` files, package versions, signing key
  expiry, the UI palette, the patch register, licensed names, generated blocks being up to date, and
  links between docs. `make commit-tests` runs the same checks by hand.
- **pre-push** scans every commit being pushed. From a contributor's clone to a fork it checks file names
  against the private paths, secrets and `.lfsconfig` changes.

In a contributor's clone every check runs except the scan for the maintainer's private text, which needs
a list only the maintainer has; you'll see a notice about it. CI runs the same commit checks over every
pull request, beside `make test`, so a clone without hooks only finds out later.

A check that is wrong for one commit can be skipped by a line in the message,
`Commit-Tests-Skip: <check>: <reason>`. The reason is for the reviewer.

### Never bypass a hook

Never `git commit --no-verify` (or `-n`) and never `git push --no-verify`. Never point `core.hooksPath`
somewhere else, and never delete `.git/index.lock`: it means another git command is running. A failing
hook or a wait is a finding: fix the cause, or say in the pull request what failed and why.

Why: the hooks are what keeps private data, secrets and broken records out of a public history that
can't be rewritten.

### The message

A subject line of at most 72 characters that says what changed (no hook checks the length, so count),
then a blank line and the detail in the body: why, what was measured, what is left.

No AI attribution lines: no `Co-Authored-By:` naming an AI, no session links, no "Generated with". The
commit-msg hook strips them, and the maintainer's push to `main` refuses them. The author is the person who sends the
change and answers for it.

### History is never rewritten

- Don't amend, rebase or force-push a commit that was pushed. Fix a mistake with a new commit.
- Main's history is linear: no merge commits. GitHub refuses force-pushes, deletions and merge commits on
  main for everyone.

Why: package versions count main's commits. A rewritten or merged history would renumber versions that
are already published, or make them go backwards.

## The repository

- Main is github.com/nanobyte-dev/walnut-linux. Contributors fork it and open pull requests
  ([CONTRIBUTING.md](../CONTRIBUTING.md)); a pull request needs a maintainer's approval and passing
  checks, and is merged on GitHub. A GameDB session's pull request is the exception: a maintainer
  imports it with the GameDB tools and closes it, because merging would publish its raw files.
- A maintainer tests someone else's pull request only in a separate clone without the hooks, the signing
  keys and the private files. A pull request's Makefile, scripts and tests run with the rights of
  whoever checks it out.
- Never change main through GitHub's web editor or its contents API, and never merge with
  `gh pr merge --admin`. The first two skip the push guard, the last skips the required checks and
  the review.
- `git clean -x` (or `-X`) and `git stash -a` reach ignored files: `config.local.mk`, `backups/` with a
  flash dump, `build/` with hours of builds, `firmware/`. Use plain `git clean` or `git stash`, and
  look at `git clean -n` first.
- A linked worktree (`git worktree add`) and a CI checkout count as contributor clones: the maintainer's
  private files aren't in them, and the tools behave as in a fresh clone.
- Generated files go under `build/`, never into tracked folders ([LAYOUT.md](LAYOUT.md)).
- A bash script that may be running is never edited in place (bash reads a script while it runs it);
  write a new file and rename it over the old one.
- Changes to security-sensitive code get a review by someone who didn't write them
  ([SECURITY-REVIEW.md](SECURITY-REVIEW.md) lists what counts and the checklist).

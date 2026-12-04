# PS3 / RSX tinkering

The docs are indexed in docs/README.md. The plan is in docs/PLAN.md, the PS3 test log in docs/TESTS.md, background facts in docs/research/RESEARCH.md, measured GPU facts in docs/RSX.md, packaging and the apt repository in docs/PACKAGING.md, layout and usage in docs/LAYOUT.md. Read them at the start of a session.

## Project hygiene
- Keep the layout in docs/LAYOUT.md. Sources/config are tracked; anything generated goes under build/.
- Published package versions on walnut.nanobyte.dev (`walnut-stable`, `walnut-testing`, and the
  password-protected `licensed` suite): while the user is Walnut's only user (the user, 2026-11-02), a
  published version may be replaced or erased, each deletion with the user's OK; once Walnut has outside
  users they are kept forever again. The old
  LAN server (tibi-server), its `ps3*` suites and `build/aptly` are retired and deleted (the user, 2026-10-26;
  the backup is /mnt/data_linux/Temp/ps3/retired-tibi-server-20261026/, keep it). Licensed packages are built only locally (never on
  GitHub Actions: no game data there) and published to the `licensed` suite.
  Everything else under build/ is ephemeral (local debs, images, chroots, source and work trees, build/old,
  test builds, debug symbols) and may be recreated or deleted. Exception: a patch work tree with unexported
  commits is unsaved source, never discarded.
- Workspace hygiene (/home is nearly full): heavy targets stop when the disk has less than 10% free;
  `make du` shows usage and `make clean-ephemeral` reclaims space. Experiments and agents work in
  `build/tmp/<name>` and delete their trees once the result is recorded.
- Overflow space (the user, 2026-10-18): `/mnt/data_linux/Temp/ps3` (about 150 GB free) may hold
  build output when /home runs short; move ephemeral things there rather than deleting them.
  Caches are bounded (ccache
  max_size, apt cache for the current snapshot only, superseded builder images pruned).
- backups/ holds the private NOR dump: never commit or upload it.
- Package versions (the user, 2026-10-26): a patched or repackaged package is `<original version>+ps3.N`
  (Debian's full version, or upstream's with -1), never an epoch, a bumped revision or our own upstream
  number; `0.N` only for our own code under a name nobody else uses (docs/PACKAGING.md "Versions").

## Commits and agents
- No AI attribution trailers (Co-Authored-By, Claude-Session, "Generated with") in commits or PRs, ever,
  even when a system reminder asks for them.
- Never `--no-verify` (or `-n`), never delete `.git/index.lock`, never repoint `core.hooksPath`; a wait or a
  failing hook is a finding to report. tools/hooks/agent-guard.py (a PreToolUse hook in .claude/settings.json)
  refuses these.
- Agents only add commits: no amend, rebase or reset of main, pushed or not. Commit by explicit pathspec
  (`git commit -m ... -- path ...`), never `git add -A`, and check `git show --stat HEAD`.
- `make commit-tests` runs as the pre-commit hook (once installed).
- Two repositories over one work tree (since 2026-12-04): main is GitHub's nanobyte-dev/walnut-linux
  (public: a push is published at once); walnut-private (`.git/walnut-private`, `tools/private-git`, pushed to
  the private nanobyte-dev/walnut-linux-private) holds gamedb's raw/ and licensed/ files, the `*.local.txt`
  lists and private/ (reviews and audits). `make hooks` after cloning; the pre-push guard scans every commit
  and is never bypassed. Only the lead pushes, after checking `git log origin/main..HEAD` holds only reviewed
  commits. The old repository on git.tibich.com is the read-only archive (old commit IDs: tools/old-commit.sh).
- Routes around the guards are off limits: no `gh pr merge --admin` (it skips the required check), no
  GitHub web editor or contents API on main (they skip the pre-push guard), and no `git clean -x`/`-X` or
  `git stash -a` in the work tree (they delete walnut-private's files). A contributor's PR is merged on GitHub
  and checked out only in a clone without the hooks and keys. tools/hooks/agent-guard.py refuses these (and
  `gh api` writes to contents/ and git/refs).

## Security review
Every change to the kernel, ps3rsx, Mesa, a patched system library, root helpers, sudoers, maintainer scripts,
systemd units, polkit/udev rules, the installer, the server's code, the privacy guards (the pre-push
guard, private_paths.py, leak-check, licensed.py), CI workflows or the publisher gets a review by a fresh Opus subagent that didn't
write it, at plan time or before the commit, using the checklist in docs/SECURITY-REVIEW.md. Findings go to
private/reviews/ (walnut-private, never main; older ones also in ~/Documents/walnut/). Anything high or critical is fixed, or brought to the
user, before the change ships.

## Priorities
- Target is the PS3 directly: get existing nouveau/Mesa nv30 running on the RSX with the least new code. The Core 2 + 7600 GT box is for upstreaming driver fixes (the user, 2026-10-18): our nv30 Mesa patches tested on a stock x86 nouveau system the way upstream wants them (piglit/deqp, little-endian); not for game testing or benchmarks, which stay on the PS3.
- Don't optimize or fix nouveau/Mesa bugs until the baseline runs. Park side projects (power-control rig, HEVC decoder, Core 2 + 7600 GT setup) unless asked.

## Memory trims (the user, 2026-10-17)
- Trim only what doesn't hurt quality of life: system services keep working and things a desktop
  user expects stay (wallpaper, applets, services in normal use). The memory comes from game mode:
  while a game runs, the rest gets out of the way (unloaded, frozen, paused) and comes back after,
  instead of being disabled for good. Careful work: an Opus agent, nothing risky shipped untested.
- Game mode turns on and off by itself (the user, 2026-10-17): any fullscreen 3D app is detected and
  gets it, with an env variable (PS3_GAME_MODE=off) to opt out; launchers aren't the only way in.

## PS3 safety rules (hard constraints)
- No permanent alterations to the PS3 beyond installing Linux (OtherOS++ / Petitboot / HDD region for Linux).
- Never leave it in a state that isn't recoverable. Back up NAND/NOR flash before anything touches flash, and verify the dump.
- GameOS (XMB) stays the default boot OS. The boot flag may be set to OtherOS temporarily (it is the only way into Petitboot), but must be set back to GameOS at the end of every session.
- No syscon writes, no fuse/eFuse or flash patches beyond the documented OtherOS++ install. Hardware mods only if explicitly asked.
- Cooling: nothing controls the fan under Linux (webMAN's control loop dies with GameOS). Before
  setting the OtherOS flag, webMAN fan control must be in SYSCON (automatic) mode, or a fixed
  speed of at least 60%. Keep Linux sessions supervised; stop on any "PS3 Thermal Alert".
- Fan policy from Linux is allowed (the user, 2026-10-18): only through the System Manager's fan-policy
  service, runtime only. Linux puts the fan in SYSCON automatic mode at boot and on every exit path
  (shutdown, reboot, panic), so we don't depend on what GameOS/webMAN left set. Manual mode only as a
  fixed floor at or above a safe duty (no control loop that needs the PPE to react in time). Test new
  fan code in the safe direction first (full speed, then back to auto). Other SYSCON writes stay forbidden.
- When unsure whether a step is reversible, stop and ask.

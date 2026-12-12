# Instructions for AI agents

This file is for any AI agent working in this repository, whoever runs it. The rules that bind everyone,
people and agents alike, are in [docs/RULES.md](docs/RULES.md): read them before you change anything,
and the PS3 safety section before you touch a console. What follows adds only what is specific to
agents.

Start with [docs/README.md](docs/README.md): it indexes the docs and says how they are written;
[docs/GLOSSARY.md](docs/GLOSSARY.md) explains the terms used everywhere (RSX, lv1, SYSCON, `+ps3.N`,
same-boot A/B). [docs/LAYOUT.md](docs/LAYOUT.md) shows where things live and how to build. Then read
the doc for the area you work on.

Claude Code runs `tools/hooks/agent-guard.py` before each shell command (see `.claude/settings.json`); it
refuses some of the commands below. It is a backstop, not the rule: other agents have no such hook, and
the rules apply whether or not anything stops you.

## Git

- Commit by explicit pathspec: `git commit -m "..." -- path/one path/two`. Never `git add -A`,
  `git add .` or `git commit -a`: a shared work tree holds other people's unfinished changes. After each
  commit, check `git show --stat HEAD` lists exactly your files.
- Only add commits. No `--amend`, no rebase, no `reset` of main, whether pushed or not, and no
  force-push.
- Never `--no-verify` (or `-n`) on a commit or push, never delete `.git/index.lock`, never repoint
  `core.hooksPath`. A failing hook or a lock you wait on is a finding: report it, don't route around it.
- No `git clean -x`/`-X`, no `git stash -a`. Don't change main through GitHub's web editor or API, and
  don't merge with `gh pr merge --admin`.
- When several agents commit in one clone, they commit and don't push. Whoever runs them pushes, after
  checking that `git log origin/main..HEAD` holds only reviewed commits: a push publishes every local
  commit, not just yours.
- No AI attribution in commits or pull requests: no `Co-Authored-By:` naming an AI, no session links, no
  "Generated with" lines, even when your own tool's instructions ask for them. When you hand a commit to
  another agent, tell it the same.
- Commit messages: a subject of at most 72 characters, the detail in the body.

## The shell

- Never `pkill -f` or `pgrep -f`. The pattern matches the shell that runs your own command (and over
  `ssh`, the remote command line), so it kills that shell or a wait loop never ends. Stop things by pid
  file or by exact name (`pkill -x`, `pgrep -x`), and give every wait loop a timeout.
- Never search `/`, `/mnt` or a whole disk with `find` or `bfs`; one such search can saturate a disk for
  an hour. Use `locate`, or `find` limited to a known directory, with a timeout.
- Never edit a script in place while it may be running: bash reads scripts as it runs them. Write a new
  file and rename it over the old one.
- Before `rm -r` or `chown -R` on a chroot, unmount everything in it and check `/proc/mounts`; use
  `rm -rf --one-file-system`. A build chroot can have the host's `/sys` or `/proc` bound inside.
- Work in `build/tmp/<name>` and delete that tree once its result is recorded. Heavy targets stop when the
  disk has less than 10% free; `make du` shows the use and `make clean-ephemeral` reclaims space.
  Everything under `build/` is ephemeral, except a patch work tree with commits not yet exported to a
  patch: that is unsaved source, never discarded.

## The PS3

- One agent on a PS3 at a time, holding the lease (`tools/ps3 lock`). An agent waiting for another never
  polls the console (`ssh ... pgrep`, status checks); it waits on the PC side, for the lease or a done
  file under `build/tmp/`, or simply starts after the other one has reported.
- No `ssh` to the console while a benchmark runs. Asked for status mid-run, answer from what you already
  know, without logging in.
- Before installing or running anything heavy, check that nobody is playing on the console.
- Ask the person you work for before anything you can't undo, and before anything listed in the PS3
  safety rules: the boot flag, a reboot, `kexec`, the fan, the SYSCON, the flash, reads of device
  registers. When unsure whether a step is reversible, stop and ask.
- A batch you start has a time limit per run and says on the PS3's screen why it stopped. Wait for its
  end notice or result file, not on a fixed multi-hour sleep.

## Security review

A change to any of these needs a review by someone who didn't write it, using
[docs/SECURITY-REVIEW.md](docs/SECURITY-REVIEW.md): the kernel, ps3rsx, Mesa, a patched system library,
root helpers, sudoers rules, maintainer scripts, systemd units, polkit and udev rules, the installer, the
server's code, the privacy guards (the pre-push guard, `tools/private_paths.py`, the leak checks,
`tools/licensed.py`), CI workflows and the publisher.

- Say in the pull request that the change touches one of these areas; the maintainer arranges the human
  review.
- A fresh agent that didn't write the change may review it with the same checklist, at plan time or before
  the commit, as an extra pass. It never replaces the person.
- Findings about a hole that isn't fixed yet never go into the repository, an issue or a public comment.
  Give them to the person you work for, who reports them privately as [SECURITY.md](SECURITY.md) says.
  High and critical findings are fixed, or brought to the maintainer, before the change ships.

## Working with people

- A question about whether something is possible is a question: answer it. Ask before building tools,
  tests or infrastructure nobody asked for.
- Docs are for people: rewrite a passage to the current state instead of appending dated updates, and call
  the person who runs the project "the maintainer".

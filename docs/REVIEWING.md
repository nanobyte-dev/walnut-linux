# Reviewing a pull request

This page is for the maintainer, or anyone the maintainer asks to review. It says what to read, what
must pass before a merge, and which settings of the repository on GitHub you can rely on. A pull request
that is a GameDB session is the exception to all of it: see [GAMEDB-REVIEW.md](GAMEDB-REVIEW.md).

## Read the diff first

Open the "Files changed" tab and read every line. That is the review. Look at what the change does, not
at what its description says it does.

Some files decide what is public, what runs with secrets, or what an agent may do. A change to any of
them gets a second look, from a second pair of eyes if there is one, and you read it again before you
approve:

- the privacy guards: `tools/private_paths.py`, `tools/private_repo.py`, `tools/licensed*`, `tools/leak-check.py`,
  `tools/commit_tests/`, and the pre-push guard;
- the git hooks (`tools/hooks/`) and `.claude/`;
- the workflows in `.github/` and what generates them (`github-ci/`);
- `AGENTS.md`, `docs/RULES.md` and `CLAUDE.md`: they tell people and AI agents what they may do;
- `.github/CODEOWNERS` itself.

GitHub asks the code owners for review on most of these paths. Do not weaken that by editing CODEOWNERS
in the same pull request that changes what it protects.

## What must pass

- **CI is green.** The "walnut: tests" check runs the host tests and the commit checks. Package workflows
  don't run on a pull request: a package is built after the merge, on `main`. A red check is a reason to ask the author to fix it, not to merge anyway. A skipped test
  with a stated reason (a check that needs ImageMagick or the Mesa clone) is fine.
- **The rules in [RULES.md](RULES.md) hold.** Commits are by pathspec with a message that says why; no
  generated files under tracked folders; no private names, paths or addresses in public text; package
  versions follow the packaging rules.
- **The change has the proof its kind needs.** A tool or doc change needs its tests. A package needs a
  build and, for a game, a smoke run. See the next sections for the PS3.

## A stranger's pull request is never run before you have read it

A pull request's Makefile, scripts and tests run with the rights of whoever checks it out. So:

1. Read the whole diff first, including test files and anything that looks like data.
2. To run it, use a separate clone: no hooks installed, no signing keys, no `config.local.mk`, no private
   files. A `git worktree` of your own clone does not count. Fetch the branch with
   `git fetch origin pull/N/head:pr-N` and check it out in that clone.
3. Never run it on the machine and account that hold the keys, and never on the PS3 before the diff is read.

If the diff is too large to read, ask the author to split it. That is a fair request.

## A pull request that needs proof on the PS3

[RULES.md](RULES.md) ("Proven on the PS3" for a contributor) says what the proof is: the smoke runs of the
games the change affects, and for a driver or Mesa change a same-boot comparison with and without it, with a
person at the TV during the first run of each side. The author attaches the results to the pull request.

If the author has no console, they say so in the pull request or the issue it follows. The maintainer
can then run it, after reading the diff and from a separate clone built into `build/tmp/`. Say in the
pull request which console, which image and which runs, and attach the numbers. Only one person uses the
PS3 at a time (`tools/ps3 lock`), and the PS3 safety rules in RULES.md apply to a borrowed run as to your own.

## Security review

A change to the kernel or ps3rsx, Mesa, a patched system library, root helpers, sudoers rules, maintainer
scripts, systemd units, polkit or udev rules, the installer, the server's code, the privacy guards, CI
workflows or the publisher needs a review by someone who did not write it, with the checklist in
[SECURITY-REVIEW.md](SECURITY-REVIEW.md). Say in your review which sections you used. Findings go to the
author as comments with a severity; high and critical ones are fixed before the merge. A finding about
a hole that is already in a released package is not posted in public: see [SECURITY.md](../SECURITY.md).

## The repository's rules on GitHub

These are set on GitHub, not in a file you can read here, so you can rely on them and need not check them
by hand:

- **Squash merges only.** The history stays linear; the pull request's title becomes the commit's subject.
  Edit the title if it is not a good subject (72 characters at most, no AI attribution lines).
- **One approval is required, from a code owner where the files have one** ([CODEOWNERS](../.github/CODEOWNERS)).
  The author of a pull request cannot approve it.
- **The check "submission: import, don't merge" is required.** It passes on an ordinary pull request. It fails
  on one that adds `submissions/` or any other private path, so that nobody merges a session's raw files.
- **Merge from the pull request's page** with the squash button, after the checks are green and you have
  approved. Never use `gh pr merge --admin`: it skips the required check and the review, so it is not a
  shortcut for a stuck pull request. If a check is stuck, find out why.
- Never edit `main` through GitHub's web editor or its API: that skips the pre-push guard.

A pull request from a fork runs its checks without secrets, and a new contributor's first run can wait for
you to approve it on the Actions tab. Approve it only after you have read the workflow files in the diff.

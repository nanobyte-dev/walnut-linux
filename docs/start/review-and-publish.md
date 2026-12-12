# How a change is reviewed and published

This page follows one change from your pull request to a console that has it. The first half is for
contributors: what runs on your pull request and what the reviewer looks for. The second half is what the
maintainer, the person who runs the project, does after that. When you reach the end you'll know which
step your change is at and what moves it on. Words such as suite, `testing` and `stable` are in the
[glossary](../GLOSSARY.md).

## Opening the pull request

Fork [nanobyte-dev/walnut-linux](https://github.com/nanobyte-dev/walnut-linux), commit on a branch of your
fork and open a pull request against `main` ([CONTRIBUTING.md](../../CONTRIBUTING.md)). Run `make hooks`
once after cloning, so the commit checks run before each commit
([RULES.md](../RULES.md#install-the-hooks-after-cloning)). Keep the change small: a small pull request is
read sooner, and the reviewer may ask you to split one too large to read. The commit message says why, with
no AI attribution lines.

Say in the description what you tested. A kernel, driver or Mesa change needs more: the smoke runs of the
games it touches and a same-boot A/B, with a person at the TV
([RULES.md](../RULES.md#proven-on-the-ps3-for-a-contributor)). Open an issue before you start on one of
those, and if you have no console, say so there.

## The checks on your pull request

GitHub runs these from the workflows in `.github/workflows/`, which `github-ci/gen-workflows.py` writes
(don't edit them by hand). A pull request from a fork runs with no secrets and a read-only token, and its
checks may wait until the maintainer approves the run.

- **walnut: tests** runs the host test suites (`make test`), the commit checks over your pull request's
  commits, and ShellCheck over every script. Its Windows jobs run the installer's tests on Python 3.8 and
  the newest Python. You can run the first two yourself: `make test`, and
  `make commit-tests RANGE=upstream/main..HEAD` for your commits (`upstream` is the project's repository,
  [dev-setup.md](dev-setup.md#the-commands-in-one-place) adds it).

A whole `make test` takes about 25 minutes on a PC and skips the suites whose source trees you haven't
made (every `mesa-*` suite needs `make mesa-work`), so CI's run covers more. Run it once on a fresh clone
before your change: a suite that is already red there isn't yours, so name it in the pull request
instead. The commit checks also print `reminders: warning` lines: those are the maintainer's dated to-do
list (`docs/reminders.toml`), and you can ignore them.
- **submission: import, don't merge** is required. It passes on an ordinary pull request and fails on one
  that adds a `submissions/` folder or any other private path, so that nobody merges a played session by
  mistake.
- **walnut: validate submission** runs only when a pull request touches `submissions/`, and checks the
  session folder's files and the tester's consent. A session's pull request is imported, never merged.
- **pkg: NAME** workflows build packages. They don't run on your pull request: a package is built after the
  merge, on `main`.

A red check is a request to fix something. Read its log first: it says what failed.

## What the reviewer reads

The reviewer reads every line of the diff, not just the description ([REVIEWING.md](../REVIEWING.md)). They
look for the rules in [RULES.md](../RULES.md): a commit message that says why, nothing private in public
text, package versions that follow the packaging rules, no generated files in tracked folders, and the
proof the kind of change needs. A played session is reviewed as [GAMEDB-REVIEW.md](../GAMEDB-REVIEW.md)
describes.

One approval is required, and the author can't give it. The files listed in `.github/CODEOWNERS` need the
maintainer's own approval: the workflows and their generator (`github-ci/`), the privacy guards and the
commit checks, the git hooks, the apt repository tools, the server's scripts, the tools that compute
package versions (`tools/pkgconf.py`, `tools/pkg-dir.sh`, `tools/deb-version.sh`) and the GameDB tools.
Don't change CODEOWNERS in a pull request that changes what it protects.

## Changes that need a security review

Some code runs with more rights than the person using it, or decides what gets published. A change to any
of these is reviewed by someone who didn't write it, with the checklist in
[SECURITY-REVIEW.md](../SECURITY-REVIEW.md): the kernel, ps3rsx, Mesa, a patched system library, root
helpers, sudoers rules, maintainer scripts, systemd units, polkit and udev rules, the installer, the
server's code, the privacy guards, CI workflows and the publisher. Say in your pull request when your
change touches one of them. If you find a security hole, don't open an issue or comment on it: report it
privately on the repository's Security tab, as [SECURITY.md](../../SECURITY.md) says.

## What the maintainer does

- Merges with the squash button on the pull request's page, after the checks are green and the approval is
  in. Never with `gh pr merge --admin` (it skips the required check and the review), never through GitHub's
  web editor or API (they skip the push guard).
- Runs a stranger's pull request only after reading all of it, and only in a separate clone with no hooks,
  no keys and no private files ([REVIEWING.md](../REVIEWING.md#a-strangers-pull-request-is-never-run-before-you-have-read-it)).
- Never merges a played session: it is imported with `tools/gamedb/submissions.py`, and the pull request
  is closed.
- Pushes to `main` (an imported session, say) only after `git log origin/main..HEAD` shows nothing but
  reviewed commits.

## After the merge

1. **testing.** A push to `main` that changes a package's own files (its folder, and the sources its
   `package.conf` names) starts that package's `pkg:` workflow. It builds the package under qemu on a GitHub
   runner and keeps the result as an artifact. Then one publisher, **walnut: publish testing**, signs every
   build that isn't in `testing` yet and uploads them together, usually within minutes. `testing` is for
   testers and may be broken: a release console has it switched off (`Enabled: no` in
   `/etc/apt/sources.list.d/walnut.sources`), and a nightly image follows it.
2. **stable.** CI never builds `stable` by itself. Once a package is proven on a PS3 (smoke runs passed,
   picture and sound right, no GPU wedge), the maintainer starts its workflow by hand and picks `stable`. It
   builds from the commit again, not from testing's copy, and publishes with the archive key. A published
   version's files never change: a fix gets a new version.
3. **licensed.** Packages that carry game data we may not redistribute are never built on GitHub. The
   maintainer builds them on their own PC and publishes them to the password-protected `licensed` suite.
4. **The site and the release.** A push that changes the GameDB pages' sources (the bundles' pages and
   records, the site, the GameDB tools) starts **Walnut site**, which rebuilds the site. The maintainer
   starts **Walnut release** by hand to make an image.

## How a player gets it

On the PS3, Walnut's packages come from `https://walnut.nanobyte.dev/apt`, and a release follows `stable`.
Update from a text console with no heavy program open: the PS3 has 256 MB of RAM, and a big upgrade next
to a browser can run out of it ([INSTALL.md](../INSTALL.md#6-system-updates)). Only the current release
gets updates; older ones are frozen and nothing is backported.

## The commands in one place

```bash
make hooks                                    # once per clone
make commit-tests                             # the commit checks, on what you staged
make commit-tests RANGE=upstream/main..HEAD   # the same over your branch's commits
make test                                     # every host test suite (about 25 minutes)
git log origin/main..HEAD                     # the maintainer, before a push
sudo apt update && sudo apt full-upgrade      # on the PS3
```

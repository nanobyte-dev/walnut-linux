# Contributing to Walnut Linux

Thank you for wanting to help. Walnut is a small project with one maintainer, so this page is short on
purpose: it says what we would like, how to send it, and what happens next. The rules a change has to
follow (PS3 safety, measuring, packaging, commits) are in [docs/RULES.md](docs/RULES.md). Everyone taking
part is expected to follow the [code of conduct](CODE_OF_CONDUCT.md).

## What help is wanted

- **GameDB sessions.** Play a game on a Walnut PS3 for ten minutes or more and send the recording. More
  sessions from more consoles make a rating mean something.
- **Docs and tools.** Fixes to the documentation, clearer instructions, and the scripts under `tools/`.
- **Game packaging.** A new game or engine as a Debian package, or a fix to an existing one.
- **Kernel, driver and Mesa changes.** The OtherOS++ kernel patches, the ps3rsx driver and our Mesa nv30
  patches. These can hurt a console, so they have the strictest rules (see below).

Bug reports and game reports are help too: use the issue templates. Questions and ideas go to
[Discussions](https://github.com/nanobyte-dev/walnut-linux/discussions).

## How to send it

**Docs, tools and packaging.** Fork the repository, make your change on a branch of your fork, and open a
pull request against `main`. Run `make hooks` once after cloning (see below). The packaging workflow is in
[docs/PACKAGING.md](docs/PACKAGING.md), and [docs/README.md](docs/README.md) indexes the rest of the docs.
Small pull requests get reviewed faster than large ones. To add a game to GameDB without writing its TOML
by hand, run `tools/gamedb/author new` and answer its questions; `tools/gamedb/author --help` has the whole
walkthrough.

**Kernel, driver and Mesa.** Open an issue first and describe what you want to change and why. A change
that is correct on paper can still wedge the GPU or corrupt a disk, so we agree on the approach before you
spend the time. [docs/RULES.md](docs/RULES.md) says what "proven on the PS3" means: the smoke test of the
affected games and, for a driver or Mesa change, a same-boot comparison with and without it, with the results
attached to the pull request and a person watching the TV during the first run of each side. If you have no
console to test on, say so in the issue; we may be able to run it.

**GameDB sessions.** On the console, `sudo apt install walnut-rate`, then:

```
walnut-rate list               # games that have a test
walnut-rate play GAME          # checks the console, starts the game, asks a short form afterwards
walnut-rate submit             # shows what will be sent, then opens the pull request (needs gh)
```

Without `gh` on the console, `walnut-rate export last /media/$USER/STICK` writes the folder to a USB stick
and you upload it from a PC as a pull request. The full steps, and what the recording contains, are at
[walnut.nanobyte.dev/gamedb/help](https://walnut.nanobyte.dev/gamedb/help/) (its source is
[website/gamedb/content/help.md](website/gamedb/content/help.md)); the session format is in
[gamedb/README.md](gamedb/README.md). A session's pull request adds one folder under `submissions/` and
nothing else.

## Terms

- **Code.** What you contribute is under the licence of the file it changes, which [LICENSE](LICENSE)
  lists: our own code is GPL-2.0 (most of it "or later"; LICENSE names the exceptions), and the upstream licence for kernel and Mesa patches and for
  Debian-based packaging. There is no sign-off line and no contributor agreement. By opening a pull request
  you say you have the right to send the change under that licence.
- **Sessions.** A submitted session is licensed CC BY 4.0 and credited to the nickname you gave, or to
  "anonymous". The session is committed to the public repository, and the pull request itself is public on
  GitHub, with your account name. If you want it removed, ask on the pull request or write to
  admin@nanobyte.dev: we take it off the site and out of the current files. Copies stay in the git history
  and in the pull request on GitHub, and we cannot delete those.
- **Artwork** made for the project is CC BY-SA 4.0.

## What to expect

The maintainer reviews every pull request from outside; GitHub requires an approval before a merge. A first
reply usually takes a few days, and may take longer. Changes to the kernel, ps3rsx, Mesa, root helpers, the
installer, CI and the server also get the security review in [docs/SECURITY-REVIEW.md](docs/SECURITY-REVIEW.md).
Checks run on your pull request; for a contributor from outside the project they wait until the maintainer
approves the run.

A session pull request is not merged. A maintainer checks it, imports it with the GameDB tools and closes
the pull request; the session then appears on the game's page. Packages are built by CI from `main`: a
merged change that touches a package goes to the `testing` suite within minutes. A package reaches `stable`
only after it has been proven on a PS3, when the maintainer publishes it by hand. Only the current release
is supported, so fixes are not backported.

## After cloning

Run `make hooks` once. It installs the git hooks that run `make commit-tests` before each commit, which
catches things like a private path in a file or a bad package version before the maintainer has to. A
contributor's clone does not hold the maintainer's private lists, so the check skips the private-text scan
and prints a notice that it did; the maintainer checks the rest before your change reaches `main`. Never bypass
the hooks with `--no-verify`: if one fails, the message says what to fix, and if you think it is wrong, open
an issue.

Then run `make doctor`. It checks that this PC has what the build and the tools need (Python 3.13 or newer,
Docker and the right to use it, qemu-user for ppc64 programs, Git LFS and its files, free disk space, the
hooks, `config.local.mk`) and prints one line per problem with the command that fixes it. If `make` stops
before it gets there, run `python3 tools/doctor.py`. To try your changes on a PS3, set the console up with
[docs/DEV-SETUP.md](docs/DEV-SETUP.md); `tools/ps3 doctor` checks the connection.

Nothing a contributor runs needs a secret: building, the host tests, deploying to your own PS3 and pull
requests all work without any login or key. The secrets (the archive key, the licensed suite's and the
shared ccache's logins) are for publishing and the server, which the maintainer runs; `tools/secret.sh`
says where they come from.

## More

[docs/RULES.md](docs/RULES.md) (the rules), [AGENTS.md](AGENTS.md) (if you work with an AI assistant),
[docs/README.md](docs/README.md) (the docs index), [SECURITY.md](SECURITY.md) (reporting a vulnerability),
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

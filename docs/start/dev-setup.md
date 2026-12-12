# Set up your PC and your PS3 for development

This page is for someone who wants to build Walnut's packages and test them on their own PS3. You do it
once. When you're done, the PC's tools can log in to your console, install your builds there and run the
bench harness, and `tools/ps3 doctor` says so. To play or to report a problem you need none of it
([install.md](install.md), [report-a-problem.md](report-a-problem.md)). Terms like RSX or `+ps3.N` are in
the [glossary](../GLOSSARY.md).

You need a Linux PC with Docker, a PS3 with Walnut installed, and both on the same network, the PS3 on a
cable.

## 1. Clone and check the PC

Fork nanobyte-dev/walnut-linux on GitHub (contributors send pull requests from a fork), clone your fork,
install the git hooks, and let `make doctor` look at the PC (the commands are at the end of this page).

`make hooks` installs the git hooks. Before each commit they run the commit checks (private paths, package
versions, lint, links between docs), and before each push they scan what you send. Run it once in every
clone, and never bypass a hook with `--no-verify`: a failing hook tells you what to fix
([RULES.md](../RULES.md#install-the-hooks-after-cloning)).

`make doctor` checks that this PC can build and test, and changes nothing. It looks at Python (3.13 or
newer), Docker and your right to use it, qemu-user (the packages are built for the PS3's PowerPC under it),
Git LFS and its files, free disk space, the hooks, and `config.local.mk` with its SSH key. Each problem
comes with the command that fixes it. The last check fails until steps 2 and 3 are done; the others
should pass before you go on. If `make` itself stops first, run `python3 tools/doctor.py`.

## 2. Tell the tools where the PS3 is

Copy `config.local.mk.example` to `config.local.mk`. It stays on your PC (git ignores it). Set these:

- `PS3_IP`: the console's address (`hostname -I` on the PS3). Ask your router to always give it the same
  one.
- `PS3_USER`: your user on the PS3, the one the first-boot wizard made.
- `PS3_SSH_KEY`: the SSH key the tools use. The default, `~/.ssh/id_ps3`, is fine: leave that line
  commented out.

Most other lines are the maintainer's (secrets, the server) or for netbooting a kernel. Leave them as the
example has them: their placeholder values do no harm.

## 3. Open up the PS3, by hand

The tools reach the console over SSH, log in with a key (nobody is there to type a password), and install
packages and stop the desktop as root with `sudo`. So you switch on, on the PS3, by hand:

- SSH, with a key of your own copied over;
- the console's host key recorded in `build/ps3_known_hosts`, so the tools know they talk to your PS3 and
  not to something else on the network;
- `sudo` without a password for your user.

The last one means any program running as you can become root, and with SSH on, so can anyone who logs in
as you. Do it only on a console you use for development, on a network you trust. No Walnut package does
these steps, and the published images never contain them: they are choices you make knowingly.

[DEV-SETUP.md](../DEV-SETUP.md) has every command, what each step grants, and how to undo it. Follow it
from "Turn on SSH" to "Passwordless sudo". Compare the host key's fingerprint with the console's before you
answer `yes`.

The [walnut-dev package](../DEV-SETUP.md#the-walnut-dev-package-optional) is optional. It keeps the tools
the harness uses on the console installed (the profiler for `PERF=1`, `gdb`, scripted input, the screenshot
tools, `rsync`) and grants nothing. If your apt sources don't have it, build and deploy it from the PC
(`make walnut-dev-deb`, then `make deploy PKGS=walnut-dev ONLY=1`, with the lease below).

## 4. Check the connection

`tools/ps3 doctor` checks the lease (below), the settings, that SSH answers, the host key, the login with
the key, passwordless sudo, and which Walnut the console runs. It logs in once. Every failure comes with
the command that fixes it and the section of DEV-SETUP.md to read, and it ends with "The PS3 is ready for
the tools." when all is well.

## The lease: one driver at a time

A PS3 has one PowerPC core and about 220 MB of RAM for Linux. Two people installing or benchmarking at once
spoil each other's results, and an `apt` unpack ruins a game someone is playing. The lease is how your own
tools take turns: `tools/ps3 lock` takes it and prints a token, and `tools/ps3 ssh`, `make deploy`,
`make bench-push` and `make bench-pull` refuse while someone else holds it.

What it covers, plainly:

- It is a file on your PC, under your account (`/run/user/<your uid>/walnut-ps3.lease`), which goes away
  when your last login on that PC ends or the PC reboots. It keeps your own shells and AI agents on that
  account from driving the console at the same time. It knows nothing of other accounts, other PCs, or a
  plain `ssh` that doesn't go through the tools.
- It is yours only where the token is: export `PS3_LEASE` in every shell you work in, or the tools refuse
  you too.
- It runs out after 120 minutes unless you give `--for MINUTES`; `renew` extends it from now. An expired
  lease is taken over by the next `lock`. Never take over a live one that isn't yours.
- On the console itself, only a bench session leaves a mark: `make deploy`, from any PC, refuses while one
  runs.

So tell anyone else who uses your PS3 when you start, and ask before you use a console someone may be
playing on ([RULES.md](../RULES.md#sharing-the-console)).

## What next

[change-a-package.md](change-a-package.md) builds and changes a package, and
[test-a-change.md](test-a-change.md) tests it on the console. The PS3 safety rules in
[RULES.md](../RULES.md#ps3-safety) apply from the first command: no reboot, boot-flag change or `kexec` on a
console that isn't yours, and no writes to the flash.

## The commands in one place

On the PC (`YOUR_NAME` is your GitHub login):

```bash
git clone https://github.com/YOUR_NAME/walnut-linux.git
cd walnut-linux
git remote add upstream https://github.com/nanobyte-dev/walnut-linux.git   # the project, for git fetch upstream
make hooks                                  # once per clone
make doctor                                 # what this PC lacks, each with its fix
cp config.local.mk.example config.local.mk  # then set PS3_IP and PS3_USER in it
tools/ps3 doctor                            # after DEV-SETUP.md's steps on the PS3
export PS3_LEASE=$(tools/ps3 lock --for 120 --note "what I am doing")
tools/ps3 status                            # free, or who holds it until when
tools/ps3 renew --for 60
tools/ps3 unlock
```

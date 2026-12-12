# Reporting a problem

This page is for anyone who hit a problem with Walnut: on the console, in the installer, in a game or in
these docs. When you're done, you'll have an issue on GitHub with what the maintainer needs to fix it.
Walnut has been tested on one console, so your report may be the first word about a problem on yours. A
report with the version, the steps and the log gets fixed far sooner than "it doesn't work".

## Security problems go elsewhere

If what you found could let someone read, change or take over something they shouldn't (a flaw in the
kernel driver, the installer, the update path, the server), don't open an issue, a discussion or a pull
request. Report it privately as [SECURITY.md](../../SECURITY.md) says: on the repository's **Security**
tab, press **Report a vulnerability**, or write to admin@nanobyte.dev if you have no GitHub account. Never
post your flash dump or anything from it, anywhere: it holds your console's keys.

## Questions and ideas

"How does this work?" and "could Walnut do this?" go to
[GitHub Discussions](https://github.com/nanobyte-dev/walnut-linux/discussions). Issues are for things that
are broken or missing.

## Pick the issue template

Open a [new issue](https://github.com/nanobyte-dev/walnut-linux/issues/new/choose). Blank issues are turned
off, so you pick one of these templates (they are in
[.github/ISSUE_TEMPLATE/](../../.github/ISSUE_TEMPLATE/)), each shown here with its own description:

| Template | What it says it is for |
|---|---|
| Hardware / Bug Report | Report hardware compatibility, install issues, or system bugs |
| Bug | Something in Walnut itself is broken: desktop, installer, tools, packages, documentation |
| Game report | A game that does not start, looks wrong, runs badly or is missing something |
| Package request | Ask for a game or program to be packaged for Walnut |

Two of them overlap (both name the installer); pick the one closer to your problem. The same page also
links "Question or idea" to Discussions and "Security problem" to SECURITY.md.

## What to include

- **The Walnut version:** `grep VERSION_ID /etc/os-release` on the PS3, and the kernel's, `uname -r`. For
  a game, its package version: `dpkg -l | grep <package>`. For the installer, the release you downloaded
  and whether the PC runs Linux or Windows.
- **Your console:** the model number (`CECH-...`, on the label underneath or on the back), the custom
  firmware and its version, and whether Walnut is on the internal disk or a USB disk.
- **What you did, what you saw, what you expected.** Numbered steps from a fresh boot, if you can. Paste
  error messages as text.
- **The diagnostic report**, made on the PS3 by `walnut-bugreport` (below). It collects the package
  versions, the kernel, the boot menu and the boot log, the disks, the memory, failed services, the last
  200 lines of the desktop's X server log and the last 400 lines of the kernel log.

Run it with `sudo`. It lives in `/usr/sbin`, which isn't on a normal user's command path on Debian, so
without `sudo` the shell says "command not found"; as root it can also read every log it collects. Under
`sudo` it still knows your user name, and finds your desktop's log in your home folder.

The report is written as `walnut-bugreport-DATE-TIME.txt` in the folder you ran it from. It replaces IPv4
and MAC addresses, the console's name and your user name in file paths with placeholders. Read the file
before you attach it, and take out anything else you don't want public.

**A screenshot** helps a game report. On the desktop, Print Screen saves the screen to
`~/Pictures/Screenshots`, and Alt+Print Screen one window or an area you drag. During a played session
recorded with `walnut-rate`, Alt+F12 (or Select and Start on the pad) marks a screenshot instead.

**When there is no report file:**

- The installer failed on your PC: copy its output, from the first `>>` line to the `!!` line, into the
  issue.
- Walnut won't boot: the messages exist only on the screen. Take a photo of it, or write down the last
  lines and any framed message from the rescue shell.

If someone asks for the kernel's messages or the failed services, these print them;
[INSTALL.md, "Troubleshooting"](../INSTALL.md#8-troubleshooting) says where the other logs are. Remove
anything private before you paste the output.

```bash
sudo dmesg | tail -n 100
systemctl --failed
sudo journalctl -b -p warning
```

## Commands to run

On the PS3, in a terminal:

```bash
grep VERSION_ID /etc/os-release
uname -r
sudo walnut-bugreport
```

Then open a new issue with the template that fits and attach the report file to it.

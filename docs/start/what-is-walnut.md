# What is Walnut?

This page is for anyone who wants to know what Walnut is before installing it or working on it. When you
reach the end, you'll know what runs, what doesn't, what you need, and which page to read next.

Walnut is a Linux distribution for the Sony PlayStation 3. It is built on Debian's port for 64-bit
big-endian PowerPC (`ppc64`), the processor family of the PS3's Cell. It starts through OtherOS++, a
custom-firmware feature that boots a second operating system next to GameOS, Sony's own system, which
stays the console's default. The aim is an open PS3 that doesn't depend on Sony, with open-source games
on it.

You use it like a small desktop computer: a USB keyboard and mouse, the Openbox desktop, a terminal, a
file manager. The controller (a DualShock 3, by cable or Bluetooth) is for games. Games come from an app
called Walnut Games, which lists what can be installed, installs it over the network and starts it full
screen. Each game has a page on [GameDB](https://walnut.nanobyte.dev/gamedb/), the games database, with a
medal for how well it ran in people's played sessions: Platinum, Gold, Silver, Bronze, Rust or Scrap.

## Where it stands

Walnut 0.1.0, the first release, is an alpha. Expect rough edges.

- **What works:** 3D graphics on the console's GPU (the RSX), with OpenGL 2.1 through our `ps3rsx`
  kernel driver and Mesa's nv30 driver. The desktop fits in the console's 256 MB of RAM, and a game mode
  frees memory while a fullscreen game runs. Sound, the wired network, USB and the DualShock 3 work. The
  games of the benchmark suite, with their frame rates and medals, are in
  [the games overview](../games/README.md#every-game-at-a-glance).
- **What doesn't:** Wi-Fi. Under OtherOS++ the hypervisor keeps the Wi-Fi chip for itself, so the PS3
  needs a network cable. No commercial game data is included either: a game that needs it uses your own
  copy.
- **Hardware:** everything was tested on one console, a Slim CECH-20xx with a NOR flash chip, on Evilnat
  4.92 custom firmware. Other models are untested, and some can't run Walnut at all: the table in
  [Before you start](../BEFORE-YOU-START.md#1-check-that-your-console-can-take-custom-firmware) says which.

## What you need

- A PS3 that can take custom firmware, made ready as [BEFORE-YOU-START.md](../BEFORE-YOU-START.md)
  describes: custom firmware, OtherOS++ with its boot menu (Petitboot), webMAN MOD, a checked backup of the
  flash chip and a GameOS backup. Allow an evening for it if the console still runs Sony's firmware.
- A network cable from the PS3 to your router.
- A USB keyboard and a USB mouse. The boot menu, the first-boot wizard and the desktop need both.
- A PC on the same network, with Python 3.8 or newer, to run the installer. Linux is the best tested.
- 17 GB free on the console's disk for the default 16 GB image, or a USB disk of 8 GB or more. The USB
  install needs a Linux PC.

## The risks

Custom firmware and a second operating system can leave a console that doesn't start, and part of the
console's flash holds data that only that one console can decrypt. So take the flash backup and check it,
and never create an OtherOS disk region: that step, which many OtherOS++ guides include, erases GameOS's
disk, and Walnut doesn't need it. Everything you do is at your own risk. The full statement is in
[INSTALL.md](../INSTALL.md#1-risk-statement--alpha-notice), and [the rules](../RULES.md#ps3-safety) say
how the project treats a console.

## Which page next

- You want Walnut on your PS3: [install.md](install.md).
- Something is broken: [report-a-problem.md](report-a-problem.md).
- You want to work on Walnut: start with [dev-setup.md](dev-setup.md), then
  [change-a-package.md](change-a-package.md) or [add-a-game.md](add-a-game.md).
- A word you don't know (RSX, XMB, SYSCON, `+ps3.N`): [the glossary](../GLOSSARY.md).
- The project's front page and credits are in [README.md](../../README.md), and how to contribute in
  [CONTRIBUTING.md](../../CONTRIBUTING.md).

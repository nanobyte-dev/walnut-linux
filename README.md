# Walnut Linux

> **Walnut 0.1.0, an alpha, is out.** It has been tested on one console, a PS3 Slim CECH-20xx.
> Download it from [walnut.nanobyte.dev/download/latest/](https://walnut.nanobyte.dev/download/latest/)
> and install it with [the guide as it was at 0.1.0](https://github.com/nanobyte-dev/walnut-linux/blob/v0.1.0/docs/INSTALL.md)
> and the `README.TXT` in the release archive. [docs/INSTALL.md](docs/INSTALL.md) describes the
> installer of the next release.

**Walnut Linux** is a Debian-based Linux distribution for the Sony PlayStation 3 (64-bit big-endian
PowerPC), with 3D graphics on the console's RSX GPU. It boots through OtherOS++ on a console with
custom firmware, next to GameOS, which stays the console's default.

What you get:

- Linux 6.12 with the OtherOS++ patches for the PS3 (see [Credits](#credits)) and our own changes:
  a swap in spare video memory, a write guard for GameOS's disk, fan and thermal handling.
- OpenGL 2.1 on the RSX through our `ps3rsx` kernel driver and Mesa's nv30 driver.
- A light X11 desktop (Openbox, tint2, PCManFM, jgmenu) that fits in the console's 256 MB of RAM,
  and a game mode that frees memory while a fullscreen game runs.
- Walnut Games, an app that installs and starts games, with each game's rating from
  [GameDB](https://walnut.nanobyte.dev/gamedb/), the site where people's played sessions rate how
  well each game runs.
- Work on the Cell's SPEs (texture compression, MIDI synthesis) through our libspeq library.

## What's not ready

Walnut is an alpha. Before you set aside an evening for it, know its limits:

- **One console model is tested,** a PS3 Slim CECH-20xx. Other models that can run custom firmware
  should work but nobody has tried them, and some models can't run Walnut at all
  ([docs/BEFORE-YOU-START.md](docs/BEFORE-YOU-START.md) has the table).
- **No Wi-Fi.** Under OtherOS++ the hypervisor keeps the Wi-Fi chip, so the PS3 needs a network cable.
- **OpenGL 2.1 is the ceiling.** A game that needs OpenGL 3 or Vulkan doesn't run until someone ports
  its renderer, and some games that do run are slow: [GameDB](https://walnut.nanobyte.dev/gamedb/)'s
  medals say how each one plays.
- **256 MB of RAM.** One game at a time and a light desktop. The browser, NetSurf, runs no
  JavaScript; a browser that does doesn't fit next to the desktop yet. A big upgrade should run from a
  text console with nothing else open.
- **No game data that isn't free.** Games whose data you have to buy need your own copy.
- **Only the current release gets updates.** An older release stays as it is; nothing is backported.

## Start here

[docs/start/](docs/start/README.md) walks you through Walnut one task at a time:

- **To use Walnut:** [what Walnut is](docs/start/what-is-walnut.md),
  [installing it](docs/start/install.md), [reporting a problem](docs/start/report-a-problem.md).
- **To work on Walnut:** [setting up your PC and PS3](docs/start/dev-setup.md),
  [changing a package](docs/start/change-a-package.md), [testing a change](docs/start/test-a-change.md),
  [adding a game](docs/start/add-a-game.md),
  [how changes are reviewed and published](docs/start/review-and-publish.md).

How each game runs is on [GameDB](https://walnut.nanobyte.dev/gamedb/); the benchmark suite's
numbers are in [docs/games/README.md](docs/games/README.md). Every reference page is indexed in
[docs/README.md](docs/README.md), and the words they use are in the [glossary](docs/GLOSSARY.md).

## What you need

A PS3 that can run custom firmware and OtherOS++ ([docs/BEFORE-YOU-START.md](docs/BEFORE-YOU-START.md)
says which models can, and how to get one ready), a network cable to the PS3 (Walnut can't use its
Wi-Fi), a USB keyboard and a mouse, and a PC with Python 3 to run the installer. A DualShock 3 works
for games, by USB or Bluetooth.

> [!WARNING]
> **Before you start Walnut, put webMAN's fan control in SYSCON (automatic) mode or a fixed speed of
> at least 60%.** GameOS's and webMAN's fan control stop while Linux runs. If the console shows a
> thermal alert, shut it down.
>
> **Back up the console's flash first** and keep the copies off the console
> ([docs/BEFORE-YOU-START.md](docs/BEFORE-YOU-START.md) shows how, and how to check the backup).
>
> Custom firmware and a second operating system carry a risk of data loss. You do this at your own
> risk; [docs/INSTALL.md](docs/INSTALL.md) lists the risks.

## Contributing and contact

Changes, game reports and played sessions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) says how,
and [docs/RULES.md](docs/RULES.md) has the rules everyone follows. Report a security problem
privately as [SECURITY.md](SECURITY.md) says, never in a public issue. The maintainer's contact is
admin@nanobyte.dev.

## Credits

Walnut stands on other people's work:

- **PS3 kernel patches** (`packages/patched/kernel/linux/patches/ps3/`): glevand's OtherOS++ patches, with graf_chokolo's work, refreshed for current kernels by Sombat Tragoongoson (psx-place) and carried for Gentoo by Damian Dudycz ([damiandudycz/ps3](https://github.com/damiandudycz/ps3)), whose repository we took them from.
- **Mainline PS3 support**: Geoff Levand, and his [ps3-linux queue](https://git.kernel.org/pub/scm/linux/kernel/git/geoff/ps3-linux.git/) on kernel.org.
- **Kernel fixes** (`packages/patched/kernel/linux/patches/local/0020`-`0032`): upstream and linuxppc-dev fixes by their authors, named in each patch.
- **Booting**: OtherOS++ and Petitboot.
- **Graphics**: Mesa's nv30 driver from the nouveau project.
- **Base system**: Debian and its ppc64 port (debian-ports).

Ours: the `ps3rsx` GPU driver, our kernel changes in `packages/patched/kernel/linux/patches/local/`, the packaging, installer and tools. Where each kernel patch came from is in [docs/OTHEROS-PATCHES.md](docs/OTHEROS-PATCHES.md).

## License

See [LICENSE](LICENSE) for full licensing details across kernel, userland, and media components.

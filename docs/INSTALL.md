# Installing Walnut Linux on the PlayStation 3

**In short:** Walnut Linux is a Debian-based distribution (ppc64 big-endian) for the Sony PlayStation 3, with
3D graphics on the RSX GPU through our `ps3rsx` driver and Mesa. This guide is for someone installing it.

- Before you start: a PS3 with custom firmware (CFW) and OtherOS++, the prerequisites, and the risks.
- The default install puts a 16 GiB disk image on the console's internal disk from a PC; the other puts
  Walnut on a USB drive.
- It then covers the first-boot setup, updates, returning to GameOS, recovery, removal and troubleshooting.

Last updated: 2026-12-12.

> [!NOTE]
> This guide describes the installer and the first-boot setup as they are in the repository now, and they
> come with the next release. For 0.1.0, follow the guide as it was at that release,
> [INSTALL.md at v0.1.0](https://github.com/nanobyte-dev/walnut-linux/blob/v0.1.0/docs/INSTALL.md), and
> the `README.TXT` in the release archive.

---

## 1. Risk Statement & Alpha Notice

> [!WARNING]
> Walnut Linux is in **public alpha**: the current release is 0.1.0.
>
> To date, this software has been tested on **only one console**: a PS3 Slim CECH-20xx (NOR flash model). While other Custom Firmware (CFW)-compatible PS3 models (Fat models and early Slims) are architecturally compatible, they remain untested by our team.
>
> Installing custom firmware, running third-party operating systems, and modifying storage carries inherent risks of data loss or hardware issues if instructions are not followed carefully. Everything you do is at your own risk and responsibility.

---

## 2. Prerequisites

Walnut needs a PS3 that is already prepared, and a few things around it. [Before you
start](BEFORE-YOU-START.md) walks you through each step with a check at the end of it; do it first. In
short, you need:

- a CFW-capable PS3 with custom firmware (tested on Evilnat 4.92), and a checked, backed-up copy of its
  flash;
- webMAN MOD with its FTP server on and the fan on SYSCON (automatic) or at least 60%;
- OtherOS++ installed with xai_plugin (`Resize VFLASH/NAND Regions`, then `Install Petitboot`), and no
  OtherOS HDD region (see below);
- a backup of GameOS made with the XMB's Backup Utility;
- a network cable to the PS3 (there is no Wi-Fi under OtherOS++);
- a PC with Python 3.8 or newer (Linux; on Windows `py walnut-install` works too; macOS is untested);
- a USB keyboard **and** a USB mouse: Petitboot, the first-boot setup and the desktop need both;
- 17 GB free on the console's disk (for the default 16 GB image), and about an hour for the install itself.

> [!WARNING]
> **Don't create an OtherOS HDD region.** Many generic OtherOS++ guides continue with a step that
> creates or resizes a region on the hard disk for Linux. That step erases GameOS's disk. Walnut lives in
> a file inside GameOS's own filesystem, so it needs no region and no repartitioning. On NAND consoles
> (Fat `CECH-A` to `CECH-G`), the OtherOS install itself writes the flash chip, and we have not tested it
> there: see [Before you start](BEFORE-YOU-START.md#5-install-otheros-and-petitboot).

This project hosts no firmware files, CFW packages (PUPs), encryption keys or proprietary Sony software,
and links to nothing illegal.

---

## 3. Switching between GameOS and Walnut

GameOS (the XMB) is the console's default system. Walnut starts only when you ask for it:

1. In the XMB, open `Custom Firmware Tools` -> `OtherOS Tools` -> `Set OtherOS Boot Flag`. The console restarts into Petitboot.
2. Petitboot is a menu on a dark blue background, driven with the arrow keys of your USB keyboard. It
   lists the boot entries it finds (`walnut`, `walnut-safe`, or `walnut-usb` for a USB install). It
   **waits for you**: it doesn't start an entry until you press Enter, and it highlights the entry you
   picked last.
3. **The flag works for one session.** Every reboot or shutdown from Linux (`sudo reboot`, the menu, a
   short press of the power button) lands in GameOS. To start Walnut again, set the flag again.
4. If Linux doesn't start, turn the console off by holding the power button and use the recovery steps
   in [Recovery via Petitboot](#recovery-via-petitboot).

<!-- held until the maintainer has checked ps3-boot-game-os once on the console:
To get from Petitboot to the XMB without starting Linux, see [Before you
start](BEFORE-YOU-START.md#6-switching-between-gameos-and-walnut).
-->

---

## 4. Installation

### Getting the release

Stable releases are numbered A.B.C. Each is at `https://walnut.nanobyte.dev/download/VERSION/` (the
newest: `download/latest/`) and on the
[GitHub releases page](https://github.com/nanobyte-dev/walnut-linux/releases), the same files in both
places. Download all of its files into one empty folder, check the signature and the checksums, and unpack
the installer:

```bash
curl -fsSL https://walnut.nanobyte.dev/walnut-archive.asc | gpg --import
gpg --verify SHA256SUMS.asc SHA256SUMS   # "Good signature" from 8FFE 9D3F C1E2 4ADC 4702  50BB 5701 1432 F8A9 8072
sha256sum -c SHA256SUMS
tar -xf walnut-VERSION.tar      # unpacks into a new folder, walnut-VERSION
```

On Windows, install [Gpg4win](https://gpg4win.org) and run the same `gpg` commands in a Command Prompt (import
the key by saving `https://walnut.nanobyte.dev/walnut-archive.asc` and running `gpg --import walnut-archive.asc`);
`certutil -hashfile walnut-VERSION.tar SHA256` prints the checksum to compare with SHA256SUMS, and `tar -xf` works
there too. On macOS, `shasum -a 256 -c SHA256SUMS` replaces `sha256sum`. The installer also checks the archive
against SHA256SUMS when it sits next to it, but only the signature proves where the files come from.

The new folder `walnut-VERSION` is the one called `DIR` below: the installer is `DIR/walnut-install`.

> [!NOTE]
> **Nightlies are not the release.** Nightly builds, made from the testing suite and updating from it,
> are at `https://walnut.nanobyte.dev/download/nightly/` (the newest three; `nightly/latest/`). They are
> for testers, are signed by the CI key (`walnut-testing.asc` on the site) instead of the archive key,
> and may be broken. If you are installing for the first time, use the release.

The archive holds the installer (`walnut-install`), `README.TXT` with the install by hand (any FTP
client, e.g. FileZilla on Windows), `MANIFEST` (every package with its version) and what goes on the
PS3, laid out like its two disks:

| In the archive | Goes to | What it is |
|---|---|---|
| `dev_hdd0/linux/walnut.img.xz` | `/dev_hdd0/linux/walnut.img`, unpacked | the 16 GiB image (a different size by `--size`) Walnut runs from (stamped blocks; the first boot checks every one) |
| `dev_hdd0/linux/walnut-good/` | `/dev_hdd0/linux/walnut-good/` | a recovery copy of the boot files |
| `dev_hdd1/kboot.conf` | `/dev_hdd1/kboot.conf` | Petitboot's `walnut` entry |
| `dev_hdd1/linux/boot/` | `/dev_hdd1/linux/boot/` | the kernel, its arguments, the initramfs |
| `dev_hdd1/linux/install/rootfs.tar.xz` | the same path | the system |
| `dev_hdd1/linux/install/install.conf` | the same path, **last** | the install manifest |

Choose either **Install A** (Internal HDD, default) or **Install B** (External USB Drive).

### Install A: Internal HDD (Default & Recommended)

Walnut runs from a single stamped disk image file (`/dev_hdd0/linux/walnut.img`) residing inside GameOS's standard filesystem. Boot configuration files live on the small cache partition `dev_hdd1`. GameOS is not erased and no disk repartitioning is necessary.

1. **Verify Free Space in GameOS**
   - In the XMB, check that your internal hard drive has 17 GB free (13 GB for a `--size 12G` image; `Settings` -> `System Settings` -> `System Information`).
2. **Ensure webMAN FTP Server is Active**
   - Confirm webMAN MOD is loaded and its FTP server is on ([Before you start](BEFORE-YOU-START.md#4-set-up-webman-mod-the-ftp-server-and-the-fan)). Note your console's IP address: the XMB shows it under `Settings` -> `Network Settings` -> `Settings and Connection Status List`.
3. **Run the PC Installer**
   - On your PC, get the release files and check them, as in [Getting the release](#getting-the-release) above. `DIR` is the unpacked folder, and you type the commands in it.
   - How you start it depends on the PC. On Linux: `python3 walnut-install COMMAND ...` (or `./walnut-install`). On Windows: `py walnut-install COMMAND ...` in a Command Prompt in that folder (`py` comes with Python from python.org). macOS is untested. Everything below shows the Linux form. The installer prints its steps as `>> ...` and every refusal as one sentence starting `!! `, never a traceback.
   - **First, look without touching anything.** This only reads from the PS3 and ends with "Nothing was written to the PS3.":
     ```bash
     python3 walnut-install check --host PS3-IP
     ```
     It shows webMAN's FTP greeting, the free space, what is on the PS3 already, and whether Walnut's menu entries and block map are there. If it can't connect, fix that first (see the failures below).
   - Then the install:
     ```bash
     python3 walnut-install internal --host PS3-IP [--size 16G]
     ```
     - `--host PS3-IP`: The IP address of your PS3. You can leave it out when the environment variable `PS3_IP` is set. If webMAN's FTP server has a password, add `--password PASSWORD`.
     - The installer connects to the PS3 first, then checks every file of the release against `SHA256SUMS` (about 25 seconds), then uploads (about 15 minutes over a cable, with a progress line). It makes the stamped image on the fly, so it needs no 16 GiB on the PC. `--dry-run` checks the release and prints the plan without contacting the PS3. Without the installer, follow `README.TXT` in the archive.
     - `--size 16G`: Total image size (default is 16 GiB: 15 GiB root filesystem + 1 GiB swap). **The size is permanent**: the image can't be resized or moved later, short of reinstalling. The system itself takes about 3 GB, and the rest is room for games, so choose with the games you want in mind. Smaller sizes can be used on 40–80 GB internal drives; the free space needed is the image plus 1 GB.
   - The installer streams the stamped disk image directly to `/dev_hdd0/linux/walnut.img`, uploads boot files and the rootfs tarball to `dev_hdd1:/linux/`, and configures `dev_hdd1:/kboot.conf`. It ends with "What to do next on your PS3".

   **If it stops.** Each refusal says what to do. The common ones:

   | It says | What to do |
   |---|---|
   | The PS3 didn't answer, or this PC can't reach it | Check the cable, that the PS3 is on and in the XMB with webMAN loaded, and the address. |
   | The PS3 refused the connection on port 21 | Turn webMAN's FTP server on in its setup. |
   | webMAN refuses FTP connections from this PC | Allow remote connections in webMAN's setup. |
   | The FTP server refused the login | webMAN's FTP has a password: give it with `--password`. |
   | The disk has less free space than needed | Free some space in GameOS, or pick a smaller image with `--size`. |
   | The upload of the image stopped | Nothing was installed and GameOS's files are as they were. Check the cable and run the same command again with `--force` added. |
   | The tar doesn't match `SHA256SUMS` | The download is damaged: download the release again. |

   **`--force`.** There is no resume: an upload that stopped is run again, from the start, with `--force`. The installer also stops when the PS3 already has a Walnut: an unfinished upload, an upload never booted, a first boot that didn't finish, or an installed system. It says which. With `--force` it says exactly what it erases and asks you to type `yes`; anything else changes nothing. An installed Walnut is erased with your files in it, so update it with `sudo apt full-upgrade` on the PS3 instead, unless you mean to start over.
4. **First Boot in Petitboot**
   - In GameOS, boot OtherOS to enter Petitboot.
   - Select the `walnut` entry from the Petitboot menu and press Enter.
5. **Initial System Unpacking**
   - On this first boot, Walnut's generic initramfs automatically executes the installation sequence:
     - Verifies every 4 KiB block stamp of the image to ensure the upload was complete and uncorrupted.
     - Creates the device-mapper linear volume sealed by the kernel write guard.
     - Formats the root filesystem (`ext4`).
     - Verifies SHA-256 and unpacks `rootfs.tar.xz`.
     - Cleans up temporary installation files and marks the install complete.
   - This process takes several minutes. Progress and verification steps are printed to the screen.
6. **Keep a copy of the boot files (do this once it has booted)**
   - GameOS can clear `dev_hdd1`. Walnut's boot menu entry, its kernel and the image's block map live there, so if that happens, Walnut no longer appears in Petitboot, and it won't boot even though the system inside the image is fine.
   - Once Walnut has booted, go back to GameOS (reboot) and run on your PC:
     ```bash
     python3 walnut-install backup --host PS3-IP
     ```
     It copies those files into `walnut-backups/DATE-TIME/` in the folder you run it from. Take a **new** backup after each kernel update, because an update rewrites the boot files. Before the first boot there is nothing to back up yet, and the command says so.
   - If `dev_hdd1` is cleared, run `python3 walnut-install repair --host PS3-IP`. It restores the newest backup, and only Walnut's missing files and menu lines, never another system's. It ends by telling you the next step: set the boot flag, pick `walnut` in Petitboot, and once Walnut runs, open a terminal and run `sudo ps3-update-kboot`, which writes the system's current kernel back (the backup's may be older). Then take a new backup.
   - **Without a backup that holds the block map** (or with one taken before the first boot), there is no repair: the way back is a new install, which erases the Walnut system.

---

### Install B: External USB Drive

If you prefer to keep your internal console drive untouched, you can install Walnut onto an external USB hard disk or high-speed flash drive (8 GB or larger).

1. **Connect the USB Drive to Your PC**
   - The USB install needs a **Linux PC**: it partitions and formats the disk with Linux's tools. On Windows or macOS, use the internal install. The disk must be at least 5 GiB (any disk sold as 8 GB or bigger); smaller ones are refused before anything is written.
2. **Run the PC Installer**
   ```bash
   python3 walnut-install usb
   ```
   - It lists the USB disks it finds, each with its model and size (`1. /dev/sdb  Cruzer Blade  14.9 GiB`), and you type the number of the one to use. Or name it yourself with `--disk /dev/sdX`. `--dry-run` prints the plan and writes nothing.
   - It then asks for your `sudo` password and for the disk's model name, typed out, as the last confirmation. Nothing skips that.
   > [!CAUTION]
   > This command will partition and format the disk you pick, completely erasing all data on that USB drive. Check the model and size in the list before you confirm.
3. **Boot on the PS3**
   - Plug the prepared USB drive into any USB port on your PS3.
   - From GameOS, switch to OtherOS and enter Petitboot.
   - Select the `walnut-usb` entry and press Enter.

---

## 5. First Boot & Setup Wizard

When Walnut Linux boots for the first time, it automatically launches the `walnut-firstboot` setup wizard on the console screen (`tty1`).

Make sure your USB keyboard is connected, then follow the screens. Each one after the first has a **Back** button that returns to the one before.

1. **Keyboard**: pick your keyboard's layout (English US or UK, German, French, Spanish, Italian, or any other from "Another layout..."). Until the desktop starts, the keys still type the US layout (the setup says so), so pick a password whose keys are in the same place on both layouts (for a German keyboard, no `y`, `z` or symbols), or change it on the desktop afterwards with `passwd`. <!-- held until console-setup's boot cost is measured (docs/TESTS.md), replacing the sentence before: The screen switches to it at once, so you type your password the same way here and on the desktop. -->
2. **Your account**: a user name (2 to 32 characters: lowercase letters, digits, `-` and `_`, starting with a letter), then the password twice. This user can run commands as administrator (`sudo`) and use the graphics, sound and controllers.
3. **Computer name**: the console's name on your network (default `walnut`).
4. **Time zone**: your region, then the city in your time zone, or UTC (the default).
5. **Clock**: asked only when the console's clock is earlier than this release's build date. The PS3's clock isn't kept between starts without GameOS, and a wrong clock makes updates and downloads fail. Choose to set the date and time (in your time zone), or to keep the clock.
6. **SSH**: logins from other computers on your network. It is off unless you turn it on here.

Then the setup applies everything and the graphical desktop (Openbox) starts. To change the keyboard layout later, run `sudo dpkg-reconfigure keyboard-configuration` in a terminal, then `sudo udevadm trigger --subsystem-match=input --action=change` so the desktop takes it (unplugging the keyboard and plugging it back in does the same).

### First steps

The desktop is up. Three things get you to a game.

1. **Plug in the controller once.** Connect your DualShock 3 to a USB port with its cable. Outside
   games the sticks move the pointer and the buttons click, so it works at once as a mouse. Plugging it in
   also pairs it with the PS3's Bluetooth: after that you can unplug it, and the PS button connects it
   wirelessly. The pad is for games and as a spare pointer; the keyboard and mouse stay your main input.
2. **Open Walnut Games.** Click its icon in the panel (a launcher next to the menu button), or find `Walnut Games` in the menu. It lists the games Walnut can install, each with a
   medal for how well it runs: Platinum is the best (a score of 90 or more out of 100: awesome), then
   Gold, Silver, Bronze, Rust and Scrap, and Untested for games nobody has played on Walnut yet. The game
   data comes over the network, so the cable must be plugged in.
3. **Install a game and start it.** Set the `Medal` filter at the top to `Platinum` for a first
   try, click a game's card to open its details on the right, and press **Install**. A progress line
   appears at the bottom of the window. When it ends, the button reads **Play**; press it. The game
   starts full screen, and when you quit it, the desktop comes back.

Walnut ships no games
preinstalled, and commercial game data (such as Quake's) is not offered: see
[Hardware compatibility & limits](#9-hardware-compatibility--limits).

---

## 6. System Updates

Updating Walnut Linux packages:

1. **Safe Update Procedure**
   - Because the PS3 has 256 MB of main memory, performing major kernel or Mesa upgrades while a full graphical desktop and multiple browser tabs or apps are open can exhaust memory.
   - To update safely, switch to a text console with `Ctrl+Alt+F2` (or open a terminal with no heavy 3D apps running) and run:
     ```bash
     sudo apt update && sudo apt full-upgrade
     ```
   - `apt update` ends with a one-line Walnut notice when a new Walnut release is available (the Walnut-Release of the newest ps3-system in the Walnut lists is newer than your VERSION_ID in `/etc/os-release`), ``Notice: A new version of walnut is available, upgrade using `apt full-upgrade` `` Updates to single packages do not trigger it. There is no daemon, timer or popup; with no new release it prints nothing.
   - *(A dedicated `walnut-update` utility that stops graphical services, performs updates with optimized disk I/O, and restarts the desktop is planned for a future release).*
2. **Kernel Updates & Fallback**
   - Kernel packages automatically detect your boot configuration:
     - On internal installs, boot files update on `dev_hdd1`.
     - On USB installs, boot files update on the USB drive.
   - The bootloader configuration automatically keeps the previous working kernel as **`walnut-prev`** in Petitboot from the first kernel update on (a fresh install has `walnut` and `walnut-safe` only). If an updated kernel fails to boot, reboot and select `walnut-prev` to return to your working system, or `walnut-safe`.

---

## 7. Getting Out, Recovery & Uninstallation

### Returning to GameOS
- To exit Linux, simply reboot or shut down:
  ```bash
  sudo reboot
  ```
  or press the PS3 power button briefly.
- Every reboot from Linux automatically starts GameOS (XMB).

### Recovery via Petitboot
- **Safe settings first**: if the system stops early in the boot with the usual kernel, turn the console off by holding the power button, set the boot flag again (the console starts GameOS) and pick the safe entry in Petitboot: **`walnut-safe`** for the internal install, **`walnut-usb-safe`** for a USB install (after its first kernel update, the kernel's release with `-safe` at its end). It is the same kernel with conservative settings (today: without the PS3's seventh SPE), and the installers write it from the first boot. Petitboot remembers the entry you picked last, so pick the usual entry again once the problem is fixed.
- **Rescue shell**: If a kernel boot or filesystem check fails in early boot, the initramfs drops to a rescue shell and displays a framed message explaining the cause. To reboot from the rescue shell, type:
  ```sh
  reboot -f
  ```
  The console then starts GameOS: set the boot flag again, and in Petitboot choose `walnut-safe`. After the first kernel update there is also `walnut-prev`, the previous kernel; a fresh install does not have it yet.
- **No `walnut` entry in Petitboot**: GameOS may have cleared `dev_hdd1`. Run `walnut-install repair` on your PC from a backup, as described under [Keep a copy of the boot files](#install-a-internal-hdd-default--recommended). Without a backup holding the block map, the only way back is a new install.
- **Editing Kernel Parameters**: In the Petitboot menu, highlight any boot entry and press `e` to edit its command line. You can append maintenance parameters (such as `init=/bin/sh` for emergency recovery). Note that the root account is locked by default for security, so system repairs should be performed using standard recovery steps or via sudo credentials.

### Uninstallation
To remove an internal install, run on your PC, with the PS3 in GameOS and webMAN's FTP server on:
```bash
python3 walnut-install uninstall --host PS3-IP
```
It lists what it removes (Walnut's own lines of `kboot.conf`, its kernels and boot files, `/dev_hdd1/linux/walnut/`, the install's files, `/dev_hdd0/linux/walnut-good/` and the image), warns that this erases the Walnut system including your files in it, and asks you to type `yes`. GameOS's files and any other system's menu entries stay. A USB install is removed by reformatting the USB disk.

---

## 8. Troubleshooting

- **No Picture / Black Screen on TV**
  - Walnut's kernel inherits the video mode set by Petitboot. If your monitor or TV displays "Signal Out of Range" or a black screen, adjust the display resolution in Petitboot before booting Linux (or configure Petitboot's video mode using `ps3-video-mode` in Petitboot's shell). Both HDMI and AV Multi-Out are supported at 1080p, 720p, and standard definition (SD).
- **Fan Noise & Temperatures**
  - Ensure that webMAN MOD was configured to SYSCON automatic mode or at least 60% manual speed before booting OtherOS.
  - If temperatures rise unusually high, check console ventilation. Linux monitors temperatures via the System Manager driver (`temp1`: Cell BE, `temp2`: RSX).
- **Log Locations**
  - Boot and drive mapping log: `/run/ps3ssd/init.log`
  - Kernel log: `dmesg`
  - Graphical X11 desktop log: `~/.local/share/xorg/Xorg.0.log` or `/var/log/Xorg.0.log`
  - Failed system services: `systemctl --failed`
- **Generating a Bug Report**
  - If you encounter a bug or hardware incompatibility, run the diagnostic collection tool:
    ```bash
    sudo walnut-bugreport
    ```
  - This generates a text file in your current directory containing system info, kernel logs, and package versions, with private network addresses, hostnames, and user names automatically redacted. Attach this report when submitting an issue.

---

## 9. Hardware Compatibility & Limits

- **Tested Hardware**: This alpha release has been validated on a **CECH-20xx Slim** console with NOR flash. Reports and feedback on other CFW-capable models (Fat CECH-A/B/C/E/G/H/J/K/L/M/P/Q, Slim CECH-21xx, and a CECH-25xx whose minimum firmware version is 3.56 or lower; see [BEFORE-YOU-START.md](BEFORE-YOU-START.md)) are welcomed via the issue tracker.
- **Game Data & Packages**: Walnut ships no games preinstalled: Walnut Games (in the menu) installs open-source games and freely redistributable game data from Walnut's repository. Proprietary and commercial game assets (such as full Quake or Quake II game data) are not bundled and must be provided by the user.
- **Supported Games**: See [docs/games/README.md](games/README.md) for detailed performance metrics, steady frame rates, and configurations for all 13 games tested in the Walnut suite.

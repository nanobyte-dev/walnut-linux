# Before you start: getting your PS3 ready for Walnut

**In short:** This page takes a PS3 from its original firmware to the state the Walnut installer needs.
You check that your model can take custom firmware, back up the flash chip and check the dump, install
custom firmware (Evilnat 4.92 is the tested one), set up webMAN MOD's FTP server and fan, install
OtherOS++ and Petitboot, learn how to switch between GameOS and Walnut, and back up GameOS. Each step ends
with "You're ready when ...". At the end you have a console that [INSTALL.md](INSTALL.md) can
install onto. Read it before your first install.

Last updated: 2026-12-12.

Walnut runs on a PS3 that already has custom firmware, OtherOS++ and webMAN MOD. This page comes before
[INSTALL.md](INSTALL.md), which covers the install itself. Allow an evening for this page if the console
still runs the original firmware, and about an hour for the install afterwards.

Every step ends with "You're ready when ...". Don't go on until that is true. Most of the work here is
done by other people's guides, which this page links: we host no firmware, update files (PUPs), keys or
tools, and we never will.

> [!WARNING]
> Walnut is in public alpha and has been tested on one console: a PS3 Slim CECH-20xx with a NOR flash
> chip. Everything here, from the firmware to the last step of the install, is at your own risk. A
> mistake while flashing custom firmware can leave a console that does not start.

## What to have

- **A network cable** from the PS3 to your router. Walnut can't use the console's Wi-Fi: under OtherOS++
  the hypervisor keeps the Wi-Fi chip for itself. The install uploads over the cable, and Walnut Games and
  updates use it afterwards.
- **A PC** with Python 3 (version 3.8 or newer) on the same network. Linux is the best tested. On
  Windows the installer runs as `py walnut-install` with Python from python.org
  ([INSTALL.md](INSTALL.md#install-a-internal-hdd-default--recommended) has the commands). macOS is
  untested.
- **A USB keyboard and a USB mouse.** Both are required. Walnut is a desktop system: Petitboot (the boot
  menu), the first-boot setup and the desktop all need them. The controller is for games.
- **A USB stick** (any size, formatted FAT32) to carry files to the console.
- **Free space on the console's disk:** 17 GB for the default 16 GB image (the image plus 1 GB to spare;
  13 GB for a 12 GB image). Walnut lives in one big file on the disk GameOS
  already uses, so check the XMB's `Settings` -> `System Settings` -> `System Information` before you
  start.
- **A second USB stick or drive**, or space on your PC, for the flash backup and the GameOS backup below.

## 1. Check that your console can take custom firmware

Custom firmware (CFW) is a modified system software that lets the PS3 run homebrew and the tools Walnut
needs. Not every PS3 can take it.

1. Find the model number on the label under the console or on the box: `CECH-` followed by letters or
   digits. The [PS3 Developer Wiki's model list](https://www.psdevwiki.com/ps3/SKU_Models) maps each
   number to the console's family and flash type.
2. Compare it with this table.

| Model number | Console | Flash chip | Can run Walnut |
|---|---|---|---|
| `CECH-A`, `B`, `C`, `E`, `G` | Fat (early) | NAND | Yes, not tested by us |
| `CECH-H` and later Fat models (up to `CECH-Q`) | Fat (later) | NOR | Yes, not tested by us |
| `CECH-20xx`, `CECH-21xx` | Slim | NOR | Yes (`CECH-20xx` is the tested one) |
| `CECH-25xx` | Slim | NOR | Only if its minimum firmware version is 3.56 or lower |
| `CECH-30xx` | Slim (late) | NOR | No |
| `CECH-40xx` and newer | SuperSlim | – | No |

3. For a `CECH-25xx`, find out the console's minimum firmware version (the oldest system software it
   accepts) with the method the guide in step 3 names for it. Don't flash anything on a `CECH-25xx` before
   you know that number: a wrong firmware file can brick it.
4. Note the flash type. It decides which Petitboot file you use in step 5.

**PS3HEN is not enough.** PS3HEN (the "HEN" many guides offer) is a software exploit you run after every
start. It is not custom firmware, and it can't install OtherOS++. If your console runs HEN today, you
still need CFW for Walnut.

You're ready when you know your model, its flash type, and that it is on the "Yes" side of the table
(for a `CECH-25xx`, that its minimum version is 3.56 or lower).

## 2. Back up the flash chip, and check the backup

The flash chip holds data that only your console can decrypt: its keys and IDs. If it is damaged and you
have no copy, nothing can restore it. So you take a dump (a copy of the whole chip) before anything writes
to it, and you check the dump.

1. Dump the flash to a USB stick by the method your CFW guide (step 3) describes. The guides put this
   before any flashing. On a CFW that includes xai_plugin, it is `Custom Firmware Tools` -> `Dump Tools`
   -> `Dump Flash`.
2. Check the dump on your PC with PyPS3checker, a free tool from the PS3 community. It is a Python
   script: get it from its [GitHub project](https://github.com/littlebalup/PyPS3tools) (the
   `PyPS3checker` folder; Windows users can take the standalone package there), then run:

   ```bash
   python3 checker_py3.py /path/to/your-dump.bin
   ```

   Read the report at the bottom. It counts errors, dangers and warnings.
3. Keep **two copies** of the dump on separate devices that are not the console. The dump holds your
   console's keys and IDs: never upload it anywhere, never put it in a repository or send it in a bug
   report.

You're ready when PyPS3checker reports 0 errors and 0 dangers, and two copies of the dump are off the
console.

## 3. Install custom firmware

Follow one maintained guide for your console's family. It walks you through the flash backup of step 2
and then the firmware installation, with its own section for each of the three families.

| Your console | Guide |
|---|---|
| Fat with a NOR chip | [ConsoleMods wiki: Installing CFW](https://consolemods.org/wiki/PS3:Installing_CFW) |
| Fat with a NAND chip | the same guide, its NAND section |
| Slim `CECH-20xx`, `CECH-21xx` and `CECH-25xx` | the same guide, its Slim section |

`CECH-30xx` and SuperSlim consoles can't take it: don't try the guides' special methods for them.

**Which CFW.** Walnut is tested on **Evilnat 4.92**. Newer Evilnat versions (4.93) should work; reports
are welcome in the issue tracker. Pick the Cobra build ("CEX Cobra") for a normal retail console.

**Evilnat 4.93 and the fan.** Evilnat 4.93 (Cobra 8.5) has its own fan controller in its XMB tools,
separate from webMAN's. Step 4 sets both.

You're ready when the XMB's `Settings` -> `System Settings` -> `System Information` shows the custom
firmware's version (for example 4.92 Evilnat) and `Custom Firmware Tools` is in the XMB.

## 4. Set up webMAN MOD: the FTP server and the fan

webMAN MOD is a plugin that usually comes with Evilnat. If your CFW lacks it, take it from its
[GitHub releases](https://github.com/aldostools/webMAN-MOD/releases). Walnut needs two of its settings.

Open webMAN's setup page. On the console, that is the `PS3 webMAN [Setup]` entry in the XMB's Game
column; from your PC it is `http://PS3-IP/setup.ps3` in a browser, with the console's IP address (find it
in the XMB under `Settings` -> `Network Settings` -> `Settings and Connection Status List`). Then:

1. **FTP.** The installer uploads through webMAN's FTP server. Leave the box
   **"Disable FTP service"** unticked, and the FTP port at 21. Leave
   **"Disable remote access to FTP/WWW services"** unticked too.
2. **The fan.** Under Linux nothing runs a fan control loop, because webMAN is a GameOS plugin and stops
   when Linux starts. Walnut's kernel puts the fan in automatic mode early in its boot, but until then
   the fan keeps whatever GameOS left. Pick **"SYSCON"** (the console's own automatic mode) in the fan
   section. If you want a fixed speed, use **"Manual"** at **60% or more**, never lower.
3. Press **Save** at the bottom of the page.

If your CFW is Evilnat 4.93, also set its own fan controller (in its XMB tools) to SYSCON, or to a fixed
speed of 60% or more. Otherwise it may keep a lower speed than webMAN's setting.

You're ready when you can connect to the console with an FTP client (FileZilla, or `ftp PS3-IP` on a PC;
webMAN asks for no password unless you set one) and see the folders `dev_hdd0` and `dev_hdd1`, and the
setup page, reloaded, shows the fan on SYSCON or at 60% or more.

## 5. Install OtherOS++ and Petitboot

OtherOS++ lets the PS3 start Linux. It installs Petitboot, a boot menu that shows Walnut. The xai_plugin
that comes with Evilnat does the install, and it needs one file from you: the Petitboot image.

1. Get the Petitboot image. It is `dtbImage.ps3.bin` in the `Petitboot/NOR` folder of the
   [xai_plugin project](https://github.com/xXEvilnatXx/xai_plugin/tree/main/Petitboot/NOR). Its MD5
   checksum must be:

   ```
   ca5e9520e03066290f68f67e9167c0fa
   ```

   Check it on your PC (`md5sum dtbImage.ps3.bin` on Linux, `certutil -hashfile dtbImage.ps3.bin MD5` on
   Windows). That is the file Walnut was tested with. xai_plugin checks the same checksum itself and
   refuses a different file.
2. Copy it to the **top folder** of your FAT32 USB stick, with exactly that name, and plug the stick into
   the PS3. xai_plugin looks for it there.
3. In the XMB, open `Custom Firmware Tools` -> `OtherOS Tools` and run two items, one after the other:
   first `Resize VFLASH/NAND Regions`, which makes room in the console's internal flash storage, then
   `Install Petitboot`. Wait until each one says it is done, and don't switch the console off meanwhile.
   Some xai_plugin versions have a single `Install OtherOS` item instead, which does both.

> [!CAUTION]
> **Don't create an OtherOS HDD region.** Many OtherOS++ guides continue after this step with creating or
> resizing a region on the hard disk for Linux. Skip that part. Walnut lives in a file inside GameOS's own
> disk, and the region step erases GameOS's disk (your games and saves). If a guide asks you to repartition
> the disk, stop.

**NAND consoles (Fat `CECH-A` to `CECH-G`).** Use `dtbImage.ps3.bin.minimal` from the
[`Petitboot/NAND` folder](https://github.com/xXEvilnatXx/xai_plugin/tree/main/Petitboot/NAND), under that
exact name, in the top folder of the USB stick: xai_plugin detects the flash type and looks for this name on
a NAND console. Its MD5 must be `6b98e0ac2413cb77659179468f6ad0b5` (the plugin checks it too).
**We have not tested this.** Only a NOR Slim has been. On a NAND console the install step writes the flash
chip itself, which is why the backup in step 2 comes first. Follow the xai_plugin project and its
community instructions, and ask for help there before you go on if anything differs.

You're ready when `Install Petitboot` (or `Install OtherOS`) has reported success, and the XMB's OtherOS
boot flag item (see below) starts Petitboot: a menu on a dark blue background, with no entry for Walnut
yet.

## 6. Switching between GameOS and Walnut

GameOS (the XMB) is what the console starts by default, and Walnut is the exception you ask for.

- To start Linux, set the OtherOS boot flag in the XMB: `Custom Firmware Tools` -> `OtherOS Tools` ->
  `Set OtherOS Boot Flag`. The console restarts into Petitboot.
- The same menu's `Set GameOS Boot Flag` sets the flag back to GameOS. You don't normally need it,
  since the flag lasts one start; xai_plugin's README says it fixes PS2 games that don't load while the
  OtherOS flag is set.
- The flag works for one start. After a reboot or shutdown from Linux the console is back in GameOS. To
  run Walnut again, set the flag again.
- **Petitboot waits for you.** It shows the list of entries and waits until you press Enter on one; it
  doesn't start Walnut by itself. It highlights the entry you picked last. A countdown only exists if
  you set a timeout in Petitboot.

<!-- held until the maintainer has checked ps3-boot-game-os once on the console:
**From Petitboot back to the XMB.** If you are in Petitboot and don't want to start Linux, open
Petitboot's shell (the menu item that exits to a shell) and run:

```sh
ps3-boot-game-os
```

The console restarts into GameOS.

If Linux itself won't start and the screen stays stuck, turn the console off by holding the power button;
the next start is GameOS.
-->

You're ready when you know which XMB item starts Petitboot, and that a reboot from Linux returns to
GameOS.

## 7. Back up GameOS

Do this before the internal install, however safe Walnut's own guard is. Plug an external FAT32 USB
drive into the console and use the XMB's `Settings` -> `System Settings` -> `Backup Utility`. It copies
your saves, games and user data. Walnut's kernel only writes to its own image file, and the backup covers
you against everything else.

You're ready when the Backup Utility has finished and the drive holds the backup.

## You're ready to install

Go through this list, then continue with [INSTALL.md](INSTALL.md):

- The flash dump is checked (0 errors, 0 dangers) and kept in two places off the console.
- The console runs CFW, and its flash type and Petitboot file are known.
- webMAN's FTP answers, and the fan is on SYSCON or 60% or more (and Evilnat 4.93's own fan setting
  matches).
- OtherOS has been installed without an HDD region, and the OtherOS boot flag gets you to Petitboot.
- A network cable runs from the PS3 to the router, with a USB keyboard and a USB mouse plugged in.
- The GameOS backup is done, and the console has 17 GB free on its disk.
- A PC with Python 3 (3.8 or newer) is on the same network.

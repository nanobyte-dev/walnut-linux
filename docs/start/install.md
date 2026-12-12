# Installing Walnut

You have a PS3 and want Walnut on it. This page goes through the install in order, and at each step links
the part of [INSTALL.md](../INSTALL.md) with the full detail, down to each refusal the installer can print.
At the end Walnut is on your console, you have a user account on it, and the desktop is running.

> [!NOTE]
> This page and INSTALL.md describe the installer and the first-boot setup as they are in the repository
> now, and they come with the next release. For 0.1.0, follow the guide as it was at that release,
> [INSTALL.md at v0.1.0](https://github.com/nanobyte-dev/walnut-linux/blob/v0.1.0/docs/INSTALL.md), and
> the `README.TXT` in the release archive. In particular, 0.1.0's installer has only the `internal` and
> `usb` commands: `check`, `backup` and `repair` below come with the next release.

Walnut is an alpha, tested on one console, and you install it at your own risk
([what-is-walnut.md](what-is-walnut.md#the-risks)).

## 1. Get the PS3 ready

Do all of [BEFORE-YOU-START.md](../BEFORE-YOU-START.md) first. Each of its steps ends with "You're ready
when ...", so you can tell when to go on. In short, the console needs custom firmware, OtherOS++ with
Petitboot (and no OtherOS disk region), webMAN MOD (a GameOS plugin) with its FTP server on, a checked
flash backup and a GameOS backup. webMAN's fan control must be on SYSCON, the console's own automatic
mode, or a fixed speed of at least 60%: in Petitboot the fan keeps whatever webMAN left, until Walnut's
kernel switches it to SYSCON's automatic mode.

Connect the network cable, a USB keyboard and a USB mouse.

## 2. Download and check the release

Releases are at `https://walnut.nanobyte.dev/download/latest/` and on the
[GitHub releases page](https://github.com/nanobyte-dev/walnut-linux/releases), the same files in both.
Download every file of the release into one empty folder, check the signature and the checksums, then
unpack it. Only the signature proves where the files come from, so compare the key's fingerprint with the
one in [INSTALL.md, "Getting the release"](../INSTALL.md#getting-the-release), which also has the Windows
and macOS commands. The unpacked folder, `walnut-VERSION`, holds the installer, `walnut-install`.

Don't use a nightly build for a first install: nightlies are for testers and may be broken.

## 3. Run the installer

First decide where Walnut lives:

- **The internal disk (the default).** Walnut becomes one image file inside GameOS's own file system, and
  GameOS stays as it is. The default image needs 17 GB free, and its size is fixed for good. The PC can run
  Linux or Windows.
- **A USB disk** of 8 GB or more, which is erased. This needs a Linux PC. Choose it if you want the
  console's own disk left alone.

The installer needs Python 3.8 or newer. On Linux you run it as `python3 walnut-install`, on Windows as
`py walnut-install`, in the unpacked folder. For the internal disk the PS3 must be in the XMB (GameOS's
menu) with webMAN loaded; its address is under `Settings` -> `Network Settings` -> `Settings and Connection
Status List`. Look first, because `check` writes nothing and `--dry-run` doesn't contact the console. Then
install; the upload takes about 15 minutes over a cable.

For a USB disk, plug it into the PC. `usb` lists the USB disks it finds and asks you to pick one, then asks
for your `sudo` password and for the disk's model name, typed out, as the last confirmation.

When the installer stops, it says why in one sentence that starts with `!! `.
[INSTALL.md](../INSTALL.md#install-a-internal-hdd-default--recommended) has a table of the common ones. It
also stops when the PS3 already has a Walnut; `--force` erases that one after it has said what goes and you
type `yes`. An installed Walnut goes with all your files in it, so update it with apt instead unless you
mean to start over.

## 4. First boot

On the console, in the XMB, open `Custom Firmware Tools` -> `Hard Ware Information / OtherOS` ->
`Set OtherOS Boot Flag`. The console restarts into Petitboot, the boot menu on a dark blue background. Pick
`walnut` with the keyboard (`walnut-usb` for a USB install) and press Enter: Petitboot waits until you do.

On an internal install, the first boot unpacks the system: it takes several minutes and prints its
progress. Then the first-boot wizard (`walnut-firstboot`) asks for your keyboard layout, a user name and
password, the console's name on the network, the time zone, the clock if it is wrong, and whether to turn
on SSH. Until the desktop starts the keys still type the US layout, so choose a password whose keys are in
the same place on both layouts, or change it later with `passwd`. The desktop starts when you finish.
[INSTALL.md](../INSTALL.md#5-first-boot--setup-wizard) describes each screen.

The flag works for one session: every reboot or shutdown from Walnut lands in GameOS, and you set the flag
again to start Walnut. If Walnut doesn't start, hold the power button to turn the console off and follow
[the recovery steps](../INSTALL.md#recovery-via-petitboot).

## 5. After the first boot

- **Back up the boot files** (internal install only). GameOS can clear the small partition that holds
  Walnut's boot menu entry, its kernel and the image's block map; Walnut then no longer boots. With a copy
  on your PC, `repair` puts them back; without one, the way back is a new install. Reboot into GameOS and
  run `backup` on the PC, and again after each kernel update. After a `repair`, start Walnut, run
  `sudo ps3-update-kboot` in a terminal, then take a new backup.
- **Plug in the DualShock 3 once** with its cable. That pairs it, and afterwards the PS button connects it
  without the cable.
- **Open Walnut Games** from the panel, set the `Medal` filter to `Platinum`, install a game and press
  **Play**. The games come over the network.
- **Update** from a text console (`Ctrl+Alt+F2`) with no heavy program open. The console has 256 MB of
  RAM, and a big upgrade next to a browser can run out of it.

Something not working? See [report-a-problem.md](report-a-problem.md).

## The commands in one place

On the PC, in the unpacked release folder (on Windows, `py` instead of `python3`; `PS3-IP` is the
console's address):

```bash
python3 walnut-install check --host PS3-IP              # what the PS3 has; writes nothing
python3 walnut-install internal --host PS3-IP --dry-run # checks the release, shows the plan
python3 walnut-install internal --host PS3-IP           # the install to the internal disk
python3 walnut-install usb --dry-run                    # or a USB disk (Linux only): the plan
python3 walnut-install usb                              # the USB install
python3 walnut-install backup --host PS3-IP             # after the first boot and each kernel update
python3 walnut-install repair --host PS3-IP             # the walnut entry is gone: run beside walnut-backups/
```

On the PS3, from a text console:

```bash
sudo apt update && sudo apt full-upgrade
```

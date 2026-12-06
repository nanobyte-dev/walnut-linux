# Walnut Installer (`walnut-install`)

The PC side of installing Walnut Linux on a PlayStation 3. One file, Python's standard library only, with
`tools/ssdimg/stamp.py` (the image's format and the upload; `lib/stamp.py` in the release archive), loaded
only from beside the script's real path, never from the current folder or Python's path. The
release archive's `README.TXT` (from `README.release` here) is what a newcomer reads; `docs/INSTALL.md` is
the full guide.

It runs on Linux and Windows (`py walnut-install ...`); macOS is untested. The internal install, `check`,
`backup`, `repair` and `uninstall` need only the network; the USB install needs a Linux PC.

## Python

It needs **Python 3.8** or newer: the floor CI's Windows job tests (`.github/workflows/walnut-tests.yml`, job
`windows`: Python 3.8 and the newest; the USB install's tests are Linux only). The version check at the top of
`walnut-install` (`MIN_PYTHON`) says so in a sentence on Python 3.6 and 3.7, which parse the file; an older
Python stops at the first f-string with a SyntaxError before it. Measured in containers: the installer's tests
(`test_walnut_install.py`) and stamp.py's (`test_ssdimg.py StampFormat StampFiles InstallManifest`) pass in
`python:3.8-slim` to `python:3.10-slim` and on the newest Python on the PC, and 3.6 and 3.7 get the sentence.
To measure again (no network inside, nothing written outside the copy):

```bash
d=build/tmp/py-min; mkdir -p $d/system/installer $d/tools/ssdimg $d/packages/walnut/system/ps3-boot
cp system/installer/walnut-install system/installer/test_walnut_install.py $d/system/installer/
cp tools/ssdimg/stamp.py tools/ssdimg/test_ssdimg.py tools/ssdimg/ps3-imgmap $d/tools/ssdimg/
cp packages/walnut/system/ps3-boot/safe.args $d/packages/walnut/system/ps3-boot/
for v in 3.7 3.8 3.10; do docker run --rm --network none --user "$(id -u):$(id -g)" -v "$PWD/$d":/w:Z -w /w \
  python:$v-slim sh -c 'python3 -I system/installer/test_walnut_install.py &&
  python3 -I tools/ssdimg/test_ssdimg.py StampFormat StampFiles InstallManifest'; done
```

## Commands

All of them but `usb` talk to the PS3 in GameOS over webMAN MOD's FTP server alone (port 21; `--host`, or
`$PS3_IP`; never its web server), and connect before any slow local work, so a wrong address or a stopped FTP server is found at
once and said in one sentence (no traceback).

| Command | What it does |
|---|---|
| `internal --host IP [--size 16G] [--force]` | Streams the stamped image to `/dev_hdd0/linux/walnut.img`, then the system, the boot files, Petitboot's `walnut` and `walnut-safe` entries, the spare boot files (`/dev_hdd0/linux/walnut-good`) and, last, the install manifest. Before the upload: the PS3's free space (the image and `FREE_MARGIN`, 1 GiB: 17 GB for 16G) and what is already there. |
| `check --host IP [--save-trailer FILE]` | Reads only, over FTP (login, `SIZE`, `RETR` of small files, `NLST`, `LIST`): webMAN's greeting, the free space, whether a Walnut image or install is there, and Walnut's menu entries. `--save-trailer` saves the last line of webMAN's reply to the `LIST` (the free space; the real test fixture) in a file on the PC. |
| `backup --host IP` | Copies dev_hdd1's `kboot.conf`, the `/linux/boot/` files Walnut's menu entries boot and the image's state folder (`/linux/walnut/`: `boot.map`, its sha256, `state`) to `./walnut-backups/YYYYMMDD-HHMMSS/` with a `backup.txt` of their sha256. Only of a finished install (state `installed`, the map of the same image), and only names any PC can keep (no Windows device name such as `CON` or `NUL`, no name ending in a dot, no two that differ only in case); a copy that stops leaves nothing. Run it after the first boot and after each kernel update. |
| `repair --host IP [--from DIR]` | Puts back, from the newest backup, Walnut's missing files on dev_hdd1 (a damaged map too) and, when the menu has no working `walnut` entry, the backup's walnut lines with the other systems' lines kept. Refuses when the image is gone, is another size than the backup's map says, an install is pending, or dev_hdd1 has an intact map that differs. Then: boot Walnut and run `sudo ps3-update-kboot`. |
| `uninstall --host IP` | Lists, then after a typed `yes` removes: Walnut's lines of `kboot.conf` (the file goes when nothing else is left), the kernels and initramfs files only Walnut's entries boot, the state folder, the install's files, `walnut-good` and the image. Files one by one; a folder only when it is Walnut's own and empty. |
| `usb [--disk /dev/sdX] [--swap-gib N]` | Lists the USB disks (`lsblk -J`: model and size) to pick one by number, or takes `--disk`; refuses a disk that isn't a whole USB disk, is mounted, holds the PC's root, or has under 5 GiB; re-runs itself with `sudo`; asks for the disk's model typed out (no option skips it); partitions (swap: 4 GiB, 1 GiB on disks under 14 GiB), formats for Petitboot and unpacks the system. |

`internal` and `usb` take `--release-dir` (default: the folder `walnut-install` is in, in a release archive)
and `--dry-run` (checks the release and prints the plan; nothing goes to the PS3 or a disk). They check every
file against the archive's `SHA256SUMS` (POSIX paths on every PC) and, when the folder was unpacked next to
the downloaded `walnut-VERSION.tar` and its `SHA256SUMS`, the tar too.

## How it reads webMAN

From webMAN MOD's source (aldostools/webMAN-MOD at 9e2952e1):

- **Free space:** webMAN's reply to a `LIST` of `/dev_hdd0` ends in
  `226 [/dev_hdd0] [ 101.4 GB free CPU: 62C | RSX: 58C]` (`include/ftp.h`, the `LIST` command), the
  only source. It is whole GiB rounded down (`include/file/file_size.h`; the digit after the point is not
  a fraction), so only the integer part is read; no number is a warning, not a refusal. webMAN's web
  server is never asked: its status page has the same number, but a query on that page is a fan command
  webMAN saves, a visit writes webMAN's allowed-address setting, and the page shows the console's IDs.
- **Reads:** `SIZE`, `RETR`, `NLST`, `LIST`, `TYPE` and `PASV` only stat, open read-only and read in
  `include/ftp.h`; that is all `check` sends, so its "Nothing was written to the PS3" holds.
- **Folders:** webMAN's `RMD` deletes a folder with everything in it, so `uninstall` removes files with
  `DELE` and a folder only when it is Walnut's own and its listing succeeded and came back empty.
- **Limits:** nothing the server sends is read past a limit (64 KiB for the menu, state and manifests,
  64 MiB for the block map and each boot file, 256 MiB for a backup, 10000 names in a listing), and its
  greeting and replies reach the terminal as printable ASCII only. Something else answering at the PS3's
  address can't fill the PC's memory or disk, or write escape sequences to the terminal.
- **An upload that stops:** webMAN keeps what arrived when the PC closes the connection, and deletes the
  file on a network error. The installer never resumes; it says to run the same command with `--force`,
  which asks first and says whether the person's files are in what it replaces.

## Tests

`python3 -I system/installer/test_walnut_install.py` (`tools/run-tests.sh --only walnut-install`). The PS3 is
a model of webMAN's FTP server (`FakeConsole`) that the installer's own `ftplib` sessions talk to; its `LIST`
trailer is a synthetic fixture, to be replaced by the line `check --save-trailer` captures from a console. No
root, no block device, no network: any other connection is refused and fails the test that made it.

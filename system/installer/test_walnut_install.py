#!/usr/bin/env python3
"""Tests for system/installer/walnut-install (docs/release/ALPHA.md M5, docs/release plan Part 3b).

Unit tests with no root permissions, no real block devices, and no real network: the PS3 is FakeConsole, a
model of webMAN MOD's FTP server (its replies as webMAN's include/ftp.h writes them) that the installer's own
ftplib sessions talk to, and the free space comes from a synthetic LIST trailer. Any other network connection
fails the test that made it. Runs on Linux and Windows; the USB install's tests are Linux only (it partitions
with Linux's tools).
"""

import ast
import ftplib
import hashlib
from importlib.machinery import SourceFileLoader
import importlib.util
import io
import json
import ntpath
import os
from pathlib import Path
import posixpath
import socket
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

# Import walnut-install by path
INSTALLER_DIR = Path(__file__).resolve().parent
INSTALLER_PATH = INSTALLER_DIR / "walnut-install"
SAFE = INSTALLER_DIR.parent.parent / "packages/walnut/system/ps3-boot/safe.args"
loader = SourceFileLoader("walnut_install", str(INSTALLER_PATH))
spec = importlib.util.spec_from_loader("walnut_install", loader)
walnut_install = importlib.util.module_from_spec(spec)
loader.exec_module(walnut_install)
STAMP = walnut_install.get_stamp_module()

LINUX = sys.platform.startswith("linux")
linux_only = unittest.skipUnless(LINUX, "the USB install is Linux only")
GIB = 1 << 30
MIB = 1 << 20

# SYNTHETIC fixture: the last line of webMAN's reply to a LIST of /dev_hdd0, written from include/ftp.h (the LIST
# command: "%d [%s] [%s %s]" with free_size() and the temperatures; webMAN-MOD 9e2952e1). Replace it with the
# line `walnut-install check --host IP --save-trailer FILE` saves from a console (docs/TESTS.md), and note the
# webMAN version it came from here.
LIST_REPLY = "226 [/dev_hdd0] [ 101.4 GB free CPU: 62C | RSX: 58C]"


def make_tar_xz(path, filenames_and_contents):
    """Create a minimal valid .tar.xz archive."""
    with tarfile.open(path, "w:xz") as tf:
        for fname, data in filenames_and_contents.items():
            ti = tarfile.TarInfo(fname)
            ti.size = len(data)
            ti.mtime = 0
            tf.addfile(ti, io.BytesIO(data))


def create_release_fixtures(release_dir, release="6.12.111+ps3.648", rootfs_files=None):
    """Populate release_dir with valid release files and matching SHA256SUMS."""
    rootfs_path = os.path.join(release_dir, "rootfs.tar.xz")
    make_tar_xz(rootfs_path, rootfs_files or {"test.txt": b"walnut alpha rootfs dummy\n"})

    kernel_path = os.path.join(release_dir, f"vmlinux-{release}")
    with open(kernel_path, "wb") as f:
        f.write(b"\x7fELFppc64dummykernel")

    initrd_path = os.path.join(release_dir, "initrd-walnut.img")
    with open(initrd_path, "wb") as f:
        f.write(b"initrdwalnutgeneric")

    args_path = os.path.join(release_dir, f"{release}.args")
    with open(args_path, "w", encoding="utf-8") as f:
        f.write("quiet splash\n")

    files = [rootfs_path, kernel_path, initrd_path, args_path]
    sums = []
    for fp in files:
        h = hashlib.sha256()
        with open(fp, "rb") as f:
            h.update(f.read())
        sums.append(f"{h.hexdigest()}  {os.path.basename(fp)}\n")

    sha256sums_path = os.path.join(release_dir, "SHA256SUMS")
    with open(sha256sums_path, "w", encoding="utf-8") as f:
        f.writelines(sums)

    return {
        "release_dir": release_dir,
        "rootfs": rootfs_path,
        "kernel": kernel_path,
        "initrd": initrd_path,
        "args_file": args_path,
        "sha256sums": sha256sums_path,
    }


def make_archive(d, rel="6.12.111+ps3.726"):
    """the release archive's layout (stamp.py prepare), with SHA256SUMS by POSIX paths"""
    boot, inst = os.path.join(d, "dev_hdd1", "linux", "boot"), os.path.join(d, "dev_hdd1", "linux", "install")
    os.makedirs(boot)
    os.makedirs(inst)
    os.makedirs(os.path.join(d, "dev_hdd0", "linux"))
    make_tar_xz(os.path.join(inst, "rootfs.tar.xz"), {"etc/hostname": b"walnut\n"})
    files = {f"dev_hdd1/linux/boot/vmlinux-{rel}": b"k", "dev_hdd1/linux/boot/initrd-walnut.img": b"i",
             f"dev_hdd1/linux/boot/{rel}.args": b"quiet\n", "dev_hdd1/kboot.conf": b"walnut='...'\n",
             "dev_hdd1/linux/install/install.conf": b"walnut-install 1\n", "dev_hdd0/linux/walnut.img.xz": b"xz"}
    for name, data in files.items():
        with open(os.path.join(d, *name.split("/")), "wb") as f:
            f.write(data)
    with open(os.path.join(d, "SHA256SUMS"), "w", newline="\n") as f:
        for name in ["dev_hdd1/linux/install/rootfs.tar.xz", *files]:
            with open(os.path.join(d, *name.split("/")), "rb") as b:
                f.write(f"{hashlib.sha256(b.read()).hexdigest()}  {name}\n")
    return boot, inst


# --- a model of the PS3's webMAN FTP server --------------------------------------------------------------

class FakeConsole:
    """dev_hdd0 and dev_hdd1 as webMAN's FTP server shows them: FS maps a POSIX path to bytes (a small file) or
    an int (the image's size only). LOG records every command; WRITES the ones that change something."""
    WRITES = ("STOR", "DELE", "RNFR", "RNTO", "MKD", "RMD", "APPE")

    def __init__(self, fs=None, welcome="220 webMAN ftpd 1.47.48", list_reply=LIST_REPLY):
        self.fs = dict(fs or {})
        self.dirs = {"/", "/dev_hdd0", "/dev_hdd1"}
        self.welcome = welcome
        self.list_reply = list_reply
        self.log = []
        self.connect_error = None
        self.login_error = None
        self.stor_fail = None     # (file name, exception): the image's STOR stops after half of it
        self.huge = {}            # path: N, a file of N zero bytes, sent in MiB pieces; SENT counts what went
        self.sent = 0
        self.list_fail = {}       # path: the exception its NLST raises (a refused or failed listing)
        self.list_lines = []      # the lines a LIST sends before its closing reply
        self.reads = ("CONNECT", "RETR", "LIST", "SIZE", "NLST", "QUIT")   # what an FTP read is logged as

    def writes(self):
        return [c for c in self.log if c[0] in self.WRITES]

    def isdir(self, d):
        return d in self.dirs or any(p.startswith(d.rstrip("/") + "/") for p in self.fs)

    def ftp_class(self):
        console = self

        class Session:
            def __init__(self, *a, **k):
                self.cwd_dir = "/"

            def connect(self, host, port=21, timeout=None):
                console.log.append(("CONNECT", "%s:%s" % (host, port)))
                if console.connect_error:
                    raise console.connect_error

            def getwelcome(self):
                return console.welcome

            def login(self, user="anonymous", passwd=""):
                if console.login_error:
                    raise console.login_error

            def voidcmd(self, cmd):
                return "200 OK"

            def path(self, p):
                return p if p.startswith("/") else posixpath.join(self.cwd_dir, p)

            def cwd(self, d):
                if not console.isdir(d):
                    raise ftplib.error_perm('550 File Error "%s"' % d)
                self.cwd_dir = d

            def mkd(self, d):
                console.log.append(("MKD", d))
                console.dirs.add(d)

            def size(self, p):
                p = self.path(p)
                console.log.append(("SIZE", p))
                if p not in console.fs:
                    raise ftplib.error_perm('550 File Error "%s"' % p)
                v = console.fs[p]
                return v if isinstance(v, int) else len(v)

            def retrbinary(self, cmd, callback, blocksize=8192, rest=None):
                p = self.path(cmd[5:])
                console.log.append(("RETR", p))
                if p in console.huge:
                    left = console.huge[p]
                    while left:
                        n = min(left, MIB)
                        console.sent += n
                        left -= n
                        callback(bytes(n))
                    return "226 OK"
                if not isinstance(console.fs.get(p), bytes):
                    raise ftplib.error_perm('550 File Error "%s"' % p)
                callback(console.fs[p])
                return "226 OK"

            def retrlines(self, cmd, callback=None):
                verb, _, arg = cmd.partition(" ")
                console.log.append((verb, arg))
                if verb == "NLST":   # ftplib's nlst() is this
                    if arg in console.list_fail:
                        raise console.list_fail[arg]
                    for n in self.names(arg):
                        callback(n)
                    return "226 OK"
                for line in console.list_lines:
                    callback(line)
                return console.list_reply

            def names(self, d):
                d = d.rstrip("/")
                return sorted({p[len(d) + 1:].split("/")[0] for p in console.fs if p.startswith(d + "/")}
                              | {".", ".."} if console.isdir(d) else set())

            def nlst(self, d):
                names = []
                self.retrlines("NLST " + d, names.append)
                return names

            def storbinary(self, cmd, f, blocksize=8192, callback=None):
                name = cmd[5:]
                p = self.path(name)
                console.log.append(("STOR", p))
                if isinstance(f, SizedStream):   # the image: its size, not 16 GiB of stamps
                    total = f.size
                    if console.stor_fail and console.stor_fail[0] == name:
                        console.fs[p] = total // 2   # webMAN keeps what came when the PC closes the connection
                        raise console.stor_fail[1]
                    f.done = total
                    console.fs[p] = total
                    return "226 OK"
                console.fs[p] = f.read()
                return "226 OK"

            def delete(self, p):
                p = self.path(p)
                console.log.append(("DELE", p))
                if p not in console.fs:
                    raise ftplib.error_perm('550 File Error "%s"' % p)
                del console.fs[p]

            def rename(self, a, b):
                a, b = self.path(a), self.path(b)
                console.log.append(("RNTO", "%s -> %s" % (a, b)))
                console.fs[b] = console.fs.pop(a)

            def rmd(self, d):
                console.log.append(("RMD", d))
                for p in [p for p in console.fs if p.startswith(d + "/")]:   # webMAN's RMD deletes everything in it
                    del console.fs[p]
                console.dirs.discard(d)

            def quit(self):
                console.log.append(("QUIT", ""))

        return Session


STREAM = STAMP.Stream


class SizedStream(STREAM):
    """stamp.py's image stream with its size kept, so FakeConsole takes the image without reading 16 GiB"""

    def __init__(self, uid, size, chunk=STAMP.MIB):
        STREAM.__init__(self, uid, size, chunk)
        self.size = size


NET = []   # every connection attempt outside FakeConsole: (host, port)


def no_network(*a, **k):
    """socket.create_connection and socket.socket.connect in the tests: recorded, and refused"""
    addr = a[-1] if a and isinstance(a[-1], tuple) else (a[0] if a else k.get("address"))
    NET.append(tuple(addr) if isinstance(addr, (tuple, list)) else addr)
    raise ConnectionRefusedError(111, "the tests make no network connections")


def run(argv, console=None, inputs=()):
    """walnut-install's main against CONSOLE: (exit code or SystemExit text, what it printed)"""
    answers = list(inputs)

    def fake_input(prompt=""):
        if not answers:
            raise EOFError
        return answers.pop(0)
    out = io.StringIO()
    patches = [patch("sys.stdout", out), patch("sys.stderr", out), patch("builtins.input", fake_input),
               patch.object(STAMP, "Stream", SizedStream),
               patch.object(socket, "create_connection", no_network),
               patch.object(socket.socket, "connect", lambda self, address: no_network(address))]
    if console is not None:
        patches.append(patch.object(ftplib, "FTP", console.ftp_class()))
    for p in patches:
        p.start()
    try:
        try:
            rc = walnut_install.main(argv)
        except SystemExit as e:
            rc = e.code
    finally:
        for p in reversed(patches):
            p.stop()
    if isinstance(rc, str):
        out.write(rc + "\n")
    return rc, out.getvalue()


class TestChecksumVerification(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fixtures = create_release_fixtures(self.tmp.name)
        with open(self.fixtures["sha256sums"]) as f:
            self.sums_all = f.readlines()

    def tearDown(self):
        self.tmp.cleanup()

    def test_checksum_good(self):
        info = walnut_install.verify_release_dir(self.tmp.name)
        self.assertEqual(info["release"], "6.12.111+ps3.648")
        self.assertEqual(info["rootfs"], self.fixtures["rootfs"])
        self.assertEqual(info["kernel"], self.fixtures["kernel"])
        self.assertEqual(info["initrd"], self.fixtures["initrd"])
        self.assertEqual(info["args_file"], self.fixtures["args_file"])
        self.assertEqual(len(info["verified_files"]), 4)

    def test_archive_layout(self):
        """the release archive, laid out like the two disks (stamp.py prepare); sums with paths"""
        rel = "6.12.111+ps3.726"
        d = os.path.join(self.tmp.name, "walnut-0.1.0")
        boot, inst = make_archive(d, rel)
        info = walnut_install.verify_release_dir(d)
        self.assertEqual(info["release"], rel)
        self.assertEqual(info["kernel"], os.path.join(boot, f"vmlinux-{rel}"))
        self.assertEqual(info["initrd"], os.path.join(boot, "initrd-walnut.img"))
        self.assertEqual(info["args_file"], os.path.join(boot, f"{rel}.args"))
        self.assertEqual(info["rootfs"], os.path.join(inst, "rootfs.tar.xz"))
        self.assertEqual(len(info["verified_files"]), 7)

    def test_archive_layout_under_windows_path_rules(self):
        """Windows: relpath answers with backslashes and SHA256SUMS names have slashes; the files are still
        found (H2: they weren't, and the install ended in 'No rootfs .tar.xz found')"""
        rel = "6.12.111+ps3.726"
        d = os.path.join(self.tmp.name, "walnut-0.1.0")
        make_archive(d, rel)

        class WinPath:
            sep = "\\"

            def relpath(self, p, start):
                return ntpath.relpath(p.replace("/", "\\"), start.replace("/", "\\"))

            def __getattr__(self, k):
                return getattr(os.path, k)

        class WinOS:
            sep = "\\"
            path = WinPath()

            def __getattr__(self, k):
                return getattr(os, k)

        self.assertEqual(WinOS().path.relpath(d + "/dev_hdd1/linux/boot/x", d), "dev_hdd1\\linux\\boot\\x")
        with patch.object(walnut_install, "os", WinOS()):
            info = walnut_install.verify_release_dir(d)
        self.assertEqual(info["release"], rel)
        self.assertTrue(info["rootfs"].endswith("rootfs.tar.xz"))
        self.assertTrue(info["initrd"].endswith("initrd-walnut.img"))

    def test_checksum_tampered(self):
        # Tamper with kernel file
        with open(self.fixtures["kernel"], "ab") as f:
            f.write(b"tampered")

        with self.assertRaises(ValueError) as ctx:
            walnut_install.verify_release_dir(self.tmp.name)
        self.assertIn("Checksum mismatch", str(ctx.exception))

    def test_checksum_missing_file(self):
        # Delete rootfs
        os.remove(self.fixtures["rootfs"])

        with self.assertRaises(ValueError) as ctx:
            walnut_install.verify_release_dir(self.tmp.name)
        self.assertIn("Missing file listed in SHA256SUMS", str(ctx.exception))

    def test_empty_sha256sums_fails(self):
        for text in ("", "\n", "# nothing\n"):
            with open(self.fixtures["sha256sums"], "w") as f:
                f.write(text)
            with self.assertRaises(ValueError) as ctx:
                walnut_install.verify_release_dir(self.tmp.name)
            self.assertIn("lists no files", str(ctx.exception))

    def test_garbled_sha256sums_fails(self):
        good = "".join(self.read_sums())
        for bad in ("garbage\n", "zz" * 32 + "  vmlinux-6.12.111+ps3.648\n", "abcd  rootfs.tar.xz\n",
                    "0" * 64 + "  ../escape\n", "0" * 64 + "  /etc/passwd\n", "0" * 64 + "  ..\\escape\n",
                    "0" * 64 + "  C:\\Windows\\x\n", "0" * 64 + "  c:x\n", "0" * 64 + "  a/../../x\n"):
            with open(self.fixtures["sha256sums"], "w") as f:
                f.write(good + bad)
            with self.assertRaises(ValueError, msg=bad):
                walnut_install.verify_release_dir(self.tmp.name)

    def read_sums(self):
        with open(self.fixtures["sha256sums"]) as f:
            return f.readlines()

    def test_files_come_from_the_verified_set(self):
        """a kernel, initrd or args file that SHA256SUMS does not list is never picked"""
        d = self.tmp.name
        # SHA256SUMS lists only the rootfs and kernel; the initrd and args file sit next to them unlisted
        lines = [l for l in self.read_sums() if "initrd" not in l and ".args" not in l]
        with open(self.fixtures["sha256sums"], "w") as f:
            f.writelines(lines)
        with self.assertRaises(ValueError) as ctx:
            walnut_install.verify_release_dir(d)
        self.assertIn("No initrd", str(ctx.exception))
        # an extra unlisted kernel next to the listed ones is ignored, not "multiple kernels"
        with open(os.path.join(d, "vmlinux-9.9.9"), "wb") as f:
            f.write(b"unlisted")
        with open(self.fixtures["sha256sums"], "w") as f:
            f.writelines(self.sums_all)
        info = walnut_install.verify_release_dir(d)
        self.assertEqual(info["kernel"], self.fixtures["kernel"])
        self.assertEqual(info["release"], "6.12.111+ps3.648")

    def test_unlisted_rootfs_is_not_used(self):
        d = self.tmp.name
        with open(os.path.join(d, "evil.tar.xz"), "wb") as f:
            f.write(b"x")
        os.remove(self.fixtures["rootfs"])
        lines = [l for l in self.read_sums() if "tar.xz" not in l]
        with open(self.fixtures["sha256sums"], "w") as f:
            f.writelines(lines)
        with self.assertRaises(ValueError) as ctx:
            walnut_install.verify_release_dir(d)
        self.assertIn("No rootfs", str(ctx.exception))

    def test_checksum_missing_sha256sums(self):
        os.remove(self.fixtures["sha256sums"])

        with self.assertRaises(ValueError) as ctx:
            walnut_install.verify_release_dir(self.tmp.name)
        self.assertIn("SHA256SUMS not found", str(ctx.exception))


class TestOuterSums(unittest.TestCase):
    """L3: the downloaded tar against the SHA256SUMS beside it, when both sit next to the unpacked folder"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = os.path.join(self.tmp.name, "walnut-0.1.0")
        os.makedirs(self.d)
        self.tar = os.path.join(self.tmp.name, "walnut-0.1.0.tar")
        with open(self.tar, "wb") as f:
            f.write(b"the release tar")

    def tearDown(self):
        self.tmp.cleanup()

    def sums(self, h):
        with open(os.path.join(self.tmp.name, "SHA256SUMS"), "w") as f:
            f.write("%s  MANIFEST\n%s  walnut-0.1.0.tar\n" % ("1" * 64, h))

    def test_match_mismatch_and_nothing_to_check(self):
        self.assertIsNone(walnut_install.check_outer_sums(self.d))          # no SHA256SUMS next to it
        self.sums(hashlib.sha256(b"the release tar").hexdigest())
        with patch("sys.stdout", io.StringIO()) as out:
            self.assertTrue(walnut_install.check_outer_sums(self.d))
        self.assertIn("matches the SHA256SUMS", out.getvalue())
        self.sums("0" * 64)
        with self.assertRaises(ValueError) as cm:
            walnut_install.check_outer_sums(self.d)
        self.assertIn("Download the release again", str(cm.exception))
        os.remove(self.tar)                                                   # the tar deleted after unpacking
        self.assertIsNone(walnut_install.check_outer_sums(self.d))


@linux_only
class TestUSBDiskRefusals(unittest.TestCase):
    def test_refusal_not_usb(self):
        def fake_runner(cmd):
            # lsblk -dno TRAN /dev/sda -> sata
            if "TRAN" in cmd:
                return "sata\n"
            if "TYPE" in cmd:
                return "disk\n"
            return ""

        with self.assertRaises(ValueError) as ctx:
            walnut_install.check_usb_disk("/dev/sda", cmd_runner=fake_runner, mounts_text="")
        self.assertIn("not 'usb'", str(ctx.exception))

    def test_refusal_partition_instead_of_disk(self):
        def fake_runner(cmd):
            if "TYPE" in cmd:
                return "part\n"
            if "TRAN" in cmd:
                return "usb\n"
            return ""

        with self.assertRaises(ValueError) as ctx:
            walnut_install.check_usb_disk("/dev/sdb1", cmd_runner=fake_runner, mounts_text="")
        self.assertIn("not a whole disk", str(ctx.exception))

    def test_refusal_mounted_lsblk(self):
        def fake_runner(cmd):
            if "TYPE" in cmd:
                return "disk\n"
            if "TRAN" in cmd:
                return "usb\n"
            if "MOUNTPOINT" in cmd:
                return "/media/usbdisk\n"
            return ""

        with self.assertRaises(ValueError) as ctx:
            walnut_install.check_usb_disk("/dev/sdb", cmd_runner=fake_runner, mounts_text="")
        self.assertIn("currently mounted", str(ctx.exception))

    def test_refusal_mounted_proc_mounts(self):
        def fake_runner(cmd):
            if "TYPE" in cmd:
                return "disk\n"
            if "TRAN" in cmd:
                return "usb\n"
            if "MOUNTPOINT" in cmd:
                return "\n"
            return ""

        mounts = "/dev/sdb1 /mnt/data ext4 rw 0 0\n"
        with self.assertRaises(ValueError) as ctx:
            walnut_install.check_usb_disk("/dev/sdb", cmd_runner=fake_runner, mounts_text=mounts)
        self.assertIn("mounted at /mnt/data", str(ctx.exception))

    def test_refusal_root_disk(self):
        def fake_runner(cmd):
            if "TYPE" in cmd:
                return "disk\n"
            if "TRAN" in cmd:
                return "usb\n"
            if "MOUNTPOINT" in cmd:
                return "\n"
            if "PKNAME" in cmd:
                return "sdb\n"
            return ""

        mounts = "/dev/sdb2 / ext4 rw,relatime 0 0\n"
        with self.assertRaises(ValueError) as ctx:
            walnut_install.check_usb_disk("/dev/sdb", cmd_runner=fake_runner, mounts_text=mounts)
        self.assertIn("PC root", str(ctx.exception))

    def test_size_in_bytes(self):
        def runner(cmd):
            return {"TYPE": "disk\n", "TRAN": "usb\n", "MOUNTPOINT": "\n", "MODEL": "Cruzer\n", "SERIAL": "S\n"}.get(
                cmd[-2], "14.9G\n" if cmd[1] == "-dno" else "16008609792\n")
        info = walnut_install.check_usb_disk("/dev/sdb", cmd_runner=runner, mounts_text="")
        self.assertEqual(info["bytes"], 16008609792)
        self.assertEqual(info["size"], "14.9G")


LSBLK = {"blockdevices": [
    {"name": "sda", "type": "disk", "tran": "sata", "size": 500107862016, "model": "Samsung SSD 860", "serial": "X"},
    {"name": "sdb", "type": "disk", "tran": "usb", "size": "16008609792", "model": "Cruzer Blade  ", "serial": "4C53"},
    {"name": "sdc", "type": "disk", "tran": "usb", "size": 8004304896, "model": None, "serial": None},
    {"name": "sr0", "type": "rom", "tran": "usb", "size": 1073741312, "model": "DVD", "serial": "D"},
    {"name": "sdd;rm", "type": "disk", "tran": "usb", "size": 8004304896, "model": "evil", "serial": ""},
]}


@linux_only
class TestUSBPickerAndSize(unittest.TestCase):
    """I9 and M9: USB disks listed with model and size and picked by number; a disk too small refused, its
    size said, before anything is written; the swap scaled down on small disks"""

    def test_lists_only_usb_whole_disks(self):
        disks = walnut_install.list_usb_disks(lambda cmd: json.dumps(LSBLK))
        self.assertEqual([d["disk"] for d in disks], ["/dev/sdb", "/dev/sdc"])
        self.assertEqual(disks[0]["model"], "Cruzer Blade")
        self.assertEqual(disks[0]["bytes"], 16008609792)
        self.assertEqual(disks[1]["model"], "")

    def test_pick_by_number(self):
        disks = walnut_install.list_usb_disks(lambda cmd: json.dumps(LSBLK))
        with patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(walnut_install.pick_usb_disk(disks, lambda p: "2"), "/dev/sdc")
        self.assertIn("1. /dev/sdb  Cruzer Blade  14.9 GiB (16.0 GB)", out.getvalue())
        self.assertIn("2. /dev/sdc  (no model name)  7.5 GiB (8.0 GB)", out.getvalue())
        for answer in ("", "0", "3", "sdb", "/dev/sdb"):
            with patch("sys.stdout", io.StringIO()), self.assertRaises(SystemExit, msg=answer):
                walnut_install.pick_usb_disk(disks, lambda p: answer)

    def test_no_usb_disk(self):
        with self.assertRaises(ValueError) as cm:
            walnut_install.pick_usb_disk([])
        self.assertIn("No USB disk found", str(cm.exception))

    def test_swap_and_minimum(self):
        f = walnut_install.usb_swap_gib
        self.assertEqual(f(16008609792), 4)       # sold as 16 GB: 14.9 GiB
        self.assertEqual(f(8004304896), 1)        # sold as 8 GB: 7.45 GiB
        self.assertEqual(f(64 * GIB, 2), 2)
        for small in (4004000000, 5 * GIB - 1):
            with self.assertRaises(ValueError) as cm:
                f(small)
            self.assertIn("needs at least 5 GiB", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            f(8004304896, 4)
        self.assertIn("smaller --swap-gib", str(cm.exception))

    def test_picker_then_checks_then_sudo(self):
        """no --disk: the list, the picked disk's checks, sudo with --disk named (the root run confirms by model)"""
        execs = []

        def fake_exec(f, argv):
            execs.append(argv)
            raise SystemExit(0)
        with tempfile.TemporaryDirectory() as d:
            create_release_fixtures(d)
            info = {"disk": "/dev/sdb", "model": "Cruzer Blade", "serial": "S", "size": "14.9G", "bytes": 16008609792}
            with patch.object(walnut_install, "run_cmd", lambda cmd: json.dumps(LSBLK)), \
                    patch.object(walnut_install, "check_usb_disk", lambda disk: dict(info, disk=disk)), \
                    patch("os.geteuid", lambda: 1000), patch("os.execvp", fake_exec):
                rc, out = run(["usb", "--release-dir", d], inputs=["1"])
        self.assertEqual(execs[0][execs[0].index("--disk") + 1], "/dev/sdb")
        self.assertNotIn("--swap-gib", execs[0])

    def test_too_small_disk_refused_before_sudo(self):
        with tempfile.TemporaryDirectory() as d:
            create_release_fixtures(d)
            info = {"disk": "/dev/sdz", "model": "Tiny", "serial": "S", "size": "3.7G", "bytes": 4004000000}
            with patch.object(walnut_install, "check_usb_disk", lambda disk: dict(info)), \
                    patch("os.execvp", lambda *a: self.fail("sudo")):
                rc, out = run(["usb", "--release-dir", d, "--disk", "/dev/sdz"])
        self.assertIn("needs at least 5 GiB", out)
        self.assertIn("3.7 GiB (4.0 GB)", out)

    def test_lsblk_failure_is_one_sentence(self):
        with tempfile.TemporaryDirectory() as d:
            create_release_fixtures(d)
            with patch.object(walnut_install, "run_cmd",
                              lambda cmd: (_ for _ in ()).throw(walnut_install.DiskToolError("Command lsblk failed: not a block device"))):
                rc, out = run(["usb", "--release-dir", d, "--disk", "/dev/sdz"])
        self.assertIn("Can't read the PC's disks", out)
        self.assertNotIn("Traceback", out)


class TestUSBOnOtherSystems(unittest.TestCase):
    def test_refused_with_a_sentence(self):
        with patch.object(walnut_install.sys, "platform", "win32"):
            rc, out = run(["usb", "--release-dir", ".", "--disk", "x"])
        self.assertIn("needs a Linux PC", out)


@linux_only
class TestSfdiskAndMkfsGeneration(unittest.TestCase):
    def test_sfdisk_script(self):
        script = walnut_install.generate_sfdisk_script("a1b2c3d4", swap_gib=4)
        lines = script.strip().splitlines()
        self.assertEqual(lines[0], "label: dos")
        self.assertEqual(lines[1], "label-id: 0xa1b2c3d4")
        self.assertEqual(lines[2], "size=4GiB, type=82")
        self.assertEqual(lines[3], "type=83")

    def test_sfdisk_script_custom_swap(self):
        script = walnut_install.generate_sfdisk_script("12345678", swap_gib=2)
        self.assertIn("size=2GiB, type=82", script)

    def test_mkfs_args(self):
        args = walnut_install.generate_mkfs_args("/dev/sdb2")
        self.assertEqual(args[0], "mkfs.ext4")
        self.assertIn("-L", args)
        self.assertEqual(args[args.index("-L") + 1], "ps3root")
        self.assertIn("-O", args)
        self.assertEqual(args[args.index("-O") + 1], "^metadata_csum,^metadata_csum_seed,^64bit,^orphan_file")
        self.assertEqual(args[-1], "/dev/sdb2")

    def test_mkswap_args(self):
        args = walnut_install.generate_mkswap_args("/dev/sdb1")
        self.assertEqual(args, ["mkswap", "-L", "ps3swap", "/dev/sdb1"])

    def test_dry_run_output(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            create_release_fixtures(tmp.name)
            fake_disk_info = {
                "disk": "/dev/sdb",
                "model": "TEST_USB_DRIVE",
                "serial": "12345678",
                "size": "64G",
                "bytes": 64 * GIB,
            }
            with patch.object(walnut_install, "check_usb_disk", return_value=fake_disk_info):
                with patch("sys.stdout", new=io.StringIO()) as fake_out:
                    walnut_install.main(["usb", "--release-dir", tmp.name, "--disk", "/dev/sdb", "--dry-run"])
                    output = fake_out.getvalue()

            # Verify sfdisk script in dry run output
            self.assertIn("label: dos", output)
            self.assertIn("label-id: 0x", output)
            self.assertIn("size=4GiB, type=82", output)
            self.assertIn("type=83", output)

            # Verify mkfs arguments in dry run output
            self.assertIn("mkfs.ext4", output)
            self.assertIn("-L ps3root", output)
            self.assertIn("^metadata_csum,^metadata_csum_seed,^64bit,^orphan_file", output)
            self.assertIn("mkswap -L ps3swap", output)
        finally:
            tmp.cleanup()


@linux_only
class TestRootConfigurationFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root_dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_fstab(self):
        walnut_install.write_fstab(self.root_dir, "a1b2c3d4")
        fstab_path = os.path.join(self.root_dir, "etc", "fstab")
        self.assertTrue(os.path.isfile(fstab_path))
        with open(fstab_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("PARTUUID=a1b2c3d4-02  /     ext4   defaults,noatime  0 1", content)
        self.assertIn("PARTUUID=a1b2c3d4-01  none  swap   sw,pri=200,noauto 0 0", content)
        self.assertIn("tmpfs                 /tmp  tmpfs  defaults,size=64M 0 0", content)

    def test_update_ps3_boot_new(self):
        walnut_install.update_ps3_boot(self.root_dir, "a1b2c3d4")
        conf_path = os.path.join(self.root_dir, "etc", "default", "ps3-boot")
        self.assertTrue(os.path.isfile(conf_path))
        with open(conf_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertEqual(
            content.strip(),
            'PS3_ROOT_ARGS="root=PARTUUID=a1b2c3d4-02 rootfstype=ext4 ro rootwait"',
        )

    def test_update_ps3_boot_existing(self):
        conf_path = os.path.join(self.root_dir, "etc", "default", "ps3-boot")
        os.makedirs(os.path.dirname(conf_path), exist_ok=True)
        with open(conf_path, "w", encoding="utf-8") as f:
            f.write('# config\nPS3_ROOT_ARGS="root=/dev/sda2 ro"\nPS3_DEFAULT=release\n')

        walnut_install.update_ps3_boot(self.root_dir, "a1b2c3d4")
        with open(conf_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn('PS3_ROOT_ARGS="root=PARTUUID=a1b2c3d4-02 rootfstype=ext4 ro rootwait"', content)
        self.assertIn("PS3_DEFAULT=release", content)
        self.assertNotIn("/dev/sda2", content)

    def test_write_kboot_conf(self):
        walnut_install.write_kboot_conf(self.root_dir, "6.12.111+ps3.648", "a1b2c3d4", "quiet splash")
        kboot_path = os.path.join(self.root_dir, "etc", "kboot.conf")
        self.assertTrue(os.path.isfile(kboot_path))
        with open(kboot_path, "r", encoding="utf-8") as f:
            content = f.read()

        expected = "walnut-usb='/boot/vmlinux-6.12.111+ps3.648 root=PARTUUID=a1b2c3d4-02 rootfstype=ext4 ro rootwait quiet splash'\n"
        self.assertIn(expected, content)

    def test_write_kboot_conf_safe_entry(self):
        """walnut-usb-safe: walnut-usb's line with the safe words at its end, a label of its own (not dev_hdd1's
        walnut or walnut-safe); none without words"""
        walnut_install.write_kboot_conf(self.root_dir, "6.12.111+ps3.648", "a1b2c3d4", "quiet splash",
                                        ["spu_base.enum_shared=0"])
        with open(os.path.join(self.root_dir, "etc", "kboot.conf"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        entry = "/boot/vmlinux-6.12.111+ps3.648 root=PARTUUID=a1b2c3d4-02 rootfstype=ext4 ro rootwait quiet splash"
        self.assertEqual(lines[1:], [f"walnut-usb='{entry}'", f"walnut-usb-safe='{entry} spu_base.enum_shared=0'"])

    def test_safe_args_read_from_the_unpacked_system(self):
        """the USB install reads the unpacked system's /usr/share/ps3-boot/safe.args with stamp.py's parser
        (the shipped file gives spu_base.enum_shared=0; a bad word is left out); a symbolic link on the way,
        a non-regular file or no file: no words"""
        stamp_mod = walnut_install.get_stamp_module()
        d = os.path.join(self.root_dir, "usr", "share", "ps3-boot")
        os.makedirs(d)
        with patch("sys.stdout", new=io.StringIO()) as out:
            self.assertEqual(walnut_install.read_safe_args(self.root_dir, stamp_mod), [])
            self.assertIn("no walnut-usb-safe entry", out.getvalue())
        with open(os.path.join(d, "safe.args"), "wb") as f:
            f.write(SAFE.read_bytes() + b"\nbad'word ok=1\n")
        with patch("sys.stderr", new=io.StringIO()):
            words = walnut_install.read_safe_args(self.root_dir, stamp_mod)
        self.assertIn("spu_base.enum_shared=0", words)
        self.assertEqual(words[-1], "ok=1")
        self.assertNotIn("bad'word", words)
        # the file a symbolic link, or a directory on the way one: refused
        outside = os.path.join(self.root_dir, "outside")
        with open(outside, "w") as f:
            f.write("init=/bin/sh\n")
        os.replace(os.path.join(d, "safe.args"), os.path.join(self.root_dir, "kept"))
        os.symlink(outside, os.path.join(d, "safe.args"))
        with patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(walnut_install.read_safe_args(self.root_dir, stamp_mod), [])
        os.unlink(os.path.join(d, "safe.args"))
        os.rename(d, d + ".real")
        os.symlink(d + ".real", d)
        os.replace(os.path.join(self.root_dir, "kept"), os.path.join(d + ".real", "safe.args"))
        with patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(walnut_install.read_safe_args(self.root_dir, stamp_mod), [])
        os.unlink(d)
        os.makedirs(os.path.join(d, "safe.args"))
        with patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(walnut_install.read_safe_args(self.root_dir, stamp_mod), [])

    def test_root_writes_follow_no_link(self):
        """the unpacked system's files are written only as regular files in real folders: a symbolic link (the
        file, or a folder on the way) or a FIFO planted in the tree is refused and nothing outside is written"""
        outside = os.path.join(self.tmp.name, "outside")
        os.makedirs(outside)
        root = os.path.join(self.tmp.name, "root")
        os.makedirs(root)
        os.symlink(outside, os.path.join(root, "etc"))   # /etc a link
        with self.assertRaises(ValueError) as cm:
            walnut_install.write_fstab(root, "a1b2c3d4")
        self.assertIn("The unpacked system's /etc/fstab is not a plain file in plain folders", str(cm.exception))
        self.assertEqual(os.listdir(outside), [])
        os.unlink(os.path.join(root, "etc"))
        os.makedirs(os.path.join(root, "etc", "default"))
        victim = os.path.join(outside, "passwd")
        with open(victim, "w") as f:
            f.write("root:x:0:0\n")
        for rel, write in (("etc/fstab", lambda: walnut_install.write_fstab(root, "a1b2c3d4")),
                           ("etc/default/ps3-boot", lambda: walnut_install.update_ps3_boot(root, "a1b2c3d4")),
                           ("etc/kboot.conf", lambda: walnut_install.write_kboot_conf(root, "1", "a1b2c3d4", ""))):
            os.symlink(victim, os.path.join(root, rel))   # the file a link
            with self.assertRaises(ValueError):
                write()
            with open(victim) as f:
                self.assertEqual(f.read(), "root:x:0:0\n")
            os.unlink(os.path.join(root, rel))
        os.symlink(outside, os.path.join(root, "boot"))   # the kernel's folder a link
        with self.assertRaises(ValueError):
            walnut_install.write_root_file(root, "boot/vmlinux-1", b"kernel")
        self.assertEqual(sorted(os.listdir(outside)), ["passwd"])
        os.mkfifo(os.path.join(root, "etc", "kboot.conf"))   # not a regular file: refused, not opened
        with self.assertRaises(ValueError):
            walnut_install.write_kboot_conf(root, "1", "a1b2c3d4", "")
        os.unlink(os.path.join(root, "etc", "kboot.conf"))
        walnut_install.write_kboot_conf(root, "1", "a1b2c3d4", "")   # and in a plain tree it writes
        self.assertTrue(os.path.isfile(os.path.join(root, "etc", "kboot.conf")))

    def test_write_kboot_conf_no_args(self):
        walnut_install.write_kboot_conf(self.root_dir, "6.12.111+ps3.648", "a1b2c3d4", "")
        kboot_path = os.path.join(self.root_dir, "etc", "kboot.conf")
        with open(kboot_path, "r", encoding="utf-8") as f:
            content = f.read()

        expected = "walnut-usb='/boot/vmlinux-6.12.111+ps3.648 root=PARTUUID=a1b2c3d4-02 rootfstype=ext4 ro rootwait'\n"
        self.assertIn(expected, content)


class TestInternalDryRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fixtures = create_release_fixtures(self.tmp.name)
        self.stamp_mod = walnut_install.get_stamp_module()

    def tearDown(self):
        self.tmp.cleanup()

    def test_internal_dry_run_calls_stamp_with_right_arguments(self):
        with patch.object(self.stamp_mod, "install") as mock_install:
            with patch("sys.stdout", new=io.StringIO()):
                walnut_install.main([
                    "internal",
                    "--release-dir", self.tmp.name,
                    "--size", "16G",
                    "--swap-mib", "1024",
                    "--host", "192.0.2.1",
                    "--dry-run",
                ])

            mock_install.assert_called_once()
            call_args = mock_install.call_args[0][0]
            self.assertEqual(call_args.size, "16G")
            self.assertEqual(call_args.swap_mib, 1024)
            self.assertEqual(call_args.host, "192.0.2.1")
            self.assertEqual(call_args.release, "6.12.111+ps3.648")
            self.assertEqual(call_args.image, "/linux/walnut.img")
            self.assertEqual(call_args.rootfs, self.fixtures["rootfs"])
            self.assertEqual(call_args.kernel, self.fixtures["kernel"])
            self.assertEqual(call_args.initrd, self.fixtures["initrd"])
            self.assertEqual(call_args.args_file, self.fixtures["args_file"])

    def test_internal_dry_run_executes_with_mock_ftp(self):
        # Runs end-to-end through stamp_mod.install with dry-run FTP mock
        with patch("sys.stdout", new=io.StringIO()) as fake_out, patch("sys.stderr", new=io.StringIO()), \
                patch.object(socket, "create_connection", no_network):
            rc = walnut_install.main([
                "internal",
                "--release-dir", self.tmp.name,
                "--size", "16G",
                "--swap-mib", "1024",
                "--host", "192.0.2.1",
                "--dry-run",
            ])
            output = fake_out.getvalue()

        self.assertEqual(rc, 0)
        # Check printed pre-steps and post-steps
        self.assertIn("Walnut Internal Install", output)
        self.assertIn("dev_hdd0/linux/walnut.img", output)
        self.assertIn("What to do next on your PS3", output)
        self.assertIn("set the boot flag to OtherOS", output)
        self.assertIn("select 'walnut'", output)
        self.assertIn("this install needs 17 GB", output)
        self.assertIn("walnut-install backup --host 192.0.2.1", output)
        with patch.object(walnut_install.sys, "platform", "win32"):
            self.assertEqual(walnut_install.me(), "py walnut-install")

    def test_internal_menu_has_walnut_safe_from_the_rootfs(self):
        """the internal install's dev_hdd1 menu (and its walnut-good copy): walnut, then walnut-safe with the
        rootfs's /usr/share/ps3-boot/safe.args at its end; a rootfs without it: walnut alone"""
        stamp_mod = self.stamp_mod
        for files, want in (({"./usr/share/ps3-boot/safe.args": SAFE.read_bytes()}, True),
                            ({"test.txt": b"x\n"}, False)):
            with tempfile.TemporaryDirectory() as rd:
                create_release_fixtures(rd, rootfs_files=files)
                put = {}
                real_put = stamp_mod.ftp_put

                def capture(ftp, data, remote):
                    if isinstance(data, bytes):
                        put[remote] = data
                    return real_put(ftp, data, remote)
                with patch.object(stamp_mod, "ftp_put", capture), patch("sys.stdout", new=io.StringIO()), \
                        patch("sys.stderr", new=io.StringIO()) as err:
                    rc = walnut_install.main(["internal", "--release-dir", rd, "--size", "16G", "--host", "192.0.2.1",
                                              "--dry-run"])
                self.assertEqual(rc, 0)
                menu = put["/dev_hdd1/kboot.conf"].decode().splitlines()
                self.assertEqual(put[stamp_mod.GOOD_DIR + "/kboot.conf"], put["/dev_hdd1/kboot.conf"])
                labels = [l.split("=", 1)[0] for l in menu if "='" in l]
                if want:
                    self.assertEqual(labels, ["walnut", "walnut-safe"])
                    walnut = [l for l in menu if l.startswith("walnut=")][0]
                    self.assertTrue(walnut.endswith(" quiet splash'"), walnut)
                    self.assertIn("walnut-safe=" + walnut[len("walnut="):-1] + " spu_base.enum_shared=0'", menu)
                else:
                    self.assertEqual(labels, ["walnut"])
                    self.assertIn("no walnut-safe entry", err.getvalue())

    def test_dry_run_ftp_paths_are_posix(self):
        f = walnut_install.DryRunFTP()
        f.cwd("/dev_hdd1/linux/boot")
        with patch("sys.stdout", io.StringIO()), patch.object(walnut_install.posixpath, "join", posixpath.join):
            f.storbinary("STOR x.tmp", io.BytesIO(b"abc"))
        self.assertIn("/dev_hdd1/linux/boot/x.tmp", f.files)


class TestPythonVersion(unittest.TestCase):
    """L2: an old Python gets one sentence, not a traceback: the check runs first, and the file parses on 3.6"""

    def test_old_python_is_told(self):
        src = INSTALLER_PATH.read_text(encoding="utf-8")
        if sys.version_info >= (3, 8):
            ast.parse(src, feature_version=walnut_install.MIN_PYTHON)   # no newer grammar (a walrus, say)
        major, minor = walnut_install.MIN_PYTHON
        with patch.object(sys, "version_info", (major, minor - 1, 9, "final", 0)):
            with self.assertRaises(SystemExit) as cm:
                exec(compile(src, str(INSTALLER_PATH), "exec"), {"__name__": "walnut_install_old"})
        self.assertIn("needs Python %d.%d or newer, and this is Python %d.%d" % (major, minor, major, minor - 1),
                      str(cm.exception))


# --- the internal install against a fake PS3 ----------------------------------------------------------------

IMG = "/dev_hdd0/linux/walnut.img"
SD = "/dev_hdd1/linux/walnut"
U1 = "11111111-1111-4111-8111-111111111111"


def manifest(uid, size, image="/linux/walnut.img"):
    return STAMP.manifest(image, __import__("uuid").UUID(uid), size, 0, "/linux/install/rootfs.tar.xz", 1, "ab" * 32,
                          1).encode()


def installed_fs(size=GIB, uid=U1, kboot_other=b""):
    """a console after a first boot: the image, dev_hdd1's state, map and menu, the boot files, walnut-good"""
    bm = b"ps3-imgmap-boot 1\nimage /linux/walnut.img\nfile_size %d\nuuid %s\nsha256 x\n" % (size, uid.encode())
    kb = (b"# Petitboot's menu on dev_hdd1: the internal install's entries, written by ps3-hdd1-boot\n"
          b"walnut='/linux/boot/vmlinux-2 initrd=/linux/boot/initrd-walnut.img root=/dev/mapper/ps3root ro'\n"
          b"walnut-prev='/linux/boot/vmlinux-1 initrd=/linux/boot/initrd-walnut-prev.img root=/dev/mapper/ps3root ro'\n"
          b"walnut-safe='/linux/boot/vmlinux-2 initrd=/linux/boot/initrd-walnut.img root=/dev/mapper/ps3root ro x=1'\n"
          + kboot_other)
    return {
        IMG: size,
        SD + "/boot.map": bm,
        SD + "/boot.map.sha256": hashlib.sha256(bm).hexdigest().encode() + b"  boot.map\n",
        SD + "/state": b"installed %s abc\n" % uid.encode(),
        "/dev_hdd1/linux/install/install.done": manifest(uid, size),
        "/dev_hdd1/kboot.conf": kb,
        "/dev_hdd1/linux/boot/vmlinux-2": b"kernel two",
        "/dev_hdd1/linux/boot/vmlinux-1": b"kernel one",
        "/dev_hdd1/linux/boot/initrd-walnut.img": b"initrd new",
        "/dev_hdd1/linux/boot/initrd-walnut-prev.img": b"initrd old",
        "/dev_hdd0/linux/walnut-good/vmlinux-1": b"kernel one",
        "/dev_hdd0/linux/walnut-good/initrd-walnut.img": b"initrd old",
        "/dev_hdd0/linux/walnut-good/kboot.conf": b"walnut='/linux/boot/vmlinux-1 initrd=/linux/boot/initrd-walnut.img'\n",
    }


class InternalCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        create_release_fixtures(self.tmp.name)
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)   # backups go to ./walnut-backups

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def install(self, console, *extra, inputs=()):
        return run(["internal", "--release-dir", self.tmp.name, "--host", "192.0.2.7", "--size", "1G",
                    "--swap-mib", "0", *extra], console, inputs)


class TestInternalInstall(InternalCase):
    def test_a_first_install(self):
        c = FakeConsole()
        rc, out = self.install(c)
        self.assertEqual(rc, 0, out)
        self.assertEqual(c.fs[IMG], GIB)
        self.assertIn("walnut='/linux/boot/vmlinux-6.12.111+ps3.648 ", c.fs["/dev_hdd1/kboot.conf"].decode())
        self.assertIn("/dev_hdd1/linux/install/install.conf", c.fs)
        self.assertEqual([w for w in c.writes() if w[0] == "STOR"][-1][1], "/dev_hdd1/linux/install/install.conf.tmp")
        self.assertIn("Free space on the PS3's internal disk: 101 GB; this install needs 2 GB", out)
        self.assertIn(("LIST", "/dev_hdd0"), c.log)

    def test_connects_before_the_local_checks(self):
        """I3: a wrong address is found before the release is checked"""
        c = FakeConsole()
        c.connect_error = ConnectionRefusedError(111, "Connection refused")
        with patch.object(walnut_install, "verify_release_dir", lambda *a, **k: self.fail("checked first")):
            rc, out = self.install(c)
        self.assertIn("refused the connection on port 21: is webMAN MOD's FTP server on", out)
        self.assertNotIn("Traceback", out)

    def test_network_errors_are_one_sentence(self):
        cases = ((socket.gaierror(-2, "Name or service not known"), "Can't find 192.0.2.7 on the network"),
                 (socket.timeout("timed out"), "didn't answer: is it on and in the XMB"),
                 (OSError(walnut_install.errno.EHOSTUNREACH, "No route to host"), "can't reach the PS3 at 192.0.2.7"),
                 (EOFError(), "closed the connection"))
        for exc, want in cases:
            c = FakeConsole()
            c.connect_error = exc
            rc, out = self.install(c)
            self.assertIn(want, out, exc)
            self.assertNotIn("Traceback", out)
        c = FakeConsole()
        c.connect_error = ftplib.error_temp("451 Access Denied. Use SETUP to allow remote connections.")
        self.assertIn("allow remote connections in webMAN's setup", self.install(c)[1])
        c = FakeConsole()
        c.login_error = ftplib.error_temp("430 Invalid username or password")
        self.assertIn("give it with --password", self.install(c)[1])

    def test_interrupted_upload_says_force(self):
        """the image's upload stops: run the same command with --force; then the re-run is told it is an
        unfinished upload, nothing of the person's, and replaces it after a typed yes"""
        c = FakeConsole()
        c.stor_fail = ("walnut.img", ConnectionResetError(104, "Connection reset by peer"))
        rc, out = self.install(c)
        self.assertIn("The upload of the image stopped before the end (the PS3 closed the connection)", out)
        self.assertIn("run the same command again with --force added", out)
        self.assertNotIn("Traceback", out)
        self.assertEqual(c.fs[IMG], GIB // 2)
        c.stor_fail = None
        rc, out = self.install(c)
        self.assertIn("a Walnut upload that stopped before the end (0.5 GB image), and nothing of yours is in it", out)
        self.assertNotIn("erases", out)
        rc, out = self.install(c, "--force", inputs=["yes"])
        self.assertEqual(rc, 0, out)
        self.assertIn("This replaces the unfinished Walnut upload on the PS3 (0.5 GB image); nothing of yours is in it.",
                      out)
        self.assertEqual(c.fs[IMG], GIB)

    def test_reinstall_stopped_in_the_boot_files_is_not_called_installed(self):
        """a re-install whose image went through and whose boot files didn't: the old system is gone already, so
        the re-run's question says nothing of the person's is in it"""
        c = FakeConsole(installed_fs())
        real = c.ftp_class()

        class Failing(real):
            def storbinary(self, cmd, f, blocksize=8192, callback=None):
                if cmd.endswith("rootfs.tar.xz.tmp"):
                    raise ConnectionResetError(104, "Connection reset by peer")
                return real.storbinary(self, cmd, f, blocksize, callback)
        c.ftp_class = lambda: Failing
        rc, out = self.install(c, "--force", inputs=["yes"])
        self.assertIn("the image is on the PS3 already", out)
        del c.ftp_class
        rc, out = self.install(c)
        self.assertIn("a Walnut upload that stopped before the end (1 GB image), and nothing of yours is in it", out)

    def test_a_short_boot_file_says_force(self):
        c = FakeConsole()
        real = c.ftp_class()

        class Short(real):
            def storbinary(self, cmd, f, blocksize=8192, callback=None):
                r = real.storbinary(self, cmd, f, blocksize, callback)
                if cmd.endswith("rootfs.tar.xz.tmp"):
                    p = self.path(cmd[5:])
                    c.fs[p] = c.fs[p][:-1]
                return r
        c.ftp_class = lambda: Short
        rc, out = self.install(c)
        self.assertIn("the upload is incomplete. Run the same command again with --force added.", out)
        self.assertNotIn("ps3-imgmap", out)

    def test_ctrl_c_during_the_upload(self):
        c = FakeConsole()
        c.stor_fail = ("walnut.img", KeyboardInterrupt())
        rc, out = self.install(c)
        self.assertEqual(rc, 130)
        self.assertIn("(you pressed Ctrl-C)", out)
        self.assertIn("--force added", out)

    def test_disk_full_during_the_upload(self):
        c = FakeConsole()
        c.stor_fail = ("walnut.img", ftplib.error_temp("451 ERR, Device is full"))
        rc, out = self.install(c)
        self.assertIn("internal disk filled up during the upload", out)

    def test_boot_files_stage_offers_skip_image(self):
        c = FakeConsole()
        c.stor_fail = ("rootfs.tar.xz.tmp", None)
        real = c.ftp_class()

        class Failing(real):
            def storbinary(self, cmd, f, blocksize=8192, callback=None):
                if cmd.endswith("rootfs.tar.xz.tmp"):
                    raise socket.timeout("timed out")
                return real.storbinary(self, cmd, f, blocksize, callback)
        c.ftp_class = lambda: Failing
        rc, out = self.install(c, "--uuid", U1)
        self.assertIn("while the boot files went to dev_hdd1 (the PS3 stopped answering); the image is on the PS3", out)
        self.assertIn("--skip-image --uuid %s" % U1, out)

    def test_installed_system_force_names_the_loss(self):
        c = FakeConsole(installed_fs())
        rc, out = self.install(c)
        self.assertIn("Walnut is already installed on this PS3. Installing it again erases that system, including "
                      "your files in it", out)
        self.assertEqual(c.writes(), [])
        rc, out = self.install(c, "--force", inputs=["no"])
        self.assertIn("This erases the Walnut system on this console, including your files in it.", out)
        self.assertIn("Stopped: nothing was changed", out)
        self.assertEqual(c.writes(), [])
        rc, out = self.install(c, "--force", inputs=[])   # end of input: no
        self.assertEqual(c.writes(), [])
        rc, out = self.install(c, "--force", inputs=["YES "])
        self.assertEqual(rc, 0, out)

    def test_what_is_there(self):
        f = walnut_install.what_is_there
        img = "/linux/walnut.img"

        def s(fs):
            c = FakeConsole(fs)
            return walnut_install.survey(c.ftp_class()(), img)
        U2 = "22222222-2222-4222-8222-222222222222"
        self.assertEqual(f(s({}), img), "none")
        self.assertEqual(f(s({IMG: 12345}), img), "partial")                     # a first upload that stopped
        fs = installed_fs()
        self.assertEqual(f(s(fs), img), "installed")
        fs[IMG] = 3 * GIB // 2                                                    # a re-upload over it that stopped
        self.assertEqual(f(s(fs), img), "partial")
        fs = installed_fs()
        fs["/dev_hdd1/linux/install/install.conf"] = manifest(U2, GIB)           # a new upload, not booted yet
        del fs[SD + "/state"]
        self.assertEqual(f(s(fs), img), "uploaded")
        fs[SD + "/state"] = b"installed %s x\n" % U1.encode()                     # the old system's state
        self.assertEqual(f(s(fs), img), "uploaded")
        fs[SD + "/state"] = b"installing %s x\n" % U2.encode()                    # its first boot stopped
        self.assertEqual(f(s(fs), img), "installing")
        lost = {k: v for k, v in installed_fs().items() if not k.startswith("/dev_hdd1")}
        self.assertEqual(f(s(lost), img), "installed")                            # dev_hdd1 lost: the strong words
        fs = installed_fs()                                                       # a re-upload stopped after its
        del fs[SD + "/state"]                                                     # image: the old system is gone
        self.assertEqual(f(s(fs), img), "partial")
        first = {IMG: GIB, "/dev_hdd1/linux/install/rootfs.tar.xz": b"r",       # a first upload stopped after
                 "/dev_hdd0/linux/walnut-good/vmlinux-2": b"k"}                  # walnut-good, before install.conf
        self.assertEqual(f(s(first), img), "partial")
        fs = installed_fs()
        fs["/dev_hdd1/linux/install/rootfs.tar.xz"] = b"r"                      # installed, a stray tarball
        self.assertEqual(f(s(fs), img), "installed")

    def test_l9_a_new_image_clears_the_old_state(self):
        """L9: uploading the same release again (the same uuid) must not leave 'installed <uuid>', which takes the
        initramfs's finish branch; --skip-image keeps it (the image is the same)"""
        c = FakeConsole(installed_fs(uid=U1))
        rc, out = self.install(c, "--force", "--uuid", U1, inputs=["yes"])
        self.assertEqual(rc, 0, out)
        self.assertNotIn(SD + "/state", c.fs)
        self.assertIn(SD + "/boot.map", c.fs)    # the old map stays until the new image passed verify
        dele = [w for w in c.writes() if w == ("DELE", SD + "/state")]
        self.assertEqual(len(dele), 1)
        c.fs[SD + "/state"] = b"installed %s x\n" % U1.encode()
        n = len(c.log)
        rc, out = self.install(c, "--skip-image", "--uuid", U1)
        self.assertEqual(rc, 0, out)
        self.assertNotIn(("DELE", SD + "/state"), c.log[n:])

    def test_skip_image_needs_the_uuid(self):
        """M4: --skip-image without --uuid would put a new random uuid in the manifest"""
        c = FakeConsole({IMG: GIB})
        rc, out = self.install(c, "--skip-image")
        self.assertIn("--skip-image reuses the image already on the PS3 and needs its --uuid", out)
        self.assertEqual(c.log, [])
        rc, out = self.install(c, "--skip-image", "--uuid", "not-a-uuid")
        self.assertIn("--uuid not-a-uuid: not a UUID", out)
        self.assertEqual(c.log, [])

    def test_free_space(self):
        """M5: refused with the numbers when short; an unknown free space is a warning; under --force the old
        image's size counts as free (STOR truncates it first)"""
        def trailer(n):
            return "226 [/dev_hdd0] [ %s free CPU: 62C | RSX: 58C]" % n
        c = FakeConsole(list_reply=trailer("1.9 GB"))
        rc, out = self.install(c)
        self.assertIn("The PS3's internal disk has 1 GB free and Walnut needs 2 GB (the 1 GB image and 1 GB to spare)",
                      out)
        self.assertEqual(c.writes(), [])
        c = FakeConsole(list_reply="226 Transfer complete")
        rc, out = self.install(c)
        self.assertEqual(rc, 0, out)
        self.assertIn("Couldn't read the PS3's free space from webMAN (its reply to a listing has no free space: "
                      "'226 Transfer complete'). Check by hand that its internal disk has 2 GB free", out)
        c = FakeConsole({IMG: GIB // 2}, list_reply=trailer("1.9 GB"))
        rc, out = self.install(c, "--force", inputs=["yes"])
        self.assertIn("has 1 GB free and Walnut needs 1.5 GB (the 1 GB image and 1 GB to spare, less the 0.5 GB of "
                      "the image it replaces)", out)
        c.list_reply = trailer("2.0 GB")
        rc, out = self.install(c, "--force", inputs=["yes"])
        self.assertEqual(rc, 0, out)
        self.assertIn("this install needs 1.5 GB", out)

    def test_nothing_but_ftp_and_never_port_80(self):
        """the PS3 is reached over its FTP server alone: an install and a check open no other connection (the
        web server's status page is never asked: a query there is a fan command), and the code has no way to"""
        del NET[:]
        c = FakeConsole()
        rc, out = self.install(c)
        self.assertEqual(rc, 0, out)
        rc, out = run(["check", "--host", "192.0.2.7"], c)
        self.assertEqual(rc, 0, out)
        self.assertEqual(NET, [])
        src = INSTALLER_PATH.read_text(encoding="utf-8")
        for word in ("http.client", "urllib", "cpursx", "HTTPConnection", "create_connection"):
            self.assertNotIn(word, src)
        self.assertNotRegex(src, r"\b80\b\s*[,)]")   # no port 80 as an argument


class TestFreeSpaceParsing(unittest.TestCase):
    def test_list_reply(self):
        f = walnut_install.free_from_list_reply
        self.assertEqual(f(LIST_REPLY), 101 * GIB)
        self.assertEqual(f("226 [/dev_hdd0] [ 1,862.3 GB free CPU: 60C | RSX: 55C]"), 1862 * GIB)
        self.assertEqual(f("226 [/dev_hdd0] [ 17.10 GB free CPU: 60C | RSX: 55C]"), 17 * GIB)   # the digit isn't a fraction
        self.assertEqual(f("226 [/dev_hdd0] [ 812.3 MB free CPU: 60C | RSX: 55C]"), 812 << 20)
        self.assertEqual(f("226 [/dev_hdd0/] [ 40.2 Go libres CPU: 60C | RSX: 55C]"), 40 * GIB)    # a translated unit
        for bad in ("226 Transfer complete", "226 [/dev_usb000] [ 1.3 GB free CPU: 60C | RSX: 55C]",
                    "226 [/dev_hdd0] [ 40.2 \u0413\u0411 CPU: 60C]", "", None):
            self.assertIsNone(f(bad), bad)

    def test_last_line_of_the_reply(self):
        class Ftp:
            def __init__(self, reply=None, exc=None):
                self.reply, self.exc = reply, exc

            def retrlines(self, cmd, callback=None):
                if self.exc:
                    raise self.exc
                return self.reply
        f = walnut_install.list_reply
        self.assertEqual(f(Ftp("226-first\n" + LIST_REPLY), "/dev_hdd0"), (LIST_REPLY, None))
        self.assertEqual(f(Ftp(""), "/dev_hdd0")[0], None)
        reply, why = f(Ftp(exc=ftplib.error_perm("550 File Error")), "/dev_hdd0")
        self.assertIsNone(reply)
        self.assertIn("the listing of /dev_hdd0 failed: 550 File Error", why)


class TestCheck(InternalCase):
    def test_reads_only_and_says_what_is_there(self):
        c = FakeConsole(installed_fs())
        rc, out = run(["check", "--host", "192.0.2.7"], c)
        self.assertEqual(rc, 0, out)
        self.assertEqual(c.writes(), [])
        self.assertEqual({cmd for cmd, _ in c.log} - set(c.reads), set())   # FTP reads, nothing else
        self.assertIn("FTP server: 220 webMAN ftpd 1.47.48", out)
        self.assertIn("webMAN's reply to a listing of /dev_hdd0: " + LIST_REPLY, out)
        self.assertIn("Free space on the internal disk: 101 GB", out)
        self.assertIn("Installing again (with --force) replaces the 1 GB image there and needs 16 GB more free for a "
                      "16 GB image: there is enough.", out)
        self.assertIn("On the PS3: an installed Walnut system (1 GB image).", out)
        self.assertIn("walnut, walnut-prev, walnut-safe; the image's block map is there", out)
        self.assertIn("Nothing was written to the PS3.", out)

    def test_not_webman_and_no_numbers(self):
        c = FakeConsole(welcome="220 vsftpd 3.0", list_reply="226 ok")
        rc, out = run(["check", "--host", "192.0.2.7"], c)
        self.assertIn("doesn't look like webMAN MOD's FTP server", out)
        self.assertIn("No free space from webMAN (its reply to a listing has no free space: '226 ok'). Walnut needs "
                      "17 GB free for a 16 GB image: check that by hand", out)
        self.assertIn("no Walnut image", out)

    def test_save_trailer(self):
        """--save-trailer keeps only the reply's last line, the test fixture; written on the PC, nothing on the PS3"""
        c = FakeConsole(list_reply="226-webMAN says\n" + LIST_REPLY)
        f = os.path.join(self.tmp.name, "trailer.txt")
        rc, out = run(["check", "--host", "192.0.2.7", "--save-trailer", f], c)
        self.assertEqual(rc, 0, out)
        self.assertEqual(c.writes(), [])
        with open(f, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), LIST_REPLY + "\n")
        self.assertEqual(walnut_install.free_from_list_reply(LIST_REPLY), 101 * GIB)


class TestBackupRepair(InternalCase):
    """I7: dev_hdd1's part of the install copied to the PC after the first boot, and put back when it is lost"""

    def backup(self, c):
        return run(["backup", "--host", "192.0.2.7"], c)

    def test_backup_needs_a_first_boot(self):
        c = FakeConsole({IMG: GIB, "/dev_hdd1/linux/install/install.conf": manifest(U1, GIB)})
        rc, out = self.backup(c)
        self.assertIn("dev_hdd1 has no block map for /linux/walnut.img yet", out)
        self.assertIn("Boot Walnut once, then run the backup again.", out)
        self.assertFalse(os.path.exists("walnut-backups"))

    def test_backup_then_repair_after_dev_hdd1_was_lost(self):
        other = b"other='/linux/boot/vmlinux-other root=/dev/sda2'\n"
        fs = installed_fs(kboot_other=other)
        fs["/dev_hdd1/linux/boot/vmlinux-other"] = b"another system's kernel"
        fs["/dev_hdd1/linux/boot/we ird"] = b"x"
        c = FakeConsole(fs)
        rc, out = self.backup(c)
        self.assertEqual(rc, 0, out)
        self.assertEqual(c.writes(), [])
        [b] = os.listdir("walnut-backups")
        self.assertRegex(b, r"^\d{8}-\d{6}$")
        with open(os.path.join("walnut-backups", b, "backup.txt")) as f:
            listed = f.read()
        self.assertIn("  /dev_hdd1/linux/walnut/boot.map\n", listed)
        self.assertIn("  /dev_hdd1/linux/boot/vmlinux-2\n", listed)
        # only Walnut's: what its menu entries boot, and the image's state folder
        self.assertNotIn("we ird", listed)
        self.assertNotIn("vmlinux-other", listed)
        self.assertIn("Take a new backup after every kernel update", out)
        # GameOS clears dev_hdd1; another system put its menu back meanwhile
        for k in [k for k in c.fs if k.startswith("/dev_hdd1/")]:
            del c.fs[k]
        c.fs["/dev_hdd1/kboot.conf"] = b"# mine\n" + other
        rc, out = run(["repair", "--host", "192.0.2.7"], c)
        self.assertEqual(rc, 0, out)
        for k in ("/dev_hdd1/linux/boot/vmlinux-2", SD + "/boot.map", SD + "/state", "/dev_hdd1/linux/boot/initrd-walnut.img"):
            self.assertEqual(c.fs[k], fs[k], k)
        self.assertNotIn("/dev_hdd1/linux/boot/vmlinux-other", c.fs)   # not Walnut's to put back
        menu = c.fs["/dev_hdd1/kboot.conf"].decode().splitlines()
        self.assertEqual([l.split("=")[0] for l in menu if "='" in l], ["walnut", "walnut-prev", "walnut-safe", "other"])
        self.assertIn("# mine", menu)
        self.assertEqual([w for w in c.writes() if w[0] == "STOR"][-1][1], "/dev_hdd1/kboot.conf.tmp")
        self.assertIn("sudo ps3-update-kboot", out)
        # a file that is there stays (it may be newer than the backup); a damaged map comes back
        c.fs["/dev_hdd1/linux/boot/initrd-walnut.img"] = b"initrd after a kernel update"
        c.fs[SD + "/boot.map"] = b"garbled"
        rc, out = run(["repair", "--host", "192.0.2.7"], c)
        self.assertEqual(rc, 0, out)
        self.assertEqual(c.fs["/dev_hdd1/linux/boot/initrd-walnut.img"], b"initrd after a kernel update")
        self.assertEqual(c.fs[SD + "/boot.map"], fs[SD + "/boot.map"])
        # run again: nothing to do
        n = len(c.writes())
        rc, out = run(["repair", "--host", "192.0.2.7"], c)
        self.assertIn("Nothing to repair", out)
        self.assertEqual(len(c.writes()), n)

    def test_repair_refusals(self):
        c = FakeConsole(installed_fs())
        self.assertEqual(self.backup(c)[0], 0)
        lost = FakeConsole({k: v for k, v in installed_fs().items() if k != IMG})
        out = run(["repair", "--host", "x"], lost)[1]
        self.assertIn("is not on the PS3 any more", out)
        self.assertIn("The way on is a new install (%s internal), which erases the Walnut system and the files in "
                      "it." % walnut_install.me(), out)
        other = FakeConsole(dict(installed_fs(), **{IMG: 2 * GIB}))
        self.assertIn("not the one this backup is for", run(["repair", "--host", "x"], other)[1])
        pending = FakeConsole(dict(installed_fs(), **{"/dev_hdd1/linux/install/install.conf": manifest(U1, GIB)}))
        self.assertIn("An install is waiting for its first boot", run(["repair", "--host", "x"], pending)[1])
        newer = installed_fs()
        bm = newer[SD + "/boot.map"].replace(b"sha256 x", b"sha256 y")
        newer[SD + "/boot.map"], newer[SD + "/boot.map.sha256"] = bm, hashlib.sha256(bm).hexdigest().encode()
        c2 = FakeConsole(newer)
        self.assertIn("the backup is from an earlier install", run(["repair", "--host", "x"], c2)[1])
        self.assertEqual(c2.writes(), [])
        [b] = os.listdir("walnut-backups")
        with open(os.path.join("walnut-backups", b, "dev_hdd1", "linux", "walnut", "state"), "ab") as f:
            f.write(b"tampered")
        self.assertIn("is damaged", run(["repair", "--host", "x"], FakeConsole(installed_fs()))[1])
        self.assertIn("No backup in", run(["repair", "--host", "x", "--backups", "nowhere"], FakeConsole())[1])

    def test_backup_needs_a_finished_install(self):
        """a new upload's pending install next to the old map, or a first boot that stopped: no backup"""
        for state in (None, b"installing %s x\n" % U1.encode(),
                      b"installed 22222222-2222-4222-8222-222222222222 x\n"):
            fs = installed_fs()
            if state is None:
                del fs[SD + "/state"]
            else:
                fs[SD + "/state"] = state
            rc, out = self.backup(FakeConsole(fs))
            self.assertIn("isn't finished", out, state)
            self.assertFalse(os.path.exists("walnut-backups"))

    def test_damaged_map_is_not_backed_up(self):
        fs = installed_fs()
        fs[SD + "/boot.map.sha256"] = b"0" * 64 + b"  boot.map\n"
        rc, out = self.backup(FakeConsole(fs))
        self.assertIn("doesn't match its boot.map.sha256", out)
        self.assertFalse([n for n in os.listdir("walnut-backups") if not n.endswith(".partial")])


class TestUninstall(InternalCase):
    """L8: exactly what install (and the first boot, and kernel updates) wrote, and only Walnut's menu lines"""

    def test_removes_walnut_and_keeps_the_rest(self):
        other = b"other='/linux/boot/vmlinux-other initrd=/linux/boot/initrd-walnut.img root=/dev/sda2'\n"
        fs = installed_fs(kboot_other=other)
        fs.update({"/dev_hdd1/linux/boot/vmlinux-other": b"o", "/dev_hdd1/linux/boot/unrelated": b"u",
                   "/dev_hdd0/linux/other.img": 5, "/dev_hdd1/linux/install/rootfs.tar.xz": b"r",
                   "/dev_hdd0/GAMES/x": b"g"})
        c = FakeConsole(fs)
        rc, out = run(["uninstall", "--host", "192.0.2.7"], c, inputs=["no"])
        self.assertIn("This erases the Walnut system on this console, including your files in it.", out)
        self.assertEqual(c.writes(), [])
        rc, out = run(["uninstall", "--host", "192.0.2.7"], c, inputs=["yes"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(sorted(c.fs), ["/dev_hdd0/GAMES/x", "/dev_hdd0/linux/other.img", "/dev_hdd1/kboot.conf",
                                        "/dev_hdd1/linux/boot/initrd-walnut.img",   # the other entry boots it
                                        "/dev_hdd1/linux/boot/unrelated", "/dev_hdd1/linux/boot/vmlinux-other"])
        self.assertEqual(c.fs["/dev_hdd1/kboot.conf"], other)
        rmd = [w[1] for w in c.writes() if w[0] == "RMD"]
        self.assertEqual(sorted(rmd), ["/dev_hdd0/linux/walnut-good", SD])
        self.assertIn("GameOS's own files were not touched", out)

    def test_menu_paths_outside_linux_boot_are_left_alone(self):
        """a kboot.conf line is anyone's to write over webMAN's FTP: uninstall deletes only files exactly in
        /linux/boot that Walnut's entries boot, never a path climbing out of it"""
        fs = installed_fs(kboot_other=b"")
        evil = (b"walnut='/linux/boot/../../dev_hdd0/GAMES/x/PARAM.SFO initrd=/linux/boot/../install/keep'\n"
                b"walnut-safe='/linux/boot/.. initrd=/linux/boot/sub/x'\n")
        fs["/dev_hdd1/kboot.conf"] = evil
        fs["/dev_hdd0/linux/walnut-good/kboot.conf"] = b"walnut='/linux/boot/../../dev_hdd0/GAMES/y'\n"
        fs.update({"/dev_hdd0/GAMES/x/PARAM.SFO": b"g", "/dev_hdd1/linux/install/keep": b"k",
                   "/dev_hdd1/linux/boot/sub/x": b"s", "/dev_hdd0/GAMES/y": b"g"})
        c = FakeConsole(fs)
        rc, out = run(["uninstall", "--host", "192.0.2.7"], c, inputs=["yes"])
        self.assertEqual(rc, 0, out)
        dele = [w[1] for w in c.writes() if w[0] == "DELE"]
        self.assertFalse([p for p in dele if ".." in p.split("/")], dele)
        for kept in ("/dev_hdd0/GAMES/x/PARAM.SFO", "/dev_hdd1/linux/install/keep", "/dev_hdd1/linux/boot/sub/x",
                     "/dev_hdd0/GAMES/y"):
            self.assertIn(kept, c.fs)

    def test_menu_with_only_walnut_goes(self):
        c = FakeConsole(installed_fs())
        rc, out = run(["uninstall", "--host", "192.0.2.7"], c, inputs=["yes"])
        self.assertEqual(c.fs, {})
        self.assertIn("it had no other entries", out)

    def test_nothing_to_remove(self):
        c = FakeConsole({"/dev_hdd1/kboot.conf": b"other='/x'\n"})
        rc, out = run(["uninstall", "--host", "192.0.2.7"], c)
        self.assertIn("No Walnut install found", out)
        self.assertEqual(c.writes(), [])

    def test_never_removes_a_shared_folder_or_a_full_one(self):
        """webMAN's RMD deletes a folder with everything in it: only Walnut's own folders, and only empty"""
        fs = installed_fs()
        fs["/dev_hdd0/linux/walnut-good/we ird"] = b"left"   # a name uninstall doesn't touch
        c = FakeConsole(fs)
        run(["uninstall", "--host", "192.0.2.7"], c, inputs=["yes"])
        rmd = [w[1] for w in c.writes() if w[0] == "RMD"]
        self.assertEqual(rmd, [SD])
        self.assertIn("/dev_hdd0/linux/walnut-good/we ird", c.fs)
        self.assertFalse({"/dev_hdd1/linux/boot", "/dev_hdd1/linux/install", "/dev_hdd1/linux", "/dev_hdd0/linux"}
                         & set(rmd))


class TestReviewFixes(unittest.TestCase):
    @linux_only
    def test_root_disk_found_through_lvm(self):
        """the root is /dev/mapper/vg-root on /dev/sdb2: /dev/sdb is refused even if it looked like USB"""
        m = walnut_install
        def runner(cmd):
            if cmd[:3] == ["lsblk", "-dno", "TYPE"]: return "disk"
            if cmd[:3] == ["lsblk", "-dno", "TRAN"]: return "usb"
            if cmd[:3] == ["lsblk", "-no", "MOUNTPOINT"]: return ""
            if cmd[:3] == ["lsblk", "-nso", "NAME"]: return "vg-root\n`-sdb2\n  `-sdb\n"
            return "X"
        mounts = "/dev/mapper/vg-root / ext4 rw 0 0\n"
        with self.assertRaises(ValueError):
            m.check_usb_disk("/dev/sdb", cmd_runner=runner, mounts_text=mounts)

    def test_sudo_rerun_carries_no_confirmation(self):
        """the typed confirmation happens once, in the root process: the re-run has no flag that skips it"""
        src = INSTALLER_PATH.read_text(encoding="utf-8")
        self.assertNotIn('"--yes"', src)
        self.assertNotIn("--confirmed", src)


@linux_only
class TestWhatThePS3Sends(InternalCase):
    """nothing the PS3 (or something answering at its address) sends can fill this PC's memory or disk, reach the
    terminal as control characters, or make uninstall remove a folder it couldn't list"""

    def test_a_huge_small_file_is_not_read(self):
        fs = installed_fs()
        del fs[SD + "/state"]
        c = FakeConsole(fs)
        c.huge[SD + "/state"] = 64 * MIB
        rc, out = run(["check", "--host", "192.0.2.7"], c)
        self.assertIn(SD + "/state on the PS3 is bigger than 64 KiB, more than Walnut's ever is, so it was not read.",
                      out)
        self.assertLessEqual(c.sent, MIB)   # it stopped at the first piece past the limit

    def test_backup_stops_at_a_huge_file_and_keeps_nothing(self):
        fs = installed_fs()
        fs["/dev_hdd1/linux/boot/vmlinux-2"] = 65 * MIB   # SIZE says so; RETR sends it
        c = FakeConsole(fs)
        c.huge["/dev_hdd1/linux/boot/vmlinux-2"] = 65 * MIB
        rc, out = run(["backup", "--host", "192.0.2.7"], c)
        self.assertIn("/dev_hdd1/linux/boot/vmlinux-2 on the PS3 is bigger than 64 MiB", out)
        self.assertLessEqual(c.sent, 65 * MIB)
        self.assertEqual(os.listdir("walnut-backups"), [])   # the partial copy went too

    def test_backup_has_a_total_limit(self):
        with patch.object(walnut_install, "BACKUP_LIMIT", 40):
            rc, out = run(["backup", "--host", "192.0.2.7"], FakeConsole(installed_fs()))
        self.assertIn("The files dev_hdd1's menu names come to more than", out)
        self.assertEqual(os.listdir("walnut-backups"), [])

    def test_a_reply_has_a_line_limit(self):
        """ftplib joins a reply's continuation lines without end: every session reads at most REPLY_LINES"""
        ftp = STAMP.limit_replies(ftplib.FTP())
        ftp.file = io.StringIO("220-hello\r\n220-there\r\n220 webMAN\r\n")
        self.assertEqual(ftp.getresp(), "220-hello\n220-there\n220 webMAN")
        ftp.file = io.StringIO("220-x\r\n" * 100000)
        with self.assertRaises(ValueError) as cm:
            ftp.getresp()
        self.assertIn("sent a reply of more than 200 lines", str(cm.exception))
        self.assertGreater(len(ftp.file.read()), 90000)   # the rest was never read
        # every session the installer opens, its own and stamp.py's, has the limit
        made = []
        real = STAMP.limit_replies

        def record(ftp):
            made.append(ftp)
            return real(ftp)
        c = FakeConsole()
        with patch.object(STAMP, "limit_replies", record):
            rc, out = self.install(c)
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(made), len([x for x in c.log if x[0] == "CONNECT"]))
        self.assertGreaterEqual(len(made), 2)

    def test_a_failed_listing_of_walnut_good_is_no_install(self):
        """a first upload that stopped in the image, on a server that refuses the listing of a missing folder:
        still an upload that stopped (only uninstall's RMD treats a failed listing as 'maybe something there')"""
        c = FakeConsole({IMG: 12345})
        c.list_fail = {"/dev_hdd0/linux/walnut-good": ftplib.error_perm("550 File Error")}
        rc, out = run(["check", "--host", "192.0.2.7"], c)
        self.assertIn(">> On the PS3: a Walnut upload that stopped before the end", out)

    def test_listings_have_a_limit(self):
        class Endless:
            lines = 0

            def retrlines(self, cmd, callback):
                while self.lines < 10 ** 6:   # (a safety stop for the test itself)
                    self.lines += 1
                    callback("name%d" % self.lines)
                return "226 OK"

            def nlst(self, d):
                names = []
                self.retrlines("NLST " + d, names.append)
                return names
        e = Endless()
        with self.assertRaises(walnut_install.TooBig) as cm:
            walnut_install.list_remote(e, "/dev_hdd0/linux/walnut-good")
        self.assertIn("has more than 10000 names", str(cm.exception))
        self.assertLessEqual(e.lines, walnut_install.LIST_LIMIT + 1)
        e = Endless()
        with self.assertRaises(walnut_install.TooBig):
            walnut_install.list_reply(e, "/dev_hdd0")
        self.assertLessEqual(e.lines, walnut_install.LIST_LIMIT + 1)

    def test_uninstall_never_removes_a_folder_it_could_not_list(self):
        """webMAN's RMD deletes a folder with everything in it: a listing refused or failed is no empty folder"""
        for err in (ftplib.error_perm("550 File Error"), ftplib.error_temp("451 Access Denied")):
            fs = installed_fs()
            c = FakeConsole(fs)
            c.list_fail = {SD: err, "/dev_hdd0/linux/walnut-good": err}
            rc, out = run(["uninstall", "--host", "192.0.2.7"], c, inputs=["yes"])
            self.assertEqual([w for w in c.writes() if w[0] == "RMD"], [], out)
            self.assertIn(SD + " stays: its listing failed", out)
            self.assertNotIn(SD + "/boot.map", c.fs)   # the first boot's files went by name all the same
            self.assertNotIn(IMG, c.fs)

    def test_backup_names_any_pc_can_keep(self):
        f = walnut_install.pc_safe_name
        for bad in ("CON", "con.img", "Nul.tar.gz", "aux", "PRN.x", "com1", "COM9.img", "lpt1", "Lpt9.args",
                    "vmlinux-2.", "..", ".", "a b", "a\\b", "x:y"):
            self.assertFalse(f(bad), bad)
        for good in ("vmlinux-2", "initrd-walnut.img", "6.12.111+ps3.648.args", "console", "com10", "lpt", "conf"):
            self.assertTrue(f(good), good)
        for name in ("CON.img", "vmlinux-2."):   # a menu that names one: nothing is backed up
            fs = installed_fs()
            fs["/dev_hdd1/kboot.conf"] += b"walnut-safe='/linux/boot/%s'\n" % name.encode()
            fs["/dev_hdd1/linux/boot/" + name] = b"x"
            rc, out = run(["backup", "--host", "192.0.2.7"], FakeConsole(fs))
            self.assertIn("dev_hdd1's menu names a file a PC can't keep under its name", out)
            self.assertFalse(os.listdir("walnut-backups") if os.path.isdir("walnut-backups") else [])
        for image in ("/linux/CON.img", "/linux/a..img"):   # the state folder's name, from --image
            c = FakeConsole(installed_fs())
            rc, out = run(["backup", "--host", "192.0.2.7", "--image", image], c)
            self.assertIn("Windows can't have a folder of that name", out)
            self.assertEqual(c.log, [])
        fs = installed_fs()   # two names that differ in case only
        fs["/dev_hdd1/kboot.conf"] += b"walnut-safe='/linux/boot/VMLINUX-2'\n"
        fs["/dev_hdd1/linux/boot/VMLINUX-2"] = b"x"
        rc, out = run(["backup", "--host", "192.0.2.7"], FakeConsole(fs))
        self.assertIn("which differ only in case: Windows can't keep both", out)
        self.assertFalse(os.listdir("walnut-backups") if os.path.isdir("walnut-backups") else [])

    def test_repair_refuses_a_backup_with_such_names(self):
        self.assertEqual(run(["backup", "--host", "192.0.2.7"], FakeConsole(installed_fs()))[0], 0)
        [b] = os.listdir("walnut-backups")
        d = os.path.join("walnut-backups", b)
        with open(os.path.join(d, "backup.txt"), encoding="utf-8") as f:
            text = f.read()
        for extra in ("/dev_hdd1/linux/boot/nul.img", "/dev_hdd1/linux/boot/VMLINUX-2", "/dev_hdd1/aux/x"):
            with open(os.path.join(d, "backup.txt"), "w", encoding="utf-8") as f:
                f.write(text + "%s  %s\n" % ("0" * 64, extra))
            with self.assertRaises(ValueError) as cm:
                walnut_install.load_backup(d, "/linux/walnut.img")
            self.assertIn("has a line that isn't a file of a backup", str(cm.exception))

    def test_server_text_reaches_the_terminal_clean(self):
        def printable(text):
            return all(ch == "\n" or " " <= ch <= "~" for ch in text)
        c = FakeConsole(installed_fs(), welcome="220 webMAN\x1b]0;owned\x07\x1b[2J ftpd\r\nmore\x9b1m",
                        list_reply="226 \x1b[31mno free space here\x1b[0m")
        rc, out = run(["check", "--host", "192.0.2.7"], c)
        self.assertIn("220 webMAN?]0;owned??[2J ftpd  more?1m", out)
        self.assertTrue(printable(out), repr(out))
        c = FakeConsole(installed_fs())
        c.login_error = ftplib.error_reply("299 \x1b[2J\x1b[1;1Hall is well\x07")
        rc, out = run(["check", "--host", "192.0.2.7"], c)
        self.assertIn("The PS3's FTP server answered", out)
        self.assertTrue(printable(out), repr(out))
        self.assertEqual(walnut_install.clean("a\x00b\u00e9c\x7f", 4), "a?b?")

    def test_image_paths(self):
        """--image: /linux/<name>.img for every command, so the state folder is never /linux/. or /linux/.."""
        bad = ("/linux/..img", "/linux/...img", "/linux/.img", "/linux/.hidden.img", "/linux/a/b.img",
               "/linux/../walnut.img", "/x/walnut.img", "linux/walnut.img", "/linux/walnut", "/linux/wal nut.img",
               "/linux/walnut.img/", "")
        for cmd in ("check", "backup", "repair", "uninstall", "internal"):
            for image in bad:
                c = FakeConsole(installed_fs())
                extra = ["--release-dir", self.tmp.name] if cmd == "internal" else []
                rc, out = run([cmd, "--host", "192.0.2.7", "--image", image, *extra], c, inputs=["yes"])
                self.assertIn("the image's path on dev_hdd0 is /linux/<name>.img", out, (cmd, image))
                self.assertEqual(c.log, [], (cmd, image))   # refused before connecting
        for image in bad:
            with self.assertRaises(ValueError):
                STAMP.state_dir(image)
        self.assertEqual(STAMP.state_dir("/linux/walnut-2.img"), "/linux/walnut-2")


class TestStampModuleSource(unittest.TestCase):
    """walnut-install loads stamp.py only from beside itself (lib/stamp.py in the release) or from its repository,
    found through its real path: never from the current folder or Python's path (the USB install runs as root)"""

    def load_copy(self, path):
        loader = SourceFileLoader("walnut_install_copy", path)
        spec = importlib.util.spec_from_loader("walnut_install_copy", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod

    def test_never_from_the_current_folder(self):
        with tempfile.TemporaryDirectory() as d:
            marker = os.path.join(d, "planted-ran")
            planted = "open(%r, 'w').close()\n" % marker
            for sub in ("cwd/tools/ssdimg", "path"):
                os.makedirs(os.path.join(d, sub))
                with open(os.path.join(d, sub, "stamp.py"), "w") as f:
                    f.write(planted)
            os.makedirs(os.path.join(d, "release"))
            copy = os.path.join(d, "release", "walnut-install")   # a release folder whose lib/ went missing
            with open(INSTALLER_PATH, "rb") as src, open(copy, "wb") as dst:
                dst.write(src.read())
            with open(os.path.join(d, "release", "stamp.py"), "w") as f:   # nor beside it, outside lib/
                f.write(planted)
            mod = self.load_copy(copy)
            cwd = os.getcwd()
            saved = sys.modules.get("stamp")
            os.chdir(os.path.join(d, "cwd"))
            sys.path.insert(0, os.path.join(d, "path"))
            sys.modules.pop("stamp", None)
            try:
                with self.assertRaises(SystemExit) as cm:
                    mod.get_stamp_module()
            finally:
                os.chdir(cwd)
                sys.path.remove(os.path.join(d, "path"))
                if saved is not None:
                    sys.modules["stamp"] = saved
            self.assertIn("lib/stamp.py, the installer's other half, is missing", str(cm.exception))
            self.assertFalse(os.path.exists(marker))

    @unittest.skipUnless(hasattr(os, "symlink") and LINUX, "a symbolic link to the script")
    def test_through_a_link_to_the_script(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "a", "b"))
            link = os.path.join(d, "a", "b", "walnut-install")
            os.symlink(os.path.abspath(INSTALLER_PATH), link)
            saved = sys.modules.get("stamp")
            try:
                mod = self.load_copy(link)
                self.assertEqual(os.path.realpath(mod.get_stamp_module().__file__),
                                 os.path.realpath(STAMP.__file__))
            finally:
                if saved is not None:
                    sys.modules["stamp"] = saved

    def test_the_sudo_rerun_is_isolated(self):
        """the root run: python -I (no current folder, PYTHONPATH or user packages) and the script's real path"""
        execs = []

        def fake_exec(f, argv):
            execs.append(argv)
            raise SystemExit(0)
        info = {"disk": "/dev/sdz", "model": "M", "serial": "S", "size": "16G", "bytes": 16 * GIB}
        with tempfile.TemporaryDirectory() as d:
            create_release_fixtures(d)
            with patch.object(walnut_install, "check_usb_disk", lambda disk: dict(info)), \
                    patch.object(sys, "platform", "linux"), \
                    patch("os.geteuid", lambda: 1000, create=True), patch("os.execvp", fake_exec):
                run(["usb", "--release-dir", d, "--disk", "/dev/sdz"])
        self.assertEqual(execs[0][1:4], [sys.executable, "-I", os.path.realpath(INSTALLER_PATH)])


class TestTypedConfirmation(unittest.TestCase):
    """Q3: nothing but the typed model name confirms a live install"""
    INFO = {"disk": "/dev/sdz", "model": "Cruzer Blade", "serial": "S1", "size": "16G", "bytes": 16 * GIB}

    def confirm(self, typed, info=None):
        def fake_input(prompt):
            if isinstance(typed, BaseException):
                raise typed
            return typed
        with patch("builtins.input", fake_input), patch("sys.stdout", io.StringIO()):
            return walnut_install.confirm_usb_disk(info or self.INFO)

    def test_exact_model_confirms(self):
        self.assertTrue(self.confirm("Cruzer Blade"))
        self.assertTrue(self.confirm("  Cruzer Blade \n"))

    def test_wrong_or_empty_input_aborts(self):
        for typed in ("cruzer blade", "yes", "y", "", "/dev/sdz", EOFError()):
            with self.assertRaises(SystemExit, msg=repr(typed)):
                self.confirm(typed)

    def test_unknown_model_is_not_confirmed_by_end_of_input(self):
        for model in ("", "   ", None):
            with self.assertRaises(SystemExit, msg=repr(model)):
                self.confirm(EOFError(), dict(self.INFO, model=model))
            with self.assertRaises(SystemExit):
                self.confirm("", dict(self.INFO, model=model))
        self.assertTrue(self.confirm("UNKNOWN", dict(self.INFO, model="")))

    def test_dry_run_asks_nothing(self):
        def boom(prompt):
            raise AssertionError("asked")
        with patch("builtins.input", boom), patch("sys.stdout", io.StringIO()):
            self.assertTrue(walnut_install.confirm_usb_disk(self.INFO, dry_run=True))

    def test_no_option_skips_it(self):
        for flag in ("--yes", "--confirmed", "-y", "--force"):
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as cm:
                walnut_install.main(["usb", "--release-dir", "/nonexistent", "--disk", "/dev/sdz", flag])
            self.assertEqual(cm.exception.code, 2, flag)

    @linux_only   # the USB install: a Linux PC only (no os.geteuid on Windows)
    def test_live_usb_run_prompts_before_any_write(self):
        """as root, a live run reaches the prompt and stops at a wrong answer: no mkfs, no sfdisk"""
        calls = []
        with tempfile.TemporaryDirectory() as d:
            create_release_fixtures(d)
            with patch.object(walnut_install, "check_usb_disk", lambda disk: dict(self.INFO)), \
                 patch("os.geteuid", lambda: 0), \
                 patch("subprocess.run", lambda *a, **k: calls.append(a)), \
                 patch("builtins.input", lambda p: "nope"), \
                 patch("sys.stdout", io.StringIO()), \
                 self.assertRaises(SystemExit):
                walnut_install.main(["usb", "--release-dir", d, "--disk", "/dev/sdz"])
        self.assertEqual(calls, [])

    @linux_only
    def test_sudo_rerun_goes_before_the_prompt_and_carries_no_skip(self):
        """not root: the process execs sudo (which asks the model itself), never prompting first"""
        execs = []
        def fake_exec(f, argv):
            execs.append(argv)
            raise SystemExit(0)
        with tempfile.TemporaryDirectory() as d:
            create_release_fixtures(d)
            with patch.object(walnut_install, "check_usb_disk", lambda disk: dict(self.INFO)), \
                 patch("os.geteuid", lambda: 1000), \
                 patch("os.execvp", fake_exec), \
                 patch("builtins.input", lambda p: self.fail("asked before sudo")), \
                 patch("sys.stdout", io.StringIO()), \
                 self.assertRaises(SystemExit):
                walnut_install.main(["usb", "--release-dir", d, "--disk", "/dev/sdz"])
        self.assertEqual(len(execs), 1)
        self.assertEqual(execs[0][0], "sudo")
        self.assertFalse({"--yes", "--confirmed", "-y"} & set(execs[0]))


if __name__ == "__main__":
    unittest.main()

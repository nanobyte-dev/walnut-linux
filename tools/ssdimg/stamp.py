#!/usr/bin/env python3
"""stamp.py: the stamped test image for the SSD test drive (docs/GAMEOS-HDD.md "Test drive, Phase A").

Runs on the PC. Generates the image as a stream and uploads it to GameOS's dev_hdd0 over webMAN MOD's
FTP server (the PS3 in GameOS, FTP on in webMAN's setup). Nothing goes to the PC's disk: the stream
comes from a generator, block by block.

  stamp.py upload --size 16G [--path /dev_hdd0/linux/ssdtest.img] [--host PS3] [--port 21]
                  [--user U --password P] [--uuid UUID] [--force]
  stamp.py dry-run --mib N [--uuid UUID] [--out FILE|-]     N MiB of the same stream (tests)
  stamp.py check FILE [--uuid UUID]                         check a local stream (tests)
  stamp.py prepare --rootfs ROOTFS.tar.xz --kernel VMLINUX --release REL --initrd INITRD --out DIR
                  [--args-file ARGS] [--safe-args SAFE] [--size 16G] [--swap-mib 1024] [--image /linux/walnut.img] [--uuid UUID]
        what install uploads, as files laid out like the two disks (the release archive)
  stamp.py kboot --release REL [--args-file ARGS] [--safe-args SAFE] [--image /linux/walnut.img]
        the kboot.conf install writes to dev_hdd1 (without the other entries it keeps), on stdout
  stamp.py install --size 16G --rootfs ROOTFS.tar.xz --kernel VMLINUX --release REL --initrd INITRD
                  [--args-file ARGS] [--safe-args SAFE] [--swap-mib 1024] [--image /linux/walnut.img] [--host ...] [--force]
        the internal install (docs/GAMEOS-HDD.md "The internal install"): the stamped image to
        dev_hdd0, the rootfs tarball, kernel, generic initramfs and Petitboot's kboot.conf entries to
        dev_hdd1 (walnut, and walnut-safe with the system's usr/share/ps3-boot/safe.args or SAFE at its end), a known-good copy of the boot files to dev_hdd0:/linux/walnut-good/, and the install
        manifest (dev_hdd1:/linux/install/install.conf) LAST: the initramfs installs only when it is
        there, so an interrupted upload never installs. --skip-image reuses an uploaded image (same --uuid).

Stamp format (version 1). The image is a sequence of 4 KiB blocks. Each block starts with a 36-byte
stamp, the other 4060 bytes are zero:

  offset  size  field
       0     8  magic b"PS3IMGv1"
       8    16  instance UUID (raw bytes, RFC 4122 order), the same in every block of one image
      24     8  this block's offset in the image, in bytes, big-endian unsigned
      32     4  CRC-32 (zlib/IEEE 802.3) of bytes 0-31, big-endian unsigned

The first 1 MiB (256 blocks) is reserved as the image's header area (Phase B puts the real header
there); for now it is stamped like the rest. ps3-imgmap (same directory) reads the stamps back on the
PS3 through the file's block list, before anything writes there.

The size must be a whole number of MiB (so of every UFS block size, 64 KiB at most: no tail
fragment). After the upload the remote size is checked with SIZE.
"""
import argparse
import ftplib
import hashlib
import io
import tarfile
import os
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import time
import uuid as uuidlib
import zlib

MAGIC = b"PS3IMGv1"
BLOCK = 4096
MIB = 1 << 20
HEADER_AREA = MIB
STAMP_LEN = 36
ZERO_TAIL = bytes(BLOCK - STAMP_LEN)
# where an install or upload is, for its caller's error message (walnut-install): None before the image's
# upload starts, "image" while it streams, "files" from then on (the boot files and the manifest), "done"
STAGE = None


def stamp(uid, offset):
    """the 36-byte stamp of the block at byte offset OFFSET of image UID (16 raw bytes)"""
    head = MAGIC + uid + struct.pack(">Q", offset)
    return head + struct.pack(">I", zlib.crc32(head) & 0xFFFFFFFF)


def block(uid, offset):
    return stamp(uid, offset) + ZERO_TAIL


def parse_stamp(b):
    """(magic_ok, uuid_bytes, offset, crc_ok) of a block's first 36 bytes"""
    head, crc = b[:32], struct.unpack(">I", b[32:36])[0]
    return (b[:8] == MAGIC, bytes(b[8:24]), struct.unpack(">Q", b[24:32])[0],
            (zlib.crc32(head) & 0xFFFFFFFF) == crc)


def chunks(uid, size, chunk=MIB, start=0):
    """the image from byte START to SIZE, CHUNK bytes at a time (CHUNK a multiple of 4 KiB)"""
    assert chunk % BLOCK == 0 and start % BLOCK == 0 and size % BLOCK == 0
    off = start
    while off < size:
        n = min(chunk, size - off)
        yield b"".join(block(uid, o) for o in range(off, off + n, BLOCK))
        off += n


class Stream:
    """a read()able file over chunks(), for ftplib's storbinary; counts what it handed out"""

    def __init__(self, uid, size, chunk=MIB):
        self.it = chunks(uid, size, chunk)
        self.buf = b""
        self.done = 0

    def read(self, n=-1):
        while (n < 0 or len(self.buf) < n):
            try:
                self.buf += next(self.it)
            except StopIteration:
                break
        if n < 0:
            n = len(self.buf)
        out, self.buf = self.buf[:n], self.buf[n:]
        self.done += len(out)
        return out


def parse_size(s):
    """'16G', '16GiB', '1024M', '1.5G' (GiB/MiB, binary) -> bytes; must be whole MiB"""
    m = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([GgMm])(?:i?[Bb])?\s*", s)
    if not m:
        raise ValueError("size %r: give GiB or MiB, e.g. 16G or 512M" % s)
    v = float(m[1]) * (1 << 30 if m[2] in "Gg" else MIB)
    if v != int(v) or int(v) % MIB:
        raise ValueError("size %r is not a whole number of MiB" % s)
    if int(v) < 2 * MIB:
        raise ValueError("size %r: at least 2 MiB (1 MiB header area plus data)" % s)
    return int(v)


def get_uuid(s):
    return uuidlib.UUID(s) if s else uuidlib.uuid4()


def clean(text, limit=200):
    """what a server said, fit for a terminal: printable ASCII only (no control characters or escape sequences),
    at most LIMIT characters"""
    text = str(text).replace("\r", " ").replace("\n", " ")
    return "".join(c if " " <= c <= "~" else "?" for c in text)[:limit]


REPLY_LINES = 200   # lines of one FTP reply (webMAN's longest: a few)


def limit_replies(ftp):
    """FTP (an ftplib.FTP) reading no reply of more than REPLY_LINES lines, and returned. ftplib caps a line's
    length but joins a reply's continuation lines ('220-...') without end: a server that never ends one would
    fill this PC's memory"""
    def getmultiline():
        line = ftp.getline()
        if line[3:4] == "-":
            code, lines = line[:3], [line]
            while True:
                if len(lines) >= REPLY_LINES:
                    raise ValueError("The FTP server at this address sent a reply of more than %d lines, more than "
                                     "webMAN's ever are, so it was not read. Is something other than webMAN MOD "
                                     "answering there?" % REPLY_LINES)
                nextline = ftp.getline()
                lines.append(nextline)
                if nextline[:3] == code and nextline[3:4] != "-":
                    break
            line = "\n".join(lines)
        return line
    ftp.getmultiline = getmultiline
    return ftp


def human(n):
    return "%.2f GiB" % (n / (1 << 30)) if n >= 1 << 30 else "%.1f MiB" % (n / MIB)


def upload(a):
    global STAGE
    size = parse_size(a.size)
    uid = get_uuid(a.uuid)
    path = a.path
    d, name = path.rsplit("/", 1)
    if not name or not d.startswith("/dev_hdd0/"):
        sys.exit("!! --path %s: a file under /dev_hdd0/ (GameOS's internal disk)" % path)
    print(">> image %s, %s (%d bytes), uuid %s" % (path, human(size), size, uid))
    ftp = limit_replies(ftplib.FTP())
    ftp.connect(a.host, a.port, timeout=60)
    print(">> connected: %s" % clean(ftp.getwelcome()))
    ftp.login(a.user, a.password)
    ftp.voidcmd("TYPE I")
    try:   # webMAN answers SIZE for an existing file; anything else means it isn't there
        old = ftp.size(path)
    except ftplib.error_perm:
        old = None
    if old is not None and not a.force:
        sys.exit("!! %s exists (%d bytes): --force replaces it (the next ps3-imgmap map/verify "
                 "must then be redone; an old map no longer matches)" % (path, old))
    cur = ""
    for part in d.strip("/").split("/"):   # the directory, made if missing
        cur += "/" + part
        try:
            ftp.cwd(cur)
        except ftplib.error_perm:
            ftp.mkd(cur)
            print(">> made %s" % cur)
    ftp.cwd(d)
    s = Stream(uid.bytes, size, a.chunk)
    t0 = last = time.monotonic()
    shown = 0

    def progress(_):
        nonlocal last, shown
        now = time.monotonic()
        if now - last >= 2 or s.done == size:
            rate = (s.done - shown) / (now - last) / MIB if now > last else 0
            avg = s.done / (now - t0) / MIB if now > t0 else 0
            eta = (size - s.done) / (avg * MIB) if avg else 0
            print("\r>> %s of %s (%.0f%%), %.1f MB/s now, %.1f MB/s average, %d s left   " % (
                human(s.done), human(size), 100 * s.done / size, rate, avg, eta), end="", flush=True)
            last, shown = now, s.done

    STAGE = "image"
    ftp.storbinary("STOR " + name, s, blocksize=256 * 1024, callback=progress)
    dt = time.monotonic() - t0
    print("\n>> sent %d bytes in %.0f s (%.1f MB/s)" % (s.done, dt, s.done / dt / MIB if dt else 0))
    got = ftp.size(path)
    ftp.quit()
    if got != size:
        sys.exit("!! The PS3 has %s bytes of the image, %d were sent: the upload is incomplete. Run the same "
                 "command again with --force added." % (got, size))
    print(">> remote size %d: complete. uuid %s" % (got, uid))
    if getattr(a, "hint", True):  # the test drive's next step; install goes on by itself
        print(">> next, on Linux: ps3-imgmap map /mnt/gameos/hdd0%s" % path[len("/dev_hdd0"):])


def dry_run(a):
    uid = get_uuid(a.uuid)
    size = a.mib * MIB
    out = sys.stdout.buffer if a.out in (None, "-") else open(a.out, "wb")
    for c in chunks(uid.bytes, size):
        out.write(c)
    out.flush()
    if out is not sys.stdout.buffer:
        out.close()
    print("uuid %s, %d bytes" % (uid, size), file=sys.stderr)


def check(a):
    """every block of a local file: magic, one UUID (or --uuid), offset, CRC, zero tail"""
    want = uuidlib.UUID(a.uuid).bytes if a.uuid else None
    bad = 0
    off = 0
    with open(a.file, "rb") as f:
        while True:
            b = f.read(BLOCK)
            if not b:
                break
            mok, u, o, cok = parse_stamp(b) if len(b) >= STAMP_LEN else (False, b"", -1, False)
            if want is None and mok:
                want = u
            if not (len(b) == BLOCK and mok and cok and u == want and o == off and b[STAMP_LEN:] == ZERO_TAIL):
                bad += 1
                if bad <= 10:
                    print("bad block at %d: magic %s crc %s uuid %s offset %s" % (off, mok, cok, u == want, o))
            off += len(b)
    print("%d blocks, %d bad, uuid %s" % (off // BLOCK, bad, uuidlib.UUID(bytes=want) if want else "-"))
    return 1 if bad or off == 0 else 0


# --- the internal install (the PC side; the initramfs does the rest on the first boot) ------
INSTALL_DIR = "/linux/install"      # on dev_hdd1
BOOT_DIR = "/linux/boot"            # on dev_hdd1
GOOD_DIR = "/dev_hdd0/linux/walnut-good"   # the known-good boot files, written only here
INITRD_NAME = "initrd-walnut.img"
GOOD_PATH = re.compile(r"^/[A-Za-z0-9._+/-]+$")
# the safe entry's arguments: packages/walnut/system/ps3-boot/safe.args, which the system carries at
# usr/share/ps3-boot/safe.args (install and prepare read it from the rootfs tarball, the ps3-boot version
# that writes the menu on later kernel updates); a word must match SAFE_WORD (ps3-update-kboot's and
# ps3-hdd1-boot's allowlist)
SAFE_ARGS_MEMBER = "usr/share/ps3-boot/safe.args"
SAFE_WORD = re.compile(r"[A-Za-z0-9_.,:=/+-]+")
# kboot.conf's walnut entries (ps3-hdd1-boot's fixed labels) and the comments heading them (stamp.py install's,
# ps3-hdd1-boot's, prepare's): what install replaces and uninstall removes; every other line is another system's
WALNUT_LABELS = ("walnut=", "walnut-prev=", "walnut-safe=")
WALNUT_COMMENTS = ("# Petitboot's menu on dev_hdd1", "# Put the walnut and walnut-safe lines in it",
                   "# Add the walnut line to it instead")


IMAGE_RE = re.compile(r"^/linux/[A-Za-z0-9_+-][A-Za-z0-9._+-]*\.img$")
IMAGE_RULE = ("--image %s: the image's path on dev_hdd0 is /linux/<name>.img, <name> letters, digits, . _ + - "
              "and not starting with a dot, nor boot or install (dev_hdd1's shared folders)")


def image_ok(image):
    """an image path every tool takes: a file in dev_hdd0's /linux ending in .img, its name before .img (the state
    folder's, state_dir) not empty and not starting with a dot (so never . or ..; the initramfs refuses those)"""
    # boot and install are dev_hdd1's shared folders (/linux/boot holds every system's kernels): an image named after
    # one would give a state folder that uninstall clears
    return bool(IMAGE_RE.match(image or "")) and posixpath.basename(image)[:-len(".img")].lower() not in ("boot", "install")


def state_dir(image):
    """the image's state on dev_hdd1 (boot.map, boot.map.sha256, state; the initramfs's $SD): /linux/<name>,
    <name> the image's file name without .img"""
    if not image_ok(image):
        raise ValueError(IMAGE_RULE % image)
    return "/linux/" + posixpath.basename(image)[:-len(".img")]


def manifest(image, uid, size, swap_mib, rootfs, rootfs_size, rootfs_sha, tar_size):
    """the install manifest ps3-imgmap-boot install-conf reads: fields in order, a closing sha256 line"""
    body = ("walnut-install 1\nimage %s\nuuid %s\nimage_size %d\nswap_mib %d\nrootfs %s\nrootfs_size %d\n"
            "rootfs_sha256 %s\ntar_size %d\n" % (image, uid, size, swap_mib, rootfs, rootfs_size, rootfs_sha, tar_size))
    return body + "sha256 %s\n" % hashlib.sha256(body.encode()).hexdigest()


def scan_rootfs(path):
    """(unpacked size, safe.args text or None) of the rootfs tarball, in one pass: the bytes it takes
    unpacked on ext4 (files rounded up to 4 KiB, plus 4 KiB per entry) and the system's
    usr/share/ps3-boot/safe.args (a regular file of at most 64 KiB, else None)"""
    total, safe = 0, None
    with tarfile.open(path, "r:xz") as t:
        for m in t:
            total += 4096 + ((m.size + 4095) // 4096 * 4096 if m.isfile() else 0)
            if posixpath.normpath(m.name).lstrip("/") == SAFE_ARGS_MEMBER:   # a tar name is POSIX on every PC
                safe = (t.extractfile(m).read().decode("utf-8", errors="replace")
                        if m.isfile() and m.size <= 65536 else None)
    return total, safe


def unpacked_size(path):
    """bytes the tarball takes unpacked on ext4: files rounded up to 4 KiB, plus 4 KiB per entry"""
    return scan_rootfs(path)[0]


def safe_args_words(text):
    """the safe entry's arguments from safe.args's TEXT, parsed as ps3-update-kboot and ps3-hdd1-boot do:
    words separated by spaces, tabs or lines, # to the line's end a comment; a word with anything but
    letters, digits and _ . , : = / + - is left out, with a message. None (no file): no words"""
    words = []
    for line in (text or "").split("\n"):
        for w in re.split(r"[ \t]+", line.split("#", 1)[0]):
            if not w:
                continue
            if SAFE_WORD.fullmatch(w):
                words.append(w)
            else:
                print("!! safe.args: %r left out: only letters, digits and _ . , : = / + -" % w, file=sys.stderr)
    return words


def safe_words_for(a, rootfs_safe):
    """the safe entry's arguments: --safe-args FILE if given, else the rootfs's safe.args (ROOTFS_SAFE);
    neither: none, with a message (the menu then has no walnut-safe until ps3-hdd1-boot's first run)"""
    if getattr(a, "safe_args", None):
        with open(a.safe_args, encoding="utf-8", errors="replace") as f:
            return safe_args_words(f.read())
    if rootfs_safe is None:
        print("!! no %s in the system: no walnut-safe entry in the menu" % SAFE_ARGS_MEMBER, file=sys.stderr)
    return safe_args_words(rootfs_safe)


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(MIB), b""):
            h.update(b)
    return h.hexdigest()


def ftp_mkdirs(ftp, d):
    cur = ""
    for part in d.strip("/").split("/"):
        cur += "/" + part
        try:
            ftp.cwd(cur)
        except ftplib.error_perm:
            ftp.mkd(cur)


def ftp_put(ftp, data, remote):
    """bytes or a local path to REMOTE through REMOTE.tmp and a rename; the size checked"""
    d, name = remote.rsplit("/", 1)
    ftp_mkdirs(ftp, d)
    ftp.cwd(d)
    f = io.BytesIO(data) if isinstance(data, bytes) else open(data, "rb")
    n = len(data) if isinstance(data, bytes) else os.path.getsize(data)
    with f:
        ftp.storbinary("STOR " + name + ".tmp", f, blocksize=256 * 1024)
    got = ftp.size(remote + ".tmp")
    if got != n:
        sys.exit("!! The PS3 has %s bytes of %s and %d were sent: the upload is incomplete. Run the same command "
                 "again with --force added." % (got, remote, n))
    try:
        ftp.delete(remote)
    except ftplib.error_perm:
        pass
    ftp.rename(remote + ".tmp", remote)
    print(">> %s (%d bytes)" % (remote, n))


GET_LIMIT = 64 << 10   # what ftp_get reads (kboot.conf: a few hundred bytes)


def ftp_get(ftp, remote, limit=GET_LIMIT):
    """a small file's bytes from the PS3, None when it isn't there; nothing past LIMIT bytes is read (a planted
    file can't fill this PC's memory)"""
    buf = io.BytesIO()

    def take(data):
        if buf.tell() + len(data) > limit:
            raise ValueError("%s on the PS3 is bigger than %d KiB, more than Walnut's ever is, so it was not read. Is "
                             "something other than webMAN MOD answering at this address, or did something replace "
                             "the file?" % (remote, limit >> 10))
        buf.write(data)
    try:
        ftp.retrbinary("RETR " + remote, take)
    except ftplib.error_perm:
        return None
    return buf.getvalue()


def kboot_entry(release, args_file, image, label="walnut", extra=()):
    """Petitboot's 'walnut' line for dev_hdd1:/kboot.conf (the boot files in BOOT_DIR there); LABEL and
    EXTRA arguments at its end for the safe entry"""
    args = []
    if args_file:
        with open(args_file) as f:
            args = f.read().split()
    args += list(extra)
    return ("%s='%s/vmlinux-%s initrd=%s/%s root=/dev/mapper/ps3root rootfstype=ext4 ro ps3ssd.image=%s %s'"
            % (label, BOOT_DIR, release, BOOT_DIR, INITRD_NAME, image, " ".join(args))).replace(" '", "'")


def kboot_entries(release, args_file, image, safe_words):
    """dev_hdd1's entries for a new install, as ps3-hdd1-boot writes them on a kernel update: walnut, then
    walnut-safe (walnut's kernel and initramfs with SAFE_WORDS at its end; none without them). No
    walnut-prev: there is one kernel"""
    lines = [kboot_entry(release, args_file, image)]
    if safe_words:
        lines.append(kboot_entry(release, args_file, image, "walnut-safe", safe_words))
    return "\n".join(lines)


def menu_lines(old):
    """kboot.conf's text OLD (bytes or None) split in two: (the walnut entries, every other line). The walnut
    entries are the lines with ps3-hdd1-boot's fixed labels (WALNUT_LABELS); the comments heading them
    (WALNUT_COMMENTS) belong to neither and are dropped; everything else is another system's and is kept as it is"""
    ours, other = [], []
    for l in (old or b"").decode(errors="replace").splitlines():
        if l.startswith(WALNUT_LABELS):
            ours.append(l)
        elif not l.startswith(WALNUT_COMMENTS):
            other.append(l)
    return ours, other


def install_menu(entry, old):
    """dev_hdd1:/kboot.conf for a new install: its walnut and walnut-safe lines (ENTRY), then the old menu's other lines (another
    install's); the old walnut, walnut-prev and walnut-safe lines go (ps3-hdd1-boot's fixed labels: they
    name the previous install's kernels)"""
    keep = menu_lines(old)[1]
    return ("\n".join(["# Petitboot's menu on dev_hdd1 (the internal install, stamp.py install)", entry] + keep)
            + "\n").encode()


def kboot(a):
    """the release's kboot.conf, for setting up by hand what install does (github-ci/build-release.sh)"""
    if not image_ok(a.image):
        sys.exit("!! " + IMAGE_RULE % a.image)
    if not re.match(r"^[A-Za-z0-9._+-]+$", a.release):
        sys.exit("!! --release %s: letters, digits, . _ + -" % a.release)
    sys.stdout.write("# Petitboot's menu on dev_hdd1 (the internal install: the boot files in dev_hdd1:%s,\n"
                     "# the image at dev_hdd0:%s)\n%s\n" % (BOOT_DIR, a.image, kboot_entries(
                         a.release, a.args_file, a.image, safe_words_for(a, "") if a.safe_args else [])))
    if not a.safe_args:
        print("!! no --safe-args: no walnut-safe line", file=sys.stderr)


def prepare(a):
    """what install uploads, as files laid out like the two disks (the release archive, for an
    install by hand: docs/INSTALL.md): OUT/dev_hdd0/linux/<image>.xz (the stamped image, xz; it
    unpacks to SIZE bytes), OUT/dev_hdd0/linux/walnut-good/ (the known-good boot files),
    OUT/dev_hdd1/kboot.conf, OUT/dev_hdd1/linux/boot/ and OUT/dev_hdd1/linux/install/ (the system
    and install.conf, which goes last)"""
    size = parse_size(a.size)
    uid = get_uuid(a.uuid)
    image = a.image
    if not image_ok(image):
        sys.exit("!! " + IMAGE_RULE % image)
    if not re.match(r"^[A-Za-z0-9._+-]+$", a.release):
        sys.exit("!! --release %s: letters, digits, . _ + -" % a.release)
    hdd0, hdd1 = os.path.join(a.out, "dev_hdd0"), os.path.join(a.out, "dev_hdd1")
    good = os.path.join(a.out, GOOD_DIR.lstrip("/"))
    boot, inst = hdd1 + BOOT_DIR, hdd1 + INSTALL_DIR
    for d in (os.path.dirname(hdd0 + image), good, boot, inst):
        os.makedirs(d, exist_ok=True)
    rootfs = INSTALL_DIR + "/rootfs.tar.xz"
    shutil.copyfile(a.rootfs, hdd1 + rootfs)
    rsize = os.path.getsize(a.rootfs)
    tsize, rootfs_safe = scan_rootfs(a.rootfs)
    root_bytes = size - HEADER_AREA - a.swap_mib * MIB
    if tsize + tsize // 16 + (256 << 20) > root_bytes:
        sys.exit("!! the system needs %s unpacked, the image's root has %s" % (human(tsize), human(root_bytes)))
    kboot = ("# Petitboot's menu on dev_hdd1 (the internal install). Already have a kboot.conf there?\n"
             "# Put the walnut and walnut-safe lines in it instead (replacing old walnut, walnut-prev and walnut-safe lines).\n%s\n"
             % kboot_entries(a.release, a.args_file, image, safe_words_for(a, rootfs_safe))).encode()
    for d in (boot, good):
        shutil.copyfile(a.kernel, "%s/vmlinux-%s" % (d, a.release))
        shutil.copyfile(a.initrd, "%s/%s" % (d, INITRD_NAME))
    if a.args_file:
        shutil.copyfile(a.args_file, "%s/%s.args" % (boot, a.release))
    for f in (hdd1 + "/kboot.conf", good + "/kboot.conf"):
        with open(f, "wb") as o:
            o.write(kboot)
    with open(hdd0 + image + ".xz", "wb") as o:
        xz = subprocess.Popen(["xz", "-T0", "-6", "-c"], stdin=subprocess.PIPE, stdout=o)
        for c in chunks(uid.bytes, size, 16 * MIB):
            xz.stdin.write(c)
        xz.stdin.close()
        if xz.wait():
            sys.exit("!! xz failed")
    with open(inst + "/install.conf", "w") as o:
        o.write(manifest(image, uid, size, a.swap_mib, rootfs, rsize, file_sha(a.rootfs), tsize))
    print(">> %s: image %s (%s, uuid %s), system %s" % (a.out, image, human(size), uid, human(rsize)))


def install(a):
    global STAGE
    size = parse_size(a.size)
    uid = get_uuid(a.uuid)
    image = a.image
    if not image_ok(image):
        sys.exit("!! " + IMAGE_RULE % image)
    if not re.match(r"^[A-Za-z0-9._+-]+$", a.release):
        sys.exit("!! --release %s: letters, digits, . _ + -" % a.release)
    rsize = os.path.getsize(a.rootfs)
    if rsize >= (4 << 30) - 1:
        sys.exit("!! %s: %d bytes, dev_hdd1 is FAT32 (under 4 GiB per file)" % (a.rootfs, rsize))
    print(">> measuring %s (unpacked size, sha256)..." % a.rootfs)
    tsize, rootfs_safe = scan_rootfs(a.rootfs)
    rsha = file_sha(a.rootfs)
    root_bytes = size - HEADER_AREA - a.swap_mib * MIB
    if tsize + tsize // 16 + (256 << 20) > root_bytes:
        sys.exit("!! the system needs %s unpacked (plus ext4's overhead), the image's root has %s: a bigger "
                 "--size or a smaller --swap-mib" % (human(tsize), human(root_bytes)))
    entry = kboot_entries(a.release, a.args_file, image, safe_words_for(a, rootfs_safe))
    if not a.skip_image:
        upload(argparse.Namespace(size=a.size, path="/dev_hdd0" + image, host=a.host, port=a.port, user=a.user,
                                  password=a.password, uuid=str(uid), chunk=a.chunk, force=a.force, hint=False))
    STAGE = "files"
    ftp = limit_replies(ftplib.FTP())
    ftp.connect(a.host, a.port, timeout=60)
    ftp.login(a.user, a.password)
    ftp.voidcmd("TYPE I")
    if a.skip_image and ftp.size("/dev_hdd0" + image) != size:
        sys.exit("!! --skip-image: /dev_hdd0%s is not %d bytes" % (image, size))
    if not a.skip_image:
        # a new image: the previous one's state goes, so its first boot installs (the initramfs's "install"
        # branch) and never takes the "finish" one, which the same release uploaded again (the same uuid)
        # would otherwise get; the old map stays until the new image passed verify, as the initramfs keeps it
        try:
            ftp.delete("/dev_hdd1%s/state" % state_dir(image))
        except ftplib.error_perm:
            pass
    rootfs = INSTALL_DIR + "/rootfs.tar.xz"
    ftp_put(ftp, a.rootfs, "/dev_hdd1" + rootfs)
    ftp_put(ftp, a.kernel, "/dev_hdd1%s/vmlinux-%s" % (BOOT_DIR, a.release))
    ftp_put(ftp, a.initrd, "/dev_hdd1%s/%s" % (BOOT_DIR, INITRD_NAME))
    kboot = install_menu(entry, ftp_get(ftp, "/dev_hdd1/kboot.conf"))
    ftp_put(ftp, kboot, "/dev_hdd1/kboot.conf")
    ftp_put(ftp, a.kernel, "%s/vmlinux-%s" % (GOOD_DIR, a.release))
    ftp_put(ftp, a.initrd, "%s/%s" % (GOOD_DIR, INITRD_NAME))
    ftp_put(ftp, kboot, GOOD_DIR + "/kboot.conf")
    m = manifest(image, uid, size, a.swap_mib, rootfs, rsize, rsha, tsize)
    ftp_put(ftp, m.encode(), "/dev_hdd1" + INSTALL_DIR + "/install.conf")
    ftp.quit()
    STAGE = "done"
    print(">> done: set the boot flag to OtherOS and pick 'walnut' in Petitboot; the first boot checks the "
          "whole image, then formats it and unpacks the system")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    sub.required = True   # (add_subparsers(required=) is Python 3.7's; this works on any)
    u = sub.add_parser("upload", help="stream the image to the PS3 over FTP (GameOS, webMAN MOD)")
    u.add_argument("--size", required=True, help="image size in GiB or MiB, e.g. 16G (whole MiB)")
    u.add_argument("--path", default="/dev_hdd0/linux/ssdtest.img")
    u.add_argument("--host", default=os.environ.get("PS3_IP"), required=not os.environ.get("PS3_IP"),
                   help="the PS3 in GameOS (default: $PS3_IP)")
    u.add_argument("--port", type=int, default=21)
    u.add_argument("--user", default="anonymous", help="webMAN takes any login")
    u.add_argument("--password", default="ps3")
    u.add_argument("--uuid", help="instance UUID (default: a new random one)")
    u.add_argument("--chunk", type=int, default=MIB, help=argparse.SUPPRESS)
    u.add_argument("--force", action="store_true", help="replace an existing file")
    d = sub.add_parser("dry-run", help="write N MiB of the stream to a file or stdout")
    d.add_argument("--mib", type=int, required=True)
    d.add_argument("--uuid")
    d.add_argument("--out", help="file (default: stdout)")
    i = sub.add_parser("install", help="the internal install: image, rootfs, boot files, manifest last")
    i.add_argument("--size", required=True, help="image size, e.g. 16G (whole MiB)")
    i.add_argument("--rootfs", required=True, help="the system as a .tar.xz")
    i.add_argument("--kernel", required=True, help="vmlinux")
    i.add_argument("--release", required=True, help="the kernel's release, e.g. 6.12.111+ps3.648")
    i.add_argument("--initrd", required=True, help="the generic initramfs (make initrd-walnut)")
    i.add_argument("--args-file", help="the kernel's extra arguments (/usr/lib/ps3/boot/<release>.args)")
    i.add_argument("--safe-args", help="walnut-safe's arguments (default: the rootfs's /%s)" % SAFE_ARGS_MEMBER)
    i.add_argument("--swap-mib", type=int, default=1024)
    i.add_argument("--image", default="/linux/walnut.img", help="the image's path on dev_hdd0")
    i.add_argument("--host", default=os.environ.get("PS3_IP"), required=not os.environ.get("PS3_IP"))
    i.add_argument("--port", type=int, default=21)
    i.add_argument("--user", default="anonymous")
    i.add_argument("--password", default="ps3")
    i.add_argument("--uuid")
    i.add_argument("--chunk", type=int, default=MIB, help=argparse.SUPPRESS)
    i.add_argument("--force", action="store_true", help="replace an existing image")
    i.add_argument("--skip-image", action="store_true", help="the image is uploaded already (pass its --uuid)")
    r = sub.add_parser("prepare", help="what install uploads, as files laid out like the two disks")
    r.add_argument("--size", default="16G")
    r.add_argument("--rootfs", required=True)
    r.add_argument("--kernel", required=True)
    r.add_argument("--release", required=True)
    r.add_argument("--initrd", required=True)
    r.add_argument("--args-file")
    r.add_argument("--safe-args", help="walnut-safe's arguments (default: the rootfs's /%s)" % SAFE_ARGS_MEMBER)
    r.add_argument("--swap-mib", type=int, default=1024)
    r.add_argument("--image", default="/linux/walnut.img")
    r.add_argument("--uuid")
    r.add_argument("--out", required=True)
    k = sub.add_parser("kboot", help="print the internal install's kboot.conf for dev_hdd1")
    k.add_argument("--release", required=True)
    k.add_argument("--args-file")
    k.add_argument("--safe-args", help="walnut-safe's arguments (packages/walnut/system/ps3-boot/safe.args); "
                   "without it, no walnut-safe line")
    k.add_argument("--image", default="/linux/walnut.img")
    c = sub.add_parser("check", help="check a local stream file")
    c.add_argument("file")
    c.add_argument("--uuid")
    a = p.parse_args(argv)
    try:
        if a.cmd == "upload":
            upload(a)
        elif a.cmd == "install":
            if a.skip_image and not a.uuid:
                sys.exit("!! --skip-image needs the uploaded image's --uuid")
            install(a)
        elif a.cmd == "dry-run":
            dry_run(a)
        elif a.cmd == "kboot":
            kboot(a)
        elif a.cmd == "prepare":
            prepare(a)
        else:
            return check(a)
    except ValueError as e:
        sys.exit("!! %s" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())

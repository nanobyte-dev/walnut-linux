#!/usr/bin/env python3
"""image-check.py TAR: the public image's rootfs tar holds nothing that belongs to the dev profile
or to licensed content. It reads the tar itself (xz, gzip or plain), so a match can't be lost to a
broken pipe the way a `tar -tf | grep -q` under pipefail can, and it fails when anything is unclear.

The dev profile's account can have any name (PS3_USER in config.local.mk), so nothing here looks for
a name. The checks are on what the public image may hold at all:

  - nothing under /home: the public image has no user until the first-run wizard makes one;
  - no login account in /etc/passwd (a UID from 1000 to 59999), no account but root with UID 0, and
    the file is there;
  - every account locked: in /etc/shadow (which must be there) each password starts with ! or *, and
    /etc/passwd's password field is x (look in shadow) or starts with ! or *;
  - /etc/sudoers and every file in /etc/sudoers.d exactly as an installed package ships it: its MD5 is
    the one dpkg's status file records for that conffile (or, for a file that isn't a conffile, the one
    in the package's md5sums file); anything else there fails, and so does a rule in /etc/sudoers that
    needs no password (NOPASSWD, !authenticate). The packages' own narrow rules (walnut-games',
    ps3-desktop's) pass this way;
  - no authorized_keys file anywhere;
  - no LAN repository source (/etc/apt/sources.list.d/ps3-lan*);
  - no path that matches one of tools/licensed.py's leak globs;
  - a dpkg status file is present and tools/leak-check.py installed finds no licensed package in it.

Exit status: 0 clean, 1 a finding (each printed), 2 the tar or a declaration can't be read.
Run it as python3 -I tools/image-check.py TAR.
"""
import hashlib
import importlib.util
import os
import posixpath
import re
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LAN_SOURCES = "etc/apt/sources.list.d/ps3-lan"
SUDOERS = "etc/sudoers"
SUDOERS_D = "etc/sudoers.d"
# Debian's range for accounts made by people (adduser.conf FIRST_UID..LAST_UID); system accounts are below it
LOGIN_UIDS = range(1000, 60000)
# a sudoers line that lets someone in without a password
NO_PASSWORD = re.compile(r"NOPASSWD|!\s*authenticate")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def normalize(name):
    """the path a member lands at, root-relative: // and ./ collapsed, .. resolved, no leading /"""
    return posixpath.normpath("/" + name).lstrip("/").rstrip("/") if name.strip("/.") else ""


def dev_hit(rel):
    """why this path can't be in the public image, or None"""
    if rel.startswith("home/"):
        return "an entry in /home (the public image has no user account)"
    if posixpath.basename(rel) in ("authorized_keys", "authorized_keys2"):
        return "an SSH authorized_keys file"
    if rel.startswith(LAN_SOURCES):
        return "the LAN repository's apt source"
    return None


def is_sudoers(rel):
    return rel == SUDOERS or rel.startswith(SUDOERS_D + "/")


def entries(text):
    """the fields of each line of a passwd-style file; blank and # lines are skipped, as glibc does"""
    for line in text.splitlines():
        line = line.lstrip()
        if line and not line.startswith("#"):
            yield line.split(":")


def login_accounts(passwd):
    """[(name, uid)] of the accounts in passwd text with a UID in LOGIN_UIDS; a line that can't be read counts"""
    found = []
    for f in entries(passwd):
        try:
            uid = int(f[2])
        except (IndexError, ValueError):
            found.append((f[0], "unreadable"))
            continue
        if uid in LOGIN_UIDS:
            found.append((f[0], uid))
    return found


def locked(field):
    return field[:1] in ("!", "*")


def account_problems(passwd, shadow):
    """what in passwd and shadow text lets an account in: [message]"""
    out = []
    for f in entries(passwd):
        if len(f) > 2 and f[2].strip().isdigit() and int(f[2]) == 0 and f[0] != "root":
            out.append("/etc/passwd: %s has UID 0 (a second root)" % f[0])
        # glibc reads shadow only when this field is x; anything else is the password itself
        if len(f) < 2:
            out.append("/etc/passwd: %s: a line without a password field" % f[0])
        elif f[1] != "x" and not locked(f[1]):
            out.append("/etc/passwd: %s has %s in its password field, which /etc/shadow can't lock"
                       % (f[0], "no password" if f[1] == "" else "a password"))
    for f in entries(shadow):
        if len(f) < 2:
            out.append("/etc/shadow: %s: a line without a password field" % f[0])
        elif not locked(f[1]):
            out.append("/etc/shadow: %s has %s (every account in the public image is locked)"
                       % (f[0], "no password" if f[1] == "" else "a password"))
    return out


def stanzas(status):
    """(package, status words, [conffile line fields]) of each stanza of a dpkg status file"""
    for block in re.split(r"\n\s*\n", status):
        pkg, state, conf, field = None, [], [], None
        for line in block.splitlines():
            if line[:1] in (" ", "\t"):
                if field == "conffiles":
                    conf.append(line.split())
                continue
            name, _, value = line.partition(":")
            field = name.strip().lower()
            if field == "package":
                pkg = value.strip()
            elif field == "status":
                state = value.split()
        if pkg:
            yield pkg, state, conf


def shipped_sudoers(status, md5sums):
    """{path: {md5}} of the sudoers files the installed packages ship: their conffiles from the status file
    (one marked obsolete or remove-on-upgrade doesn't count), else their md5sums files' lines"""
    conffiles, other = {}, {}
    for pkg, state, conf in stanzas(status):
        if state[1:] != ["ok", "installed"]:
            continue
        for f in conf:
            if len(f) == 2 and is_sudoers(normalize(f[0])):
                conffiles.setdefault(normalize(f[0]), set()).add(f[1])
        for rel, digest in md5sums.get(pkg, ()):
            other.setdefault(rel, set()).add(digest)
    return conffiles, other


def sudoers_problems(members, status, md5sums):
    """[message] for each sudoers file that isn't exactly what an installed package ships"""
    conffiles, other = shipped_sudoers(status, md5sums)
    out = []
    for rel in sorted(members):
        kind, digest, text = members[rel]
        if kind != "file":
            out.append("/%s: a %s, not a file a package ships" % (rel, kind))
            continue
        want = conffiles.get(rel) or other.get(rel)
        if not want:
            out.append("/%s: a sudoers file no installed package ships" % rel)
        elif digest not in want:
            out.append("/%s: not the file its package ships (changed after the package installed it)" % rel)
        if rel == SUDOERS:
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("#") and not re.match(r"#include(dir)?\s", s):
                    continue
                if NO_PASSWORD.search(s):
                    out.append("/%s: a rule that needs no password: %s" % (rel, s[:100]))
    return out


def kind_of(m):
    if m.isfile():
        return "file"
    if m.isdir():
        return "directory"
    if m.issym():
        return "symlink"
    if m.islnk():
        return "hard link"
    return "special file"


def scan(tar_path, status_out):
    """prints each finding; returns the number found. Writes the dpkg status file to status_out."""
    lic = load("licensed", os.path.join(HERE, "licensed.py"))
    globs = lic.globs()
    found = 0
    status = None
    passwd = shadow = None
    sudoers = {}  # {path: (kind, md5, text)} of /etc/sudoers and what is in /etc/sudoers.d, judged after the loop
    md5sums = {}  # {package: [(path, md5)]}: the sudoers lines of var/lib/dpkg/info/<package>[:arch].md5sums
    with tarfile.open(tar_path, "r:*") as tf:
        for m in tf:
            rel = normalize(m.name)
            if ".." in m.name.split("/"):
                print("LEAK: a '..' in a member name of the image: %s" % m.name[:80])
                found += 1
            if not rel:
                continue
            why = dev_hit(rel)
            if why:
                print("LEAK: /%s: %s" % (rel, why))
                found += 1
            g = lic.glob_hit(rel, globs)
            if g:
                print("LEAK: licensed content path in the image: /%s (matches %s)" % (rel, g))
                found += 1
            if is_sudoers(rel):
                data = tf.extractfile(m).read() if m.isfile() else b""
                sudoers[rel] = (kind_of(m), hashlib.md5(data).hexdigest(), data.decode("utf-8", "replace"))
            elif rel == "var/lib/dpkg/status" and m.isfile():
                data = tf.extractfile(m).read()
                with open(status_out, "wb") as out:
                    out.write(data)
                status = data.decode("utf-8", "replace")
            elif rel == "etc/passwd" and m.isfile():
                passwd = tf.extractfile(m).read().decode("utf-8", "replace")
            elif rel == "etc/shadow" and m.isfile():
                shadow = tf.extractfile(m).read().decode("utf-8", "replace")
            elif rel.startswith("var/lib/dpkg/info/") and rel.endswith(".md5sums") and m.isfile():
                pkg = posixpath.basename(rel)[:-len(".md5sums")].split(":")[0]
                for line in tf.extractfile(m).read().decode("utf-8", "replace").splitlines():
                    digest, _, path = line.strip().partition(" ")
                    if is_sudoers(normalize(path.strip())):
                        md5sums.setdefault(pkg, []).append((normalize(path.strip()), digest))
        # tarfile ends its iteration quietly at a bad or cut-short header; the stream is only whole when the
        # block where it stopped is tar's end-of-archive block (512 zero bytes), as GNU tar would end it
        tf.fileobj.seek(tf.offset)
        if tf.fileobj.read(512) != b"\0" * 512:
            print("!! the tar stops at a bad or short header, or without its end-of-archive block")
            found += 1
    for problem in sudoers_problems(sudoers, status or "", md5sums):
        print("LEAK: " + problem)
        found += 1
    for name, missing in (("etc/passwd", passwd is None), ("etc/shadow", shadow is None)):
        if missing:
            print("!! no %s in the image" % name)
            found += 1
    for name, uid in login_accounts(passwd or ""):
        print("LEAK: a login account in /etc/passwd: %s (UID %s; the public image has none)" % (name, uid))
        found += 1
    for problem in account_problems(passwd or "", shadow or ""):
        print("LEAK: " + problem)
        found += 1
    if status is None:
        print("!! no var/lib/dpkg/status in the image")
        found += 1
    return found, status is not None


def main(argv):
    if len(argv) != 2:
        print(__doc__.split("\n")[0], file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as d:
        status = os.path.join(d, "status")
        try:
            found, have_status = scan(argv[1], status)
        except (OSError, tarfile.TarError, SystemExit) as e:
            print("!! cannot read %s: %s" % (argv[1], e), file=sys.stderr)
            return 2
        if have_status:
            r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "leak-check.py"), "installed", status],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            sys.stdout.write(r.stdout)
            if r.returncode == 2:
                return 2
            if r.returncode:
                found += 1
    if found:
        print("!! the image check found %d problem(s)" % found)
        return 1
    print("image check clean")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

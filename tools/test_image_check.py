#!/usr/bin/env python3
"""Host test of tools/image-check.py on fabricated rootfs tars, and of system/image/customize.sh's two profiles.

image-check: a clean public image passes; anything in /home (whatever the name), a login account or a second
UID 0 account in /etc/passwd, an account that isn't locked (in /etc/shadow or in passwd's own password field),
a sudoers file that isn't exactly what an installed package ships (by the MD5 dpkg records for the conffile, or
its md5sums line), a rule in /etc/sudoers that needs no password, an authorized_keys file, the LAN repository, a
licensed content path, a licensed package in the status file, a missing passwd, shadow or status file and an
unreadable or broken tar each fail.

customize.sh, run on a small fake root with stand-ins for chroot and install (no root, no image build): the
public profile's root passes image-check; the dev profile's fails it whatever PS3_USER is; PS3_USER=tibi (the
maintainer's setting) makes the same user, groups, home, key and sudoers line the script always made; a
missing or malformed PS3_USER, or one whose name a package's sudoers file already has, is refused before
anything is written for the user.
Run as python3 -I tools/test_image_check.py."""
import hashlib
import io
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOL = os.path.join(HERE, "image-check.py")
CUSTOMIZE = os.path.join(ROOT, "system", "image", "customize.sh")
PASSWD = ("root:x:0:0:root:/root:/bin/bash\n"
          "daemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin\n"
          "messagebus:x:100:101::/nonexistent:/usr/sbin/nologin\n"
          "nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\n")
# every account locked, as the public image has them (* never had a password, ! is passwd -l)
SHADOW = ("root:*:20000:0:99999:7:::\n"
          "daemon:*:20000:0:99999:7:::\n"
          "messagebus:!*:20000::::::\n"
          "nobody:*:20000:0:99999:7:::\n")
# sudo's own file (Debian's, shortened) and a package's narrow rule, as walnut-games ships it
SUDOERS = (b"# This file MUST be edited with the 'visudo' command as root.\n"
           b"Defaults secure_path=\"/usr/sbin:/usr/bin:/sbin:/bin\"\n"
           b"root ALL=(ALL:ALL) ALL\n"
           b"%sudo ALL=(ALL:ALL) ALL\n"
           b"@includedir /etc/sudoers.d\n")
GAMES_RULE = b"# walnut-games\n%sudo ALL=(root) NOPASSWD: /usr/lib/ps3/sbin/walnut-games-helper\n"


def md5(data):
    return hashlib.md5(data).hexdigest()


def stanza(package, conffiles=(), state="install ok installed", section="admin"):
    """a dpkg status stanza; conffiles: (path, md5[, flag]) tuples"""
    text = "Package: %s\nStatus: %s\nSection: %s\nVersion: 1\n" % (package, state, section)
    if conffiles:
        text += "Conffiles:\n" + "".join(" %s\n" % " ".join(c) for c in conffiles)
    return text + "\n"


STATUS = (stanza("bash", section="shells")
          + stanza("sudo", [("/etc/sudoers", md5(SUDOERS)), ("/etc/pam.d/sudo", md5(b"pam"))])
          + stanza("walnut-games", [("/etc/sudoers.d/walnut-games", md5(GAMES_RULE))], section="games"))


class Symlink(str):
    """a symlink member in make_tar's files, to this target"""


def licensed_name_and_glob():
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "licensed.py"), "names"], stdout=subprocess.PIPE, text=True, check=True)
    g = subprocess.run([sys.executable, "-I", os.path.join(HERE, "licensed.py"), "globs"], stdout=subprocess.PIPE, text=True, check=True)
    return r.stdout.split()[0], g.stdout.split("\n")[0]


def make_tar(path, files, mode="w:xz"):
    with tarfile.open(path, mode) as t:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            if isinstance(data, Symlink):
                ti.type, ti.linkname = tarfile.SYMTYPE, str(data)
                t.addfile(ti)
                continue
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))


def run(tar):
    p = subprocess.run([sys.executable, "-I", TOOL, tar], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return p.returncode, p.stdout


def base_files():
    return {"./var/lib/dpkg/status": STATUS.encode(), "./etc/hostname": b"walnut\n", "./etc/passwd": PASSWD.encode(),
            "./etc/shadow": SHADOW.encode(), "./etc/sudoers": SUDOERS, "./etc/sudoers.d/walnut-games": GAMES_RULE}


class ImageCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tar = os.path.join(self.tmp.name, "rootfs.tar.xz")
        self.base = base_files()

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, extra=None, drop=(), want=0, text=None):
        files = dict(self.base)
        files.update(extra or {})
        for d in drop:
            files.pop(d)
        make_tar(self.tar, files)
        rc, out = run(self.tar)
        self.assertEqual(rc, want, out)
        if text:
            self.assertIn(text, out)
        return out

    def test_clean(self):
        self.check(want=0, text="image check clean")

    def test_shipped_sudoers_files_are_fine(self):
        # sudo's /etc/sudoers and walnut-games' rule in the base, as their packages' conffiles; a file that isn't
        # a conffile passes by its package's md5sums line
        rule = b"%sudo ALL=(root) NOPASSWD: /usr/lib/ps3/sbin/helper\n"
        self.check({"./etc/sudoers.d/helper": rule,
                    "./var/lib/dpkg/status": (STATUS + stanza("helper")).encode(),
                    "./var/lib/dpkg/info/helper:ppc64.md5sums": ("%s  etc/sudoers.d/helper\n" % md5(rule)).encode()},
                   want=0, text="image check clean")

    def test_home_of_any_name(self):
        for name in ("tibi", "walnut", "someone-else", "x"):
            self.check({"./home/%s/.bashrc" % name: b"x"}, want=1, text="an entry in /home")

    def test_home_directory_alone_is_fine(self):
        files = dict(self.base)
        with tarfile.open(self.tar, "w") as t:
            for name, data in files.items():
                ti = tarfile.TarInfo(name)
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
            d = tarfile.TarInfo("./home")
            d.type = tarfile.DIRTYPE
            t.addfile(d)
        rc, out = run(self.tar)
        self.assertEqual(rc, 0, out)

    def test_home_first_in_a_large_tar(self):
        # the old pipeline failed open when grep matched early and tar got SIGPIPE
        extra = {"./home/dev/a": b"x"}
        extra.update({"./usr/share/f%d" % i: b"y" for i in range(2000)})
        self.check(extra, want=1, text="an entry in /home")

    def test_unknown_sudoers_file(self):
        for name in ("tibi", "walnut", "90-anyone", "walnut-games.bak"):
            self.check({"./etc/sudoers.d/%s" % name: b"x ALL=(ALL) NOPASSWD:ALL\n"}, want=1,
                       text="a sudoers file no installed package ships")

    def test_sudoers_files_no_package_ships(self):
        # no conffiles in the status file and no md5sums: nothing is shipped, so even sudo's own file fails
        out = self.check({"./var/lib/dpkg/status": (stanza("sudo") + stanza("walnut-games")).encode()}, want=1)
        self.assertIn("/etc/sudoers: a sudoers file no installed package ships", out)
        self.assertIn("/etc/sudoers.d/walnut-games: a sudoers file no installed package ships", out)

    def test_packaged_sudoers_file_changed(self):
        self.check({"./etc/sudoers.d/walnut-games": b"ALL ALL=(ALL) NOPASSWD: ALL\n"}, want=1,
                   text="/etc/sudoers.d/walnut-games: not the file its package ships")

    def test_main_sudoers_changed(self):
        out = self.check({"./etc/sudoers": SUDOERS + b"%sudo ALL=(ALL) NOPASSWD: ALL\n"}, want=1)
        self.assertIn("/etc/sudoers: not the file its package ships", out)
        self.assertIn("/etc/sudoers: a rule that needs no password: %sudo ALL=(ALL) NOPASSWD: ALL", out)

    def test_main_sudoers_rule_without_a_password_even_as_shipped(self):
        # what the status file records for sudo can't make a passwordless rule in /etc/sudoers acceptable
        for rule in (b"%sudo ALL=(ALL) NOPASSWD: ALL\n", b"Defaults !authenticate\n", b"Defaults:dev ! authenticate\n"):
            main = SUDOERS + rule
            st = STATUS.replace(md5(SUDOERS), md5(main))
            self.check({"./etc/sudoers": main, "./var/lib/dpkg/status": st.encode()}, want=1,
                       text="/etc/sudoers: a rule that needs no password")

    def test_main_sudoers_comment_is_not_a_rule(self):
        main = SUDOERS + b"# %sudo ALL=(ALL) NOPASSWD: ALL\n"
        st = STATUS.replace(md5(SUDOERS), md5(main))
        self.check({"./etc/sudoers": main, "./var/lib/dpkg/status": st.encode()}, want=0)

    def test_md5sums_line_must_match(self):
        self.check({"./etc/sudoers.d/helper": b"ALL ALL=(ALL) NOPASSWD: ALL\n",
                    "./var/lib/dpkg/status": (STATUS + stanza("helper")).encode(),
                    "./var/lib/dpkg/info/helper.md5sums": ("%s  etc/sudoers.d/helper\n" % md5(b"x")).encode()},
                   want=1, text="/etc/sudoers.d/helper: not the file its package ships")

    def test_only_installed_packages_and_current_conffiles_ship(self):
        conf = [("/etc/sudoers.d/walnut-games", md5(GAMES_RULE))]
        for st in (stanza("walnut-games", conf, state="deinstall ok config-files"),
                   stanza("walnut-games", [conf[0] + ("obsolete",)]),
                   stanza("walnut-games", [conf[0] + ("remove-on-upgrade",)])):
            text = STATUS.replace(stanza("walnut-games", conf, section="games"), st)
            self.assertNotEqual(text, STATUS)
            self.check({"./var/lib/dpkg/status": text.encode()}, want=1,
                       text="/etc/sudoers.d/walnut-games: a sudoers file no installed package ships")
        # nor does a package that isn't installed through its md5sums file
        self.check({"./etc/sudoers.d/helper": b"x\n",
                    "./var/lib/dpkg/info/helper.md5sums": ("%s  etc/sudoers.d/helper\n" % md5(b"x\n")).encode()},
                   want=1, text="/etc/sudoers.d/helper: a sudoers file no installed package ships")

    def test_sudoers_entries_that_are_not_files(self):
        self.check({"./etc/sudoers.d/dev": Symlink("/tmp/rule")}, want=1, text="/etc/sudoers.d/dev: a symlink")
        self.check({"./etc/sudoers": Symlink("/tmp/rule")}, want=1, text="/etc/sudoers: a symlink")

    def test_login_account(self):
        pw = PASSWD + "dev:x:1000:1000::/home/dev:/bin/bash\n"
        self.check({"./etc/passwd": pw.encode()}, want=1, text="a login account in /etc/passwd: dev")

    def test_unreadable_passwd_line(self):
        pw = PASSWD + "broken:x:notanumber:0::/:/bin/sh\n"
        self.check({"./etc/passwd": pw.encode()}, want=1, text="a login account in /etc/passwd: broken")

    def test_no_passwd(self):
        self.check(drop=["./etc/passwd"], want=1, text="no etc/passwd")

    def test_second_root(self):
        for uid in ("0", "00"):
            pw = PASSWD + "toor:x:%s:0::/root:/bin/bash\n" % uid
            self.check({"./etc/passwd": pw.encode(), "./etc/shadow": (SHADOW + "toor:!:20000::::::\n").encode()},
                       want=1, text="/etc/passwd: toor has UID 0 (a second root)")

    def test_no_shadow(self):
        self.check(drop=["./etc/shadow"], want=1, text="no etc/shadow")

    def test_locked_accounts_pass(self):
        for field in ("*", "!", "!*", "!$y$j9T$salt$hash"):
            self.check({"./etc/shadow": SHADOW.replace("root:*:", "root:%s:" % field).encode()}, want=0)

    def test_root_with_no_password_or_a_password(self):
        for field, why in (("", "root has no password"), ("$y$j9T$salt$hash", "root has a password")):
            self.check({"./etc/shadow": SHADOW.replace("root:*:", "root:%s:" % field).encode()}, want=1,
                       text="/etc/shadow: " + why)

    def test_password_field_in_passwd(self):
        # glibc reads shadow only when passwd's field is x, so a locked shadow doesn't help
        for field, why in (("", "no password"), ("$y$j9T$salt$hash", "a password")):
            pw = PASSWD.replace("root:x:", "root:%s:" % field)
            self.check({"./etc/passwd": pw.encode()}, want=1, text="/etc/passwd: root has " + why)

    def test_unreadable_shadow_line(self):
        self.check({"./etc/shadow": (SHADOW + "garbage\n").encode()}, want=1,
                   text="/etc/shadow: garbage: a line without a password field")

    def test_authorized_keys_anywhere(self):
        for path in ("./root/.ssh/authorized_keys", "./etc/ssh/authorized_keys2"):
            self.check({path: b"ssh-ed25519 AAAA x"}, want=1, text="authorized_keys")

    def test_lan_repository(self):
        self.check({"./etc/apt/sources.list.d/ps3-lan.list": b"x"}, want=1, text="the LAN repository")

    def test_licensed_path(self):
        _, glob = licensed_name_and_glob()
        path = "./" + glob.replace("*", "x").replace("?", "x")
        self.check({path: b"x"}, want=1, text="licensed content path")

    def test_licensed_package(self):
        name, _ = licensed_name_and_glob()
        st = STATUS + "Package: %s\nStatus: install ok installed\nSection: local/games\nVersion: 1\n\n" % name
        self.check({"./var/lib/dpkg/status": st.encode()}, want=1, text="licensed package installed")

    def test_no_status_file(self):
        self.check(drop=["./var/lib/dpkg/status"], want=1, text="no var/lib/dpkg/status")

    def test_unreadable_tar(self):
        with open(self.tar, "wb") as f:
            f.write(b"not a tar at all" * 100)
        rc, out = run(self.tar)
        self.assertEqual(rc, 2, out)


def raw_members(files):
    """tar members without the end-of-archive block"""
    buf = io.BytesIO()
    t = tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT)
    for name, data in files.items():
        ti = tarfile.TarInfo(name)
        ti.size = len(data)
        t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


EOA = b"\0" * 1024


class BrokenStreams(unittest.TestCase):
    """a tar that stops making sense after valid members: the guard fails instead of calling it clean"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "r.tar")
        self.ok = raw_members(base_files())
        self.dev = raw_members({"./home/dev/.ssh/id_rsa": b"x"})

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, data, want):
        with open(self.path, "wb") as f:
            f.write(data)
        rc, out = run(self.path)
        self.assertEqual(rc, want, out)
        return out

    def test_whole_stream_is_clean(self):
        self.check(self.ok + EOA, 0)

    def test_garbage_between_members(self):
        self.check(self.ok + b"\x07garbage" * 64 + self.dev + EOA, 1)

    def test_header_cut_short(self):
        self.check(self.ok + self.dev[:300], 1)

    def test_no_end_of_archive_block(self):
        self.check(self.ok + self.dev, 1)
        self.check(self.ok, 1)

    def test_names_are_normalized(self):
        for name in ("./home//dev/x", "./home/./dev/x", "./usr/../home/dev/x", "home/dev/../dev/x", "/home/dev/x",
                     "./etc//sudoers.d/dev", "./etc/sudoers.d/./dev", "./usr/../etc/sudoers.d/dev"):
            files = base_files()
            files[name] = b"x"
            out = self.check(raw_members(files) + EOA, 1)
            self.assertIn("LEAK", out, name)

    def test_empty_status_file(self):
        files = base_files()
        files["./var/lib/dpkg/status"] = b""
        self.check(raw_members(files) + EOA, 2)


# --- customize.sh -------------------------------------------------------------------------------------
# chroot ROOT CMD...: logs the command and does what the image's own tools would for the few customize.sh runs
# (useradd adds passwd and shadow lines with the next UID from 1000 and makes the home; passwd -l puts a ! before
# the password, passwd -d empties it; id reads passwd); anything else fails
CHROOT_STUB = r"""#!/bin/sh
r=$1; shift
echo "chroot $*" >> "$LOG"
case $1 in
useradd)
	eval "u=\${$#}"
	n=$(awk -F: '$3 >= 1000 && $3 < 60000' "$r/etc/passwd" | wc -l)
	echo "$u:x:$((1000 + n)):$((1000 + n))::/home/$u:/bin/bash" >> "$r/etc/passwd"
	echo "$u:!:20000:0:99999:7:::" >> "$r/etc/shadow"
	mkdir -p "$r/home/$u" ;;
passwd)
	awk -F: -v OFS=: -v f="$2" -v u="$3" '$1 == u { $2 = (f == "-d") ? "" : (substr($2, 1, 1) == "!") ? $2 : "!" $2 } 1' \
		"$r/etc/shadow" > "$r/etc/shadow.new" && mv "$r/etc/shadow.new" "$r/etc/shadow" ;;
id) awk -F: -v f="$2" -v u="$3" '$1 == u { print (f == "-u") ? $3 : $4; ok = 1 } END { exit !ok }' "$r/etc/passwd" ;;
locale-gen) ;;
*) echo "chroot stand-in: unexpected command: $*" >&2; exit 1 ;;
esac
"""
# install ...: logs the call, then runs the real install without -o/-g (a test can't give files away)
INSTALL_STUB = r"""#!/bin/bash
echo "install $*" >> "$LOG"
args=()
while [ $# -gt 0 ]; do case $1 in -o|-g) shift 2 ;; *) args+=("$1"); shift ;; esac; done
exec "$REAL_INSTALL" "${args[@]}"
"""


def fake_root(path):
    for d in ("etc/ssh", "etc/default", "etc/sudoers.d", "var/lib/dpkg/info", "home"):
        os.makedirs(os.path.join(path, d), exist_ok=True)
    for name, data in base_files().items():
        p = os.path.join(path, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
    with open(os.path.join(path, "etc/ssh/ssh_host_ed25519_key"), "w") as f:
        f.write("host key\n")


def run_customize(script, work, profile, user, pubkey=True, prepare=None):
    """runs customize.sh on a fresh fake root in work/root (prepare(root) first, if given); returns (exit status,
    output, log lines, root)"""
    root = os.path.join(work, "root")
    shutil.rmtree(root, ignore_errors=True)
    fake_root(root)
    if prepare:
        prepare(root)
    bin_dir = os.path.join(work, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    for name, body in (("chroot", CHROOT_STUB), ("install", INSTALL_STUB)):
        p = os.path.join(bin_dir, name)
        with open(p, "w") as f:
            f.write(body)
        os.chmod(p, 0o755)
    key = os.path.join(work, "authorized_keys")
    with open(key, "w") as f:
        f.write("ssh-ed25519 AAAAC3Nza test@pc\n")
    log = os.path.join(work, "log")
    open(log, "w").close()
    env = {"PATH": bin_dir + os.pathsep + os.environ.get("PATH", ""), "LOG": log, "PROFILE": profile,
           "REAL_INSTALL": shutil.which("install"), "LC_ALL": "C"}
    if user is not None:
        env["PS3_USER"] = user
    if pubkey:
        env["PUBKEY_FILE"] = key
    p = subprocess.run(["bash", script, root], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    with open(log) as f:
        lines = [line.replace(root, "$R").replace(key, "$KEY").rstrip("\n") for line in f]
    return p.returncode, p.stdout, lines, root


def shadow_field(root, name):
    with open(os.path.join(root, "etc/shadow")) as f:
        return [line.split(":")[1] for line in f if line.startswith(name + ":")]


def tree(root):
    """{path: (kind, mode, content)} of everything under root"""
    out = {}
    for d, dirs, files in os.walk(root):
        for n in dirs + files:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root)
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                out[rel] = ("link", None, os.readlink(p))
            elif stat.S_ISDIR(st.st_mode):
                out[rel] = ("dir", None, None)
            else:
                with open(p, "rb") as f:
                    out[rel] = ("file", stat.S_IMODE(st.st_mode), f.read())
    return out


def tar_of(root, path):
    with tarfile.open(path, "w") as t:
        t.add(root, arcname=".")


class Customize(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def image_check(self, root):
        tar = os.path.join(self.work, "image.tar")
        tar_of(root, tar)
        return run(tar)

    def test_public_profile_passes_image_check(self):
        rc, out, log, root = run_customize(CUSTOMIZE, self.work, "public", None)
        self.assertEqual(rc, 0, out)
        self.assertIn("chroot passwd -l root", log)
        self.assertNotIn("useradd", "\n".join(log))
        self.assertEqual(shadow_field(root, "root"), ["!*"])
        rc, out = self.image_check(root)
        self.assertEqual(rc, 0, out)

    def test_public_profile_ignores_ps3_user(self):
        rc, out, log, root = run_customize(CUSTOMIZE, self.work, "public", "tibi")
        self.assertEqual(rc, 0, out)
        self.assertEqual(os.listdir(os.path.join(root, "home")), [])
        self.assertEqual(os.listdir(os.path.join(root, "etc/sudoers.d")), ["walnut-games"])

    def test_dev_profile_fails_image_check_whatever_the_name(self):
        for user in ("tibi", "walnut", "dev_1"):
            rc, out, log, root = run_customize(CUSTOMIZE, self.work, "dev", user)
            self.assertEqual(rc, 0, out)
            rc, out = self.image_check(root)
            self.assertEqual(rc, 1, out)
            self.assertIn("/home/%s" % user, out)
            self.assertIn("/etc/sudoers.d/%s: a sudoers file no installed package ships" % user, out)
            self.assertIn("a login account in /etc/passwd: %s" % user, out)
            self.assertIn("authorized_keys", out)
            self.assertIn("/etc/shadow: root has no password", out)

    def test_dev_profile_with_the_maintainers_user_is_unchanged(self):
        # what customize.sh did before PS3_USER, when the user was always tibi: the same commands, the same
        # owner (the first user's 1000:1000), the same files and modes
        rc, out, log, root = run_customize(CUSTOMIZE, self.work, "dev", "tibi")
        self.assertEqual(rc, 0, out)
        self.assertEqual(log, [
            "chroot useradd -m -s /bin/bash -G sudo,video,render,audio,input tibi",
            "chroot passwd -l tibi",
            "chroot id -u tibi",
            "chroot id -g tibi",
            "install -d -m 700 -o 1000 -g 1000 $R/home/tibi/.ssh",
            "install -m 600 -o 1000 -g 1000 $KEY $R/home/tibi/.ssh/authorized_keys",
            "chroot passwd -d root",
            "chroot locale-gen",
        ])
        t = tree(root)
        self.assertEqual(t["etc/sudoers.d/tibi"], ("file", 0o440, b"tibi ALL=(ALL) NOPASSWD:ALL\n"))
        self.assertEqual(t["home/tibi/.ssh/authorized_keys"], ("file", 0o600, b"ssh-ed25519 AAAAC3Nza test@pc\n"))
        self.assertEqual(os.stat(os.path.join(root, "home/tibi/.ssh")).st_mode & 0o777, 0o700)
        self.assertEqual(sorted(os.listdir(os.path.join(root, "etc/sudoers.d"))), ["tibi", "walnut-games"])
        self.assertEqual(shadow_field(root, "tibi"), ["!"])
        self.assertEqual(shadow_field(root, "root"), [""])

    def test_dev_profile_without_a_key_file(self):
        rc, out, log, root = run_customize(CUSTOMIZE, self.work, "dev", "walnut", pubkey=False)
        self.assertEqual(rc, 0, out)
        self.assertFalse(os.path.exists(os.path.join(root, "home/walnut/.ssh")))
        self.assertTrue(os.path.exists(os.path.join(root, "etc/sudoers.d/walnut")))

    def test_dev_profile_refuses_a_bad_user_name(self):
        for user in (None, "", "Tibi", "a b", "x.y", "../evil", "-x", "a" * 33, "dev\nroot ALL=(ALL) ALL"):
            rc, out, log, root = run_customize(CUSTOMIZE, self.work, "dev", user)
            self.assertEqual(rc, 1, (user, out))
            self.assertIn("is not a user name", out)
            self.assertEqual(log, [], user)
            self.assertEqual(os.listdir(os.path.join(root, "etc/sudoers.d")), ["walnut-games"], user)
            self.assertEqual(os.listdir(os.path.join(root, "home")), [], user)

    def test_dev_profile_refuses_a_name_a_sudoers_file_has(self):
        # a package's own rule (walnut-games ships /etc/sudoers.d/walnut-games) is never overwritten, and a
        # link there isn't followed
        def link(root):
            os.symlink("/nonexistent", os.path.join(root, "etc/sudoers.d/dangling"))
        for user, prepare, kept in (("walnut-games", None, GAMES_RULE), ("dangling", link, None)):
            rc, out, log, root = run_customize(CUSTOMIZE, self.work, "dev", user, prepare=prepare)
            self.assertEqual(rc, 1, (user, out))
            self.assertIn("already has /etc/sudoers.d/%s" % user, out)
            self.assertEqual(log, [], user)
            self.assertEqual(os.listdir(os.path.join(root, "home")), [], user)
            p = os.path.join(root, "etc/sudoers.d", user)
            if kept is None:
                self.assertEqual(os.readlink(p), "/nonexistent")
                self.assertFalse(os.path.exists("/nonexistent"))
            else:
                with open(p, "rb") as f:
                    self.assertEqual(f.read(), kept)


if __name__ == "__main__":
    unittest.main()

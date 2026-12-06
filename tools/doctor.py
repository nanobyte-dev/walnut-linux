#!/usr/bin/env python3
"""doctor.py: checks that this PC has what Walnut's build and tools need (make doctor). It changes nothing.

One line per check: "ok" with what it found, or "FAIL" with the problem and the command that fixes it.
Exit status 0 when nothing is wrong, 1 otherwise. The checks:

  python   Python 3.13 or newer (the commit checks use PurePath.full_match; CI runs 3.14)
  docker   Docker is installed and this user can use it: in the docker group, or rootless Docker or Podman
  qemu     ppc64 programs run here through qemu-user's binfmt entry, with its F flag (the package builds
           run ppc64 programs inside containers, which only works with it)
  git-lfs  Git LFS is installed and set up, and its files are pulled (not left as pointers)
  disk     the file system that holds build/ is at most 90% full (the heavy targets stop above that)
  hooks    the commit hooks are installed and up to date (tools/hooks/install.sh --check)
  config   config.local.mk exists with PS3_IP and PS3_USER (make deploy, the bench and tools/ps3 need
           them), and the SSH key PS3_SSH_KEY names is there (docs/DEV-SETUP.md)

It looks at nothing that only the maintainer's own clone has (the private repository, the private
lists), so a contributor's clone passes without them. The PS3 side is `tools/ps3 doctor`'s.
If make itself stops before this runs (a Python too old for the Makefile's own helpers), run
python3 tools/doctor.py directly.
"""
import grp
import os
import pwd
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHON_MIN = (3, 13)
DISK_MAX_USED = 90  # tools/disk-check.sh: the heavy targets stop when build/'s file system is fuller
BINFMT = "/proc/sys/fs/binfmt_misc"
PPC64_MAGIC = "7f454c4602020100000000000000000000020015"  # ELF, 64-bit, big-endian, machine 21 (PowerPC 64)
GUIDE = "docs/DEV-SETUP.md"


class System:
    """every probe of this PC, in one place, so the test can stand in for each"""

    def python(self):
        return tuple(sys.version_info[:3])

    def which(self, name):
        return shutil.which(name)

    def run(self, argv, timeout=60):
        """(exit status, stdout and stderr together); 127 when the program can't be started"""
        try:
            p = subprocess.run(argv, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True, timeout=timeout)
            return p.returncode, p.stdout
        except (OSError, subprocess.TimeoutExpired) as e:
            return 127, str(e)

    def read(self, path):
        try:
            with open(path) as f:
                return f.read()
        except OSError:
            return None

    def listdir(self, path):
        try:
            return sorted(os.listdir(path))
        except OSError:
            return []

    def exists(self, path):
        return os.path.exists(path)

    def used_percent(self, path):
        """the way df's Use% counts: used / (used + available to users), rounded up"""
        st = os.statvfs(path)
        used = (st.f_blocks - st.f_bfree) * st.f_frsize
        avail = st.f_bavail * st.f_frsize
        return -(-used * 100 // (used + avail)) if used + avail else 0

    def user(self):
        return pwd.getpwuid(os.getuid()).pw_name

    def session_gids(self):
        return set(os.getgroups())

    def group(self, name):
        """(gid, members listed in /etc/group), or None when there is no such group"""
        try:
            g = grp.getgrnam(name)
            return g.gr_gid, list(g.gr_mem)
        except KeyError:
            return None

    def primary_gid(self, user):
        try:
            return pwd.getpwnam(user).pw_gid
        except KeyError:
            return None


def last_line(text):
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    return lines[-1] if lines else ""


def check_python(s):
    v = s.python()
    have = ".".join(str(x) for x in v)
    if v[:2] >= PYTHON_MIN:
        return True, "Python %s" % have
    return False, ("Python %s is older than the %d.%d the tools need" % ((have,) + PYTHON_MIN),
                   "install Python %d.%d or newer from your distribution (or https://www.python.org/downloads/) "
                   "and make it the python3 on your PATH" % PYTHON_MIN)


def check_docker(s):
    if not s.which("docker"):
        return False, ("Docker isn't installed",
                       "install Docker Engine (https://docs.docker.com/engine/install/), or your distribution's "
                       "docker.io (Debian, Ubuntu) or moby-engine (Fedora) package")
    rc, out = s.run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=30)
    if rc == 0:
        return True, "Docker %s, usable by %s" % (last_line(out) or "(version unknown)", s.user())
    low = out.lower()
    user = s.user()
    if "permission denied" in low:
        g = s.group("docker")
        if g and (user in g[1] or s.primary_gid(user) == g[0]) and g[0] not in s.session_gids():
            return False, ("%s is in the docker group, but this login session started before that" % user,
                           "log out and back in (or run: newgrp docker)")
        return False, ("%s may not use Docker (not in the docker group)" % user,
                       "sudo usermod -aG docker %s, then log out and back in (the docker group can do anything "
                       "root can on this PC, which is how Docker works)" % user)
    if "cannot connect" in low or "is the docker daemon running" in low:
        return False, ("the Docker daemon isn't running", "sudo systemctl enable --now docker")
    return False, ("docker info failed (exit %d): %s" % (rc, last_line(out)), "run docker info to see the whole message")


def check_qemu(s):
    entry = None
    for name in s.listdir(BINFMT):
        text = s.read(os.path.join(BINFMT, name)) or ""
        if name == "qemu-ppc64" or ("magic " + PPC64_MAGIC) in text:
            entry = (name, text)
            break
    install = ("install qemu-user-static (Debian, Ubuntu: sudo apt install qemu-user-static binfmt-support; "
               "Fedora: sudo dnf install qemu-user-static-ppc), then: sudo systemctl restart systemd-binfmt")
    if not entry:
        if not s.exists(os.path.join(BINFMT, "register")):
            return False, ("binfmt_misc isn't mounted, so no foreign programs run here",
                           "sudo systemctl restart proc-sys-fs-binfmt_misc.mount systemd-binfmt (then, if still "
                           "missing: " + install + ")")
        return False, ("no binfmt entry runs ppc64 programs through qemu-user", install)
    name, text = entry
    lines = text.splitlines()
    if not lines or lines[0].strip() != "enabled":
        return False, ("the binfmt entry %s is disabled" % name,
                       "sudo sh -c 'echo 1 > %s/%s'" % (BINFMT, name))
    flags = next((x.split(":", 1)[1].strip() for x in lines if x.startswith("flags:")), "")
    if "F" not in flags:
        return False, ("the binfmt entry %s has no F flag, so the builds' containers can't use it" % name,
                       "use the qemu-user-static package's entry (it sets F): " + install)
    interp = next((x.split(None, 1)[1] for x in lines if x.startswith("interpreter ")), "?")
    return True, "ppc64 programs run through %s (binfmt %s)" % (interp, name)


def check_lfs(s):
    rc, out = s.run(["git", "lfs", "version"])
    if rc != 0:
        return False, ("Git LFS isn't installed",
                       "sudo apt install git-lfs (Fedora: sudo dnf install git-lfs), then: git lfs install --skip-repo, "
                       "then: git lfs pull")
    rc, filt = s.run(["git", "config", "--get", "filter.lfs.process"])
    if rc != 0 or not filt.strip():
        return False, ("Git LFS is installed but not set up for git", "git lfs install --skip-repo, then: git lfs pull")
    rc, files = s.run(["git", "lfs", "ls-files"], timeout=120)
    if rc != 0:
        return False, ("git lfs ls-files failed: %s" % last_line(files), "run git lfs ls-files to see the whole message")
    rows = [x.split() for x in files.splitlines() if x.strip()]
    pointers = [r for r in rows if len(r) >= 3 and r[1] == "-"]
    if pointers:
        return False, ("%d of %d Git LFS files are pointers, not their content (for example %s)"
                       % (len(pointers), len(rows), " ".join(pointers[0][2:])), "git lfs pull")
    return True, "Git LFS, its %d files pulled" % len(rows)


def check_disk(s):
    path = os.path.join(ROOT, "build")
    where = "build/"
    if not s.exists(path):
        path, where = ROOT, "the repository (build/ doesn't exist yet)"
    pct = s.used_percent(path)
    if pct > DISK_MAX_USED:
        return False, ("the file system holding %s is %d%% full; the heavy targets stop above %d%%"
                       % (where, pct, DISK_MAX_USED),
                       "free space there: make du shows what build/ holds, make clean-ephemeral deletes what can "
                       "be built again")
    return True, "the file system holding %s is %d%% full" % (where, pct)


def check_hooks(s):
    rc, out = s.run(["bash", os.path.join(ROOT, "tools", "hooks", "install.sh"), "--check"])
    if rc == 0:
        return True, "the commit hooks, pinned from main"
    first = next((x.strip().lstrip("!").strip() for x in out.splitlines() if x.strip()), "")
    return False, ("the commit hooks are missing or out of date" + (" (%s)" % first if first else ""), "make hooks")


def check_config(s):
    if not s.exists(os.path.join(ROOT, "config.local.mk")):
        return False, ("there is no config.local.mk (make deploy, the bench and tools/ps3 need the PS3's address and user)",
                       "cp config.local.mk.example config.local.mk, then set PS3_IP and PS3_USER in it (%s)" % GUIDE)
    rc, out = s.run(["bash", os.path.join(ROOT, "tools", "config-get.sh"), "PS3_IP", "PS3_USER", "PS3_SSH_KEY"])
    vals = (out.splitlines() + ["", "", ""])[:3] if rc == 0 else None
    if vals is None:
        return False, ("tools/config-get.sh can't read the settings: %s" % last_line(out),
                       "run tools/config-get.sh PS3_IP to see the whole message")
    ip, user, key = (v.strip() for v in vals)
    empty = [n for n, v in (("PS3_IP", ip), ("PS3_USER", user)) if not v]
    if empty:
        return False, ("%s %s empty in config.local.mk" % (" and ".join(empty), "is" if len(empty) == 1 else "are"),
                       "set PS3_IP (the PS3's address; on the PS3: hostname -I) and PS3_USER (your user on it) "
                       "in config.local.mk")
    if not key or not s.exists(key):
        return False, ("no SSH key at %s (PS3_SSH_KEY)" % (key or "(empty)"),
                       "ssh-keygen -t ed25519 -f %s, then copy it to the PS3 (%s#ssh-key)" % (key or "~/.ssh/id_ps3", GUIDE))
    return True, "config.local.mk: %s@%s, key %s" % (user, ip, key)


CHECKS = (("python", check_python), ("docker", check_docker), ("qemu", check_qemu), ("git-lfs", check_lfs),
          ("disk", check_disk), ("hooks", check_hooks), ("config", check_config))


def main(argv, s=None):
    if len(argv) > 1:
        print(__doc__.strip())
        return 0 if argv[1] in ("-h", "--help") else 2
    s = s or System()
    bad = 0
    for name, check in CHECKS:
        try:
            good, what = check(s)
        except Exception as e:  # a probe that breaks is a finding, not a crash
            good, what = False, ("the check itself failed: %s: %s" % (type(e).__name__, e), "report it as a bug")
        if good:
            print("ok   %s: %s" % (name, what))
        else:
            bad += 1
            print("FAIL %s: %s. Fix: %s" % ((name,) + what))
    if bad:
        print("%d problem%s. When they're fixed, run make doctor again." % (bad, "" if bad == 1 else "s"))
        return 1
    print("This PC is ready. tools/ps3 doctor checks the connection to the PS3 (%s)." % GUIDE)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

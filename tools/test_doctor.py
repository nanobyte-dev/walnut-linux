#!/usr/bin/env python3
"""Host test of tools/doctor.py (make doctor) with every probe stood in for: nothing on this PC is asked.

A PC with everything passes (exit 0, one ok line per check); a contributor's clone, without the maintainer's
private repository and lists, passes too and is never asked about them; each problem gives exactly one FAIL line
with the command that fixes it and exit 1. Run as python3 -I tools/test_doctor.py."""
import importlib.util
import io
import os
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("doctor", os.path.join(HERE, "doctor.py"))
doctor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(doctor)
ROOT = doctor.ROOT
BINFMT = doctor.BINFMT
QEMU = ("enabled\ninterpreter /usr/bin/qemu-ppc64-static\nflags: F\noffset 0\nmagic %s\n"
        "mask ffffffffffffff00fffffffffffffffffffeffff\n" % doctor.PPC64_MAGIC)
LFS_FILES = "0ebb8993bf * gamedb/games/a/shots/ps3-120s.jpg\n77286ccd69 * gamedb/games/a/shots/ps3-180s.jpg\n"


class Fake:
    """a PC where everything is set up; a test changes one thing. Every path and command asked is recorded."""

    def __init__(self):
        self.version = (3, 14, 0)
        self.programs = {"docker", "git", "bash"}
        self.files = {
            BINFMT + "/register": "",
            BINFMT + "/status": "enabled\n",
            BINFMT + "/qemu-ppc64": QEMU,
            ROOT + "/build": "",
            ROOT + "/config.local.mk": "PS3_IP := 192.0.2.1\n",
            "/home/dev/.ssh/id_ps3": "key",
        }
        self.commands = {
            "docker info": (0, "28.1.1\n"),
            "git lfs version": (0, "git-lfs/3.7.0\n"),
            "git config --get filter.lfs.process": (0, "git-lfs filter-process\n"),
            "git lfs ls-files": (0, LFS_FILES),
            "install.sh --check": (0, "commit hooks installed: pre-commit, commit-msg, pre-push (pinned from main)\n"),
            "config-get.sh": (0, "192.0.2.1\ndev\n/home/dev/.ssh/id_ps3\n"),
        }
        self.used = 70
        self.name = "dev"
        self.gids = {1000, 963}
        self.groups = {"docker": (963, ["dev"])}
        self.asked = []

    def python(self):
        return self.version

    def which(self, name):
        self.asked.append("which " + name)
        return "/usr/bin/" + name if name in self.programs else None

    def run(self, argv, timeout=60):
        line = " ".join(os.path.basename(a) if a.startswith(ROOT) else a for a in argv)
        self.asked.append("run " + line)
        for key, result in self.commands.items():
            if key in line:
                return result
        raise AssertionError("an unexpected command: %s" % line)

    def read(self, path):
        self.asked.append("read " + path)
        return self.files.get(path)

    def listdir(self, path):
        self.asked.append("listdir " + path)
        return sorted({p[len(path) + 1:].split("/")[0] for p in self.files if p.startswith(path + "/")})

    def exists(self, path):
        self.asked.append("exists " + path)
        return path in self.files

    def used_percent(self, path):
        return self.used

    def user(self):
        return self.name

    def session_gids(self):
        return self.gids

    def group(self, name):
        return self.groups.get(name)

    def primary_gid(self, user):
        return 1000


def run(fake):
    out = io.StringIO()
    with redirect_stdout(out):
        rc = doctor.main(["doctor.py"], fake)
    return rc, out.getvalue()


class Doctor(unittest.TestCase):
    def fails(self, fake, check, *texts):
        """exactly one FAIL line, for check, holding every text; exit 1"""
        rc, out = run(fake)
        self.assertEqual(rc, 1, out)
        bad = [x for x in out.splitlines() if x.startswith("FAIL")]
        self.assertEqual(len(bad), 1, out)
        self.assertTrue(bad[0].startswith("FAIL %s: " % check), out)
        self.assertIn(". Fix: ", bad[0])
        for t in texts:
            self.assertIn(t, bad[0])
        self.assertIn("1 problem.", out)
        return bad[0]

    def test_all_well(self):
        rc, out = run(Fake())
        self.assertEqual(rc, 0, out)
        self.assertEqual([x.split(":")[0] for x in out.splitlines() if x.startswith("ok")],
                         ["ok   python", "ok   docker", "ok   qemu", "ok   git-lfs", "ok   disk", "ok   hooks", "ok   config"])
        self.assertIn("This PC is ready.", out)
        self.assertIn("tools/ps3 doctor", out)

    def test_contributor_clone_is_never_asked_about_private_things(self):
        # no walnut-private, no tools/*.local.txt: install.sh --check doesn't look for them in such a clone, and
        # doctor itself never does
        f = Fake()
        rc, out = run(f)
        self.assertEqual(rc, 0, out)
        for a in f.asked:
            for private in ("walnut-private", ".local.txt", "private_repo", "licensed", "WALNUT_"):
                self.assertNotIn(private, a)

    def test_old_python(self):
        f = Fake()
        f.version = (3, 12, 3)
        self.fails(f, "python", "Python 3.12.3 is older than the 3.13", "install Python 3.13 or newer")

    def test_python_313_is_enough(self):
        f = Fake()
        f.version = (3, 13, 0)
        self.assertEqual(run(f)[0], 0)

    def test_no_docker(self):
        f = Fake()
        f.programs.discard("docker")
        self.fails(f, "docker", "Docker isn't installed", "https://docs.docker.com/engine/install/")

    def test_not_in_the_docker_group(self):
        f = Fake()
        f.commands["docker info"] = (1, "permission denied while trying to connect to the Docker daemon socket\n")
        f.groups["docker"] = (963, [])
        f.gids = {1000}
        self.fails(f, "docker", "not in the docker group", "sudo usermod -aG docker dev, then log out and back in")

    def test_in_the_group_but_not_this_session(self):
        f = Fake()
        f.commands["docker info"] = (1, "Got permission denied while trying to connect\n")
        f.gids = {1000}
        self.fails(f, "docker", "this login session started before that", "newgrp docker")

    def test_docker_daemon_down(self):
        f = Fake()
        f.commands["docker info"] = (1, "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. "
                                        "Is the docker daemon running?\n")
        self.fails(f, "docker", "isn't running", "sudo systemctl enable --now docker")

    def test_rootless_docker_needs_no_group(self):
        f = Fake()
        f.groups = {}
        f.gids = {1000}
        self.assertEqual(run(f)[0], 0)

    def test_no_qemu(self):
        f = Fake()
        del f.files[BINFMT + "/qemu-ppc64"]
        self.fails(f, "qemu", "no binfmt entry runs ppc64 programs", "qemu-user-static",
                   "sudo systemctl restart systemd-binfmt")

    def test_binfmt_not_mounted(self):
        f = Fake()
        for p in [p for p in f.files if p.startswith(BINFMT)]:
            del f.files[p]
        self.fails(f, "qemu", "binfmt_misc isn't mounted")

    def test_qemu_entry_disabled(self):
        f = Fake()
        f.files[BINFMT + "/qemu-ppc64"] = QEMU.replace("enabled", "disabled")
        self.fails(f, "qemu", "is disabled", "echo 1 > %s/qemu-ppc64" % BINFMT)

    def test_qemu_entry_without_the_f_flag(self):
        f = Fake()
        f.files[BINFMT + "/qemu-ppc64"] = QEMU.replace("flags: F", "flags: ")
        self.fails(f, "qemu", "has no F flag")

    def test_qemu_entry_under_another_name(self):
        f = Fake()
        f.files[BINFMT + "/ppc64-be"] = f.files.pop(BINFMT + "/qemu-ppc64")
        self.assertEqual(run(f)[0], 0)

    def test_no_git_lfs(self):
        f = Fake()
        f.commands["git lfs version"] = (1, "git: 'lfs' is not a git command.\n")
        self.fails(f, "git-lfs", "Git LFS isn't installed", "git lfs install --skip-repo", "git lfs pull")

    def test_git_lfs_not_set_up(self):
        f = Fake()
        f.commands["git config --get filter.lfs.process"] = (1, "")
        self.fails(f, "git-lfs", "not set up", "git lfs install --skip-repo")

    def test_git_lfs_pointers(self):
        f = Fake()
        f.commands["git lfs ls-files"] = (0, LFS_FILES.replace(" * gamedb/games/a/shots/ps3-180s", " - gamedb/games/a/shots/ps3-180s"))
        self.fails(f, "git-lfs", "1 of 2 Git LFS files are pointers", "gamedb/games/a/shots/ps3-180s.jpg", "Fix: git lfs pull")

    def test_disk_full(self):
        f = Fake()
        f.used = 91
        self.fails(f, "disk", "91% full", "above 90%", "make du", "make clean-ephemeral")

    def test_disk_at_the_limit_is_fine(self):
        f = Fake()
        f.used = 90
        self.assertEqual(run(f)[0], 0)

    def test_no_build_directory_yet(self):
        f = Fake()
        del f.files[ROOT + "/build"]
        rc, out = run(f)
        self.assertEqual(rc, 0, out)
        self.assertIn("build/ doesn't exist yet", out)

    def test_hooks_missing(self):
        f = Fake()
        f.commands["install.sh --check"] = (1, "!! .git/hooks/pre-commit is not the commit-tests stub: make hooks\n")
        self.fails(f, "hooks", "missing or out of date", "is not the commit-tests stub", "Fix: make hooks")

    def test_no_config_local(self):
        f = Fake()
        del f.files[ROOT + "/config.local.mk"]
        self.fails(f, "config", "no config.local.mk", "cp config.local.mk.example config.local.mk", "PS3_IP and PS3_USER")

    def test_config_without_user(self):
        f = Fake()
        f.commands["config-get.sh"] = (0, "192.0.2.1\n\n/home/dev/.ssh/id_ps3\n")
        self.fails(f, "config", "PS3_USER is empty in config.local.mk", "hostname -I")

    def test_config_without_both(self):
        f = Fake()
        f.commands["config-get.sh"] = (0, "\n\n/home/dev/.ssh/id_ps3\n")
        self.fails(f, "config", "PS3_IP and PS3_USER are empty")

    def test_no_ssh_key(self):
        f = Fake()
        del f.files["/home/dev/.ssh/id_ps3"]
        self.fails(f, "config", "no SSH key at /home/dev/.ssh/id_ps3", "ssh-keygen -t ed25519 -f /home/dev/.ssh/id_ps3",
                   "docs/DEV-SETUP.md#ssh-key")

    def test_several_problems_one_line_each(self):
        f = Fake()
        f.version = (3, 11, 2)
        f.used = 99
        del f.files[ROOT + "/config.local.mk"]
        rc, out = run(f)
        self.assertEqual(rc, 1)
        self.assertEqual([x.split(":")[0] for x in out.splitlines() if x.startswith("FAIL")],
                         ["FAIL python", "FAIL disk", "FAIL config"])
        self.assertIn("3 problems.", out)

    def test_a_broken_probe_is_a_finding(self):
        f = Fake()

        def boom(path):
            raise OSError("no such file system")
        f.used_percent = boom
        self.fails(f, "disk", "the check itself failed: OSError")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for tools/gamedb/rate, the PC side of a played session (rate start, rate fetch), on a PC without a PS3, a
network or a GitHub account: python3 -I tools/gamedb/test_rate.py (tools/tests.toml, suite gamedb-rate).

A fake ssh on PATH stands in for the PS3. It records its arguments and runs the command line it was given with
bash, as the PS3's login shell would, with fake walnut-rate, systemctl, systemd-run and pgrep first on PATH. The
fake walnut-rate's export is the real one (walnut_rate.py) with a made-up console identity.
- Every login: ControlPath=none, ControlMaster=no, BatchMode, StrictHostKeyChecking and only the recorded host key
  (no global file, no KnownHostsCommand, no updates), nothing forwarded (-a -x, ClearAllForwardings, no tunnel),
  IdentitiesOnly with --key; what the PS3 prints reaches the terminal with its escape sequences written out.
- start: the check's findings shown on the PC, then systemd-run --user with DISPLAY and XAUTHORITY running
  walnut-rate play --from-pc GAME; a refusing check starts nothing; a master connection open on this PC is named and
  nothing logs in; a bad game id or host, or no recorded host key, is refused before any login.
- fetch: no yes to "is the game over" or to the consent: no login at all. A nickname holding quotes, $( and
  backquotes arrives as typed and runs nothing. The PC and the PS3 have different user names, host names and
  addresses, and neither side's appears in the committed folder. The branch adds only submissions/<game>/<id>/,
  with the noreply address, and leaves the tester's checkout, index and HEAD as they were; the "remote" is never
  touched. author.*/committer.* in git's settings and GIT_AUTHOR_*/GIT_COMMITTER_* in the environment don't change
  the commit's identity, git's record is read back (another one: no branch), and a noreply address in user.email
  still has its name shown and asked. A second fetch of the same session is refused (the branch exists). Without the TV's form,
  tools/gamedb/author (mocked) is offered: 0 commits, 1 and 2 commit nothing; what it wrote is scrubbed of the PC's
  names again.
- receive(), the fetched folder as untrusted data: links, hard links, devices, ../, absolute paths, a second
  session, a file beside the folder, a duplicate, .git* names, too many files, an oversize file and a stream over
  its cap are refused, and nothing lands outside the new directory; a folder named without a file isn't made.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SCRATCH = REPO / "build" / "tmp" / "rate-tests"
sys.dont_write_bytecode = True


def load_rate():
    loader = importlib.machinery.SourceFileLoader("rate", str(HERE / "rate"))
    spec = importlib.util.spec_from_loader("rate", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


rate = load_rate()
sc = rate.sc
wr = rate.wr

GAME = "chromium-bsu"
RUN = "ps3-bench-20261030T120000Z-session-%s-base" % GAME
JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 60 + b"\xff\xd9"
PS3_IDENT = (["ps3user", "Pat Ps3"], ["ps3box", "203.0.113.7"], "/home/ps3user")
PC_USERS, PC_HOSTS = {"pcuser", "Casey Pc"}, {"pchost", "198.51.100.9"}
SECRETS = ("ps3user", "Pat Ps3", "ps3box", "203.0.113.7", "pcuser", "Casey Pc", "pchost", "198.51.100.9", "/home/")
NICK = "a'b\"c $(touch PWNED) `touch PWNED2`"
NOREPLY = "1234567+tester@users.noreply.github.com"

FAKE_SSH = r'''#!%(py)s -I
import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["FAKE_DIR"] + "/ssh.jsonl", "a") as f:
    f.write(json.dumps(args) + "\n")
if "-G" in args:
    sys.exit(0)
if "-O" in args:
    if os.path.exists(os.environ["FAKE_DIR"] + "/master"):
        sys.stderr.write("Master running (pid=4242)\n")
        sys.exit(0)
    sys.stderr.write("Control socket connect(/x): No such file or directory\n")
    sys.exit(255)
i = 0
while args[i].startswith("-"):
    i += 2 if args[i] in ("-o", "-i", "-p", "-l", "-F", "-J") else 1
command = args[i + 1:]
if len(command) != 1:
    sys.exit("fake ssh: one command line expected")
ps3 = os.environ["FAKE_DIR"] + "/ps3"
env = dict(os.environ, PATH=ps3 + "/bin:" + os.environ["PATH"], HOME=ps3 + "/home", TMPDIR=ps3 + "/tmp")
sys.exit(subprocess.run(["bash", "-c", command[0]], env=env, cwd=ps3 + "/home").returncode)
'''

FAKE_WALNUT_RATE = r'''#!%(py)s -I
import json, os, sys
from pathlib import Path
d = Path(os.environ["FAKE_DIR"])
with open(d / "walnut-rate.jsonl", "a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "DISPLAY": os.environ.get("DISPLAY"),
                        "XAUTHORITY": os.environ.get("XAUTHORITY")}) + "\n")
if (d / "evil").exists():
    sys.stderr.write("\x1b]52;c;ZXZpbA==\x07\x1b[2J\x1b]0;title\x07the PS3 speaks\n")
    sys.stderr.flush()
if sys.argv[1:2] == ["check"]:
    print((d / "check.txt").read_text(), end="")
    sys.exit(int((d / "check.rc").read_text()))
if sys.argv[1:2] == ["export"]:
    sys.dont_write_bytecode = True
    sys.path.insert(0, %(lib)r)
    import walnut_rate as wr
    wr.BENCH = Path(%(bench)r)
    wr.OUT = d / "ps3" / "runs"
    users, hosts, home = %(ident)r
    wr.console_identity = lambda run=None: (tuple(users), tuple(hosts), home, [])
    sys.exit(wr.main(sys.argv[1:]))
sys.exit(0)
'''

FAKE_AUTHOR = r'''#!%(py)s -I
import os, sys
from pathlib import Path
d = Path(os.environ["FAKE_DIR"])
(d / "author.args").write_text("\n".join(sys.argv[1:]))
rc = int((d / "author.rc").read_text())
if rc == 0:
    (Path(sys.argv[2]) / "session.toml").write_text('sound = "yes"\nmusic = "none"\nform = "pc"\n'
                                                     'notes = "typed by pcuser on pchost"\n')
sys.exit(rc)
'''


def write(p, text, mode=None):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    if mode:
        p.chmod(mode)
    return p


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd)] + list(a), check=True, capture_output=True, text=True).stdout.strip()


def make_run(runs, lines=(), form=True):
    """a played session's run directory on the "PS3", made up from scratch (no LFS objects or Pillow needed)"""
    run = Path(runs) / RUN
    write(run / "bench.txt", "kind=session\ngame=%s\nvariant=base\nplay_seconds=612\nended=quit\n"
          "shot=60s:shots/ps3-60s.xwd:1200\nshot_mark=95.5s:shots/ps3-mark-95s.xwd:900\n" % GAME)
    write(run / "versions", "%s 0.9.16.1-3+ps3.4\nmesa 26.2.4-1+ps3.900\n" % GAME)
    write(run / "game.log", "starting\n" + "".join(x + "\n" for x in lines))
    write(run / "out.log", "ok\n")
    if form:
        write(run / "session.toml", 'sound = "yes"\nmusic = "none"\nform = "tk"\n')
    (run / "shots").mkdir(exist_ok=True)
    for s in ("ps3-60s", "ps3-mark-95s"):
        (run / "shots" / (s + ".jpg")).write_bytes(JPEG)
    return run


def captured(f, *a, stdin=""):
    """f(*a) with sys.stdin reading `stdin`, everything written to file descriptors 1 and 2 kept (rate's prints and
    the fake ssh's output, in order): (the result or SystemExit's code, the output)"""
    with tempfile.TemporaryFile(mode="w+") as t:
        sys.stdout.flush()
        sys.stderr.flush()
        saved = os.dup(1), os.dup(2)
        old_in = sys.stdin
        os.dup2(t.fileno(), 1)
        os.dup2(t.fileno(), 2)
        sys.stdin = io.StringIO(stdin)
        try:
            try:
                rc = f(*a)
            except SystemExit as e:
                rc = e.code
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(saved[0], 1)
            os.dup2(saved[1], 2)
            os.close(saved[0])
            os.close(saved[1])
            sys.stdin = old_in
        t.seek(0)
        return rc, t.read()


class World(unittest.TestCase):
    """a scratch directory with the fake PS3, the tester's clone of their fork and its "GitHub" remote"""

    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.d = Path(tempfile.mkdtemp(dir=SCRATCH))
        self.addCleanup(shutil.rmtree, self.d, True)
        d = self.d
        py = sys.executable
        write(d / "bin" / "ssh", FAKE_SSH % {"py": py}, 0o755)
        ps3 = d / "ps3"
        for sub in ("home", "tmp", "runs"):
            (ps3 / sub).mkdir(parents=True)
        write(ps3 / "bin" / "walnut-rate", FAKE_WALNUT_RATE % {
            "py": py, "lib": str(REPO / "packages/walnut/apps/walnut-rate/files/lib"), "bench": str(REPO / "bench"),
            "ident": PS3_IDENT}, 0o755)
        write(ps3 / "bin" / "systemctl", "#!/bin/sh\necho \"systemctl $*\" >> \"$FAKE_DIR/calls\"\n"
              "case \"$*\" in *is-active*) [ -e \"$FAKE_DIR/active\" ] && exit 0; exit 3 ;; esac\nexit 0\n", 0o755)
        write(ps3 / "bin" / "systemd-run", "#!/bin/sh\necho \"systemd-run $*\" >> \"$FAKE_DIR/calls\"\n"
              "printf '%s\\n' \"$@\" > \"$FAKE_DIR/systemd-run.args\"\nexit 0\n", 0o755)
        write(ps3 / "bin" / "pgrep", "#!/bin/sh\n[ -e \"$FAKE_DIR/nodesktop\" ] && exit 1\nexit 0\n", 0o755)
        write(d / "check.txt", "walnut-rate check: looking at the console (a few seconds)\n"
              "  ! this terminal is an SSH login: start the session and leave it (no more commands)\nready\n")
        write(d / "check.rc", "0")
        write(d / "author", FAKE_AUTHOR % {"py": py}, 0o755)
        write(d / "author.rc", "0")
        write(d / "known_hosts", "ps3box ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeKeyForTheTestsOnly\n")
        # the tester's clone of their fork: "GitHub" is a local bare repository, the fork remote's push URL a path
        # that doesn't exist (nothing may ever push there)
        self.origin = d / "origin.git"
        git(d, "init", "-q", "--bare", "-b", "main", str(self.origin))
        seed = d / "seed"
        git(d, "init", "-q", "-b", "main", str(seed))
        for k, v in (("user.name", "Seed"), ("user.email", "seed@example.org"), ("commit.gpgsign", "false")):
            git(seed, "config", k, v)
        write(seed / "README.md", "walnut\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "upstream")
        git(seed, "push", "-q", str(self.origin), "main")
        self.clone = d / "clone"
        git(d, "clone", "-q", str(self.origin), str(self.clone))
        for k, v in (("user.name", "Real Name"), ("user.email", "real@example.org"), ("commit.gpgsign", "false")):
            git(self.clone, "config", k, v)
        git(self.clone, "remote", "add", "fork", "https://github.com/tester/walnut-linux.git")
        git(self.clone, "remote", "set-url", "--push", "fork", str(d / "nowhere" / "never-pushed.git"))
        write(self.clone / "mine.txt", "a local commit of the tester's\n")
        git(self.clone, "add", "mine.txt")
        git(self.clone, "commit", "-qm", "local work")
        write(self.clone / "mine.txt", "staged\n")
        git(self.clone, "add", "mine.txt")
        write(self.clone / "mine.txt", "staged, then changed again\n")
        self.origin_refs = git(self.origin, "show-ref")
        # the environment and rate's own paths, all inside the scratch directory
        (d / "pchome").mkdir()
        env = {"PATH": "%s:%s" % (d / "bin", os.environ["PATH"]), "FAKE_DIR": str(d), "XDG_RUNTIME_DIR": str(d),
               "GIT_CEILING_DIRECTORIES": str(SCRATCH), "HOME": str(d / "pchome")}   # no ~/.ssh or ~/.gitconfig of ours
        old_env = {k: os.environ.get(k) for k in list(env) + ["PS3_LEASE", "PS3_USER", "PS3_IP", "PS3_SSH_KEY"]}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in old_env.items()])
        for k in ("PS3_LEASE", "PS3_USER", "PS3_IP", "PS3_SSH_KEY"):
            os.environ.pop(k, None)
        os.environ.update(env)
        self.assertEqual(shutil.which("ssh"), str(d / "bin" / "ssh"))        # never the real one
        saved = {k: getattr(rate, k) for k in ("GIT_REPO", "KNOWN_HOSTS", "TMP", "AUTHOR", "ROOT", "interactive",
                                               "pc_identity")}
        self.addCleanup(lambda: [setattr(rate, k, v) for k, v in saved.items()])
        rate.GIT_REPO, rate.KNOWN_HOSTS, rate.TMP, rate.AUTHOR = self.clone, d / "known_hosts", d / "tmp", d / "author"
        rate.ROOT = d / "noconfig"           # no config.local.mk and no tools/ps3 there: this PC's are never read
        rate.interactive = lambda: True
        rate.pc_identity = lambda user, addr: (PC_USERS | {user}, PC_HOSTS | {addr})
        rate.ssh_takes.cache_clear()
        self.addCleanup(rate.ssh_takes.cache_clear)

    def ssh_calls(self):
        f = self.d / "ssh.jsonl"
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    def wr_calls(self):
        f = self.d / "walnut-rate.jsonl"
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    def logins(self):
        return [c for c in self.ssh_calls() if "-O" not in c and "-G" not in c]    # -O, -G: asked here, no login

    def assert_login_options(self, key=None):
        """every login: no shared connection, no prompt, only the recorded host key, nothing of this PC's forwarded"""
        self.assertTrue(self.logins())
        for c in self.logins():
            for opt in ("-a", "-x", "ControlPath=none", "ControlMaster=no", "BatchMode=yes", "StrictHostKeyChecking=yes",
                        "UserKnownHostsFile=%s" % (self.d / "known_hosts"), "GlobalKnownHostsFile=/dev/null",
                        "KnownHostsCommand=none", "UpdateHostKeys=no", "ForwardAgent=no", "ForwardX11=no",
                        "ClearAllForwardings=yes", "PermitLocalCommand=no", "Tunnel=no"):
                self.assertIn(opt, c)
            self.assertEqual(c[-2], "ps3user@ps3box")
            if key:
                self.assertEqual(c[c.index("-i") + 1], str(key))
                self.assertIn("IdentitiesOnly=yes", c)
            else:
                self.assertNotIn("-i", c)

    def assert_clone_untouched(self):
        self.assertEqual(git(self.clone, "symbolic-ref", "HEAD"), "refs/heads/main")
        self.assertEqual(git(self.clone, "log", "-1", "--format=%s"), "local work")
        self.assertEqual(git(self.clone, "status", "--porcelain"), "MM mine.txt")
        self.assertEqual(git(self.clone, "show", ":mine.txt"), "staged")
        self.assertEqual((self.clone / "mine.txt").read_text(), "staged, then changed again\n")
        self.assertEqual(git(self.clone, "worktree", "list", "--porcelain").count("worktree "), 1)
        self.assertEqual(git(self.origin, "show-ref"), self.origin_refs)
        self.assertFalse((self.d / "nowhere").exists())


class Start(World):
    def start(self, *argv):
        return captured(rate.main, ["start", "--host", "ps3user@ps3box"] + list(argv))

    def test_start(self):
        rc, out = self.start(GAME)
        self.assertEqual(rc, 0, out)
        self.assertIn("this terminal is an SSH login", out)             # the check's findings, shown here
        self.assertIn("tools/gamedb/rate fetch", out)
        self.assert_login_options()
        self.assertEqual(len(self.logins()), 1)                          # one login: the check and the start
        check = [c for c in self.wr_calls() if c["argv"][0] == "check"]
        self.assertEqual(check[0]["argv"], ["check", GAME])
        self.assertEqual((check[0]["DISPLAY"], check[0]["XAUTHORITY"]), (":0", str(self.d / "ps3/home/.Xauthority")))
        args = (self.d / "systemd-run.args").read_text().splitlines()
        self.assertEqual(args[:2], ["--user", "--unit=" + rate.UNIT])
        self.assertIn("--setenv=DISPLAY=:0", args)
        self.assertIn("--setenv=XAUTHORITY=%s" % (self.d / "ps3/home/.Xauthority"), args)
        self.assertEqual(args[args.index("walnut-rate"):], ["walnut-rate", "play", "--from-pc", GAME])
        # with a launcher and --close
        (self.d / "systemd-run.args").unlink()
        self.assertEqual(self.start(GAME, "Chromium B.S.U. (windowed)", "--close")[0], 0)
        args = (self.d / "systemd-run.args").read_text().splitlines()
        self.assertEqual(args[args.index("walnut-rate"):],
                         ["walnut-rate", "play", "--from-pc", "--close", GAME, "Chromium B.S.U. (windowed)"])
        self.assertEqual(self.wr_calls()[-1]["argv"], ["check", "--close", GAME])

    def test_refusals(self):
        write(self.d / "check.txt", "  - close Firefox-esr (firefox-esr, pid 950, 302 MB)\nnot ready: 1 thing to fix\n")
        write(self.d / "check.rc", "1")
        rc, out = self.start(GAME)
        self.assertEqual(rc, 1)
        self.assertIn("close Firefox-esr", out)
        self.assertIn("--close asks", out)
        self.assertFalse((self.d / "systemd-run.args").exists())         # nothing started
        # a session from the PC still open, then no desktop for this user: refused on the PS3, nothing started
        (self.d / "active").touch()
        rc, out = self.start(GAME)
        self.assertEqual(rc, 1)
        self.assertIn("still open on the PS3", out)
        (self.d / "active").unlink()
        (self.d / "nodesktop").touch()
        rc, out = self.start(GAME)
        self.assertIn("the SSH user must be the desktop's user", out)
        self.assertFalse((self.d / "systemd-run.args").exists())
        # refused before any login: a master connection open on this PC (named), a bad game id or host
        (self.d / "nodesktop").unlink()
        (self.d / "master").touch()
        n = len(self.logins())
        rc, out = self.start(GAME)
        self.assertEqual(rc, 1)
        self.assertIn("Master running (pid=4242)", out)
        self.assertIn("ssh -O exit ps3user@ps3box", out)
        (self.d / "master").unlink()
        for argv in (["start", "--host", "ps3user@ps3box", "../etc"], ["start", "--host=-oProxyCommand=x@ps3box", GAME],
                     ["start", "--host", "ps3user@-oProxyCommand=x", GAME], ["start", "--host", "ps3box", GAME],
                     ["start", GAME]):
            self.assertEqual(captured(rate.main, argv)[0], 1, argv)
        self.assertEqual(len(self.logins()), n)
        # no recorded host key: the step to record it, no login
        (self.d / "known_hosts").unlink()
        rc, out = self.start(GAME)
        self.assertEqual(rc, 1)
        self.assertIn("ssh -a -x -o ClearAllForwardings=yes -o GlobalKnownHostsFile=/dev/null -o KnownHostsCommand=none "
                      "-o UserKnownHostsFile=%s ps3user@ps3box true" % (self.d / "known_hosts"), out)
        self.assertEqual(len(self.logins()), n)

    def test_lease(self):
        """someone else holding the PS3's lease (tools/ps3, the real one): refused before any login"""
        root = self.d / "root"
        (root / "tools").mkdir(parents=True)
        shutil.copy2(REPO / "tools" / "ps3", root / "tools" / "ps3")
        rate.ROOT = root
        write(self.d / "walnut-ps3.lease", "token=someoneelse\nowner=another agent\nnote=a batch\npid=1\nhost=box\n"
              "start=%d\nexpiry=%d\n" % (time.time() - 60, time.time() + 3600))
        rc, out = self.start(GAME)
        self.assertEqual(rc, 1)
        self.assertIn("someone else is using the PS3", out)
        self.assertIn("another agent", out)
        self.assertEqual(self.logins(), [])
        (self.d / "walnut-ps3.lease").unlink()
        rc, out = self.start(GAME)
        self.assertEqual(rc, 0, out)

    def test_key_and_escapes(self):
        """--key: only that key is offered; what the PS3 prints reaches this terminal without its escape sequences"""
        key = write(self.d / "pchome" / "id_test", "not a real key\n")
        (self.d / "evil").touch()
        rc, out = self.start(GAME, "--key", str(key))
        self.assertEqual(rc, 0, out)
        self.assert_login_options(key)
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\x07", out)
        self.assertIn("\\x1b]52;c;ZXZpbA==\\x07", out)                 # shown as text
        self.assertIn("the PS3 speaks", out)

    def test_host_from_the_environment(self):
        os.environ.update(PS3_USER="ps3user", PS3_IP="ps3box")
        rc, out = captured(rate.main, ["start", GAME])
        self.assertEqual(rc, 0, out)
        self.assert_login_options()


class Fetch(World):
    def fetch(self, answers, *argv):
        return captured(rate.main, ["fetch", "--host", "ps3user@ps3box"] + list(argv), stdin=answers)

    def branch_files(self, branch):
        names = git(self.clone, "ls-tree", "-r", "--name-only", branch, "--", "submissions").splitlines()
        return {n: subprocess.run(["git", "-C", str(self.clone), "show", "%s:%s" % (branch, n)], check=True,
                                  capture_output=True).stdout for n in names}

    def test_no_login_without_a_yes(self):
        make_run(self.d / "ps3" / "runs")
        rc, out = self.fetch("n\n")
        self.assertEqual(rc, 1)
        self.assertIn("not connecting", out)
        rc, out = self.fetch("y\nnick\nn\n")                             # the game is over, but no consent
        self.assertEqual(rc, 1)
        self.assertIn("CC BY 4.0", out)
        self.assertEqual(self.ssh_calls(), [])
        rate.interactive = lambda: False                                  # no terminal: no answer is a no
        self.assertEqual(self.fetch("y\n")[0], 1)
        self.assertEqual(self.ssh_calls(), [])
        self.assert_clone_untouched()

    def test_fetch_and_commit(self):
        """the PC's and the PS3's names in the logs, a nickname with quotes and $(: the committed folder holds
        neither side's names and the nickname as typed, and only the folder is committed"""
        run = make_run(self.d / "ps3" / "runs", lines=(
            "ps3user logged in on ps3box from 203.0.113.7 as Pat Ps3, home /home/ps3user/.local",
            "the PC pcuser on pchost at 198.51.100.9 is Casey Pc's"))
        rc, out = self.fetch("y\ny\n", "--nick", NICK, "--noreply", NOREPLY)
        self.assertEqual(rc, 0, out)
        self.assert_login_options()
        export = [c["argv"] for c in self.wr_calls() if c["argv"][0] == "export"]
        self.assertEqual(len(export), 1)
        self.assertEqual(export[0][1], "last")
        self.assertEqual(export[0][export[0].index("--nick") + 1], NICK)   # as typed: one argument
        self.assertEqual(export[0][-4:], ["--publish", "yes", "--yes", "--from-pc"])
        for f in ("PWNED", "PWNED2"):
            self.assertFalse((self.d / "ps3" / "home" / f).exists())
            self.assertFalse(Path(f).exists())
        sid = wr.submission_id(run)
        branch = "session-%s-%s" % (GAME, sid)
        top = "submissions/%s/%s/" % (GAME, sid)
        self.assertIn("git push fork " + branch, out)
        self.assertIn("is red on purpose", out)
        self.assertIn("rate: also scrubbed here", out)
        # the commit: only the folder, on top of origin's main (not the tester's local commit), the noreply author
        self.assertEqual(git(self.clone, "rev-parse", branch + "^"), git(self.clone, "rev-parse", "origin/main"))
        self.assertEqual(git(self.clone, "log", "-1", "--format=%an <%ae>|%cn <%ce>", branch),
                         "tester <%s>|tester <%s>" % (NOREPLY, NOREPLY))
        subject = git(self.clone, "log", "-1", "--format=%s", branch)
        self.assertLessEqual(len(subject), 72)
        self.assertNotIn("Co-Authored-By", git(self.clone, "log", "-1", "--format=%B", branch))
        changed = git(self.clone, "diff", "--name-only", branch + "^", branch).splitlines()
        self.assertTrue(changed and all(c.startswith(top) for c in changed), changed)
        files = self.branch_files(branch)
        self.assertEqual(set(files), set(changed))
        for n, data in files.items():
            if not n.endswith(".jpg"):
                text = data.decode()
                for s in SECRETS:
                    self.assertNotIn(s, text, n)
        self.assertIn("player logged in on host from host as player", files[top + "game.log"].decode())
        sub = tomllib.loads(files[top + "submitter.toml"].decode())
        self.assertEqual((sub["nickname"], sub["publish"], sub["game"]), (NICK, True, GAME))
        self.assertEqual(sc.check_files(GAME, sid, {n[len(top):]: b for n, b in files.items()},
                                        sc.games_dir_exists(REPO / "gamedb/games"))["id"], sid)
        self.assert_clone_untouched()
        self.assertEqual(list((self.d / "tmp").iterdir()), [])          # the fetched copy is gone once committed
        self.assertEqual(os.listdir(self.d / "ps3" / "tmp"), [])         # and the PS3's temporary folder
        # the same session again: refused, the branch is there
        rc, out = self.fetch("y\ny\n", "--nick", "x", "--noreply", NOREPLY)
        self.assertEqual(rc, 1)
        self.assertIn("exists already", out)

    def test_identity_asked(self):
        make_run(self.d / "ps3" / "runs")
        # no noreply address typed: the git identity shown as public and asked; no: nothing committed
        rc, out = self.fetch("y\n\ny\n\nn\n")
        self.assertEqual(rc, 1, out)
        self.assertIn("Real Name <real@example.org>", out)
        self.assertIn("nothing committed", out)
        self.assertEqual(git(self.clone, "branch", "--list", "session-*"), "")
        # the noreply address typed at the question
        rc, out = self.fetch("y\n\ny\n%s\n" % NOREPLY)
        self.assertEqual(rc, 0, out)
        self.assertIn("<%s>" % NOREPLY, git(self.clone, "log", "-1", "--format=%an <%ae>", "--branches=session-*"))
        self.assert_clone_untouched()

    def test_identity_overrides(self):
        """git's author.* and committer.* settings and GIT_AUTHOR_*/GIT_COMMITTER_* in the environment would win over
        user.*: the commit is still made, and checked, as the identity shown"""
        make_run(self.d / "ps3" / "runs")
        for k, v in (("author.name", "Leak Author"), ("author.email", "leak-author@example.org"),
                     ("committer.name", "Leak Committer"), ("committer.email", "leak-committer@example.org")):
            git(self.clone, "config", k, v)
        env = {"GIT_AUTHOR_NAME": "Env Leak", "GIT_AUTHOR_EMAIL": "env-leak@example.org", "GIT_COMMITTER_NAME": "Env Leak",
               "GIT_COMMITTER_EMAIL": "env-leak@example.org", "EMAIL": "env-leak@example.org"}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in env])
        (self.d / "evil").touch()
        rc, out = self.fetch("y\ny\n", "--nick", "", "--noreply", NOREPLY)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("\x1b", out)                                       # the export's messages, written out
        self.assertIn("the PS3 speaks", out)
        branch = "--branches=session-*"
        self.assertEqual(git(self.clone, "log", "-1", "--format=%an <%ae>|%cn <%ce>", branch),
                         "tester <%s>|tester <%s>" % (NOREPLY, NOREPLY))
        self.assertEqual(git(self.clone, "log", "-1", "--format=%ad", "--date=format:%z", branch), "+0000")
        self.assertIn("as tester <%s> (what git recorded)" % NOREPLY, out)
        self.assertNotIn("leak", git(self.clone, "log", "-1", "--format=%an%ae%cn%ce%B", branch).lower())

    def test_never_signed(self):
        """commit.gpgsign = true in the tester's git settings: their key never signs the session's commit (a stand-in
        gpg.program records any call and fails)"""
        make_run(self.d / "ps3" / "runs")
        gpg = write(self.d / "bin" / "fake-gpg", "#!/bin/sh\necho \"$@\" >> \"$FAKE_DIR/gpg.calls\"\nexit 1\n", 0o755)
        for k, v in (("commit.gpgsign", "true"), ("gpg.program", str(gpg)), ("user.signingkey", "ABCDEF0123456789")):
            git(self.clone, "config", k, v)
        rc, out = self.fetch("y\ny\n", "--nick", "", "--noreply", NOREPLY)
        self.assertEqual(rc, 0, out)
        self.assertFalse((self.d / "gpg.calls").exists())
        self.assertEqual(git(self.clone, "log", "-1", "--format=%G?", "--branches=session-*"), "N")
        self.assertNotIn("gpgsig", git(self.clone, "cat-file", "commit", git(self.clone, "rev-parse", "--branches=session-*")))

    def test_identity_read_back(self):
        """whatever made git record another identity than the one shown: no branch"""
        make_run(self.d / "ps3" / "runs")
        real = rate.commit_env
        self.addCleanup(setattr, rate, "commit_env", real)
        rate.commit_env = lambda ident: dict(real(ident), GIT_COMMITTER_EMAIL="someone@example.org")
        rc, out = self.fetch("y\ny\n", "--nick", "", "--noreply", NOREPLY)
        self.assertEqual(rc, 1, out)
        self.assertIn("git recorded the commit as tester <%s> (committer tester <someone@example.org>)" % NOREPLY, out)
        self.assertIn("no branch made", out)
        self.assertEqual(git(self.clone, "branch", "--list", "session-*"), "")
        self.assert_clone_untouched()

    def test_noreply_in_git_still_asked(self):
        """git's own e-mail is a noreply address: the name that goes with it (often a full name) is shown and asked"""
        make_run(self.d / "ps3" / "runs")
        git(self.clone, "config", "user.email", NOREPLY)
        rc, out = self.fetch("y\n\ny\nn\n")
        self.assertEqual(rc, 1, out)
        self.assertIn("will be public: Real Name <%s>" % NOREPLY, out)
        self.assertIn("nothing committed", out)
        self.assertEqual(git(self.clone, "branch", "--list", "session-*"), "")
        rc, out = self.fetch("y\n\ny\ny\n")
        self.assertEqual(rc, 0, out)
        self.assertEqual(git(self.clone, "log", "-1", "--format=%an <%ae>", "--branches=session-*"),
                         "Real Name <%s>" % NOREPLY)

    def test_form_on_the_pc(self):
        make_run(self.d / "ps3" / "runs", form=False)
        for rc_author, want in ((2, 1), (1, 1), (0, 0)):
            write(self.d / "author.rc", str(rc_author))
            rc, out = self.fetch("y\ny\ny\n", "--nick", "", "--noreply", NOREPLY)
            self.assertEqual(rc, want, out)
            args = (self.d / "author.args").read_text().splitlines()
            self.assertEqual(args[0], "session")
            self.assertTrue(args[1].endswith("/submissions/%s/%s" % (GAME, Path(args[1]).name)), args)
            if want:
                self.assertIn("nothing committed", out)
                self.assertEqual(git(self.clone, "branch", "--list", "session-*"), "")
        files = self.branch_files(git(self.clone, "for-each-ref", "--format=%(refname:short)", "refs/heads/session-*"))
        form = [v.decode() for k, v in files.items() if k.endswith("/session.toml")][0]
        self.assertIn('form = "pc"', form)
        self.assertIn('notes = "typed by player on host"', form)         # scrubbed of this PC's names after the form
        self.assertIn("scrubbed of this PC's names after the form: session.toml", out)
        self.assert_clone_untouched()

    def test_push_line(self):
        """the push command names the remote of the tester's fork, whatever it is called and however it is reached"""
        git(self.clone, "remote", "remove", "fork")
        for url in ("https://github.com/tester/walnut-linux.git", "git@github.com:tester/walnut-linux.git",
                    "ssh://git@github.com/tester/walnut-linux"):
            git(self.clone, "remote", "set-url", "origin", url)
            out = rate.next_steps(self.clone, "session-x-y", "tester")
            self.assertIn("\n  git push origin session-x-y\n", out)
            self.assertIn("https://github.com/tester/walnut-linux and press", out)
            self.assertIn("is red on purpose", out)
        self.assertEqual(rate.base_ref(self.clone)[0], "refs/remotes/origin/main")
        git(self.clone, "remote", "add", "upstream", "https://github.com/%s.git" % rate.UPSTREAM)
        self.assertIn("  git push origin session-x-y\n", rate.next_steps(self.clone, "session-x-y", "tester"))
        # a clone of the upstream itself, its owner in any case: how to add the fork, then the push
        git(self.clone, "remote", "remove", "upstream")
        git(self.clone, "remote", "set-url", "origin", "https://github.com/%s.git" % rate.UPSTREAM.upper())
        out = rate.next_steps(self.clone, "session-x-y", "tester")
        self.assertIn("git remote add fork https://github.com/tester/walnut-linux.git\n  git push fork session-x-y", out)
        self.assert_clone_untouched()

    def test_session_not_over(self):
        make_run(self.d / "ps3" / "runs")
        (self.d / "active").touch()
        rc, out = self.fetch("y\ny\n", "--nick", "", "--noreply", NOREPLY)
        self.assertEqual(rc, 1)
        self.assertIn("isn't over on the PS3", out)
        self.assertEqual([c for c in self.wr_calls() if c["argv"][0] == "export"], [])

    def test_export_refused(self):
        make_run(self.d / "ps3" / "runs")
        rc, out = self.fetch("y\ny\n", "--nick", "ps3user", "--noreply", NOREPLY)   # the PS3's user as a nickname
        self.assertEqual(rc, 1)
        self.assertIn("leave it out of the nickname", out)
        self.assertIn("refused the session", out)
        self.assertEqual(git(self.clone, "branch", "--list", "session-*"), "")


def tar_of(members):
    """a tar stream of [(name, kind, data)]: kind file, dir, sym, lnk, chr"""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as t:
        for name, kind, data in members:
            ti = tarfile.TarInfo(name)
            ti.mtime = int(time.time())
            if kind == "file":
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
                continue
            ti.type = {"dir": tarfile.DIRTYPE, "sym": tarfile.SYMTYPE, "lnk": tarfile.LNKTYPE, "chr": tarfile.CHRTYPE}[kind]
            if kind in ("sym", "lnk"):
                ti.linkname = data
            t.addfile(ti)
    return buf.getvalue()


class Receive(unittest.TestCase):
    TOP = "submissions/%s/2026-10-30-k3f9q2" % GAME

    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.d = Path(tempfile.mkdtemp(dir=SCRATCH))
        self.addCleanup(shutil.rmtree, self.d, True)

    def receive(self, members, cap=None):
        dest = self.d / ("dest-%d" % len(list(self.d.iterdir())))
        dest.mkdir()
        return rate.receive(io.BytesIO(tar_of(members)), dest, cap), dest

    def good(self):
        return [("submissions", "dir", None), (self.TOP, "dir", None), (self.TOP + "/bench.txt", "file", b"kind=session\n"),
                (self.TOP + "/shots/ps3-60s.jpg", "file", JPEG)]

    def refused(self, members, why, cap=None):
        with self.assertRaises(rate.Stop) as e:
            self.receive(members, cap)
        self.assertIn(why, str(e.exception))
        self.assertEqual(sorted(p.name for p in self.d.iterdir() if not p.name.startswith("dest-")), [])
        self.assertFalse((self.d / "evil").exists())

    def test_good(self):
        folder, dest = self.receive(self.good())
        self.assertEqual(folder, dest / self.TOP)
        self.assertEqual((folder / "bench.txt").read_bytes(), b"kind=session\n")
        self.assertEqual(oct((folder / "shots/ps3-60s.jpg").stat().st_mode & 0o777), oct(0o644 & ~current_umask()))

    def test_no_empty_folders(self):
        """the folders the PS3 names without a file in them are not made"""
        g, t = self.good(), self.TOP
        folder, dest = self.receive(g + [(t + "/fresh-home/.config/empty", "dir", None), (t + "/objects", "dir", None)])
        self.assertEqual(sorted(str(p.relative_to(folder)) for p in folder.rglob("*")),
                         ["bench.txt", "shots", "shots/ps3-60s.jpg"])

    def test_refusals(self):
        g, t = self.good(), self.TOP
        self.refused(g + [(t + "/shots/x.jpg", "sym", "/etc/passwd")], "not a plain file")
        self.refused(g + [(t + "/game.log", "lnk", t + "/bench.txt")], "not a plain file")
        self.refused(g + [(t + "/dev", "chr", None)], "not a plain file")
        self.refused(g + [("../evil", "file", b"x")], "named")
        self.refused(g + [(t + "/../../../evil", "file", b"x")], "named")
        self.refused(g + [("/tmp/evil", "file", b"x")], "named")
        self.refused(g + [("evil", "file", b"x")], "outside submissions/")
        self.refused(g + [("submissions/%s/2026-10-30-zzzzzz/bench.txt" % GAME, "file", b"x")], "more than one session")
        self.refused(g + [("submissions/%s/x/bench.txt" % GAME, "file", b"x")], "a folder named")
        self.refused(g + [("submissions/extra", "file", b"x")], "outside the session's folder")
        self.refused(g + [(t + "/bench.txt", "file", b"again")], "twice")
        self.refused(g + [(t + "/bench.txt/x", "file", b"x")], "twice")
        self.refused([("submissions", "dir", None)], "no session folder")
        for name in (".gitattributes", ".gitignore", ".GitModules", ".git. ", "fresh-home/.git/config"):
            self.refused(g + [(t + "/" + name, "file", b"* filter=lfs\n")], "named")
        self.refused(g + [(t + "/fresh-home/.gitx", "dir", None)], "named")
        old = sc.FILES_MAX, sc.FILE_MAX
        try:
            sc.FILES_MAX = 3
            self.refused(g + [(t + "/a%d" % i, "file", b"x") for i in range(3)], "more than 3 files")
            sc.FILES_MAX, sc.FILE_MAX = old[0], 100
            self.refused(g + [(t + "/big", "file", b"x" * 101)], "too much")
        finally:
            sc.FILES_MAX, sc.FILE_MAX = old
        self.refused(g + [(t + "/big", "file", b"x" * 50000)], "more than", cap=20000)
        (self.d / "dest-x").mkdir()
        with self.assertRaises(rate.Stop) as e:
            rate.receive(io.BytesIO(b"not a tar stream at all" * 100), self.d / "dest-x")
        self.assertIn("no readable folder", str(e.exception))
        busy = self.d / "busy"
        busy.mkdir()
        (busy / "x").touch()
        with self.assertRaises(rate.Stop):
            rate.receive(io.BytesIO(tar_of(g)), busy)                   # only into a new, empty directory


def current_umask():
    m = os.umask(0)
    os.umask(m)
    return m


class Parts(unittest.TestCase):
    def test_remote_command_quoting(self):
        """each argument is one word for the PS3's shell, whatever it holds"""
        args = ["last", NICK, "", "a b", "x\ny", "$HOME", "-n"]
        out = subprocess.run(["bash", "-c", rate.remote_command(args).replace("sh -s --", "printf '%s\\0'", 1)],
                             capture_output=True, check=True).stdout
        self.assertEqual(out.split(b"\0")[:-1], [a.encode() for a in args])

    def test_noreply(self):
        for a, login in ((NOREPLY, "tester"), ("tester@users.noreply.github.com", "tester"),
                         ("12+Some-One@users.noreply.github.com", "Some-One")):
            self.assertEqual(rate.NOREPLY_RE.match(a)[2], login)
        for a in ("tester@example.org", "1+-x@users.noreply.github.com", "1+a@users.noreply.github.com.evil.org",
                  "1+a b@users.noreply.github.com"):
            self.assertIsNone(rate.NOREPLY_RE.match(a), a)

    def test_help(self):
        p = subprocess.run([sys.executable, "-I", str(HERE / "rate"), "--help"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        for s in ("Python 3.11", "git, ssh", "docs/DEV-SETUP.md", "desktop", "rate start GAME", "rate fetch",
                  "noreply", "never pushes"):
            self.assertIn(s, p.stdout)
        self.assertNotIn("sudo -n", p.stdout)


def tearDownModule():
    with contextlib.suppress(OSError):
        SCRATCH.rmdir()                  # only when empty: another run's files stay


if __name__ == "__main__":
    unittest.main(verbosity=1)

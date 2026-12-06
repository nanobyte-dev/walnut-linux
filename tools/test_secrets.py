#!/usr/bin/env python3
"""test_secrets.py: where the maintainer's secrets come from (tools/secret.sh) and the scripts that read them
(apt-repo/licensed-auth.sh, tools/ccache-remote.sh with tools/ccache-relay.py, tools/config-get.sh).

Every test runs copies of the scripts in a temporary tree with its own config.mk and config.local.mk, and an
environment without any WALNUT_* variable, so this PC's own config.local.mk and secrets are never read. A
terminal is a pseudo-terminal (os.openpty), so "asks only on a terminal" is tested both ways. No network:
the ccache store is a local HTTP server."""
import base64
import http.server
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SECRET = "pa ss'wo\"rd"     # quotes and a space: a value that would break a shell command line


class Tree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = self.t = Path(self.tmp.name)
        for rel in ("tools/config-get.sh", "tools/secret.sh", "tools/ccache-remote.sh", "tools/ccache-relay.py",
                    "apt-repo/licensed-auth.sh"):
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / rel, t / rel)
        (t / "github-ci").mkdir()
        (t / "github-ci" / "packages.toml").write_text(
            '[package.trustedpkg]\ntier = "trusted"\n\n[package.extpkg]\ntier = "external"\n')
        # any shell make starts for a recipe is logged: config-get.sh must start none (a value on a command line)
        (t / "logsh").write_text('#!/bin/sh\necho "$*" >> "%s/shell.log"\nexec /bin/sh "$@"\n' % t)
        (t / "logsh").chmod(0o755)
        (t / "config.mk").write_text("SHELL := %s/logsh\n-include $(dir $(lastword $(MAKEFILE_LIST)))config.local.mk\n" % t)
        self.home = t / "home"
        self.home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LANG": "C.UTF-8"}

    def config(self, text, mode=0o600):
        p = self.t / "config.local.mk"
        p.write_text(text)
        p.chmod(mode)

    def stub(self, name, body):
        p = self.t / name
        p.write_text("#!/bin/sh\n" + body)
        p.chmod(0o755)
        return p

    def run_cmd(self, argv, stdin=subprocess.DEVNULL, env=None, timeout=30):
        return subprocess.run(argv, cwd=self.t, env=env or self.env, stdin=stdin, capture_output=True, text=True,
                              timeout=timeout)

    def secret(self, *args, **kw):
        return self.run_cmd(["bash", str(self.t / "tools/secret.sh"), *args], **kw)

    def on_terminal(self, argv, typed=""):
        """argv with a pseudo-terminal as stdin, TYPED already waiting in it; stdout and stderr are pipes"""
        master, slave = os.openpty()
        try:
            if typed:
                os.write(master, typed.encode())
            return self.run_cmd(argv, stdin=slave)
        finally:
            os.close(slave)
            os.close(master)

    def no_shell_started(self):
        log = self.t / "shell.log"
        self.assertFalse(log.exists(), log.read_text() if log.exists() else "")


class Sources(Tree):
    def test_value_from_config(self):
        self.config("WALNUT_LICENSED_PASS := %s\n" % SECRET)
        r = self.secret("WALNUT_LICENSED_PASS")
        self.assertEqual((r.returncode, r.stdout), (0, SECRET + "\n"), r.stderr)
        self.assertEqual(r.stderr, "")
        self.no_shell_started()

    def test_config_others_can_read_is_refused(self):
        for mode in (0o644, 0o640, 0o604):
            self.config("WALNUT_LICENSED_PASS := %s\n" % SECRET, mode=mode)
            r = self.secret("WALNUT_LICENSED_PASS")
            self.assertEqual((r.returncode, r.stdout), (2, ""), oct(mode))
            self.assertIn("chmod 600 config.local.mk", r.stderr)
            self.assertNotIn(SECRET, r.stderr)
        # a secret from elsewhere is still given: only a secret written in the file needs the file closed
        self.stub("cmd", "echo pw\n")
        self.config("WALNUT_SECRET_CMD := %s/cmd\n" % self.t, mode=0o644)
        self.assertEqual(self.secret("WALNUT_LICENSED_PASS").stdout, "pw\n")

    def test_a_value_make_would_change_is_refused(self):
        """make ends a value at #, expands $ ($$ as well), joins a line ending in \\ to the next one and keeps
        trailing spaces, so such a value would come out changed without a word: it is refused, and the
        message names the ways that keep it as it is"""
        pwned = self.t / "pwned"
        for line in ("WALNUT_LICENSED_PASS := Xk9#p2$$Lq$zW",
                     "WALNUT_LICENSED_PASS=ab$$cd",
                     "override WALNUT_LICENSED_PASS := pre$(shell touch %s)post" % pwned,
                     "export WALNUT_LICENSED_PASS ::= ends in a backslash\\",
                     "  WALNUT_LICENSED_PASS ?= ends in a space ",
                     "define WALNUT_LICENSED_PASS"):
            self.config("OTHER := 1\n" + line + "\nNEXT := 2\n")
            r = self.secret("WALNUT_LICENSED_PASS")
            self.assertEqual((r.returncode, r.stdout), (2, ""), line)
            self.assertIn("WALNUT_LICENSED_PASS_FILE", r.stderr)
            self.assertIn("WALNUT_SECRET_CMD", r.stderr)
        self.assertFalse(pwned.exists())
        self.no_shell_started()
        # the environment still wins (CI): its value is never read by make
        r = self.secret("WALNUT_LICENSED_PASS", env=dict(self.env, WALNUT_LICENSED_PASS="-n#$x"))
        self.assertEqual((r.returncode, r.stdout), (0, "-n#$x\n"), r.stderr)

    def test_only_the_secret_lines_are_read_as_written(self):
        f = self.home / "pw"
        f.write_text(SECRET + "\n")
        f.chmod(0o600)
        self.config("#WALNUT_LICENSED_PASS := commented#out$$\nWALNUT_LICENSED_PASSWORD := x#y$$\n"
                    "WALNUT_LICENSED_PASS_FILE := $(HOME)/pw\n")
        r = self.secret("WALNUT_LICENSED_PASS")
        self.assertEqual((r.returncode, r.stdout), (0, SECRET + "\n"), r.stderr)

    def test_environment_wins(self):
        self.config("WALNUT_CCACHE_AUTH := from:config\n")
        r = self.secret("WALNUT_CCACHE_AUTH", env=dict(self.env, WALNUT_CCACHE_AUTH="from:env"))
        self.assertEqual(r.stdout, "from:env\n")

    def test_file_of_mode_600(self):
        f = self.t / "pw"
        f.write_text(SECRET + "\nsecond line\n")
        f.chmod(0o600)
        self.config("WALNUT_LICENSED_PASS_FILE := %s\n" % f)
        r = self.secret("WALNUT_LICENSED_PASS")
        self.assertEqual((r.returncode, r.stdout), (0, SECRET + "\n"), r.stderr)

    def test_file_others_can_read_is_refused(self):
        f = self.t / "pw"
        f.write_text(SECRET + "\n")
        self.config("WALNUT_LICENSED_PASS_FILE := %s\n" % f)
        for mode in (0o640, 0o604, 0o620):
            f.chmod(mode)
            r = self.secret("WALNUT_LICENSED_PASS")
            self.assertEqual(r.returncode, 2, oct(mode))
            self.assertIn("chmod 600", r.stderr)
            self.assertEqual(r.stdout, "")
            self.assertNotIn(SECRET, r.stderr)

    def test_missing_or_empty_file_is_refused(self):
        self.config("WALNUT_LICENSED_PASS_FILE := %s/absent\n" % self.t)
        self.assertEqual(self.secret("WALNUT_LICENSED_PASS").returncode, 2)
        f = self.t / "empty"
        f.write_text("")
        f.chmod(0o600)
        self.config("WALNUT_LICENSED_PASS_FILE := %s\n" % f)
        self.assertEqual(self.secret("WALNUT_LICENSED_PASS").returncode, 2)

    def test_secret_cmd_gets_the_name_as_its_own_argument(self):
        rec = self.t / "argv"
        self.stub("cmd", 'for a in "$@"; do echo "$a" >> %s; done\nprintf "first\\nuser: x\\n"\n' % rec)
        self.config("WALNUT_SECRET_CMD := %s/cmd show --field password\n" % self.t)
        r = self.secret("WALNUT_LICENSED_PASS")
        self.assertEqual((r.returncode, r.stdout), (0, "first\n"), r.stderr)
        self.assertEqual(rec.read_text().splitlines(), ["show", "--field", "password", "walnut-licensed-pass"])
        # a name of the maintainer's own, set per secret
        rec.unlink()
        self.config("WALNUT_SECRET_CMD := %s/cmd show\nWALNUT_SIGN_KEY_SECRET := Some Folder/Archive Key\n" % self.t)
        r = self.secret("WALNUT_SIGN_KEY")
        self.assertEqual(r.stdout, "first\nuser: x\n")     # the key: all of the output
        self.assertEqual(rec.read_text().splitlines(), ["show", "Some Folder/Archive Key"])
        self.no_shell_started()

    def test_secret_cmd_is_never_run_by_a_shell(self):
        rec = self.t / "argv"
        self.stub("cmd", 'for a in "$@"; do echo "$a" >> %s; done\necho pw\n' % rec)
        # ; and ` are just characters of the words: nothing runs but the command itself
        self.config("WALNUT_SECRET_CMD := %s/cmd `touch %s/pwned1` ;touch %s/pwned2\n" % (self.t, self.t, self.t))
        r = self.secret("WALNUT_LICENSED_PASS")
        self.assertEqual(r.stdout, "pw\n", r.stderr)
        self.assertEqual(rec.read_text().splitlines()[:3], ["`touch", "%s/pwned1`" % self.t, ";touch"])
        self.config("WALNUT_SECRET_CMD := %s/cmd; touch %s/pwned3\n" % (self.t, self.t))
        r = self.secret("WALNUT_LICENSED_PASS")
        self.assertEqual(r.returncode, 3)       # "cmd;" is no command: the next way, and there is none
        for n in (1, 2, 3):
            self.assertFalse((self.t / ("pwned%d" % n)).exists())

    def test_failing_or_silent_cmd_falls_through(self):
        self.stub("fail", "echo half-printed; exit 1\n")
        self.config("WALNUT_SECRET_CMD := %s/fail\n" % self.t)
        r = self.secret("WALNUT_LICENSED_PASS")
        self.assertEqual(r.returncode, 3)
        self.assertIn("gave nothing for walnut-licensed-pass", r.stderr)
        self.assertNotIn("half-printed", r.stdout + r.stderr)
        self.stub("silent", "exit 0\n")
        self.config("WALNUT_SECRET_CMD := %s/silent\n" % self.t)
        self.assertEqual(self.secret("WALNUT_LICENSED_PASS").returncode, 3)

    def test_a_value_comes_before_the_cmd(self):
        rec = self.t / "argv"
        self.stub("cmd", "echo ran > %s; echo other\n" % rec)
        self.config("WALNUT_LICENSED_PASS := %s\nWALNUT_SECRET_CMD := %s/cmd\n" % (SECRET, self.t))
        self.assertEqual(self.secret("WALNUT_LICENSED_PASS").stdout, SECRET + "\n")
        self.assertFalse(rec.exists())

    def test_prompt_only_on_a_terminal(self):
        self.config("")
        r = self.secret("--prompt", "WALNUT_LICENSED_PASS")       # stdin /dev/null
        self.assertEqual((r.returncode, r.stdout), (3, ""))
        self.assertNotIn("password:", r.stderr)
        r = self.on_terminal(["bash", str(self.t / "tools/secret.sh"), "--prompt", "WALNUT_LICENSED_PASS"], SECRET + "\n")
        self.assertEqual((r.returncode, r.stdout), (0, SECRET + "\n"), r.stderr)
        self.assertIn("The licensed suite's password:", r.stderr)
        self.assertNotIn(SECRET, r.stderr)
        # no question without --prompt, even on a terminal; and never for the key
        r = self.on_terminal(["bash", str(self.t / "tools/secret.sh"), "WALNUT_LICENSED_PASS"], SECRET + "\n")
        self.assertEqual((r.returncode, r.stdout), (3, ""))
        r = self.on_terminal(["bash", str(self.t / "tools/secret.sh"), "--prompt", "WALNUT_SIGN_KEY"], "x\n")
        self.assertEqual(r.returncode, 3)
        self.assertIn("WALNUT_SIGN_KEY_FILE", r.stderr)

    def test_never_printed_to_a_terminal(self):
        self.config("WALNUT_LICENSED_PASS := %s\n" % SECRET)
        master, slave = os.openpty()
        try:
            r = subprocess.run(["bash", str(self.t / "tools/secret.sh"), "WALNUT_LICENSED_PASS"], cwd=self.t,
                               env=self.env, stdin=subprocess.DEVNULL, stdout=slave, stderr=subprocess.PIPE,
                               text=True, timeout=30)
            os.set_blocking(master, False)
            try:
                shown = os.read(master, 4096).decode()
            except BlockingIOError:
                shown = ""
        finally:
            os.close(slave)
            os.close(master)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn(SECRET, shown + r.stderr)

    def test_unknown_name(self):
        self.assertEqual(self.secret("HOME").returncode, 2)
        self.assertEqual(self.secret().returncode, 2)


class LicensedAuth(Tree):
    def auth(self, *args):
        return ["bash", str(self.t / "apt-repo/licensed-auth.sh"), *args]

    def test_no_login_exits_3_without_asking(self):
        """make game-data's path: on a terminal, nothing configured, no --prompt: exit 3, no question, no file"""
        out = self.t / "licensed.netrc"
        for cfg in ("", "WALNUT_LICENSED_USER := walnut\n"):
            self.config(cfg)
            r = self.on_terminal(self.auth(str(out), "netrc"), "typed\ntyped\n")
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertFalse(out.exists())
            self.assertNotIn("user name:", r.stderr)
            self.assertNotIn("password:", r.stderr)
            self.assertIn("!! ", r.stderr)         # it says what is missing

    def test_writes_a_new_600_file(self):
        self.config("WALNUT_LICENSED_USER := walnut\nWALNUT_LICENSED_PASS := %s\n" % SECRET)
        out = self.t / "auth"
        r = self.run_cmd(self.auth(str(out)))
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(out.read_text(), "walnut:%s\n" % SECRET)
        self.assertEqual(out.stat().st_mode & 0o777, 0o600)
        net = self.t / "netrc"
        self.assertEqual(self.run_cmd(self.auth(str(net), "netrc")).returncode, 0)
        self.assertEqual(net.read_text(), "machine walnut.nanobyte.dev login walnut password %s\n" % SECRET)
        # an existing file is never written into (it could be readable by others)
        old = self.t / "old"
        old.write_text("keep\n")
        r = self.run_cmd(self.auth(str(old)))
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(old.read_text(), "keep\n")
        self.assertNotIn(SECRET, r.stdout + r.stderr)

    def test_prompt_asks_for_what_is_missing(self):
        self.config("")
        out = self.t / "auth"
        r = self.on_terminal(self.auth("--prompt", str(out)), "alice\n%s\n" % SECRET)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(out.read_text(), "alice:%s\n" % SECRET)
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        out.unlink()
        r = self.run_cmd(self.auth("--prompt", str(out)))     # --prompt, but no terminal: exit 3
        self.assertEqual(r.returncode, 3)
        self.assertFalse(out.exists())

    def test_usage(self):
        self.config("")
        self.assertEqual(self.run_cmd(self.auth()).returncode, 2)
        self.assertEqual(self.run_cmd(self.auth(str(self.t / "x"), "json")).returncode, 2)


class FakeStore(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        FakeStore.seen.append((self.path, self.headers.get("Authorization")))
        body = b"cached"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class CcacheRemote(Tree):
    # CMD: what the build would see: the login in its environment (it must not be), and one fetch through the relay
    CMD = ["python3", "-c", "import os, urllib.request\n"
           "print('env:', os.environ.get('WALNUT_CCACHE_AUTH', 'none'))\n"
           "s = os.environ.get('CCACHE_REMOTE_STORAGE')\n"
           "print('store:', 'none' if not s else urllib.request.urlopen(s.split('|')[0] + '/ab/cd').read().decode())\n"]

    def remote(self, pkg, env):
        return self.run_cmd(["bash", str(self.t / "tools/ccache-remote.sh"), "--for", pkg, *self.CMD], env=env)

    def bin_with_ip(self, addr):
        b = self.t / "bin"
        b.mkdir(exist_ok=True)
        (b / "ip").write_text("#!/bin/sh\n%s\n" % ("echo '4: docker0    inet %s/8 scope host docker0'" % addr if addr else "exit 1"))
        (b / "ip").chmod(0o755)
        return "%s:%s" % (b, self.env["PATH"])

    def test_the_login_reaches_the_relay_only(self):
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeStore)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        FakeStore.seen = []
        self.config("WALNUT_CCACHE_AUTH := u:%s\n" % SECRET)
        env = dict(self.env, PATH=self.bin_with_ip("127.0.0.1"),
                   WALNUT_CCACHE_URL="http://127.0.0.1:%d/ccache/" % srv.server_address[1])
        r = self.remote("trustedpkg", env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("env: none\nstore: cached\n", r.stdout)
        auth = "Basic " + base64.b64encode(("u:" + SECRET).encode()).decode()
        self.assertEqual(FakeStore.seen, [("/ccache/ab/cd", auth)])
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        self.no_shell_started()

    def test_ci_environment_login_is_not_passed_on(self):
        env = dict(self.env, PATH=self.bin_with_ip(""), WALNUT_CCACHE_AUTH="u:" + SECRET)
        r = self.remote("trustedpkg", env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("env: none\nstore: none\n", r.stdout)       # no docker0 here: built without the cache
        self.assertIn("no docker0 address", r.stderr)

    def test_no_login_builds_without_asking(self):
        self.config("")
        r = self.on_terminal(["bash", str(self.t / "tools/ccache-remote.sh"), "--for", "trustedpkg", *self.CMD], "x\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("store: none", r.stdout)
        self.assertEqual(r.stderr, "")

    def test_an_external_build_never_looks_up_the_login(self):
        rec = self.t / "asked"
        self.stub("cmd", "echo asked > %s; echo u:p\n" % rec)
        self.config("WALNUT_SECRET_CMD := %s/cmd\n" % self.t)
        env = dict(self.env, PATH=self.bin_with_ip("127.0.0.1"), WALNUT_CCACHE_AUTH="u:" + SECRET)
        r = self.remote("extpkg", env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("env: none\nstore: none\n", r.stdout)
        self.assertIn("not trusted", r.stderr)
        self.assertFalse(rec.exists())

    def test_the_port_file_is_in_a_private_directory(self):
        """the relay's port file is made in a new directory of mode 700, which is gone when the build ends: nobody
        else can put a port file there first (a relay stand-in records where it was told to write)"""
        rec = self.t / "relay-rec"
        (self.t / "tools/ccache-relay.py").write_text(
            "import os, stat, sys, time\n"
            "d = os.path.dirname(sys.argv[2])\n"
            "st = os.lstat(d)\n"
            "open(%r, 'w').write('%%s %%o %%d\\n' %% (d, stat.S_IMODE(st.st_mode), st.st_uid))\n"
            "open(sys.argv[2], 'w').write('1')\n"
            "time.sleep(60)\n" % str(rec))
        self.config("WALNUT_CCACHE_AUTH := u:p\n")
        env = dict(self.env, PATH=self.bin_with_ip("127.0.0.1"))
        r = self.run_cmd(["bash", str(self.t / "tools/ccache-remote.sh"), "--for", "trustedpkg", "true"], env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        d, mode, uid = rec.read_text().split()
        self.assertEqual((int(mode, 8), int(uid)), (0o700, os.getuid()))
        self.assertFalse(os.path.exists(d))       # removed at the end, and the relay stopped (else run_cmd times out)

    def test_a_refused_login_file_stops_the_build(self):
        f = self.t / "auth"
        f.write_text("u:p\n")
        f.chmod(0o644)
        self.config("WALNUT_CCACHE_AUTH_FILE := %s\n" % f)
        r = self.remote("trustedpkg", dict(self.env, PATH=self.bin_with_ip("")))
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("env:", r.stdout)


class ConfigGet(Tree):
    def test_values_print_without_a_shell(self):
        self.config("A := %s\nB := two words\n" % SECRET)
        r = self.run_cmd(["bash", str(self.t / "tools/config-get.sh"), "A", "B", "UNSET"])
        self.assertEqual(r.stdout, "%s\ntwo words\n\n" % SECRET)
        self.no_shell_started()
        self.assertEqual(self.run_cmd(["bash", str(self.t / "tools/config-get.sh"), "A)"]).returncode, 2)

    def test_an_environment_value_is_printed_as_it_is(self):
        for v in ("-n", "-e", "-E", "-n -e"):
            r = self.run_cmd(["bash", str(self.t / "tools/config-get.sh"), "A"], env=dict(self.env, A=v))
            self.assertEqual(r.stdout, v + "\n")


if __name__ == "__main__":
    unittest.main()

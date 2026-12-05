#!/usr/bin/env python3
"""the push guard (tools/hooks/pre_push.py, pinned by install.sh) and install.sh's stubs, on scratch repositories
with bare ones as remotes (python3 -I tools/hooks/test_pre_push.py). The fixtures are made at run time: a random private string
in a fake replace list and a random fake NOR dump's fingerprint, never the real lists. Git LFS's pre-push is a
fake git-lfs on PATH that records what it was given. A remote at a local path is a URL the hook can't identify,
so it counts as upstream; the URL forms themselves are tested by running the hook with the URL as git passes it.
GIT_ALLOW_PROTOCOL=file keeps every test off the network (an ls-remote of a GitHub URL fails at once: the hook then
checks the whole history being pushed)."""
import hashlib
import importlib.util
import os
import secrets
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
TOOL_FILES = ("tools/hooks/pre_push.py", "tools/hooks/install.sh", "tools/hooks/pre-commit", "tools/hooks/commit-msg", "tools/private_paths.py",
              "tools/public-scan.py", "tools/licensed.py", "tools/licensed-files.txt", "tools/game_data.py",
              "tools/nor_fingerprint.py", "tools/private_repo.py", "tools/commit_tests/run.py", "tools/commit_tests/core.py",
              "tools/commit_tests/checks/private.py", "tools/public-scan-allow.txt")
ZERO = "0" * 40
BASE_ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "WALNUT_"))}
BASE_ENV.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
                GIT_COMMITTER_EMAIL="t@example.invalid", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
FAKE_LFS = """#!/bin/sh
# a stand-in for git-lfs: records the pre-push call (argv, stdin); --dry-run prints $LFS_DRYRUN (what it would upload)
[ "$1" = pre-push ] || exit 0
shift
if [ "$1" = --dry-run ]; then cat "$LFS_DRYRUN" 2>/dev/null; exit 0; fi
printf '%s\\n' "$@" > "$LFS_LOG.argv"
cat > "$LFS_LOG.stdin"
exit 0
"""


def load_hook():
    spec = importlib.util.spec_from_file_location("pre_push", str(HERE / "pre_push.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_nor():
    spec = importlib.util.spec_from_file_location("nor_fingerprint", str(REPO / "tools" / "nor_fingerprint.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Fixture:
    """a main clone (w) with our tools committed, the fake private lists (untracked), the stub installed, a bare
    remote "up" at a local path (unknown: upstream), a fake git-lfs; t.dump is the fake NOR dump"""

    def __init__(self, private=None):
        """private: [(host, path)] put in place of the real private repositories in the guard this fixture commits"""
        self.tmp = Path(tempfile.mkdtemp(prefix="pre-push-tests-"))
        self.w, self.bare = self.tmp / "w", self.tmp / "up.git"
        self.token = "pv" + "-" + secrets.token_hex(6)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "git-lfs").write_text(FAKE_LFS)
        (bin_dir / "git-lfs").chmod(0o755)
        self.lfs_log = self.tmp / "lfs"
        self.env = dict(BASE_ENV, PATH="%s:%s" % (bin_dir, os.environ["PATH"]), LFS_LOG=str(self.lfs_log),
                        GIT_ALLOW_PROTOCOL="file", LFS_DRYRUN=str(self.tmp / "dryrun"))
        self.run("git", "init", "-q", "-b", "main", str(self.w))
        self.run("git", "init", "-q", "--bare", str(self.bare))
        for f in TOOL_FILES:
            self.write(f, (REPO / f).read_bytes(), mode=(REPO / f).stat().st_mode & 0o777)
        if private is not None:
            src = (self.w / "tools/hooks/pre_push.py").read_text()
            start = src.index("PRIVATE = (")
            end = src.index("\n", src.index("walnut-private's remote", start))
            self.write("tools/hooks/pre_push.py", src[:start] + "PRIVATE = %r" % (tuple(private),) + src[end:])
        self.write("tools/public-strip-blobs.txt", "")
        self.write(".gitignore", "tools/*.local.txt\n")
        self.write("README.md", "a public file\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "tools")
        self.write("tools/public-replace.local.txt", "regex:%s==>(private)\n" % self.token, mode=0o600)
        self.dump = os.urandom(2 << 20)
        (self.tmp / "dump").write_bytes(self.dump)
        self.write("tools/nor-fingerprint.local.txt", load_nor().make(str(self.tmp / "dump")), mode=0o600)
        self.pinned = self.w / ".git/walnut-guard"
        self.install()
        self.git("remote", "add", "up", str(self.bare))
        r = self.git("push", "-q", "up", "main", check=False)   # a clean first push
        assert r.returncode == 0, r.stdout + r.stderr

    def install(self, env=None):
        """make hooks: the stubs and the guard pinned from main's last commit (no pre-push hook was there before)"""
        r = self.run("bash", str(self.w / "tools/hooks/install.sh"), cwd=self.w, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        for h in ("pre-commit", "commit-msg"):   # the commit tests aren't what is tested here
            p = self.w / ".git/hooks" / h
            if p.exists():
                p.unlink()
        return r

    def run(self, *args, cwd=None, inp=None, env=None):
        return subprocess.run(list(args), cwd=cwd, input=inp, capture_output=True, text=True, env=env or self.env)

    def git(self, *args, where=None, check=True):
        r = self.run("git", "-C", str(where or self.w), *args)
        if check and r.returncode:
            raise RuntimeError("git %s: %s" % (args, r.stderr))
        return r

    def write(self, rel, data, mode=None, where=None):
        p = (where or self.w) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        (p.write_bytes if isinstance(data, bytes) else p.write_text)(data)
        if mode:
            p.chmod(mode)

    def commit(self, rel, data, msg="a change", where=None):
        self.write(rel, data, where=where)
        self.git("add", "-f", "--", rel, where=where)
        self.git("commit", "-q", "-m", msg, where=where)

    def push(self, *args, where=None):
        if self.lfs_log.with_suffix(".argv").exists():
            self.lfs_log.with_suffix(".argv").unlink()
        return self.git("push", "up", *args, where=where, check=False)

    def remote_head(self, ref="main"):
        return self.git("rev-parse", "-q", "--verify", ref, where=self.bare, check=False).stdout.strip()

    def hook(self, url, lines, remote="x", where=None):
        """the hook run directly, the way git runs it: argv REMOTE URL, the refs on stdin"""
        if self.lfs_log.with_suffix(".argv").exists():
            self.lfs_log.with_suffix(".argv").unlink()
        return self.run("python3", "-I", str(self.pinned / "tools/hooks/pre_push.py"), remote, url,
                        cwd=where or self.w, inp="".join(" ".join(x) + "\n" for x in lines))

    def line(self, ref="main", where=None):
        sha = self.git("rev-parse", ref, where=where).stdout.strip()
        return ("refs/heads/" + ref, sha, "refs/heads/" + ref, self.remote_head(ref) or ZERO)

    def lfs_called(self):
        p = self.lfs_log.with_suffix(".argv")
        return p.read_text().split("\n")[:2] if p.exists() else None

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Urls(unittest.TestCase):
    def test_forms(self):
        h = load_hook()
        cases = {
            "upstream": ["https://github.com/nanobyte-dev/walnut-linux", "https://github.com/nanobyte-dev/walnut-linux.git",
                         "https://github.com/nanobyte-dev/walnut-linux/", "https://github.com/nanobyte-dev/WALNUT-LINUX",
                         "https://GitHub.com/Nanobyte-Dev/Walnut-Linux.git/", "git@github.com:nanobyte-dev/walnut-linux.git",
                         "github.com:nanobyte-dev/walnut-linux", "ssh://git@github.com/nanobyte-dev/walnut-linux.git",
                         "ssh://git@ssh.github.com:443/nanobyte-dev/walnut-linux.git",
                         "https://user:x@github.com/nanobyte-dev/walnut-linux.git"],
            "private": ["git@git.tibich.com:chibicitiberiu/ps3-linux.git", "ssh://git@git.tibich.com/chibicitiberiu/ps3-linux",
                        "git@github.com:nanobyte-dev/walnut-linux-private.git", "https://github.com/nanobyte-dev/walnut-linux-private",
                        "ssh://git@github.com/nanobyte-dev/walnut-linux-private.git/", "github.com:Nanobyte-Dev/Walnut-Linux-Private"],
            "fork": ["git@github.com:someone/walnut-linux.git", "https://github.com/some-one/walnut-linux"],
            "unknown": ["gh:nanobyte-dev/walnut-linux", "mygithub:nanobyte-dev/walnut-linux.git", "/srv/git/walnut-linux.git",
                        "file:///srv/git/walnut-linux.git", "../walnut-linux", "git@github.com:nanobyte-dev/walnut-linux-privatex.git",
                        "git@github.com:nanobyte-dev/walnut-linux/private", "git@github.com:other/walnut-linux-private.git",
                        "https://github.com/nanobyte-dev/walnut-linux-private/x", "git@git.tibich.com:chibicitiberiu/ps3-linux-other",
                        "git@git.tibich.com:other/ps3-linux", "https://gitlab.com/nanobyte-dev/walnut-linux",
                        "git@github.com:nanobyte-dev/other.git", "https://github.com.evil.example/nanobyte-dev/walnut-linux-private",
                        "https://github.com/someone/walnut-linux/extra", "",
                        # L2: a client could read the host differently from the hand parser
                        "https://evil.example#@github.com/nanobyte-dev/walnut-linux-private",
                        "https://evil.example?@github.com/nanobyte-dev/walnut-linux-private",
                        "https://evil.example\\@github.com/nanobyte-dev/walnut-linux-private",
                        "https://github.com/nanobyte-dev/walnut-linux-private?x", "https://a@b@github.com/nanobyte-dev/walnut-linux-private",
                        "ssh://git@[::1]/nanobyte-dev/walnut-linux-private", "ext::ssh git@github.com nanobyte-dev/walnut-linux-private",
                        "-uhttps://github.com/nanobyte-dev/walnut-linux-private",
                        # N6: plaintext transports are never private
                        "http://github.com/nanobyte-dev/walnut-linux-private", "git://github.com/nanobyte-dev/walnut-linux-private",
                        "git://github.com/nanobyte-dev/walnut-linux", "HTTP://git.tibich.com/chibicitiberiu/ps3-linux"],
        }
        for want, urls in cases.items():
            for u in urls:
                self.assertEqual(h.classify(u), want, u)


class Hook(unittest.TestCase):
    def setUp(self):
        self.t = Fixture()

    def tearDown(self):
        self.t.close()

    def refused(self, r, needle):
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(needle, r.stderr)
        self.assertNotIn(self.t.token, r.stderr + r.stdout, "a finding must never repeat the private text")

    # --- the plan's test pushes (git push to an unknown URL: upstream) ---
    def test_clean_push_passes_and_chains_to_lfs(self):
        t = self.t
        t.commit("docs/a.md", "a clean change\n")
        r = t.push("main")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(t.remote_head(), t.git("rev-parse", "main").stdout.strip())
        self.assertEqual(t.lfs_called(), ["up", str(t.bare)])
        sent = t.lfs_log.with_suffix(".stdin").read_text().split()
        self.assertEqual(sent[0], "refs/heads/main")
        self.assertEqual(sent[1], t.git("rev-parse", "main").stdout.strip())

    def test_private_path_refused(self):
        t = self.t
        before = t.remote_head()
        t.commit("gamedb/games/g/rating/sessions/s1/raw/log.txt", "harness log\n")
        r = t.push("main")
        self.refused(r, "gamedb/games/g/rating/sessions/s1/raw/log.txt")
        self.assertEqual(t.remote_head(), before)
        self.assertIsNone(t.lfs_called())

    def test_private_directory_refused(self):
        t = self.t
        t.commit("private/reviews/2026-12-03.md", "a review\n")
        self.refused(t.push("main"), "private/reviews/2026-12-03.md")

    def test_private_path_with_an_already_public_blob_refused(self):
        """the object list can't see it (README.md's bytes are upstream already): the per-commit path check does"""
        t = self.t
        t.commit("gamedb/games/g/licensed/pkg/README.md", "a public file\n")
        self.refused(t.push("main"), "gamedb/games/g/licensed/pkg/README.md")

    def test_replaced_string_refused(self):
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        self.refused(t.push("main"), "private pattern")

    def test_string_added_and_removed_inside_the_range_refused(self):
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        t.commit("docs/a.md", "the id is gone\n")
        self.assertNotIn(t.token, (t.w / "docs/a.md").read_text())
        self.refused(t.push("main"), "private pattern")

    def test_from_a_linked_worktree(self):
        """the lists live in the main worktree only; the three refusals hold from a linked one"""
        t = self.t
        wt = t.tmp / "wt"
        t.git("worktree", "add", "-q", "-b", "side", str(wt), "main")
        self.assertFalse((wt / "tools/public-replace.local.txt").exists())
        t.commit("gamedb/games/g/rating/sessions/s1/raw/log.txt", "x\n", where=wt)
        self.refused(t.push("side", where=wt), "raw/log.txt")
        t.git("reset", "-q", "--hard", "main", where=wt)
        t.commit("docs/a.md", "the id is %s\n" % t.token, where=wt)
        self.refused(t.push("side", where=wt), "private pattern")
        t.commit("docs/a.md", "gone\n", where=wt)
        self.refused(t.push("side", where=wt), "private pattern")
        t.git("reset", "-q", "--hard", "main", where=wt)
        t.commit("docs/b.md", "clean\n", where=wt)
        r = t.push("side", where=wt)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(t.lfs_called(), ["up", str(t.bare)])

    def test_attribution_trailer_refused(self):
        t = self.t
        for msg in ("a change\n\nCo-Authored-By: Claude Opus <noreply@anthropic.com>\n", "a change\n\nClaude-Session: https://x\n",
                    "a change\n\nGenerated with [Claude Code](https://claude.com/claude-code)\n"):
            t.git("reset", "-q", "--hard", t.remote_head())
            t.commit("docs/a.md", "x %s\n" % secrets.token_hex(3), msg=msg)
            self.refused(t.push("main"), "AI attribution")

    def test_private_string_in_a_commit_message_refused(self):
        t = self.t
        t.commit("docs/a.md", "x\n", msg="about %s" % t.token)
        self.refused(t.push("main"), "private pattern")

    def test_missing_lists_refused(self):
        t = self.t
        t.commit("docs/a.md", "clean\n")
        rl, fp = t.w / "tools/public-replace.local.txt", t.w / "tools/nor-fingerprint.local.txt"
        rl.rename(t.tmp / "rl")
        self.refused(t.push("main"), "aren't usable")
        # $WALNUT_PUBLIC_REPLACE alone doesn't stand in for the default list
        r = t.run("git", "-C", str(t.w), "push", "up", "main", env=dict(t.env, WALNUT_PUBLIC_REPLACE=str(t.tmp / "rl")))
        self.refused(r, "aren't usable")
        (t.tmp / "rl").rename(rl)
        fp.rename(t.tmp / "fp")
        self.refused(t.push("main"), "nor-fingerprint")
        (t.tmp / "fp").rename(fp)
        rl.write_text("\n")
        self.refused(t.push("main"), "has no pattern")

    def test_annotated_tag_message_refused(self):
        t = self.t
        t.git("tag", "-a", "-m", "release %s" % t.token, "v1", "main")
        self.refused(t.push("v1"), "private pattern")

    def test_ref_deletion_passes(self):
        t = self.t
        t.git("push", "-q", "up", "main:refs/heads/old")
        r = t.push(":refs/heads/old")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(t.remote_head("old"), "")

    def test_lfs_object_content(self):
        t = self.t
        body = ("the id is %s\n" % t.token).encode()
        oid = hashlib.sha256(body).hexdigest()
        ptr = "version https://git-lfs.github.com/spec/v1\noid sha256:%s\nsize %d\n" % (oid, len(body))
        t.commit("gamedb/games/g/rating/shot.png", ptr)
        self.refused(t.push("main"), "not looked into")    # the object isn't in the store: refused, not trusted
        store = t.w / ".git/lfs/objects" / oid[:2] / oid[2:4]
        store.mkdir(parents=True)
        (store / oid).write_bytes(body)
        self.refused(t.push("main"), "private pattern")

    def test_nor_dump_by_content_refused(self):
        t = self.t
        t.commit("docs/blob.dat", t.dump[: 1 << 20] + os.urandom(1000))
        self.refused(t.push("main"), "the NOR dump by content")

    def test_secret_refused(self):
        t = self.t
        t.commit("docs/a.md", "token ghp_" + "A1b2C3d4" * 5 + "\n")
        self.refused(t.push("main"), "GitHub token")

    def test_strip_blob_refused(self):
        t = self.t
        data = b"a third-party image\n"
        sha = subprocess.run(["git", "hash-object", "--stdin"], input=data, capture_output=True, env=t.env).stdout.decode().strip()
        t.commit("tools/public-strip-blobs.txt", "%s an image\n" % sha)
        t.install()     # make hooks: the pinned copy reads main's list
        t.git("push", "-q", "up", "main")
        t.commit("docs/img.bin.txt", data)
        self.refused(t.push("main"), "public-strip-blobs.txt")

    # --- the destination, as git passes it ---
    def test_every_upstream_form_scanned(self):
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        for url in ("git@github.com:nanobyte-dev/walnut-linux.git", "https://github.com/nanobyte-dev/walnut-linux",
                    "https://github.com/nanobyte-dev/WALNUT-LINUX", "gh:nanobyte-dev/walnut-linux",
                    "git@github.com:nanobyte-dev/walnut-linux-privatex.git", "git@github.com:other/walnut-linux-private.git"):
            self.refused(t.hook(url, [t.line()]), "private pattern")

    def test_private_remotes_unscanned(self):
        t = self.t
        t.commit("gamedb/games/g/rating/sessions/s1/raw/log.txt", "the id is %s\n" % t.token)
        for url in ("git@git.tibich.com:chibicitiberiu/ps3-linux.git", "git@github.com:nanobyte-dev/walnut-linux-private.git",
                    "https://github.com/nanobyte-dev/walnut-linux-private", "ssh://git@github.com/nanobyte-dev/walnut-linux-private"):
            r = t.hook(url, [t.line()], remote="origin")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("unscanned", r.stderr)
            self.assertEqual(t.lfs_called(), ["origin", url])

    def test_fork_without_lists_runs_contributor_checks(self):
        t = self.t
        for f in ("public-replace.local.txt", "nor-fingerprint.local.txt"):
            (t.w / "tools" / f).unlink()
        url = "git@github.com:someone/walnut-linux.git"
        t.commit("docs/a.md", "no private list here: %s\n" % t.token)
        r = t.hook(url, [t.line()])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("contributor checks", r.stderr)
        self.assertEqual(t.lfs_called(), ["x", url])
        t.commit("gamedb/games/g/rating/sessions/s1/raw/log.txt", "x\n")
        self.refused(t.hook(url, [t.line()]), "raw/log.txt")
        t.git("reset", "-q", "--hard", "HEAD~1")
        t.commit("docs/b.md", "AKIA" + "ABCDEFGHIJKLMNOP\n")
        self.refused(t.hook(url, [t.line()]), "AWS access key")
        # the same push to upstream: refused for want of the lists
        self.refused(t.hook("https://github.com/nanobyte-dev/walnut-linux", [t.line()]), "aren't usable")

    def test_insteadof_remote(self):
        """a remote named through url.<base>.insteadOf: the hook gets the rewritten URL (here a local path:
        unknown, upstream), and what it scans and refuses is the same"""
        t = self.t
        t.git("config", "url.%s.insteadOf" % t.bare, "gh:nanobyte-dev/walnut-linux")
        t.git("remote", "add", "gh", "gh:nanobyte-dev/walnut-linux")
        t.commit("docs/a.md", "clean\n")
        r = t.git("push", "gh", "main", check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(t.lfs_log.with_suffix(".argv").read_text().split("\n")[:2], ["gh", str(t.bare)])
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        self.refused(t.git("push", "gh", "main", check=False), "private pattern")

    def test_credentials_never_printed(self):
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        tok = "tok" + secrets.token_hex(8)
        r = t.hook("https://user:%s@github.com/nanobyte-dev/walnut-linux.git" % tok, [t.line()])
        self.refused(r, "private pattern")
        self.assertNotIn(tok, r.stderr + r.stdout)

    def test_fork_with_lists_gets_the_full_checks(self):
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        self.refused(t.hook("git@github.com:someone/walnut-linux.git", [t.line()]), "private pattern")

    def test_no_tracking_ref_counts_as_public(self):
        """H1: a remote-tracking ref says nothing about what the destination has (git remote set-url of the private
        remote, a fetch into another remote's namespace): a private commit under refs/remotes/<upstream>/ is checked"""
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        t.git("remote", "add", "github", "git@github.com:nanobyte-dev/walnut-linux.git")
        t.git("update-ref", "refs/remotes/github/main", "main")
        t.git("update-ref", "refs/remotes/up/main", "main")
        self.refused(t.hook("git@github.com:nanobyte-dev/walnut-linux.git", [t.line()], remote="github"), "private pattern")
        t.git("checkout", "-q", "-b", "new")
        r = t.push("new")       # a real push of a new branch: up's tracking ref claims main, up doesn't have it
        self.refused(r, "private pattern")

    def fake_github(self):
        """an ssh that answers for github.com from t.bare: git ls-remote of a GitHub URL works offline"""
        t = self.t
        ssh = t.tmp / "bin" / "fake-ssh"
        ssh.write_text('#!/bin/sh\n# fake ssh: run the git command on the local bare repository\nexec git-upload-pack "%s"\n' % t.bare)
        ssh.chmod(0o755)
        return dict(t.env, GIT_SSH_COMMAND=str(ssh), GIT_ALLOW_PROTOCOL="file:ssh")

    def test_what_github_has_is_not_checked_again(self):
        """the bases come from git ls-remote of a GitHub URL: a commit the destination really has is not checked again;
        an unknown destination's answer counts for nothing (N5)"""
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        t.git("fetch", "-q", str(t.w), "main:refs/heads/had", where=t.bare)   # the remote has it (put there by fetch)
        t.commit("docs/b.md", "clean\n")
        url = "ssh://git@github.com/nanobyte-dev/walnut-linux.git"
        r = t.run("python3", "-I", str(t.pinned / "tools/hooks/pre_push.py"), "x", url, cwd=t.w,
                  inp=" ".join(t.line()) + "\n", env=self.fake_github())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.refused(t.push("main"), "private pattern")        # the local bare repository: unknown, not asked

    def test_an_insteadof_rewrite_makes_ls_remote_untrusted(self):
        """N2: git ls-remote URL would ask another repository (url.<P>.insteadOf URL): nothing counts as there"""
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        priv = t.tmp / "p.git"
        t.git("init", "-q", "--bare", str(priv))
        t.git("fetch", "-q", str(t.w), "main:refs/heads/main", where=priv)
        url = "ssh://git@github.com/nanobyte-dev/walnut-linux.git"
        t.git("config", "url.%s.insteadOf" % priv, url)
        t.commit("docs/b.md", "clean\n")
        # the push itself is refused earlier (a rewrite rule matches its URL, R3-1); what ls-remote would answer is
        # tested on its own: nothing counts as there
        code = ("import importlib.util, sys\n"
                "spec = importlib.util.spec_from_file_location('pp', sys.argv[1]); m = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(m)\n"
                "bases, why = m.remote_bases(sys.argv[2], sys.argv[3], 'upstream')\n"
                "print(len(bases), why)\n")
        r = t.run("python3", "-I", "-c", code, str(t.pinned / "tools/hooks/pre_push.py"), str(t.w), url, env=self.fake_github())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("0 git ls-remote would ask another URL"), r.stdout)
        t.git("config", "--unset", "url.%s.insteadOf" % priv)
        r = t.run("python3", "-I", "-c", code, str(t.pinned / "tools/hooks/pre_push.py"), str(t.w), url, env=self.fake_github())
        n, why = r.stdout.split(None, 1)
        self.assertEqual((int(n) > 0, why.strip()), (True, "None"), r.stdout)   # without the rule: the fake GitHub's answer

    def test_tracking_refs_of_a_rewritten_remote_dont_count(self):
        """a remote whose configured URL is upstream's but which insteadOf sends elsewhere is not upstream"""
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        t.git("config", "url.git@git.tibich.com:chibicitiberiu/ps3-linux.insteadOf", "git@github.com:nanobyte-dev/walnut-linux")
        t.git("remote", "add", "github", "git@github.com:nanobyte-dev/walnut-linux")
        t.git("update-ref", "refs/remotes/github/main", "main")
        self.refused(t.hook("git@github.com:nanobyte-dev/walnut-linux.git", [t.line()], remote="x"), "rewrite rule")

    def test_git_replace_is_refused_and_never_believed(self):
        """H2: a replacement hiding a raw/ file from git log is refused (push sends the original)"""
        t = self.t
        t.commit("gamedb/games/g/rating/sessions/s1/raw/log.txt", "the id is %s\n" % t.token)
        bad = t.git("rev-parse", "HEAD").stdout.strip()
        tree = t.git("rev-parse", "HEAD~1^{tree}").stdout.strip()
        good = t.git("commit-tree", tree, "-p", "HEAD~1", "-m", "a change").stdout.strip()
        t.git("replace", bad, good)
        self.refused(t.push("main"), "refs/replace/")
        self.assertNotEqual(t.remote_head(), bad)

    def test_grafts_are_refused(self):
        t = self.t
        t.commit("docs/a.md", "the id is %s\n" % t.token)
        t.commit("docs/a.md", "gone\n")
        (t.w / ".git/info").mkdir(exist_ok=True)
        (t.w / ".git/info/grafts").write_text(t.git("rev-parse", "HEAD").stdout)   # HEAD looks parentless
        self.refused(t.push("main"), "info/grafts")

    def lfs_object(self, body):
        oid = hashlib.sha256(body).hexdigest()
        store = self.t.w / ".git/lfs/objects" / oid[:2] / oid[2:4]
        store.mkdir(parents=True, exist_ok=True)
        (store / oid).write_bytes(body)
        return oid

    def test_lfs_pointer_with_another_version_line(self):
        """M1: git-lfs reads pointers with its legacy version lines too, and uploads their objects"""
        t = self.t
        body = ("the id is %s\n" % t.token).encode()
        oid = self.lfs_object(body)
        for version in ("https://hawser.github.com/spec/v1", "http://git-media.io/v/2"):
            t.git("reset", "-q", "--hard", t.remote_head())
            t.commit("docs/shot.png", "\nversion %s\noid sha256:%s\nsize %d\n" % (version, oid, len(body)))
            self.refused(t.push("main"), "private pattern")

    def test_legacy_pointer_without_its_object_refused(self):
        """M1: a pointer git-lfs would upload, whose object isn't here to be read, is refused like any pointer"""
        t = self.t
        oid = hashlib.sha256(os.urandom(16)).hexdigest()
        t.commit("docs/shot.png", "version https://hawser.github.com/spec/v1\noid sha256:%s\nsize 16\n" % oid)
        self.refused(t.push("main"), "not looked into")

    def test_any_named_lfs_object_in_the_store_is_read(self):
        t = self.t
        body = ("the id is %s\n" % t.token).encode()
        oid = self.lfs_object(body)
        t.commit("docs/notes.md", "not a pointer, but it names oid sha256:%s\n" % oid)
        self.refused(t.push("main"), "private pattern")

    def test_checked_out_guard_files_decide_nothing(self):
        """M3: an edit to the checked-out guard (a weakened private_paths.py, an allow list) doesn't change the push
        guard: the stub runs the copy make hooks pinned from main"""
        t = self.t
        (t.w / "tools/private_paths.py").write_text("def reason(*a, **k):\n    return None\ndef read_data_allow(r):\n    return set()\n")
        (t.w / "tools/hooks/pre_push.py").write_text("import sys\nsys.exit(0)\n")
        t.commit("gamedb/games/g/rating/sessions/s1/raw/log.txt", "x\n")
        self.refused(t.push("main"), "raw/log.txt")

    def test_maintainer_clone_without_lists_refused_for_a_fork(self):
        """L1: with walnut-private beside the clone, a fork push needs the lists (a fork is public too)"""
        t = self.t
        priv = t.w / ".git/walnut-private"
        t.git("init", "-q", "--bare", str(priv))
        for f in ("public-replace.local.txt", "nor-fingerprint.local.txt"):
            (t.w / "tools" / f).rename(t.tmp / f)
        t.commit("docs/a.md", "clean\n")
        url = "git@github.com:someone/walnut-linux.git"
        self.refused(t.hook(url, [t.line()]), "a fork is public too")
        shutil.rmtree(priv)
        r = t.hook(url, [t.line()])
        self.assertEqual(r.returncode, 0, r.stderr)     # a contributor clone: contributor checks
        (t.tmp / "public-replace.local.txt").rename(t.w / "tools/public-replace.local.txt")
        self.refused(t.hook(url, [t.line()]), "nor-fingerprint")    # one list alone: the maintainer's, incomplete

    def test_attribution_in_a_tag_message_refused(self):
        """L3"""
        t = self.t
        t.git("tag", "-a", "-m", "release\n\nCo-Authored-By: Claude <noreply@anthropic.com>", "v2", "main")
        self.refused(t.push("v2"), "AI attribution")

    def test_strip_list_missing_from_the_pinned_copy_refused(self):
        """L4"""
        t = self.t
        f = t.pinned / "tools/public-strip-blobs.txt"
        f.parent.chmod(0o755)
        f.unlink()
        t.commit("docs/a.md", "clean\n")
        r = t.push("main")
        self.refused(r, "public-strip-blobs.txt")
        self.assertIn("run make hooks", r.stderr)

    def test_lfs_endpoint_settings_refused(self):
        """L7: git lfs pre-push follows lfs.url and .lfsconfig: set, every push is refused (private ones too); a
        commit changing .lfsconfig is refused"""
        t = self.t
        t.commit("docs/a.md", "clean\n")
        t.git("config", "lfs.url", "https://lfs.example.invalid/x")
        self.refused(t.push("main"), "LFS endpoint")
        self.refused(t.hook("git@git.tibich.com:chibicitiberiu/ps3-linux.git", [t.line()]), "LFS endpoint")
        t.git("config", "--unset", "lfs.url")
        t.commit(".lfsconfig", "[remote \"up\"]\n\tlfsurl = https://lfs.example.invalid/x\n")
        self.refused(t.push("main"), "LFS endpoint")
        (t.w / ".lfsconfig").write_text("[lfs]\n\tconcurrenttransfers = 2\n")
        t.git("commit", "-q", "-am", "harmless")
        self.refused(t.push("main"), ".lfsconfig")

    def test_lists_of_both_worktrees_are_read(self):
        """L8: a stale replace list in a linked worktree doesn't hide the main worktree's patterns"""
        t = self.t
        wt = t.tmp / "wt"
        t.git("worktree", "add", "-q", "-b", "side", str(wt), "main")
        t.write("tools/public-replace.local.txt", "regex:nothing-%s\n" % secrets.token_hex(4), where=wt)
        t.commit("docs/a.md", "the id is %s\n" % t.token, where=wt)
        self.refused(t.push("side", where=wt), "private pattern")

    def test_private_paths_in_any_case(self):
        t = self.t
        t.commit("gamedb/games/g/rating/sessions/s1/RAW/log.txt", "x\n")
        self.refused(t.push("main"), "RAW/log.txt")

    def test_lfsconfig_in_head_or_the_index_refused(self):
        """N4: git-lfs falls back to the index's and HEAD's .lfsconfig when the work tree has none"""
        t = self.t
        t.commit(".lfsconfig", "[lfs]\n\turl = https://lfs.example.invalid/x\n")
        (t.w / ".lfsconfig").unlink()
        self.refused(t.push("main"), "HEAD's .lfsconfig")
        t.git("reset", "-q", "--hard", "HEAD~1")
        t.write(".lfsconfig", "[lfs]\n\turl = https://lfs.example.invalid/x\n")
        t.git("add", ".lfsconfig")
        (t.w / ".lfsconfig").unlink()
        self.refused(t.push("main"), "the index's .lfsconfig")

    def test_stale_pin_refused(self):
        """N7: a guard change committed to main counts only after make hooks: until then the push is refused"""
        t = self.t
        t.commit("tools/private_paths.py", (t.w / "tools/private_paths.py").read_text() + "# a change\n")
        self.refused(t.push("main"), "run make hooks")
        t.install()
        r = t.push("main")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_what_lfs_would_upload_is_checked(self):
        """N8: git lfs pre-push's own range (its --dry-run list) is read from the store and checked too"""
        t = self.t
        body = ("the id is %s\n" % t.token).encode()
        oid = self.lfs_object(body)
        t.commit("docs/a.md", "clean\n")
        (t.tmp / "dryrun").write_text("push %s => gamedb/x/shot.png\n" % oid)
        self.refused(t.push("main"), "private pattern")
        (t.tmp / "dryrun").write_text("push %s => gamedb/x/gone.png\n" % ("cd" * 32))
        self.refused(t.push("main"), "not looked into")
        (t.tmp / "dryrun").unlink()
        r = t.push("main")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_named_lfs_object_over_the_cap_refused(self):
        """M1's residual: a blob naming an object in the store too big to read is refused, not passed unread"""
        t = self.t
        oid = hashlib.sha256(b"big").hexdigest()
        store = t.w / ".git/lfs/objects" / oid[:2] / oid[2:4]
        store.mkdir(parents=True)
        with open(store / oid, "wb") as f:
            f.truncate((64 << 20) + 1)      # sparse: no disk used
        t.commit("docs/notes.md", "ext-0-foo first\nversion https://git-lfs.github.com/spec/v1\noid sha256:%s\n" % oid)
        self.refused(t.push("main"), "over 64 MB")

    def test_one_push_url_per_remote(self):
        """N1: git lfs pre-push uploads to the remote's last push URL whatever URL git passes: a remote with two, or
        a URL that isn't the remote's push URL, is refused for every destination (fake private hosts here)"""
        t2 = Fixture(private=[("private.example", "me/priv")])
        try:
            purl = "ssh://git@private.example/me/priv.git"
            t2.commit("gamedb/games/g/rating/sessions/s1/raw/log.txt", "x\n")
            t2.git("remote", "add", "origin", purl)
            r = t2.hook(purl, [t2.line()], remote="origin")
            self.assertEqual(r.returncode, 0, r.stderr)       # one push URL, the private one: unscanned
            self.assertIn("unscanned", r.stderr)
            t2.git("remote", "set-url", "--add", "--push", "origin", purl)
            t2.git("remote", "set-url", "--add", "--push", "origin", str(t2.bare))
            for url in (purl, str(t2.bare)):
                r = t2.hook(url, [t2.line()], remote="origin")
                self.assertNotEqual(r.returncode, 0, r.stderr)
                self.assertIn("2 push URLs", r.stderr)
                self.assertIsNone(t2.lfs_called())
            t2.git("config", "--unset-all", "remote.origin.pushurl")
            t2.git("config", "remote.origin.pushurl", str(t2.bare))
            r = t2.hook(purl, [t2.line()], remote="origin")      # a URL that isn't origin's push URL
            self.assertNotEqual(r.returncode, 0, r.stderr)
            self.assertIn("isn't the remote origin's push URL", r.stderr)
            self.assertIsNone(t2.lfs_called())
        finally:
            t2.close()

    def test_no_rewrite_rule_may_match_the_push_url(self):
        """R3-1: git-lfs applies pushInsteadOf even to an explicit pushurl (git doesn't): a rewrite rule matching the
        URL being pushed to is refused (fake private host)"""
        t2 = Fixture(private=[("private.example", "me/priv")])
        try:
            purl = "ssh://git@private.example/me/priv.git"
            t2.git("remote", "add", "origin", purl)
            t2.git("config", "remote.origin.pushurl", purl)
            t2.commit("docs/a.md", "x\n")
            r = t2.hook(purl, [t2.line()], remote="origin")
            self.assertEqual(r.returncode, 0, r.stderr)
            for kind in ("pushInsteadOf", "insteadOf"):
                t2.git("config", "url.%s.%s" % (t2.bare, kind), "ssh://git@private.example/")
                r = t2.hook(purl, [t2.line()], remote="origin")
                self.assertNotEqual(r.returncode, 0, r.stderr)
                self.assertIn("rewrite rule", r.stderr)
                self.assertIsNone(t2.lfs_called())
                t2.git("config", "--unset", "url.%s.%s" % (t2.bare, kind))
        finally:
            t2.close()

    def test_remote_names_with_spaces(self):
        """R3-2: a remote named "a b" (git config accepts it) still gets the one-push-URL rule"""
        t2 = Fixture(private=[("private.example", "me/priv")])
        try:
            purl = "ssh://git@private.example/me/priv.git"
            t2.git("config", "remote.a b.url", purl)
            t2.git("config", "--add", "remote.a b.pushurl", purl)
            t2.git("config", "--add", "remote.a b.pushurl", str(t2.bare))
            t2.commit("docs/a.md", "x\n")
            r = t2.hook(purl, [t2.line()], remote="a b")
            self.assertNotEqual(r.returncode, 0, r.stderr)
            self.assertIn("2 push URLs", r.stderr)
            self.assertIsNone(t2.lfs_called())
        finally:
            t2.close()

    def test_lfs_dry_run_lines(self):
        """R3-3: the empty file's oid (git-lfs lists every empty file) passes; R3-4: a line the check can't read
        refuses"""
        t = self.t
        t.commit("docs/a.md", "clean\n")
        dry = t.tmp / "dryrun"
        dry.write_text("push e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 => tools/empty.txt\n")
        r = t.push("main")
        self.assertEqual(r.returncode, 0, r.stderr)
        t.commit("docs/b.md", "clean\n")
        dry.write_text("Pushing %s => docs/x.png\n" % ("ab" * 32))
        self.refused(t.push("main"), "can't read")

    def test_crash_is_a_refusal(self):
        t = self.t
        t.commit("docs/a.md", "clean\n")
        t.write("tools/licensed-files.txt", "/absolute\n")   # licensed.py fails closed on it
        self.refused(t.push("main"), "failed to run")


class Install(unittest.TestCase):
    """install.sh: the stubs, the pinned guard, LFS's own pre-push, walnut-private's hook"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pre-push-install-"))
        self.w = self.tmp / "w"
        self.env = dict(BASE_ENV, GIT_ALLOW_PROTOCOL="file")
        self.git("init", "-q", "-b", "main", str(self.w), top=False)
        for f in TOOL_FILES + ("tools/public-strip-blobs.txt",):
            p = self.w / f
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / f if (REPO / f).exists() else os.devnull, p)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "tools")
        self.hooks = self.w / ".git/hooks"
        self.pinned = self.w / ".git/walnut-guard"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *a, top=True, env=None):
        return subprocess.run(["git", "-C", str(self.w), *a] if top else ["git", *a], capture_output=True, text=True,
                              env=env or self.env)

    def install(self, *a, env=None):
        return subprocess.run(["bash", str(self.w / "tools/hooks/install.sh"), *a], capture_output=True, text=True,
                              env=env or self.env)

    def test_replaces_only_lfs_own_pre_push(self):
        if subprocess.run(["git", "lfs", "version"], capture_output=True, env=self.env).returncode:
            self.skipTest("no git-lfs")
        subprocess.run(["git", "-C", str(self.w), "lfs", "install", "--local"], capture_output=True, check=True, env=self.env)
        self.assertNotIn("Installed by make hooks", (self.hooks / "pre-push").read_text())
        self.assertEqual(self.install("--check").returncode, 1)
        r = self.install()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Git LFS's own pre-push: replaced", r.stdout)
        self.assertIn("walnut-guard", (self.hooks / "pre-push").read_text())
        self.assertEqual(self.install("--check").returncode, 0)
        self.assertIn("git lfs post-checkout", (self.hooks / "post-checkout").read_text())   # LFS's others untouched

    def test_leaves_another_pre_push_alone(self):
        (self.hooks / "pre-push").write_text("#!/bin/sh\necho mine\ngit lfs pre-push \"$@\"\n")
        r = self.install()
        self.assertEqual(r.returncode, 1)
        self.assertIn("isn't ours: left alone", r.stderr)
        self.assertIn("echo mine", (self.hooks / "pre-push").read_text())

    def test_stub_refuses_without_the_pinned_guard(self):
        self.assertEqual(self.install().returncode, 0)
        for h in ("pre-commit", "commit-msg"):
            (self.hooks / h).unlink()
        subprocess.run(["chmod", "-R", "u+w", str(self.pinned)], check=True)
        shutil.rmtree(self.pinned)
        bare = self.tmp / "b.git"
        self.git("init", "-q", "--bare", str(bare), top=False)
        r = self.git("push", str(bare), "HEAD:refs/heads/main")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("nothing is pushed", r.stderr)

    def test_pinned_copy_is_mains_last_commit(self):
        """M3: the stub runs the pinned copy, not the checked-out file; --check finds a copy that isn't main's"""
        self.assertEqual(self.install().returncode, 0)
        pinned = self.pinned / "tools/private_paths.py"
        self.assertEqual(pinned.read_bytes(), (self.w / "tools/private_paths.py").read_bytes())
        self.assertEqual(pinned.stat().st_mode & 0o222, 0, "the pinned files are read-only")
        self.assertIn("walnut-guard/tools/hooks/pre_push.py", (self.hooks / "pre-push").read_text())
        self.assertEqual(self.install("--check").returncode, 0)
        # an uncommitted edit doesn't reach the pinned copy, and --check stays clean
        (self.w / "tools/private_paths.py").write_text("# weakened\n")
        self.assertEqual(self.install().returncode, 0)
        self.assertNotEqual(pinned.read_text(), "# weakened\n")
        # a commit on main makes the pinned copy stale until make hooks
        for h in ("pre-commit", "commit-msg"):     # (the commit tests aren't in this repository)
            (self.hooks / h).unlink()
        r = self.git("commit", "-q", "-am", "weaken")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.install("--check")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("is not main's tools/private_paths.py", r.stdout)
        self.assertEqual(self.install().returncode, 0)
        self.assertEqual(self.install("--check").returncode, 0)

    def test_commit_hooks_run_the_pinned_copy(self):
        """N3: a checked-out tools/hooks/commit-msg (a pull request's) never runs: the stubs run main's pinned copy"""
        self.assertEqual(self.install().returncode, 0)
        marker = self.tmp / "ran"
        for h in ("pre-commit", "commit-msg"):
            (self.w / "tools/hooks" / h).write_text("#!/bin/sh\ntouch '%s'\nexit 0\n" % marker)
            self.assertIn("walnut-guard/tools/hooks/" + h, (self.hooks / h).read_text())
        (self.w / "docs").mkdir()
        (self.w / "docs/a.md").write_text("x\n")
        self.git("add", "docs/a.md")
        self.git("commit", "-q", "-m", "a change")
        self.assertFalse(marker.exists(), "the checkout's commit hook ran")

    def test_walnut_private_gets_its_own_guard(self):
        """M2: in the maintainer's clone walnut-private's git dir gets a pre-push that refuses all but the private
        repositories"""
        priv = self.tmp / "walnut-private"
        self.git("init", "-q", "--bare", str(priv), top=False)
        env = dict(self.env, WALNUT_PRIVATE_GIT=str(priv))
        r = self.install("--test", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("--private-repo", (priv / "hooks/pre-push").read_text())
        self.assertEqual(self.install("--check", "--test", env=env).returncode, 0)
        (self.w / "tools/x.local.txt").write_text("private\n")
        pg = ["--git-dir=%s" % priv, "--work-tree=%s" % self.w]
        self.git(*pg, "add", "-f", "tools/x.local.txt", top=False, env=env)
        self.git(*pg, "commit", "-q", "-m", "private", top=False, env=env)
        bare = self.tmp / "b.git"
        self.git("init", "-q", "--bare", str(bare), top=False)
        r = self.git(*pg, "push", str(bare), "HEAD:refs/heads/x", top=False, env=env)
        self.assertNotEqual(r.returncode, 0, r.stderr)
        self.assertIn("walnut-private (the private files) goes only to", r.stderr)
        self.assertEqual(self.git("-C", str(bare), "for-each-ref", top=False).stdout, "")
        hook = str(self.pinned / "tools/hooks/pre_push.py")
        for url, rc in (("git@github.com:nanobyte-dev/walnut-linux-private.git", 0), ("git@git.tibich.com:chibicitiberiu/ps3-linux", 0),
                        ("git@github.com:nanobyte-dev/walnut-linux.git", 1), ("gh:nanobyte-dev/walnut-linux-private", 1),
                        ("git@github.com:someone/walnut-linux.git", 1)):
            r = subprocess.run(["python3", "-I", hook, "--private-repo", "x", url], input="", capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, rc, url)
        # --check notices a missing walnut-private hook
        (priv / "hooks/pre-push").unlink()
        self.assertEqual(self.install("--check", "--test", env=env).returncode, 1)

    def private_setup(self):
        priv = self.tmp / "walnut-private"
        self.git("init", "-q", "--bare", str(priv), top=False)
        return priv, dict(self.env, WALNUT_PRIVATE_GIT=str(priv))

    def test_writes_the_private_setup(self):
        """L5: make hooks writes main's exclude lines and walnut-private's whitelist and attributes, then leaves them
        byte for byte alone; --check finds what is missing and writes nothing"""
        pr = load("private_repo", REPO / "tools/private_repo.py")
        priv, env = self.private_setup()
        main_ex = self.w / ".git/info/exclude"
        main_ex.write_text("# mine\nbuild-local/")      # the user's own line, no newline at the end
        r = self.install("--check", "--test", env=env)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("lacks walnut-private's paths", r.stdout)
        self.assertEqual(main_ex.read_text(), "# mine\nbuild-local/")
        r = self.install("--test", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(main_ex.read_text().startswith("# mine\nbuild-local/\n"))
        self.assertEqual(pr.rules(main_ex), ["build-local/", *pr.MAIN_EXCLUDE])
        self.assertEqual(pr.rules(priv / "info/exclude"), list(pr.PRIVATE_EXCLUDE))
        self.assertEqual(pr.rules(priv / "info/attributes"), list(pr.PRIVATE_ATTRIBUTES))
        files = [main_ex, priv / "info/exclude", priv / "info/attributes"]
        before = [f.read_bytes() for f in files]
        r = self.install("--test", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([f.read_bytes() for f in files], before)
        self.assertEqual(self.install("--check", "--test", env=env).returncode, 0)
        # main's git no longer sees a private file; a line lost later is appended again, alone
        (self.w / "gamedb/games/g/rating/raw").mkdir(parents=True)
        (self.w / "gamedb/games/g/rating/raw/log.txt").write_text("x\n")
        self.assertEqual(self.git("status", "--porcelain", "--", "gamedb").stdout, "")
        main_ex.write_text(main_ex.read_text().replace("tools/*.local.txt\n", ""))
        r = self.install("--test", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(pr.rules(main_ex)), sorted(["build-local/", *pr.MAIN_EXCLUDE]))

    def test_leaves_a_different_whitelist_alone(self):
        pr = load("private_repo", REPO / "tools/private_repo.py")
        priv, env = self.private_setup()
        (priv / "info").mkdir(exist_ok=True)
        (priv / "info/exclude").write_text("*\n!gamedb/\n")
        (priv / "info/attributes").write_text("* filter=lfs\n")
        r = self.install("--test", env=env)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("is not walnut-private's whitelist (left alone", r.stdout)
        self.assertIn("is not walnut-private's attributes (left alone", r.stdout)
        self.assertIn(pr.PRIVATE_EXCLUDE[-1], r.stdout)
        self.assertEqual((priv / "info/exclude").read_text(), "*\n!gamedb/\n")
        self.assertEqual((priv / "info/attributes").read_text(), "* filter=lfs\n")
        self.assertEqual(self.install("--check", "--test", env=env).returncode, 1)

    def test_warns_about_a_list_walnut_private_doesnt_track(self):
        """L3: main's .gitignore hides a new tools/*.local.txt from walnut-private: make hooks names it (no failure)"""
        priv, env = self.private_setup()
        for f in ("kept.local.txt", "new.local.txt"):
            (self.w / "tools" / f).write_text("private\n")
        pg = ["--git-dir=%s" % priv, "--work-tree=%s" % self.w]
        self.git(*pg, "add", "-f", "tools/kept.local.txt", top=False, env=env)
        r = self.install("--test", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("!! tools/new.local.txt is not in walnut-private", r.stdout)
        self.assertNotIn("kept.local.txt", r.stdout)
        self.assertNotIn("private\n", r.stdout)
        r = self.install("--check", "--test", env=env)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("tools/new.local.txt", r.stdout)

    def test_test_switches_need_the_test_flag(self):
        """L8: make hooks and setup ignore WALNUT_PRIVATE_GIT and WALNUT_CONTRIBUTOR_MODE unless given --test, and
        never take main's own git dir for walnut-private"""
        git_dir = self.w / ".git"
        attrs, pre_push = git_dir / "info/attributes", self.hooks / "pre-push"
        self.assertEqual(self.install().returncode, 0)
        before = (attrs.read_bytes() if attrs.exists() else None, pre_push.read_bytes(),
                  (git_dir / "info/exclude").read_bytes())
        stale = dict(self.env, WALNUT_PRIVATE_GIT=str(git_dir))       # a stale export naming main's .git
        r = self.install(env=stale)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("WALNUT_PRIVATE_GIT is ignored", r.stderr)
        r = subprocess.run(["python3", "-I", "tools/private_repo.py", "setup"], cwd=self.w, capture_output=True,
                           text=True, env=stale)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # with --test the switch counts, but main's own git dir is refused before anything is written
        r = self.install("--test", env=stale)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("main's own git dir", r.stderr)
        r = subprocess.run(["python3", "-I", "tools/private_repo.py", "setup", "--test"], cwd=self.w,
                           capture_output=True, text=True, env=stale)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        after = (attrs.read_bytes() if attrs.exists() else None, pre_push.read_bytes(),
                 (git_dir / "info/exclude").read_bytes())
        self.assertEqual(after, before, "main's attributes, exclude or pre-push changed")
        self.assertIn(b"walnut-guard/tools/hooks/pre_push.py", pre_push.read_bytes())
        # a real walnut-private beside the git dir, its setup not done: contributor mode doesn't hide that
        priv = git_dir / "walnut-private"
        self.git("init", "-q", "--bare", str(priv), top=False)
        contrib = dict(self.env, WALNUT_CONTRIBUTOR_MODE="1")
        r = self.install("--check", env=contrib)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("is not walnut-private's guard", r.stdout)
        r = subprocess.run(["python3", "-I", "tools/private_repo.py", "setup", "--check"], cwd=self.w,
                           capture_output=True, text=True, env=contrib)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("lacks walnut-private's paths", r.stdout)
        self.assertEqual(self.install("--check", "--test", env=contrib).returncode, 0)   # --test: it counts

    def test_no_private_setup_in_a_contributor_clone(self):
        r = self.install()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("walnut-private", r.stdout)
        self.assertNotIn("walnut-private", (self.w / ".git/info/exclude").read_text())


if __name__ == "__main__":
    unittest.main()

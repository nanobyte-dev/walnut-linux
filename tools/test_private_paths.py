#!/usr/bin/env python3
"""tools/private_paths.py (the one list of private paths), the commit check's use of it (maintainer mode too), and
tools/public-scan.py --range (python3 -I tools/test_private_paths.py). Fixtures are made at run time in temporary
directories; no real private list is read."""
import importlib.util
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "WALNUT_"))}
ENV.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@example.invalid", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
FILTER_REPO = shutil.which("git-filter-repo") or os.path.expanduser("~/.local/bin/git-filter-repo")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pp = load("private_paths", HERE / "private_paths.py")
NAMES = ["quake-data-x", "doom-wad"]
SAMPLE = [
    "tools/public-replace.local.txt", "x/y.local.txt", "x/y.local.txt/z", "tools/a.local.txt.example",
    "packages/licensed/a/b", "packages/licensed", "packages/licensedx/a", "gamedb/games/g/licensed/p/f",
    "gamedb/engines/e/licensed/p/debian/control", "gamedb/games/g/x/licensed/p", "gamedb/games/g/licensed",
    "gamedb/games/g/rating/sessions/s/raw/log.xz", "gamedb/raw/x", "gamedb/rawx/y", "docs/gamedb/raw/x",
    "packages/games/doom-wad/debian/control", "packages/a/b/doom-wad/x", "packages/a/b/c/doom-wad/x",
    "packages/doom-wad/x", "packages/games/doom-wadx/y", "README.md", "gamedb/games/g/page.md",
    "private/review.md", "private/audit/2026/x.md", "docs/private/x.md", "privatex/y", "src/lib/private.h",
]


class Rules(unittest.TestCase):
    def test_filter_repo_args(self):
        self.assertEqual(pp.filter_repo_args(["n1"]), [
            "--path-glob", "*.local.txt", "--path", "packages/licensed/", "--path-glob", "gamedb/*/*/licensed/*",
            "--path-regex", "^gamedb/(.+/)?raw/", "--path", "private/", "--path-glob", "packages/*/n1/*", "--path-glob", "packages/*/*/n1/*"])

    def test_dropped_agrees_with_git_filter_repo(self):
        """the sample paths through git filter-repo itself: what it drops is exactly what dropped() names"""
        if not os.path.exists(FILTER_REPO):
            self.skipTest("no git-filter-repo")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            subprocess.run(["git", "init", "-q", "-b", "main", tmp], check=True, env=ENV)
            for p in SAMPLE:
                if any(q.startswith(p + "/") for q in SAMPLE):
                    continue    # a file can't also be a directory
                (d / p).parent.mkdir(parents=True, exist_ok=True)
                (d / p).write_text(p + "\n")
            subprocess.run(["git", "-C", tmp, "add", "-A"], check=True, env=ENV)
            subprocess.run(["git", "-C", tmp, "commit", "-qm", "c"], check=True, env=ENV)
            before = set(subprocess.run(["git", "-C", tmp, "ls-files"], capture_output=True, text=True, env=ENV).stdout.split())
            # run as installed (its own #! interpreter): a distribution's git-filter-repo imports its module from
            # that Python, not from the one running this test (CI's setup-python)
            r = subprocess.run([FILTER_REPO, "--quiet", "--force", "--invert-paths", *pp.filter_repo_args(NAMES)],
                               cwd=tmp, env=ENV, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, "git filter-repo failed: " + r.stderr[-2000:])
            after = set(subprocess.run(["git", "-C", tmp, "ls-files"], capture_output=True, text=True, env=ENV).stdout.split())
            self.assertEqual(before - after, {p for p in before if pp.dropped(p, NAMES)})
            self.assertTrue(before - after)

    def test_setup_lists_agree_with_the_drops(self):
        """tools/private_repo.py's MAIN_EXCLUDE and PRIVATE_EXCLUDE (what make hooks writes) on the sample paths,
        through git's own ignore rules: what main's exclude hides is dropped (never public), walnut-private's
        whitelist takes exactly that, and every fixed drop rule hides something"""
        pr = load("private_repo", HERE / "private_repo.py")
        sample = SAMPLE + ["packages/licensed/p/debian/control", "tools/x.local.txt", "gamedb/engines/e/licensed/p/a"]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            subprocess.run(["git", "init", "-q", "-b", "main", tmp], check=True, env=ENV)
            files = [p for p in sample if not any(q.startswith(p + "/") for q in sample)]
            for p in files:
                (d / p).parent.mkdir(parents=True, exist_ok=True)
                (d / p).write_text(p + "\n")
            (d / "main.txt").write_text("\n".join(pr.MAIN_EXCLUDE) + "\n")
            (d / "private.txt").write_text("\n".join(pr.PRIVATE_EXCLUDE) + "\n")

            def ls(*a):
                out = subprocess.run(["git", "-C", tmp, "ls-files", "-z", "-o", *a], capture_output=True, text=True,
                                     check=True, env=ENV).stdout
                return set(out.split("\0")) & set(files)
            hidden = ls("-i", "--exclude-from=" + str(d / "main.txt"))
            taken = ls("--exclude-from=" + str(d / "private.txt"))
        self.assertTrue(hidden)
        self.assertEqual({p for p in hidden if not pp.dropped(p, [])}, set())
        self.assertEqual(taken, hidden)
        for opt, val in pp.DROP_FIXED:
            self.assertTrue([p for p in hidden if pp._fr_match(opt, val, p)], "nothing hidden for %s %s" % (opt, val))
        self.assertEqual(pr.PRIVATE_ATTRIBUTES, ("* -filter -diff -merge -text",))

    def test_refusals(self):
        self.assertEqual(pp.refusal("backups/nor.bin"), pp.MSG_PRIVATE_DIR)
        self.assertEqual(pp.refusal("a/b/firmware/x"), pp.MSG_PRIVATE_DIR)
        self.assertEqual(pp.refusal("x/.local/y"), pp.MSG_PRIVATE_DIR)
        self.assertEqual(pp.refusal("tools/x.local.txt"), pp.MSG_LOCAL)
        self.assertIsNone(pp.refusal("config.local.mk.example"))
        self.assertEqual(pp.refusal("disk.IMG"), pp.MSG_DUMP)
        self.assertIsNone(pp.refusal("docs/backupsx/a.md"))
        self.assertEqual(pp.refusal("private/audits/2026-12/x.md"), pp.MSG_PRIVATE_TOP)
        self.assertIsNone(pp.refusal("docs/private/x.md"))
        self.assertIsNone(pp.refusal("privatex/y"))
        self.assertTrue(pp.dropped("private/a/b.md", []))
        self.assertFalse(pp.dropped("src/private/a.h", []))

    def test_reason(self):
        self.assertIn("walnut-private", pp.reason("gamedb/games/g/rating/sessions/s/raw/a", NAMES))
        self.assertIsNotNone(pp.reason("x/doom-wad/maps/e1.dat", NAMES))
        self.assertIsNotNone(pp.reason("x/Game-Data/a.PK3", NAMES))
        self.assertIsNotNone(pp.reason("games/DOOM2.WAD", NAMES))
        self.assertIsNone(pp.reason("games/DOOM2.WAD", NAMES, data_allow={"games/DOOM2.WAD"}))
        self.assertIsNotNone(pp.reason("src/sdk/libfoo.a", NAMES, globs=["*/sdk/*"]))
        self.assertIsNone(pp.reason("docs/README.md", NAMES, globs=["*/sdk/*"]))

    def test_reason_beyond_the_drops(self):
        """L8: the hook's and CI's rules also catch the drops in another case, and gamedb/**/licensed/ at any depth"""
        for p in ("gamedb/games/g/rating/sessions/s/RAW/x", "gamedb/games/g/Licensed/p/f", "tools/X.LOCAL.txt",
                  "PRIVATE/review.md", "gamedb/g/licensed/p/f", "Backups/nor"):
            self.assertIsNotNone(pp.reason(p, NAMES), p)
        self.assertIsNone(pp.reason("docs/licensed.md", NAMES))

    def test_lfs_pointer_parser(self):
        """M1: every version line git-lfs accepts, white space around the pointer, nothing else"""
        nor = load("nor_fingerprint", HERE / "nor_fingerprint.py")
        oid = "ab" * 32
        for v in ("https://git-lfs.github.com/spec/v1", "https://hawser.github.com/spec/v1", "http://git-media.io/v/2"):
            self.assertEqual(nor.lfs_oid(("\n version %s\noid sha256:%s\nsize 3\n" % (v, oid)).encode()), oid, v)
        self.assertIsNone(nor.lfs_oid(("version https://example.com/v1\noid sha256:%s\nsize 3\n" % oid).encode()))
        self.assertIsNone(nor.lfs_oid(b"hello"))
        self.assertEqual(nor.lfs_oids_loose(("see oid sha256:%s here" % oid).encode()), [oid])

    def test_export_ignores_the_game_data_allow_list(self):
        """L5: the export's path check reads no allow list (an uncommitted line must not weaken it)"""
        if not os.path.exists(FILTER_REPO):
            self.skipTest("no git-filter-repo")
        with tempfile.TemporaryDirectory() as tmp:
            src, out = os.path.join(tmp, "src"), os.path.join(tmp, "out")
            os.makedirs(os.path.join(src, "tools", "commit_tests", "checks"))
            subprocess.run(["git", "init", "-q", "-b", "main", src], check=True, env=ENV)
            for f in ("public-export.sh", "private_paths.py", "licensed.py", "licensed-files.txt", "public-scan.py",
                      "nor_fingerprint.py", "game_data.py", "public-scan-allow.txt", "private_repo.py"):
                shutil.copy(HERE / f, os.path.join(src, "tools", f))
            shutil.copy(HERE / "commit_tests" / "checks" / "private.py", os.path.join(src, "tools", "commit_tests", "checks"))
            Path(src, "tools", "public-strip-blobs.txt").write_text("")
            Path(src, "tools", "public-replace.local.txt").write_text("literal:NOT-IN-THIS-REPO\n")
            Path(src, "games").mkdir()
            Path(src, "games", "own.wad").write_text("x\n")
            Path(src, "tools", "game-data-allow.txt").write_text("games/own.wad\n")
            subprocess.run(["git", "-C", src, "add", "-A"], check=True, env=ENV)
            subprocess.run(["git", "-C", src, "commit", "-qm", "c"], check=True, env=ENV)
            env = dict(ENV, PATH=os.path.dirname(FILTER_REPO) + ":" + os.environ["PATH"])
            r = subprocess.run(["bash", os.path.join(src, "tools", "public-export.sh"), out], env=env, cwd=src,
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn("games/own.wad", r.stdout)

    def test_export_reads_names_unquoted(self):
        """N9: a name git would C-quote (a quote character) still meets the by-name refusals"""
        if not os.path.exists(FILTER_REPO):
            self.skipTest("no git-filter-repo")
        with tempfile.TemporaryDirectory() as tmp:
            src, out = os.path.join(tmp, "src"), os.path.join(tmp, "out")
            os.makedirs(os.path.join(src, "tools", "commit_tests", "checks"))
            subprocess.run(["git", "init", "-q", "-b", "main", src], check=True, env=ENV)
            for f in ("public-export.sh", "private_paths.py", "licensed.py", "licensed-files.txt", "public-scan.py",
                      "nor_fingerprint.py", "game_data.py", "public-scan-allow.txt", "private_repo.py"):
                shutil.copy(HERE / f, os.path.join(src, "tools", f))
            shutil.copy(HERE / "commit_tests" / "checks" / "private.py", os.path.join(src, "tools", "commit_tests", "checks"))
            Path(src, "tools", "public-strip-blobs.txt").write_text("")
            Path(src, "tools", "public-replace.local.txt").write_text("literal:NOT-IN-THIS-REPO\n")
            Path(src, "backups").mkdir()
            Path(src, "backups", 'we"ird.txt').write_text("x\n")
            subprocess.run(["git", "-C", src, "add", "-A"], check=True, env=ENV)
            subprocess.run(["git", "-C", src, "commit", "-qm", "c"], check=True, env=ENV)
            env = dict(ENV, PATH=os.path.dirname(FILTER_REPO) + ":" + os.environ["PATH"])
            r = subprocess.run(["bash", os.path.join(src, "tools", "public-export.sh"), out], env=env, cwd=src,
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn('backups/we"ird.txt', r.stdout)

    def test_check_cli(self):
        r = subprocess.run([sys.executable, "-I", str(HERE / "private_paths.py"), "check"], input="docs/a.md\nbackups/x\n",
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(r.stdout.split(":")[0], "backups/x")
        r = subprocess.run([sys.executable, "-I", str(HERE / "private_paths.py"), "check"], input="docs/a.md\n",
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with tempfile.TemporaryDirectory() as tmp:      # licensed.py can't read its list: fail closed
            (Path(tmp) / "tools").mkdir()
            (Path(tmp) / "tools/licensed-files.txt").write_text("/absolute\n")
            r = subprocess.run([sys.executable, "-I", str(HERE / "private_paths.py"), "check", "--repo", tmp],
                               input="docs/a.md\n", capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = subprocess.run([sys.executable, "-I", str(HERE / "private_paths.py"), "filter-repo-args"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


class CommitCheckModes(unittest.TestCase):
    """the commit check refuses walnut-private's paths staged in main, in every kind of clone"""

    def setUp(self):
        sys.path.insert(0, str(HERE / "commit_tests" / "tests"))
        import test_checks
        self.tc = test_checks
        self.r = test_checks.Scratch()
        self.priv = Path(tempfile.mkdtemp(prefix="walnut-private-"))
        subprocess.run(["git", "init", "-q", "--bare", str(self.priv)], check=True, env=ENV)
        self.saved = {k: os.environ.get(k) for k in ("WALNUT_PRIVATE_GIT", "WALNUT_CONTRIBUTOR_MODE")}

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.r.close()
        shutil.rmtree(self.priv, ignore_errors=True)

    def stage(self):
        for p in ("gamedb/games/g/rating/sessions/s/raw/log.txt", "gamedb/games/g/licensed/pkg/debian/control"):
            self.r.write(p, "x\n")
            self.r.add(p)

    def test_refused_in_every_clone(self):
        # after the switch: the maintainer's clone, one without walnut-private (a fresh clone, a linked
        # worktree) and a contributor's all refuse walnut-private's paths staged in main
        self.stage()
        for env in ({"WALNUT_PRIVATE_GIT": str(self.priv)}, {}, {"WALNUT_CONTRIBUTOR_MODE": "1"}):
            for k in ("WALNUT_PRIVATE_GIT", "WALNUT_CONTRIBUTOR_MODE"):
                os.environ.pop(k, None)
            os.environ.update(env)
            errs = [e for e in self.r.errors(["private"]) if "walnut-private's file" in e[3]]
            self.assertEqual(sorted(e[2] for e in errs), ["gamedb/games/g/licensed/pkg/debian/control",
                                                          "gamedb/games/g/rating/sessions/s/raw/log.txt"], env)

    def test_private_directory_refused_in_every_mode(self):
        self.r.write("private/reviews/r.md", "a review\n")
        self.r.add("private/reviews/r.md")
        for env in ({}, {"WALNUT_PRIVATE_GIT": str(self.priv)}):
            os.environ.pop("WALNUT_PRIVATE_GIT", None)
            os.environ.update(env)
            self.assertTrue([e for e in self.r.errors(["private"]) if "top-level private/" in e[3]], env)


class ScanRange(unittest.TestCase):
    def test_range_sees_only_the_range_and_every_commit_in_it(self):
        token = "pv" + "-" + secrets.token_hex(6)
        with tempfile.TemporaryDirectory() as tmp:
            def git(*a):
                return subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True, text=True, env=ENV).stdout
            git("init", "-q", "-b", "main")
            Path(tmp, "old.md").write_text("old %s\n" % token)
            git("add", "-A")
            git("commit", "-qm", "old")
            base = git("rev-parse", "HEAD").strip()
            Path(tmp, "old.md").write_text("old\n")
            git("commit", "-qam", "clean")
            mid = git("rev-parse", "HEAD").strip()
            Path(tmp, "a.md").write_text("new %s\n" % token)
            git("add", "-A")
            git("commit", "-qm", "add")
            Path(tmp, "a.md").write_text("new\n")
            git("commit", "-qam", "remove")
            lst = Path(tmp, "list.txt")
            lst.write_text("regex:%s\n" % token)

            def scan(*rng):
                return subprocess.run([sys.executable, "-I", str(HERE / "public-scan.py"), tmp, "--replace", str(lst),
                                       "--fingerprint", os.devnull, "--enforce", "--range", *rng],
                                      capture_output=True, text=True, env=ENV)
            r = scan("main", "--not", base, mid)      # the commit that added and the one that removed it
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("a.md: matches a private pattern", r.stdout)
            self.assertNotIn("old.md", r.stdout)
            self.assertNotIn(token, r.stdout + r.stderr)
            r = scan(mid, "--not", base)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # H2: a replacement that hides the text from git doesn't hide it from the scan (push sends the original)
            bad = git("rev-parse", "main~1").strip()
            git("replace", bad, mid)
            self.assertNotIn("a.md", git("ls-tree", "-r", "main~1"))     # plain git sees the replacement's tree
            r = scan("main", "--not", base, mid)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("a.md: matches a private pattern", r.stdout)


if __name__ == "__main__":
    unittest.main()

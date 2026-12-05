#!/usr/bin/env python3
"""test_release_infra.py: Part 0 of the release plan, on small throwaway repositories (never the real .git):
tools/deb-version.sh's rule for licensed packages (walnut-private), tools/licensed.py check and gen-workflows'
tier check giving the same verdict on the maintainer's clone and a contributor's, deb-prepare.sh's file list, and
the required check "submission: import, don't merge". A walnut-private here is a bare git dir in the temp tree
named by WALNUT_PRIVATE_GIT; the private paths are ignored by the clone's .git/info/exclude, as on the maintainer's."""
import importlib.util
import os
import re
import shutil
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIC = "gamedb/games/gm/licensed/lic"


def run(cmd, cwd, env=None, check=True):
    e = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    e.update(env or {})
    p = subprocess.run(cmd, cwd=cwd, env=e, capture_output=True, text=True)
    if check and p.returncode:
        raise AssertionError("%s: %s%s" % (cmd, p.stdout, p.stderr))
    return p


class Repo(unittest.TestCase):
    """a main repository with tooling, a free package and a licensed one; the licensed one's files are moved
    into walnut-private by switch()"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="relinfra-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.r = self.tmp / "repo"
        for f in ("pkg-dir.sh", "pkgconf.py", "private_repo.py", "deb-version.sh", "licensed.py"):
            (self.r / "tools").mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / "tools" / f, self.r / "tools" / f)
        for f in ("deb-prepare.sh", "deb-build.sh", "deb-chroot.sh"):
            (self.r / "tools" / f).write_text("# %s\n" % f)
        (self.r / "tools/licensed-files.txt").write_text("")
        (self.r / "build-containers").mkdir()
        (self.r / "build-containers/Dockerfile.deb").write_text("FROM x\n")
        self.put("packages/g/free/package.conf", "TYPE=native\n")
        self.put("packages/g/free/debian/control", "Source: free\nSection: games\n\nPackage: free\n")
        self.put("gamedb/games/gm/build.toml", '[[licensed]]\nname = "lic"\nbuilder = "source"\n')
        self.put(LIC + "/package.conf", "TYPE=native\n")
        self.put(LIC + "/debian/control", "Source: lic\nSection: local/games\n\nPackage: lic\nSection: local/games\n")
        self.put(LIC + "/data.sh", "echo 1\n")
        self.put("gamedb/games/gm/rating/sessions/s/raw/f", "raw\n")
        run(["git", "init", "-q", "-b", "main"], self.r)
        run(["git", "add", "-A"], self.r)
        run(["git", "commit", "-qm", "one"], self.r)
        self.priv = self.tmp / "priv"
        self.env = {"WALNUT_PRIVATE_GIT": str(self.priv)}
        self.private_dirs = ["gamedb/games/gm/licensed", "gamedb/games/gm/rating/sessions/s/raw"]

    def put(self, rel, text):
        p = self.r / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit(self, msg="c"):
        run(["git", "add", "-A"], self.r)
        run(["git", "commit", "-q", "--allow-empty", "-m", msg], self.r)

    def switch(self):
        """the private paths leave main (info/exclude, one commit removing them) and walnut-private takes them"""
        run(["git", "init", "-q", "--bare", str(self.priv)], self.tmp)
        run(["git", "--git-dir=%s" % self.priv, "config", "core.bare", "false"], self.tmp)
        (self.priv / "info").mkdir(exist_ok=True)
        ancestors = sorted({a for d in self.private_dirs for a in [d] + [str(x) for x in Path(d).parents] if a != "."})
        (self.priv / "info/exclude").write_text("*\n" + "".join("!%s/\n" % a for a in ancestors)
                                                + "".join("!%s/**\n" % d for d in self.private_dirs))
        (self.priv / "info/attributes").write_text("* -filter -diff -merge -text\n")
        with open(self.r / ".git/info/exclude", "a") as f:
            f.write("".join(d + "/\n" for d in self.private_dirs))
        run(["git", "rm", "-rq", "--cached"] + self.private_dirs, self.r)
        self.commit("licensed and raw leave main")
        self.pcommit("initial private")

    def pg(self, *a, check=True):
        return run(["git", "--git-dir=%s" % self.priv, "--work-tree=%s" % self.r] + list(a), self.r, check=check)

    def pcommit(self, msg="p"):
        self.pg("add", "-f", "--", *self.private_dirs)
        self.pg("commit", "-q", "--allow-empty", "-m", msg)

    def version(self, pkg, contributor=False):
        env = dict(self.env, WALNUT_CONTRIBUTOR_MODE="1") if contributor else dict(self.env)
        env.setdefault("WALNUT_OFFICIAL_VERSION", "1")    # the plain number; the ~local rule has its own tests
        return run(["tools/deb-version.sh", pkg], self.r, env).stdout.split("\n")[:3]


class DebVersion(Repo):
    def test_before_the_switch_a_licensed_package_counts_like_any(self):
        self.commit("two")
        self.assertEqual(self.version("lic")[0], "1")      # main's count up to the last commit that touched it

    def test_licensed_sum_and_stability(self):
        self.commit("two")                                     # main: 2 commits
        self.switch()                                          # main: 3, walnut-private: 1
        n0 = int(self.version("lic")[0])
        # main's part: the last commit touching the package or the tooling (the switch, commit 3); walnut-private's: 1
        self.assertEqual(n0, 4)
        # another private path (a session import) must not move this package's version
        self.put("gamedb/games/gm/rating/sessions/s/raw/g", "more\n")
        self.pcommit("import")
        self.assertEqual(int(self.version("lic")[0]), n0)
        # a change to this package's sources does
        self.put(LIC + "/data.sh", "echo 2\n")
        self.assertTrue(self.version("lic")[0].startswith("%d~dev" % (n0 + 1)), "uncommitted: a dev build")
        self.pcommit("change lic")
        self.assertEqual(self.version("lic")[0], str(n0 + 2))     # walnut-private's count: the 1st commit, the import, this one
        # a change to the shared tooling does too (main's count)
        before = int(self.version("lic")[0])
        (self.r / "tools/deb-build.sh").write_text("# changed\n")
        self.commit("tooling")
        self.assertGreater(int(self.version("lic")[0]), before)

    def test_licensed_without_walnut_private_after_the_switch_stops(self):
        self.switch()
        for env in ({"WALNUT_CONTRIBUTOR_MODE": "1"}, {"WALNUT_PRIVATE_GIT": str(self.tmp / "nowhere")}):
            p = run(["tools/deb-version.sh", "lic"], self.r, dict(env, WALNUT_OFFICIAL_VERSION="1"), check=False)
            self.assertEqual(p.returncode, 2, p.stderr)
            self.assertEqual(p.stdout, "")
            self.assertIn("walnut-private was not found", p.stderr)
        run(["tools/deb-version.sh", "free"], self.r, {"WALNUT_CONTRIBUTOR_MODE": "1"})   # a free package is fine

    def test_main_count_includes_the_licensed_dir_before_the_switch(self):
        self.put(LIC + "/data.sh", "echo 3\n")
        self.commit("lic after the tooling")                  # main's count 2 touches lic
        self.commit("other")
        self.switch()
        self.assertEqual(self.version("lic")[0], "5")          # main's 4 (the switch commit touches lic) + walnut-private's 1

    def test_free_packages_never_look_at_walnut_private(self):
        self.commit("two")
        a = self.version("free")
        self.switch()
        self.pcommit("more")
        self.assertEqual(self.version("free"), a)
        self.assertEqual(self.version("free", contributor=True), a)

    def test_private_dirty_check(self):
        self.switch()
        self.assertNotIn("~dev", self.version("lic")[0])
        self.put(LIC + "/data.sh", "dirty\n")
        self.assertIn("~dev", self.version("lic")[0])
        self.put(LIC + "/new-file", "untracked in walnut-private\n")
        self.pg("checkout", "--", LIC + "/data.sh")
        self.assertIn("~dev", self.version("lic")[0])


def _vercmp():
    spec = importlib.util.spec_from_file_location("walnut_repo", ROOT / "apt-repo" / "walnut-repo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.vercmp    # dpkg --compare-versions, in Python (dpkg is not installed on every host)


class LocalSuffix(Repo):
    """a clean build outside CI of a free package is N~local (below the official N, which replaces it); CI, a
    licensed package and a BUILD=xcc package (tools/prebuilt-upload.sh) get the plain N; a dirty tree is ~dev"""

    def setUp(self):
        super().setUp()
        self.put("packages/g/big/package.conf", "TYPE=native\nBUILD=xcc\n")
        self.put("packages/g/big/debian/control", "Source: big\nSection: games\n\nPackage: big\n")
        self.put("packages/g/linux/package.conf", "TYPE=native\n")
        self.put("packages/g/linux/debian/control", "Source: linux\nSection: kernel\n\nPackage: linux\n")
        self.commit("big and linux")

    def n(self, pkg, **env):
        # run() starts from os.environ: blank the switches (on a runner GITHUB_ACTIONS=true is set), then apply env
        e = dict(self.env, GITHUB_ACTIONS="", WALNUT_OFFICIAL_VERSION="")
        e.update(env)
        return run(["tools/deb-version.sh", pkg], self.r, e).stdout.split("\n")[0]

    def test_clean_local_build_is_tilde_local(self):
        plain = self.n("free", WALNUT_OFFICIAL_VERSION="1")
        self.assertRegex(plain, r"^\d+$")
        self.assertEqual(self.n("free"), plain + "~local")
        self.assertEqual(self.n("free", GITHUB_ACTIONS="false"), plain + "~local")

    def test_ci_and_the_official_switch_give_the_plain_number(self):
        plain = self.n("free", WALNUT_OFFICIAL_VERSION="1")
        self.assertEqual(self.n("free", GITHUB_ACTIONS="true"), plain)
        self.assertEqual(self.n("free", WALNUT_OFFICIAL_VERSION="0"), plain + "~local")   # only "1" asks for it

    def test_dirty_tree_is_dev_not_local(self):
        self.put("packages/g/free/debian/control", "Source: free\nSection: games\n\nPackage: free\n# x\n")
        self.assertRegex(self.n("free"), r"^\d+~dev\d{14}$")
        self.assertRegex(self.n("free", GITHUB_ACTIONS="true"), r"^\d+~dev\d{14}$")

    def test_licensed_and_prebuilt_packages_are_exempt(self):
        for pkg in ("lic", "big"):
            self.assertRegex(self.n(pkg), r"^\d+$", pkg)
        self.switch()
        self.assertRegex(self.n("lic"), r"^\d+$")

    def test_a_package_under_packages_licensed_is_licensed(self):
        # licensed like gamedb's licensed/ (exempt from ~local, counted with walnut-private), not a free package
        self.put("packages/licensed/pl/package.conf", "TYPE=native\n")
        self.put("packages/licensed/pl/debian/control", "Source: pl\nSection: local/games\n\nPackage: pl\n")
        self.commit("pl")
        self.assertRegex(self.n("pl"), r"^\d+$")
        self.assertRegex(self.n("free"), r"^\d+~local$")

    def test_the_kernel_is_exempt(self):
        # its ABI name carries the number (deb-prepare.sh): a .local kernel would be another package, installed next to
        # the official one of the same N and listed above it by ps3-update-kboot; a local kernel is the plain N
        plain = self.n("linux", WALNUT_OFFICIAL_VERSION="1")
        self.assertRegex(plain, r"^\d+$")
        self.assertEqual(self.n("linux"), plain)
        self.put("packages/g/linux/debian/control", "Source: linux\nSection: kernel\n\nPackage: linux\n# x\n")
        self.assertRegex(self.n("linux"), r"^\d+~dev\d{14}$")                 # a dirty tree is still a test build

    def test_variant_stays_dev(self):
        self.assertRegex(self.n("linux", LINUX_VARIANT="lockdep"), r"^\d+~dev\d{14}$")
        self.assertRegex(self.n("linux", LINUX_VARIANT="lockdep", GITHUB_ACTIONS="true"), r"^\d+~dev\d{14}$")
        self.assertRegex(self.n("free", LINUX_VARIANT="lockdep"), r"^\d+~local$")   # only the linux package has a variant

    def test_local_sorts_below_the_official_version_and_above_the_previous_one(self):
        vercmp = _vercmp()
        n = int(self.n("free", WALNUT_OFFICIAL_VERSION="1"))
        local, plain = "1.0+ps3.%d~local" % n, "1.0+ps3.%d" % n
        self.assertLess(vercmp(local, plain), 0)
        self.assertGreater(vercmp(local, "1.0+ps3.%d" % (n - 1)), 0)
        self.assertLess(vercmp("0.%d~local" % n, "0.%d" % n), 0)
        self.assertLess(vercmp(plain, "1.0+ps3.%d~dev20261201000000" % (n + 1)), 0)   # a dev build is above the release
        # the number the script prints, in its places
        self.assertEqual(vercmp("1.0+ps3.%s" % self.n("free"), local), 0)


class Modes(Repo):
    def check(self, contributor):
        env = dict(self.env, WALNUT_CONTRIBUTOR_MODE="1") if contributor else self.env
        p = run(["python3", "-I", "tools/licensed.py", "check"], self.r, env, check=False)
        return p.returncode, p.stdout, p.stderr

    def test_licensed_check_same_on_both_kinds_of_clone(self):
        self.switch()
        maint = self.check(False)
        self.assertEqual(maint[0], 0, maint)
        self.assertEqual(self.check(True), maint)             # files present but ignored: a contributor-mode run
        shutil.rmtree(self.r / "gamedb/games/gm/licensed")     # a real contributor clone has none of them
        self.assertEqual(self.check(True), maint)

    def test_licensed_check_still_finds_a_loose_licensed_dir(self):
        self.switch()
        with open(self.r / ".git/info/exclude", "w") as f:    # the exclude lines lost: the files show as loose
            f.write("")
        rc, out, err = self.check(True)
        self.assertEqual(rc, 1, err)
        self.assertIn("licensed directories present", err)

    def test_licensed_check_before_the_switch(self):
        self.assertEqual(self.check(False)[0], 0)

    def test_gen_workflows_tier_check(self):
        spec = importlib.util.spec_from_file_location("genwf", ROOT / "github-ci" / "gen-workflows.py")
        gw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gw)
        E = lambda tier: types.SimpleNamespace(dir=LIC, tier=tier)
        for dirs in ({}, {"lic": LIC}):
            gw.DIRS.clear()
            gw.DIRS.update(dirs)
            ok = gw.tier_errors([], {"lic"}, types.SimpleNamespace(entries={"lic": E("licensed")}))
            self.assertEqual(ok, [], dirs)
            bad = gw.tier_errors([], {"lic"}, types.SimpleNamespace(entries={"lic": E("trusted")}))
            self.assertEqual(len(bad), 1, dirs)               # the same verdict with and without the directory
            bad = gw.tier_errors([], set(), types.SimpleNamespace(entries={"lic": E("licensed")}))
            self.assertEqual(len(bad), 1, dirs)
        gw.DIRS.clear()


class Prepare(Repo):
    PIPE = ("python3 -I tools/private_repo.py ls-files -o -z -- \"$PD\" | "
            "while IFS= read -r -d '' f; do printf '%s\\0' \"${f#\"$PD\"/}\"; done | (cd \"$PD\" && xargs -0 cp -P --parents -t \"$OUT\" --)")

    def test_deb_prepare_uses_the_shared_listing(self):
        text = (ROOT / "tools/deb-prepare.sh").read_text()
        self.assertIn("private_repo.py ls-files", text)
        self.assertNotIn('git -C "$PD" ls-files', text)
        m = re.search(r"python3 -I tools/private_repo.py ls-files[^\n]*\n(?:\t\t[^\n]*\n)+", text)
        self.assertTrue(m)
        self.assertEqual(re.sub(r"\s+", " ", m.group(0).replace("\\0", "")).count("xargs -0 cp -P --parents"), 1)

    def test_symlinks_and_dash_names(self):
        text = (ROOT / "tools/deb-prepare.sh").read_text()
        self.assertIn('xargs -0 cp -P --parents -t "$top/$T" --)', text)
        self.assertEqual(self.PIPE.count("cp -P --parents"), 1)
        self.put("packages/g/free/-L", "dash\n")
        (self.r / "secret").write_text("S3CRET\n")
        os.symlink("../../../secret", self.r / "packages/g/free/link")
        run(["git", "add", "-Af"], self.r)
        run(["git", "commit", "-qm", "link"], self.r)
        out = self.tmp / "o"
        out.mkdir()
        run(["bash", "-c", "set -e; " + self.PIPE], self.r, dict(PD="packages/g/free", OUT=str(out)))
        self.assertTrue((out / "link").is_symlink())            # copied as a link, not read through
        self.assertTrue((out / "-L").is_file())

    def listing(self, contributor):
        out = self.tmp / ("out-c" if contributor else "out-m")
        out.mkdir()
        env = dict(self.env, PD=LIC, OUT=str(out))
        if contributor:
            env["WALNUT_CONTRIBUTOR_MODE"] = "1"
        run(["bash", "-c", "set -e; " + self.PIPE], self.r, env, check=not contributor)   # no files: cp has no operand
        return sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())

    def test_licensed_files_come_from_walnut_private(self):
        self.switch()
        self.put(LIC + "/untracked.txt", "new, in walnut-private's others\n")
        files = self.listing(False)
        self.assertEqual(files, ["data.sh", "debian/control", "package.conf", "untracked.txt"])
        self.assertEqual(self.listing(True), [])               # a contributor clone has none


class SubmissionGuard(Repo):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("genwf", ROOT / "github-ci" / "gen-workflows.py")
        cls.gw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gw)
        spec = importlib.util.spec_from_file_location("pp", ROOT / "tools" / "private_paths.py")
        cls.pp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.pp)
        cls.names = cls.gw.guard_names()    # the real licensed names, as the generator writes them into the guard

    def guard_script(self, names=None):
        text = self.gw.submission_guard(self.names if names is None else names)
        self.assertIn("pull_request:", text)
        self.assertNotIn("pull_request_target", text.replace("never pull_request_target", ""))
        self.assertNotIn("secrets", text.replace("no secrets", ""))
        self.assertIn("name: \"submission: import, don't merge\"", text)
        m = re.search(r"run: \|\n((?:          .*\n)+)", text)
        return "\n".join(ln[10:] for ln in m.group(1).splitlines()) + "\n"

    def pr(self, files, names=None):
        run(["git", "checkout", "-q", "-B", "pr", "main"], self.r)
        for rel in files:
            self.put(rel, "x\n")
        run(["git", "add", "-Af"], self.r)
        run(["git", "commit", "-qm", "pr"], self.r)
        run(["git", "checkout", "-q", "-B", "m", "main"], self.r)
        run(["git", "merge", "-q", "--no-ff", "pr", "-m", "merge"], self.r)
        p = run(["bash", "-c", self.guard_script(names)], self.r, {"RUNNER_TEMP": str(self.tmp)}, check=False)
        run(["git", "checkout", "-q", "main"], self.r)
        return p

    def test_guard(self):
        self.assertEqual(self.pr(["docs/a.md", "gamedb/games/gm/rating/notes.md"]).returncode, 0)
        p = self.pr(["submissions/g/1/f"])
        self.assertEqual(p.returncode, 1)
        self.assertIn("submissions/g/1/f", p.stdout)
        self.assertEqual(self.pr(["gamedb/games/gm/rating/sessions/t/raw/x"]).returncode, 1)
        self.assertEqual(self.pr(["gamedb/raw/x"]).returncode, 1)
        for rel in ("tools/public-replace.local.txt", "private/audit.md", "gamedb/games/gm/licensed/lic/x",
                    "packages/licensed/p/x", "packages/games/%s/debian/control" % self.names[0]):
            self.assertEqual(self.pr([rel]).returncode, 1, rel)

    def test_guard_agrees_with_private_paths(self):
        """the guard refuses exactly what tools/private_paths.py calls private by where it is, with the real names"""
        self.assertTrue(self.names)
        rels = ["tools/x.local.txt", "a/b.local.txt", "a/B.LOCAL.TXT", "tools/y.local.txt/f", "a/c.LOCAL.txt/d/f",
                "a/b.local.txtx/f", "packages/licensed/p/f", "gamedb/games/g/licensed/p/f",
                "gamedb/engines/e/licensed/p/f", "gamedb/games/g/x/licensed/f", "gamedb/games/g/rating/sessions/s/raw/f",
                "gamedb/raw/f", "private/a", "Private/a", "docs/private/a", "docs/ok.md", "gamedb/games/g/rating/notes.md",
                "tools/ok.py", "packages/licensedx/f"]
        for n in (self.names[0], self.names[-1]):
            rels += ["packages/games/%s/debian/control" % n, "packages/patched/x/%s/f" % n, "packages/a/b/c/%s/d/f" % n,
                     "packages/games/%s/debian/control" % n.upper(),
                     # near misses: right under packages/, a longer name either way, a file of that name, outside packages/
                     "packages/%s/f" % n, "packages/games/%sx/f" % n, "packages/games/x%s/f" % n, "packages/games/%s" % n,
                     "docs/%s/f" % n, "gamedb/games/%s/notes.md" % n]
        for rel in rels:
            want = (self.pp.reason(rel, self.names) or "").startswith("private by where it is")
            self.assertEqual(want, self.pr([rel]).returncode == 1, rel)

    def test_every_licensed_name_is_in_the_guard(self):
        # the generator reads the declared names (every clone has them); the maintainer's licensed directories add none
        spec = importlib.util.spec_from_file_location("lic", ROOT / "tools" / "licensed.py")
        lic = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lic)
        self.assertEqual(set(self.names), lic.names(ROOT))
        text = (ROOT / ".github/workflows/walnut-submission-guard.yml").read_text()
        for n in self.names:
            self.assertIn("^packages/.+/%s/\n" % n.replace(".", "\\.").replace("+", "\\+"), text, n)

    def test_names_are_literal(self):
        # . and + are the only ERE metacharacters a package name can have
        self.assertEqual(self.pr(["packages/g/a.b+c/f"], ["a.b+c"]).returncode, 1)
        self.assertEqual(self.pr(["packages/g/axbbc/f"], ["a.b+c"]).returncode, 0)

    def test_guard_fails_closed_when_git_diff_fails(self):
        # a one-commit history has no HEAD^1: the listing fails, and the check must fail with it
        p = run(["bash", "-c", self.guard_script()], self.r, {"RUNNER_TEMP": str(self.tmp)}, check=False)
        self.assertNotEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main()

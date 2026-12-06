#!/usr/bin/env python3
"""test_private.py: GameDB's tools on both kinds of clone (tools/private_repo.py): the maintainer's, where
walnut-private tracks the sessions' raw/ files and the main repository ignores them (after the switch) or tracks
them (before), and a contributor clone, which has none. Scratch repositories in a temp dir, never the real .git."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import check       # noqa: E402
import gitfiles    # noqa: E402
import schema      # noqa: E402
import submissions  # noqa: E402
import private_repo as private_repo_mod  # noqa: E402

SESSION = "gamedb/games/g/rating/sessions/s1"
ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(*a, cwd=None):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class Scratch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, ENV)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("WALNUT_CONTRIBUTOR_MODE", None)
        os.environ.pop("WALNUT_PRIVATE_GIT", None)
        self.top = Path(self.tmp.name) / "main"
        self.top.mkdir()
        git("init", "-q", cwd=self.top)
        (self.top / "gamedb/games/g").mkdir(parents=True)
        (self.top / "gamedb/games/g/index.md").write_text("x\n")
        git("add", "-A", cwd=self.top)
        git("commit", "-q", "-m", "init", cwd=self.top)
        self.priv = Path(self.tmp.name) / "priv.git"
        git("init", "-q", "--bare", str(self.priv))
        (self.priv / "info").mkdir(exist_ok=True)
        (self.priv / "info" / "exclude").write_text("*\n!*/\n!**/raw/**\n")
        git("--git-dir=%s" % self.priv, "--work-tree=%s" % self.top, "commit", "-q", "--allow-empty", "-m", "init")

    def switch(self):
        """the switch: main ignores the private paths"""
        (self.top / ".gitignore").write_text("gamedb/**/raw/\n*.swp\n")
        git("add", ".gitignore", cwd=self.top)
        git("commit", "-q", "-m", "ignore", cwd=self.top)

    def session(self):
        s = self.top / SESSION
        (s / "raw").mkdir(parents=True)
        (s / "result.toml").write_text("id = 's1'\n")
        (s / "raw" / "cmd.xz").write_bytes(b"raw")
        return s

    def track_raw(self):
        """walnut-private tracks the session's raw/ (main's .gitignore applies to it too, hence -f)"""
        git("--git-dir=%s" % self.priv, "--work-tree=%s" % self.top, "add", "-f", "--", SESSION + "/raw", cwd=self.top)
        git("--git-dir=%s" % self.priv, "--work-tree=%s" % self.top, "commit", "-q", "-m", "raw", cwd=self.top)

    def maintainer(self):
        return mock.patch.dict(os.environ, {"WALNUT_PRIVATE_GIT": str(self.priv)})

    def contributor(self):
        return mock.patch.dict(os.environ, {"WALNUT_CONTRIBUTOR_MODE": "1"})

    def main_files(self):
        return git("ls-files", cwd=self.top).split("\n")

    def priv_files(self):
        return git("--git-dir=%s" % self.priv, "ls-tree", "-r", "--name-only", "HEAD").split("\n")


class Accept(Scratch):
    def test_after_the_switch_raw_goes_to_walnut_private(self):
        self.switch()
        s = self.session()
        with self.maintainer():
            out = submissions.commit(s, "import s1")
        self.assertIn("walnut-private", out)
        self.assertIn(SESSION + "/result.toml", self.main_files())
        self.assertNotIn(SESSION + "/raw/cmd.xz", self.main_files())
        self.assertEqual(self.priv_files(), [SESSION + "/raw/cmd.xz"])
        self.assertEqual(git("status", "--porcelain", cwd=self.top), "")

    def test_a_changed_index_md_goes_in_the_same_commit(self):
        self.switch()
        s = self.session()
        index = self.top / "gamedb/games/g/index.md"
        other = self.top / "gamedb/games/g/notes.txt"
        other.write_text("unrelated\n")
        with self.maintainer():
            submissions.commit(s, "unchanged index", with_paths=[index])
        self.assertEqual(git("show", "--stat", "--format=", "HEAD", cwd=self.top).count("index.md"), 0)
        index.write_text("published\n")
        s2 = self.top / "gamedb/games/g/rating/sessions/s2"
        s2.mkdir(parents=True)
        (s2 / "result.toml").write_text("id = 's2'\n")
        with self.maintainer():
            submissions.commit(s2, "with index", with_paths=[index])
        files = git("show", "--name-only", "--format=", "HEAD", cwd=self.top).split("\n")
        self.assertEqual(sorted(files), ["gamedb/games/g/index.md", "gamedb/games/g/rating/sessions/s2/result.toml"])
        self.assertIn("?? gamedb/games/g/notes.txt", git("status", "--porcelain", cwd=self.top))   # nothing else swept in

    def test_contributor_clone_refuses_and_commits_nothing(self):
        self.switch()
        s = self.session()
        before = git("rev-parse", "HEAD", cwd=self.top)
        with self.contributor(), self.assertRaises(SystemExit) as e:
            submissions.commit(s, "import s1")
        self.assertIn("contributor clone", str(e.exception))
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.top), before)
        self.assertEqual(git("--git-dir=%s" % self.priv, "ls-tree", "-r", "HEAD").strip(), "")

    def old_session(self):
        """main tracks an earlier session's raw/: before the switch"""
        o = self.top / "gamedb/games/g/rating/sessions/s0/raw"
        o.mkdir(parents=True)
        (o / "cmd.xz").write_bytes(b"old")
        git("add", "-A", cwd=self.top)
        git("commit", "-q", "-m", "old", cwd=self.top)

    def test_before_the_switch_main_commits_everything(self):
        self.old_session()
        s = self.session()
        for mode in (self.maintainer(), self.contributor()):
            with mode:
                self.assertTrue(submissions.raw_is_private(self.top, SESSION) is False)
        with self.maintainer():
            out = submissions.commit(s, "import s1")
        self.assertNotIn("walnut-private", out)
        self.assertIn(SESSION + "/raw/cmd.xz", self.main_files())
        self.assertEqual(git("--git-dir=%s" % self.priv, "ls-tree", "-r", "HEAD").strip(), "")

    def test_a_clone_without_walnut_private_after_the_switch_refuses(self):
        # M2: main tracks no raw/ and there is no walnut-private (a fresh maintainer clone): not into main
        s = self.session()
        before = git("rev-parse", "HEAD", cwd=self.top)
        with self.contributor(), self.assertRaises(SystemExit) as e:
            submissions.commit(s, "import s1")
        self.assertIn("neither ignores", str(e.exception))
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.top), before)
        self.assertNotIn(SESSION + "/raw/cmd.xz", self.main_files())

    def test_maintainer_without_main_ignore_lines_refuses(self):
        # L7: walnut-private is here but main's ignore lines are lost: raw/ must not be staged into main
        s = self.session()
        with self.maintainer(), self.assertRaises(SystemExit) as e:
            submissions.commit(s, "import s1")
        self.assertIn("ignore lines", str(e.exception))
        self.assertEqual(git("diff", "--cached", "--name-only", cwd=self.top), "")

    def test_walnut_private_is_committed_before_main(self):
        # L7: if the private commit fails, main has no commit without its raw/
        self.switch()
        s = self.session()
        before = git("rev-parse", "HEAD", cwd=self.top)
        with self.maintainer(), mock.patch.dict(os.environ, {"GIT_AUTHOR_NAME": "", "GIT_COMMITTER_NAME": ""}), \
                mock.patch.object(private_repo_mod, "private_git_cmd", lambda t: ["git", "-c", "user.useConfigOnly=true",
                                  "-c", "user.name=", "--git-dir=%s" % self.priv, "--work-tree=%s" % t]):
            with self.assertRaises(subprocess.CalledProcessError):
                submissions.commit(s, "import s1")
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.top), before)

    def test_a_session_without_raw_needs_no_walnut_private(self):
        self.switch()
        s = self.session()
        for f in (s / "raw").iterdir():
            f.unlink()
        (s / "raw").rmdir()
        with self.contributor():
            out = submissions.commit(s, "import s1")
        self.assertNotIn("walnut-private", out)
        self.assertIn(SESSION + "/result.toml", self.main_files())


class Listings(Scratch):
    def test_gitfiles_keeps_the_private_folder_on_the_maintainers_clone(self):
        self.switch()
        s = self.session()
        (s / ".result.toml.swp").write_text("junk")
        self.track_raw()
        with self.maintainer():
            self.assertEqual(sorted(p.name for p in gitfiles.iterdir(s)), ["raw", "result.toml"])
        with self.contributor():     # the same folder, as a contributor sees it: raw/ is main's ignored
            self.assertEqual(sorted(p.name for p in gitfiles.iterdir(s)), ["result.toml"])

    def test_gamedb_files_lists_the_private_files_on_the_maintainers_clone(self):
        self.switch()
        self.session()
        self.track_raw()
        with self.maintainer():
            files = schema.gamedb_files(self.top)
        self.assertIn(SESSION + "/raw/cmd.xz", files)
        self.assertIn(SESSION + "/result.toml", files)
        with self.contributor():
            files = schema.gamedb_files(self.top)
        self.assertNotIn(SESSION + "/raw/cmd.xz", files)
        self.assertIn(SESSION + "/result.toml", files)

    def test_gamedb_files_before_the_switch(self):
        self.session()
        with self.contributor():
            self.assertIn(SESSION + "/raw/cmd.xz", schema.gamedb_files(self.top))


class Literal(Scratch):
    def test_gitfiles_asks_for_literal_paths(self):
        # L9: git's pathspec magic and globs are off for the names read from a directory listing
        self.switch()
        s = self.session()
        seen = []
        with self.maintainer(), mock.patch.object(gitfiles.private_repo, "ls_files",
                                                  lambda root, specs, others=False: seen.extend(specs) or []):
            gitfiles.iterdir(s)
        self.assertEqual(seen, [":(literal)" + SESSION + "/raw"])

    def test_commit_takes_a_session_folder_literally(self):
        # L9: a folder named "s*" must not stage its sibling "s1"
        self.switch()
        sessions = self.top / "gamedb/games/g/rating/sessions"
        (sessions / "s*" / "raw").mkdir(parents=True)
        (sessions / "s*" / "result.toml").write_text("id = 'x'\n")
        (sessions / "s*" / "raw" / "cmd.xz").write_bytes(b"r")
        (sessions / "s1").mkdir()
        (sessions / "s1" / "result.toml").write_text("other\n")
        with self.maintainer():
            submissions.commit(sessions / "s*", "import")
        self.assertIn("gamedb/games/g/rating/sessions/s*/result.toml", self.main_files())
        self.assertNotIn(SESSION + "/result.toml", self.main_files())

    def test_main_tracking_a_private_path_is_warned_about(self):
        # L8
        self.session()
        git("add", "-A", cwd=self.top)
        git("commit", "-q", "-m", "raw in main", cwd=self.top)
        self.track_raw()
        with self.maintainer():
            self.assertEqual(schema.main_tracked_private(self.top), [SESSION + "/raw/cmd.xz"])
        with self.contributor():
            self.assertEqual(schema.main_tracked_private(self.top), [])
        self.switch()
        git("rm", "-q", "--cached", "-r", SESSION + "/raw", cwd=self.top)
        git("commit", "-q", "-m", "untrack", cwd=self.top)
        with self.maintainer():
            self.assertEqual(schema.main_tracked_private(self.top), [])


class Notes(Scratch):
    def test_contributor_note(self):
        self.switch()
        s = self.session()
        content = self.top / "gamedb/games"
        with self.maintainer():
            self.assertIsNone(check.contributor_note(content))
        for f in (s / "raw").iterdir():
            f.unlink()
        (s / "raw").rmdir()
        with self.contributor():
            self.assertIn("contributor clone", check.contributor_note(content))
        with self.maintainer():
            self.assertIsNone(check.contributor_note(content))


if __name__ == "__main__":
    unittest.main()

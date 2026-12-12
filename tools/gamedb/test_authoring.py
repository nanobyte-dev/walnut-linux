#!/usr/bin/env python3
"""test_authoring.py: tools/gamedb/author (authoring.py, tomlwrite.py), the "pc" form, and the importer publishing a
draft game on its first played session (run-tests.sh suite gamedb-authoring).

- tomlwrite.py: what it writes, tomllib reads back as the same data (nested tables, arrays of tables, quoting).
- Every required field of each kind the tool writes is asked (or filled in by the tool), and the files it writes
  for a new game, a todo item and a session form pass the real checks (check.py, schema.py, submission_check.py).
- The checks' problems are shown and the related question is asked again until nothing is left.
- `author session DIR`: exit 0 / 1 / 2, a link in the folder is never followed, notes the scrub would refuse are
  asked again.
- import-run.py: the first played session of a draft publishes it; an incomplete page stays a draft.
"""
import contextlib
import datetime
import io
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import authoring  # noqa: E402
import check  # noqa: E402
import schema  # noqa: E402
import submission_check  # noqa: E402
import test_gamedb  # noqa: E402
import tomlwrite  # noqa: E402

TODAY = datetime.date(2026, 12, 6)


def run_author(argv, answers, env=None):
    """(exit status, what it printed) of author with the answers typed one per line"""
    out = io.StringIO()
    rc = authoring.main(argv, io.StringIO("".join(a + "\n" for a in answers)), out, env if env is not None else {}, TODAY)
    return rc, out.getvalue()


class TomlWrite(unittest.TestCase):
    def test_round_trip(self):
        data = {"id": "a", "n": 3, "pi": 1.5, "ok": True, "when": datetime.date(2026, 1, 2),
                "list": ["x", "y"], "nested": [["a"], ["b", "c"]], "none": None,
                "odd key": "v", "text": 'quote " back \\ tab \t line\nnext \x7f del',
                "table": {"a": 1, "sub": {"b": [1, 2]}},
                "item": [{"kind": "x", "tags": {"k": "v"}}, {"kind": "y"}]}
        text = tomlwrite.dumps(data)
        want = {k: v for k, v in data.items() if v is not None}
        self.assertEqual(tomllib.loads(text), want)

    def test_scalars_before_tables(self):
        text = tomlwrite.dumps({"t": {"a": 1}, "z": 2})
        self.assertLess(text.index("z = 2"), text.index("[t]"))

    def test_refuses_what_it_cannot_write(self):
        with self.assertRaises(TypeError):
            tomlwrite.dumps({"x": object()})
        with self.assertRaises(TypeError):
            tomlwrite.dumps({"": 1})


class RequiredFieldsAreAsked(unittest.TestCase):
    def test_every_required_key_is_a_question_or_filled_in(self):
        for kind in ("index", "build", "test", "todo", "form"):
            path = authoring.PATHS.get(kind, ())
            keys = schema.spec(kind, *path)["keys"]
            req = [k for k in keys if authoring.need(kind, k) != "optional"]
            asked = set(authoring.question_keys(kind)) | set(authoring.AUTO.get(kind, ()))
            self.assertTrue(req, kind)
            for k in req:
                self.assertIn(k, asked, "%s: required key %s is never asked" % (kind, k))

    def test_questions_exist_in_the_schema(self):
        for kind in ("index", "build", "test", "todo"):
            for k in authoring.question_keys(kind):
                authoring.sp_of(kind, k)
                self.assertIn((kind, k), authoring.PROMPTS, "%s %s has no prompt" % (kind, k))

    def test_the_pc_form(self):
        self.assertIn("pc", schema.enum("form", "form"))
        self.assertEqual(set(submission_check.SESSION_FORMS), set(schema.enum("form", "form")) - {"chat"})
        form = authoring.load_session_form()
        for key, _, options, dflt in form.QUESTIONS:
            self.assertEqual({v for v, _ in options}, set(schema.enum("form", key)), key)
        self.assertEqual(form.FORM_VERSION, 2)


class NewGame(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.content = Path(self.tmp.name) / "games"
        self.content.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    # id, title, summary, license, license_source, homepage, tags, controller, designed_for, status, status_note,
    # packages, suite, needs_data, desktop, process, home (a list: ends on an empty line), play_mark, overview
    ORDER = ("id", "title", "summary", "license", "source", "homepage", "tags", "controller", "designed_for", "status",
             "note", "packages", "suite", "needs")

    def answers(self, before=None, **over):
        """before: {question: [answers typed first]}, to refuse or explain at that question"""
        a = dict(id="tuxrace", title="Tux Race", summary="A kart race.", license="GPL-3.0-or-later", source="",
                 homepage="https://example.org/", tags="racing", controller="full", designed_for="", status="",
                 note="", packages="tuxrace", suite="", needs="no", desktop="tuxrace.desktop")
        a.update(over)
        before = before or {}
        head = [x for k in self.ORDER for x in before.get(k, []) + [a[k]]]
        return head + (a["data"] if "data" in a else []) + [a["desktop"], "tuxrace", ".config/tuxrace", "", "", "Overview text."]

    def new(self, answers, argv=()):
        return run_author(["new", "--content", str(self.content), *argv], answers)

    def test_a_good_game_passes_the_real_checks(self):
        rc, out = self.new(self.answers())
        self.assertEqual(rc, 0, out)
        self.assertEqual(authoring.game_problems(self.content, "tuxrace"), [])
        self.assertEqual(check.check(self.content), {})       # the whole-catalog check, as CI runs it
        fm = check.front_matter(self.content / "tuxrace" / "index.md")
        self.assertIs(fm["draft"], True)
        self.assertEqual(fm["status"], "candidate")
        self.assertTrue((self.content / "tuxrace" / "rating" / "test.toml").is_file())
        todo = tomllib.loads((self.content / "tuxrace" / "todo.toml").read_text())
        self.assertEqual(todo["item"][0]["added"], TODAY)
        self.assertIn("Overview text.", (self.content / "tuxrace" / "index.md").read_text())

    def test_a_question_mark_explains(self):
        rc, out = self.new(self.answers(before={"summary": ["?"]}))
        self.assertEqual(rc, 0, out)
        self.assertIn("One or two sentences on the game for the catalog's card", out)
        rc, out = self.new(self.answers(before={"tags": ["?"]}, id="tuxrace2"))       # the tag list is shown
        self.assertIn("Allowed values", out)
        self.assertIn("fps", out)

    def test_the_help_is_plain_text_without_internals(self):
        class Say:
            def __init__(self):
                self.lines = []

            def say(self, text):
                self.lines.append(text)

            def editor(self):
                return None

        t = Say()
        for kind in ("index", "build", "test", "todo", "form"):
            for key in authoring.question_keys(kind):
                authoring.explain(t, kind, key)
        text = "\n".join(t.lines)
        for bad in ("`", "**", "](", "freshhome", "VRAM", ".py", "check.py"):
            self.assertNotIn(bad, text)
        self.assertIn("someone has to play the game on the PS3 and rate it", text)

    def test_a_refused_answer_is_asked_again(self):
        rc, out = self.new(self.answers(before={"homepage": ["not a url"], "tags": ["fun"], "controller": ["joystick"]}))
        self.assertEqual(rc, 0, out)
        self.assertIn("isn't in the form", out)
        self.assertIn("is not a tag", out)
        self.assertIn("Pick one of: full, partial, keyboard, unknown", out)

    def test_the_checks_problems_are_shown_and_the_question_asked_again(self):
        # shooter is implied by fps: the answers are well formed, check.py refuses the pair
        rc, out = self.new(self.answers(tags="shooter, fps"))
        self.assertEqual(rc, 1, out)          # input ended at "which question?" with no answer: stopped, problems left
        self.assertIn("The checks found 1 problem", out)
        self.assertIn("'shooter' is implied", out)
        self.assertIn("These questions look related: tags", out)
        # the files are kept, so the person can fix them by hand
        self.assertTrue((self.content / "tuxrace" / "index.md").is_file())

    def test_the_loop_runs_until_clean(self):
        # after the overview: the problem shows, the person names "tags" and gives "fps"
        rc, out = self.new(self.answers(tags="shooter, fps") + ["tags", "fps"])
        self.assertEqual(rc, 0, out)
        self.assertIn("'shooter' is implied", out)
        self.assertEqual(authoring.game_problems(self.content, "tuxrace"), [])
        fm = check.front_matter(self.content / "tuxrace" / "index.md")
        self.assertEqual(fm["tags"], ["fps"])

    def test_data_questions_follow_needs_data(self):
        a = self.answers(needs="yes")
        i = a.index("yes")                     # after needs_data: desktop, then the page's data questions come at the end
        a = a[:i + 1] + [a[i + 1]] + ["https://example.org/data", "Download the files.", "Copy them to `~/.tuxrace`.", ""] \
            + a[i + 2:]
        rc, out = self.new(a)
        self.assertEqual(rc, 0, out)
        fm = check.front_matter(self.content / "tuxrace" / "index.md")
        self.assertEqual(fm["data_guide"], "https://example.org/data")
        self.assertEqual(len(fm["data_steps"]), 2)

    def test_an_existing_game_is_not_overwritten(self):
        self.assertEqual(self.new(self.answers())[0], 0)
        before = (self.content / "tuxrace" / "index.md").read_text()
        rc, out = self.new(["tuxrace"] + self.answers(id="tuxrace2"))
        self.assertEqual(rc, 0, out)
        self.assertIn("already exists", out)
        self.assertEqual((self.content / "tuxrace" / "index.md").read_text(), before)
        self.assertTrue((self.content / "tuxrace2" / "index.md").is_file())

    def test_ended_input_is_a_usage_error(self):
        rc, out = self.new(["tuxrace", "Tux Race"])
        self.assertEqual(rc, 2)
        self.assertIn("input ended", out)

    def test_the_editor_writes_a_long_text(self):
        editor = Path(self.tmp.name) / "editor.sh"
        editor.write_text("#!/bin/sh\nprintf 'From the editor.\\nTwo lines.\\n' > \"$1\"\n")
        editor.chmod(0o755)
        a = self.answers()
        a[-1] = "e"
        rc, out = run_author(["new", "--content", str(self.content)], a, {"EDITOR": str(editor)})
        self.assertEqual(rc, 0, out)
        self.assertIn("From the editor.\nTwo lines.", (self.content / "tuxrace" / "index.md").read_text())

    def test_help_explains_how_to_add_a_game(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = authoring.main(["--help"])
        self.assertEqual(rc, 0)
        for want in ("tools/gamedb/author new", "check.py", "pull request", "draft"):
            self.assertIn(want, buf.getvalue())
        self.assertEqual(authoring.main(["frobnicate"], io.StringIO(""), io.StringIO(), {}, TODAY), 2)


class TodoEntry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.content = Path(self.tmp.name) / "games"
        test_gamedb.write_game(self.content)
        self.todo = self.content / "ex" / "todo.toml"

    def tearDown(self):
        self.tmp.cleanup()

    def todo_run(self, answers, game="ex"):
        return run_author(["todo", game, "--content", str(self.content)], answers)

    def test_appended_as_text_with_the_comments_kept(self):
        head = "# my notes: keep this\n[[item]]\nkind = \"fix\"  # inline note\ntext = \"old\"\nadded = 2026-10-01\n"
        self.todo.write_text(head)
        rc, out = self.todo_run(["research", "Find out why the menu is slow.", "", "PLAN 2.6"])
        self.assertEqual(rc, 0, out)
        text = self.todo.read_text()
        self.assertTrue(text.startswith(head))
        data = tomllib.loads(text)
        self.assertEqual([i["kind"] for i in data["item"]], ["fix", "research"])
        self.assertEqual(data["item"][1]["added"], TODAY)
        self.assertEqual(data["item"][1]["source"], "PLAN 2.6")
        self.assertEqual(check.check(self.content), {})

    def test_a_new_file_and_session_questions(self):
        rc, out = self.todo_run(["session", "Play it.", "2026-11-01", "", "3", "Ex", "ready"])
        self.assertEqual(rc, 0, out)
        item = tomllib.loads(self.todo.read_text())["item"][0]
        self.assertEqual((item["order"], item["launcher"], item["pc"]), (3, "Ex", "ready"))

    def test_a_bad_answer_is_asked_again_and_a_bad_file_is_not_written(self):
        rc, out = self.todo_run(["wish", "research", "Text.", "", ""])
        self.assertEqual(rc, 0, out)
        self.assertIn("Pick one of", out)
        self.assertEqual(len(tomllib.loads(self.todo.read_text())["item"]), 1)

    def test_an_unknown_game_is_a_usage_error(self):
        self.assertEqual(self.todo_run([], "nope")[0], 2)


def folder_of(root, game="ex", sid="2026-10-30-k3f9q2", **over):
    """a minimal session folder that passes submission_check, and the games dir with the game's test"""
    games = Path(root) / "games"
    (games / game / "rating").mkdir(parents=True, exist_ok=True)
    (games / game / "rating" / "test.toml").write_text('process = "x"\nhome = [".x"]\n')
    d = Path(root) / "submissions" / game / sid
    d.mkdir(parents=True, exist_ok=True)
    (d / "bench.txt").write_text("kind=session\ngame=%s\nvariant=base\nseconds=600\n" % game)
    (d / "submitter.toml").write_text(tomlwrite.dumps({
        "nickname": "tester", "publish": True, "walnut_rate": "1.0", "exported": "2026-10-30T10:00:00Z",
        "run": "20261030T100000Z-session-%s-base" % game, "game": game, "id": sid}))
    return d, games


FORM = ["yes", "none", "", "", "", "", "", "", "The game worked well."]       # eight answers, then the notes


class SessionForm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir, self.games = folder_of(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, answers, *extra, d=None):
        return run_author(["session", str(d or self.dir), "--games", str(self.games), *extra], answers)

    def test_fills_the_form_and_the_folder_passes(self):
        rc, out = self.session(FORM)
        self.assertEqual(rc, 0, out)
        form = tomllib.loads((self.dir / "session.toml").read_text())
        self.assertEqual((form["form"], form["form_version"], form["game"], form["variant"]), ("pc", 2, "ex", "base"))
        self.assertEqual(form["sound"], "yes")
        self.assertEqual(form["glitches"], "none")
        self.assertEqual(form["notes"], "The game worked well.")
        self.assertEqual(schema.validate_text((self.dir / "session.toml").read_text(), "form",
                                              "gamedb/games/ex/rating/sessions/s/form.toml"), [])
        info = submission_check.check_folder(self.dir, submission_check.games_dir_exists(self.games))
        self.assertEqual(info["game"], "ex")

    def test_choices_by_number_and_word(self):
        rc, out = self.session(["2", "no", "3", "", "", "", "", "", "Notes."][:8] + ["Notes."])
        self.assertEqual(rc, 0, out)
        form = tomllib.loads((self.dir / "session.toml").read_text())
        self.assertEqual((form["sound"], form["music"], form["glitches"]), ("partly", "no", "broken"))

    def test_an_existing_session_toml_is_only_checked(self):
        (self.dir / "session.toml").write_text('form = "tk"\nnotes = "x"\nform_version = 2\ngame = "ex"\nvariant = "base"\n')
        rc, out = self.session([])
        self.assertEqual(rc, 0, out)
        self.assertIn("already", out)
        self.assertIn("tk", (self.dir / "session.toml").read_text())
        rc, out = self.session(FORM, "--again")
        self.assertEqual(rc, 0, out)
        self.assertIn('"pc"', (self.dir / "session.toml").read_text())

    def test_problems_exit_1_in_plain_words(self):
        (self.dir / "session.toml").write_text('form = "chat"\nnotes = "x"\n')
        rc, out = self.session([])
        self.assertEqual(rc, 1, out)
        self.assertIn("doesn't pass the check", out)
        self.assertIn("form", out)
        (self.dir / "session.toml").write_text("not toml [")
        rc, out = self.session([])
        self.assertEqual(rc, 1, out)
        (self.dir / "session.toml").unlink()
        (self.dir / "stray.bin").write_text("x")
        rc, out = self.session(FORM)
        self.assertEqual(rc, 1, out)
        self.assertIn("not a file a submission has", out)

    def test_notes_the_scrub_would_refuse_are_asked_again(self):
        rc, out = self.session(FORM[:-1] + ["I saved to /home/someone/games/x.", "Fine now."])
        self.assertEqual(rc, 0, out)
        self.assertIn("left", out)
        self.assertEqual(tomllib.loads((self.dir / "session.toml").read_text())["notes"], "Fine now.")

    def test_usage_errors_exit_2(self):
        self.assertEqual(self.session([], d=Path(self.tmp.name) / "missing")[0], 2)
        self.assertEqual(self.session(FORM[:3])[0], 2)                       # input ends in the middle
        self.assertFalse((self.dir / "session.toml").exists())
        self.assertEqual(run_author(["session"], [])[0], 2)
        self.assertEqual(run_author(["session", str(self.dir), "--bogus"], [])[0], 2)

    def test_links_are_never_followed(self):
        outside = Path(self.tmp.name) / "outside"
        outside.write_text("secret\n")
        # the folder itself a link
        link = Path(self.tmp.name) / "link"
        link.symlink_to(self.dir)
        self.assertEqual(self.session(FORM, d=link)[0], 2)
        # session.toml a link: nothing is written through it
        (self.dir / "session.toml").symlink_to(outside)
        rc, out = self.session(FORM)
        self.assertEqual(rc, 1, out)
        self.assertEqual(outside.read_text(), "secret\n")
        (self.dir / "session.toml").unlink()
        # a link elsewhere in the folder: the check refuses the folder
        (self.dir / "versions").symlink_to(outside)
        rc, out = self.session(FORM)
        self.assertEqual(rc, 1, out)
        self.assertIn("a link", out)
        self.assertEqual(outside.read_text(), "secret\n")

    def test_the_variant_comes_from_bench_txt(self):
        (self.dir / "bench.txt").write_text("kind=session\ngame=ex\nvariant=gl2\n")
        self.assertEqual(self.session(FORM)[0], 0)
        self.assertEqual(tomllib.loads((self.dir / "session.toml").read_text())["variant"], "gl2")

    def test_submission_check_reads_session_toml(self):
        files = {"bench.txt": b"kind=session\ngame=ex\n", "submitter.toml": (self.dir / "submitter.toml").read_bytes()}
        ok = lambda t: submission_check.check_files("ex", "2026-10-30-k3f9q2", dict(files, **{"session.toml": t}), lambda g: True)
        ok(b'form = "pc"\n')
        ok(b"saved = true\n")                          # a form without a form key is as before
        with self.assertRaises(submission_check.Refused) as e:
            ok(b'form = "telepathy"\n')
        self.assertIn("form is", str(e.exception))
        with self.assertRaises(submission_check.Refused) as e:
            ok(b"form = [\n")
        self.assertIn("not TOML", str(e.exception))
        with self.assertRaises(submission_check.Refused) as e:      # nested far too deep: no traceback
            ok(b"a = " + b"[" * 5000 + b"]" * 5000)
        self.assertIn("not TOML", str(e.exception))
        (self.dir / "session.toml").write_bytes(b"a = " + b"[" * 5000 + b"]" * 5000)
        rc, out = self.session([])
        self.assertEqual(rc, 1, out)


class FirstSessionPublishesTheDraft(unittest.TestCase):
    """import-run.py: a draft game's first played session removes `draft = true`"""

    def setUp(self):
        self.base = test_gamedb.Importer("test_crash_freeze_is_the_crash")
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.addCleanup(self.base.tearDown)
        self.base.write_bench(kind="session")
        self.index = self.base.content / "ex" / "index.md"

    def draft(self, drop=None):
        text = self.index.read_text()
        head, rest = text.split("\n+++\n", 1)
        lines = [l for l in head.splitlines() if not (drop and l.startswith(drop + " "))]
        self.index.write_text("\n".join(lines) + '\ndraft = true\nstatus = "candidate"\n+++\n' + rest)

    def fm(self):
        return check.front_matter(self.index)

    def test_the_first_played_session_publishes_a_complete_draft(self):
        self.draft()
        self.base.do()
        fm = self.fm()
        self.assertNotIn("draft", fm)
        self.assertEqual(fm["status"], "tested")
        self.assertEqual(fm["title"], "Example")
        self.assertEqual(check.check(self.base.content, REPO).get("ex", []), [])

    def test_an_incomplete_page_stays_a_draft_and_says_why(self):
        self.draft(drop="summary")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.base.do()
        self.assertIs(self.fm()["draft"], True)
        self.assertEqual(self.fm()["status"], "candidate")
        self.assertIn("stays a draft", buf.getvalue())
        self.assertIn("summary", buf.getvalue())

    def test_a_demo_or_a_second_session_does_not_publish(self):
        self.draft()
        self.base.write_bench(kind="demo")
        self.base.do()
        self.assertIs(self.fm()["draft"], True)
        # a played session is in already: the draft is the maintainer's decision
        self.base.write_bench(kind="session")
        sess = self.base.content / "ex" / check.SESSIONS / "2026-10-01-session"
        sess.mkdir(parents=True)
        (sess / "result.toml").write_text('schema = 1\nkind = "session"\ngame = "ex"\nrun = "other"\n')
        self.base.ir.import_run(self.base.run_dir, "ex", self.base.content, session="2026-10-02-session")
        self.assertIs(self.fm()["draft"], True)

    def test_a_dry_run_changes_nothing(self):
        self.draft()
        before = self.index.read_text()
        self.base.ir.import_run(self.base.run_dir, "ex", self.base.content, dry=True)
        self.assertEqual(self.index.read_text(), before)

    def test_a_published_game_is_left_alone(self):
        before = self.index.read_text()
        self.base.do()
        self.assertEqual(self.index.read_text(), before)


if __name__ == "__main__":
    unittest.main()

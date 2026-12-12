#!/usr/bin/env python3
"""authoring.py: the questionnaire behind tools/gamedb/author (run `tools/gamedb/author --help`).

It asks one question at a time for the fields gamedb/schemas/ defines, writes the files with tomlwrite.py,
then runs the real checks (check.py for a game, schema.validate_text and submission_check.py for a played
session) and shows what they find in plain words until nothing is left. The rules that live in the checks'
own code (data_guide when build.toml says needs_data, the automatic tags, package names) are not copied
here: the checks say, and the tool asks again about the field the problem names. Standard library only.

Exit status of main(): 0 done and clean, 1 problems remain (the files are written, the problems listed),
2 a usage error or input that ended early.
"""
import argparse
import datetime
import importlib.util
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if str(HERE) not in sys.path:          # python3 -I leaves the script's directory out
    sys.path.insert(0, str(HERE))
import check  # noqa: E402
import schema  # noqa: E402
import submission_check  # noqa: E402
import tomlwrite  # noqa: E402

CONTENT = REPO / "gamedb" / "games"
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")
LONG = ("text", "notes", "body")                   # typed in $EDITOR when one is set
LINES = ("home", "data_steps", "known_issues")    # lists whose items are sentences or paths: one per line
# questions asked beyond the schema's required keys (an optional key still shown to a newcomer), per kind
EXTRA = {"index": ("license_source", "designed_for", "status_note", "data_guide", "data_steps"),
         "build": ("desktop",),
         "test": ("play_mark",),
         "todo": ("source", "order", "launcher", "pc")}
# keys the tool fills in itself, never asked
AUTO = {"index": ("draft",), "form": ("form", "form_version", "saved", "game", "variant")}
# asked only once an earlier answer says so (the real check names the rule; this only saves a newcomer a failed round)
ASK_IF = {("index", "data_guide"): ("build", "needs_data", True), ("index", "data_steps"): ("build", "needs_data", True),
          ("todo", "order"): ("todo", "kind", "session"), ("todo", "launcher"): ("todo", "kind", "session"),
          ("todo", "pc"): ("todo", "kind", "session")}
DEFAULTS = {("index", "status"): "candidate", ("build", "suite"): "free", ("build", "needs_data"): False,
            ("index", "designed_for"): "pad"}
HINTS = {("index", "license"): "Examples: GPL-2.0-or-later, GPL-3.0-or-later, MIT, BSD-3-Clause, CC-BY-SA-4.0, "
                               "Zlib. Name the licence of the engine and of the data, as the project states it.",
         ("index", "homepage"): "The project's own web page, starting with https://",
         ("index", "id"): "Lower case letters, digits and dashes, starting with a letter or digit, at most 64 "
                          "characters (openarena, super-tux-kart). It names the game's folder and never changes.",
         ("build", "packages"): "Debian package names, separated by commas (supertuxkart, supertuxkart-data). "
                                "Find them with `apt search` or on packages.debian.org.",
         ("build", "desktop"): "The menu entries the package installs, separated by commas (supertuxkart.desktop): "
                               "look in /usr/share/applications/ after installing the package.",
         ("test", "process"): "The name `pgrep -x` finds while the game runs: start the game, then run "
                              "`ps -eo comm | sort -u` and pick it. No slashes or spaces.",
         ("test", "home"): "Where the game keeps its settings and saves, relative to your home directory, one per "
                           "line (.config/supertuxkart or .local/share/supertuxkart). A session moves them aside "
                           "so the game starts on fresh defaults. Never a folder every program shares.",
         ("test", "play_mark"): "A regular expression for a line the game prints when play starts (a map loaded, a "
                                "race started). Leave it empty when the game prints none.",
         ("todo", "text"): "What to do, with the numbers it rests on and how to start; the current state, "
                           "not the history."}


# the one-line question for each key a newcomer is asked (the schema's meaning, longer and for the docs, is what `?` shows)
PROMPTS = {
    ("index", "id"): "The game's id: a short name in lower case letters, digits and dashes. It names the game's folder.",
    ("index", "title"): "The game's name as players know it.",
    ("index", "summary"): "One or two sentences about the game, for its card in the catalog.",
    ("index", "license"): "The game's licence (engine and data).",
    ("index", "license_source"): "Where you read the licence: a licence file in the source, or the Debian copyright file.",
    ("index", "homepage"): "The project's web page (https://...).",
    ("index", "tags"): "Tags for the game, separated by commas; at least one genre. Type ? for the list.",
    ("index", "controller"): "How well does the game work with a gamepad?",
    ("index", "designed_for"): "Was the game made for a gamepad, or for keyboard and mouse?",
    ("index", "status"): "Where does this game stand?",
    ("index", "status_note"): "Why it stands there, in one line.",
    ("index", "data_guide"): "The web page that tells a player how to get the game's own data.",
    ("index", "data_steps"): "The steps for getting that data in place, one sentence per line.",
    ("build", "packages"): "The Debian packages that install the game, separated by commas.",
    ("build", "suite"): "Which game suite is it in?",
    ("build", "needs_data"): "Must the player bring data the game can't run without?",
    ("build", "desktop"): "The game's menu entries (.desktop files), separated by commas.",
    ("test", "process"): "The name of the game's process while it runs.",
    ("test", "home"): "Where the game keeps its settings and saves, relative to your home folder, one per line.",
    ("test", "play_mark"): "A pattern for a line the game prints when play starts.",
    ("todo", "kind"): "What kind of item is this? One of session, benchmark, package, fix, research, upstream (? says what each means).",
    ("todo", "text"): "What needs doing.",
    ("todo", "added"): "The date it was written down.",
    ("todo", "source"): "Where it came from (a plan item, a document).",
    ("todo", "order"): "Its place in the played-session queue (1 comes first).",
    ("todo", "launcher"): "The game's launchers the session uses (PS3 and PC).",
    ("todo", "pc"): "The PC side of the session and its state.",
    ("form", "notes"): "Anything else you noticed while playing: what worked, what didn't.",
}
# what each allowed value means, shown by `?`
VALUES = {
    ("index", "controller"): {"full": "every part of the game works with a gamepad", "partial": "the gamepad works in part",
                              "keyboard": "keyboard and mouse only", "unknown": "nobody has tried it yet"},
    ("index", "designed_for"): {"pad": "made for a gamepad", "keyboard-mouse": "a PC game made for keyboard and mouse"},
    ("index", "status"): {"candidate": "worth trying", "tried": "started on the PS3", "blocked": "can't run here yet",
                          "dropped": "decided against", "impossible": "no open engine exists", "tested": "played on the PS3"},
    ("build", "suite"): {"free": "the game and its data are free", "licensed": "its data is licensed (the maintainer's)",
                         "none": "not in a suite yet"},
    ("todo", "kind"): {"session": "someone has to play the game on the PS3 and rate it",
                       "benchmark": "a measured run with a script, to compare two settings or repeat a result",
                       "package": "work on how the game is packaged or what its default settings are",
                       "fix": "a change to the game's or the engine's own code to make it work",
                       "research": "something to find out before deciding what to do",
                       "upstream": "a change to send to the game's own project"},
}


class Ended(Exception):
    """the input ended before the questions did"""


class Terminal:
    """what the tool says and reads: a line at a time from inp (readline editing when inp is a real terminal)"""

    def __init__(self, inp=None, out=None, env=None, today=None):
        self.inp = inp or sys.stdin
        self.out = out or sys.stdout
        self.env = os.environ if env is None else env
        self.today = today or datetime.date.today()

    def say(self, text=""):
        self.out.write(text + "\n")

    def read(self, prompt):
        if self.inp is sys.stdin and self.out is sys.stdout and sys.stdin.isatty():
            try:
                import readline  # noqa: F401  (line editing for input())
                return input(prompt)
            except EOFError:
                raise Ended()
        self.out.write(prompt)
        self.out.flush()
        line = self.inp.readline()
        if not line:
            self.out.write("\n")
            raise Ended()
        return line.rstrip("\n").rstrip("\r")

    def editor(self):
        return (self.env.get("VISUAL") or self.env.get("EDITOR") or "").strip()

    def edit(self, initial=""):
        """what the person types in $VISUAL or $EDITOR, or None when it couldn't run"""
        cmd = shlex.split(self.editor())
        with tempfile.TemporaryDirectory(prefix="walnut-author-") as tmp:
            path = Path(tmp) / "text.md"
            path.write_text(initial)
            try:
                rc = subprocess.run(cmd + [str(path)]).returncode
            except OSError as e:
                self.say("  The editor %r didn't start (%s)." % (cmd[0], e.strerror or e))
                return None
            if rc:
                self.say("  The editor stopped with an error, so nothing was taken from it.")
                return None
            return path.read_text().strip()


# ---- the questions, from the schemas --------------------------------------------------------------------------

PATHS = {"todo": ("item",)}       # where a kind's keys sit in its schema (todo.toml: [[item]] tables)


def sp_of(kind, key):
    return schema.spec(kind, *PATHS.get(kind, ()), key)


def need(kind, key):
    """"must": every file of the kind needs it (a draft game too); "later": a published game needs it, a draft may
    lack it; "optional" """
    sp = sp_of(kind, key)
    if schema._req(sp, "draft") or sp.get("required") is True:
        return "must"
    return "later" if schema._req(sp, "published") else "optional"


def question_keys(kind):
    """the keys the tool asks for a kind, in the schema's order: every required key, then the EXTRA ones, less
    those the tool fills in itself"""
    keys = schema.spec(kind, *PATHS.get(kind, ()))["keys"]
    return [k for k in keys if k not in AUTO.get(kind, ()) and (need(kind, k) != "optional" or k in EXTRA.get(kind, ()))]


def allowed(kind, key):
    """[(value, what it means)] a key's answer may be: its enum, or the tags of gamedb/tags.toml; [] for free text"""
    sp = sp_of(kind, key)
    items = sp.get("items") if isinstance(sp.get("items"), dict) else {}
    if items.get("ref") == "tags":
        tax = check.taxonomy()
        out = []
        for t in tax["tags"].values():
            if not t["automatic"]:
                out.append((t["id"], "%s: %s%s" % (t["group"], t["label"], " (a kind of %s)" % t["parent"] if t["parent"] else "")
                            + (", " + t["description"] if t.get("description") else "")))
        return out
    path = PATHS.get(kind, ()) + (key,)
    try:
        return [(v, "") for v in schema.enum(kind, *path)] or [(v, "") for v in schema.enum(kind, *path, "[]")]
    except (KeyError, TypeError):
        return []


def default_of(kind, key):
    sp = sp_of(kind, key)
    return sp.get("default", DEFAULTS.get((kind, key)))


def first_line(text, n=200):
    """a schema meaning cut to its first sentence, and to n characters at a word"""
    s = text.split(". ", 1)[0]
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0] + " ..."


# what `?` says where the schema's meaning (written for the docs) names internals a person adding a game doesn't need
PLAIN = {
    ("index", "license_source"): "where you read the licence: the Debian package's copyright file (say which version) or the "
                                 "project's own licence file; the game data's own licence too, when it has one",
    ("index", "tags"): "tags from gamedb/tags.toml: only the most specific tag of a group, and at least one genre "
                       "for a game that will be published",
    ("index", "data_guide"): "the web page where a player reads how to get the game's own data; needed when the game "
                             "needs data, and left out otherwise",
    ("index", "data_steps"): "the steps for getting and setting up that data, one sentence per line, with commands "
                             "in backticks; needed when the game needs data, and left out otherwise",
    ("index", "designed_for"): "the input the game was made for: pad, or keyboard-mouse for a PC game",
    ("index", "status"): "where the game stands: candidate (worth trying), tried (started on the PS3), blocked (can't "
                         "run here yet), dropped (decided against), impossible (no open engine), tested (played on the PS3)",
    ("build", "packages"): "the Debian packages that install the game; none of them licensed",
    ("build", "suite"): "which game suite it joins once it runs with picture and sound: free (its data is free), "
                        "licensed (its data is licensed, so it is not in the public image) or none (not in a suite yet)",
    ("test", "process"): "the game's process name while it runs",
    ("test", "home"): "the folders where the game keeps its settings and saves",
    ("test", "play_mark"): "a pattern for a line the game prints when play starts",
    ("todo", "kind"): "the kind of work this item is; each kind is explained below",
    ("todo", "source"): "where the item came from: a plan item (PLAN 2.6), a document, ...",
}


def plain_text(s):
    """a schema meaning (Markdown, for the docs) as plain words for the terminal"""
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = s.replace("`", "").replace("**", "")
    return s


def explain(term, kind, key):
    sp = sp_of(kind, key)
    meaning = plain_text(PLAIN.get((kind, key)) or sp.get("meaning", key))
    term.say("  %s%s" % (meaning[:1].upper(), meaning[1:]))
    term.say("  Needed: %s." % {"must": "yes, it can't be left out",
                                "later": "to publish the game; a draft can leave it for later",
                                "optional": "no, press Enter to skip it"}[need(kind, key)])
    if (kind, key) in HINTS:
        term.say("  " + plain_text(HINTS[(kind, key)]))
    vals = allowed(kind, key)
    if vals:
        term.say("  Allowed values:")
        for v, what in vals:
            what = VALUES.get((kind, key), {}).get(v) or plain_text(what or "")
            term.say("    %s%s" % (v, "  " + what if what else ""))
    if sp.get("type") == "list":
        term.say("  %s" % ("One item per line; an empty line ends the list." if key in LINES
                           else "Separate the items with commas."))
    if sp.get("type") == "bool":
        term.say("  Answer yes or no.")
    if key in LONG and term.editor():
        term.say("  Type `e` to write it in your editor (%s), or type it here on one line." % term.editor())


def parse_scalar(sp, text, choices=()):
    """(value, None) or (None, why it was refused) for one answer as the spec describes it"""
    t = sp.get("type", "str")
    text = text.strip()
    if t == "bool":
        if text.lower() in ("y", "yes", "true"):
            return True, None
        if text.lower() in ("n", "no", "false"):
            return False, None
        return None, "Answer yes or no."
    if t in ("int", "number", "float"):
        try:
            v = int(text) if t == "int" else float(text) if t == "float" else (int(text) if re.fullmatch(r"-?\d+", text) else float(text))
        except ValueError:
            return None, "That should be a number."
        if "min" in sp and v < sp["min"]:
            return None, "That should be %s or more." % sp["min"]
        return v, None
    if t == "date":
        try:
            return datetime.date.fromisoformat(text), None
        except ValueError:
            return None, "A date looks like 2026-12-31."
    if sp.get("nonempty") and not text:
        return None, "That can't be empty."
    if sp.get("pattern") and not re.fullmatch(sp["pattern"], text):
        return None, "That isn't in the form the file needs (%s). Type ? for an explanation." % sp["pattern"]
    if choices and text not in choices:
        return None, "Pick one of: %s." % ", ".join(choices)
    return text, None


def parse(kind, key, text):
    """(value, None) or (None, why) for the answer to a key; a list is read as its type says"""
    sp = sp_of(kind, key)
    choices = [v for v, _ in allowed(kind, key)]
    if sp.get("type") != "list":
        return parse_scalar(sp, text, choices)
    items = sp.get("items") if isinstance(sp.get("items"), dict) else {"type": "str"}
    out = []
    for part in ([text] if key in LINES else text.split(",")):
        part = part.strip()
        if not part:
            continue
        if items.get("ref") == "tags":
            if part not in choices:
                return None, "%r is not a tag. Type ? to list the tags." % part
            out.append(part)
            continue
        v, why = parse_scalar(items, part, choices if "enum" in items else ())
        if why:
            return None, "%s: %s" % (part, why)
        out.append(v)
    return out, None


def show_default(default):
    if isinstance(default, bool):
        return "yes" if default else "no"
    if isinstance(default, list):
        return ", ".join(default)
    return str(default)


def ask(term, kind, key, current=None, label=None):
    """ask one question until the answer is good; the value, or None when it was skipped. current: the
    answer given before (shown as the default)"""
    sp = sp_of(kind, key)
    level = need(kind, key)
    default = current if current is not None else default_of(kind, key)
    term.say("")
    term.say("%s%s: %s" % (label or key, "" if level == "must" else " (optional)" if level == "optional" else " (can wait)",
                          PROMPTS.get((kind, key)) or first_line(sp.get("meaning", ""))))
    if sp.get("type") == "list" and key in LINES:
        return ask_lines(term, kind, key, current)
    suffix = "[%s] " % show_default(default) if default not in (None, "") else ""
    if key in LONG and term.editor():
        term.say("  (type e to write it in your editor)")
    while True:
        raw = term.read("  %s> " % suffix).strip()
        if raw == "?":
            explain(term, kind, key)
            continue
        if key in LONG and raw.lower() == "e" and term.editor():
            raw = term.edit(current if isinstance(current, str) else "") or ""
            if not raw:
                continue
        if raw == "":
            if default not in (None, ""):
                return default
            if level != "must":
                return None
            term.say("  This one can't be left out. Type ? to see what it is.")
            continue
        v, why = parse(kind, key, raw)
        if why:
            term.say("  " + why)
            continue
        return v


def ask_lines(term, kind, key, current=None):
    items = []
    term.say("  One per line; an empty line ends the list.")
    if current:
        term.say("  Now: %s. An empty first line keeps them." % "; ".join(current))
    sp = sp_of(kind, key)
    while True:
        raw = term.read("  %s %d: " % (key, len(items) + 1)).strip()
        if raw == "?":
            explain(term, kind, key)
            continue
        if raw == "":
            if items:
                return items
            if current:
                return current
            if need(kind, key) != "must":
                return None
            term.say("  This one can't be left out. Type ? to see what it is.")
            continue
        v, why = parse_scalar(sp.get("items") or {"type": "str"}, raw)
        if why:
            term.say("  " + why)
            continue
        items.append(v)


def ask_kind(term, kind, answers=None, skip=(), only=None, others=None):
    """the answers {key: value} for the kind's questions (answers already given are the defaults); only: just
    these keys; others: {kind: answers} of the files asked before, for the questions that depend on them"""
    answers = dict(answers or {})
    for key in question_keys(kind):
        if key in skip or (only is not None and key not in only):
            continue
        cond = ASK_IF.get((kind, key))
        if cond:
            ctx = dict(others or {})
            ctx[kind] = answers
            if ctx.get(cond[0], {}).get(cond[1]) != cond[2]:
                continue
        v = ask(term, kind, key, answers.get(key))
        if v is None:
            answers.pop(key, None)
        else:
            answers[key] = v
    return answers


# ---- writing and checking ---------------------------------------------------------------------------------

def index_text(a, body):
    fm = {k: a[k] for k in ("id", "title", "summary", "license", "license_source", "homepage", "tags", "controller",
                            "designed_for", "data_guide", "data_steps", "known_issues") if k in a}
    fm["draft"] = True
    for k in ("status", "status_note"):
        if k in a:
            fm[k] = a[k]
    return "+++\n" + tomlwrite.dumps(fm) + "+++\n\n" + (body.strip() + "\n" if body and body.strip() else "")


def todo_header(gid):
    return ("# The backlog of %s (gamedb/README.md \"todo.toml\"): one [[item]] for each thing still to do, kind, text\n"
            "# and the date it was added; `tools/gamedb/author todo %s` appends another.\n" % (gid, gid))


def write_files(content, gid, answers, today):
    """write the new game's four files from answers {"index": .., "build": .., "test": .., "body": ..}; the paths"""
    g = Path(content) / gid
    (g / "rating").mkdir(parents=True, exist_ok=True)
    files = {g / "index.md": index_text(answers["index"], answers.get("body", ""))}
    if answers.get("build"):
        files[g / "build.toml"] = tomlwrite.dumps(answers["build"])
    files[g / "rating" / "test.toml"] = tomlwrite.dumps(answers["test"])
    files[g / "todo.toml"] = todo_header(gid) + "\n" + tomlwrite.dumps(
        {"item": [{"kind": "session", "text": "The first played session on the PS3 (docs/games/SUITE.md, "
                                              "\"Played sessions\"); until it is in, this page stays a draft.",
                   "added": today}]})
    for p, text in files.items():
        p.write_text(text)
    return list(files)


def game_problems(content, gid, apt=None, repo=REPO):
    """[(file, problem)] of a game folder: check.py's checks for one game, and each file against its schema"""
    gdir = Path(content) / gid
    found = []
    for rel, kind in (("index.md", "index"), ("build.toml", "build"), ("todo.toml", "todo"), ("rating/test.toml", "test")):
        p = gdir / rel
        if p.is_file():
            for e in schema.validate_text(p.read_text(), kind, p, repo):
                found.append((rel, e))
    ctx = check.context(repo, content, apt)
    for e in check.check_game(gdir, check.licensed(repo), repo, ctx):
        found.append(("", e))
    return found


def fields_named(problem, keys):
    """the question keys a problem's wording names"""
    out = []
    for k in keys:
        for word in {k, k[:-1] if len(k) > 3 and k.endswith("s") else k}:      # "tags" is named by "tag 'fps'"
            if re.search(r"(?<![A-Za-z_])%s(?![A-Za-z_])" % re.escape(word), problem):
                out.append(k)
                break
    return out


def show_problems(term, found, keys):
    term.say("")
    term.say("The checks found %d problem%s:" % (len(found), "" if len(found) == 1 else "s"))
    hinted = []
    for rel, p in found:
        term.say("  - %s%s" % (rel + ": " if rel else "", p))
        hinted += [k for k in fields_named(p, keys) if k not in hinted]
    if hinted:
        term.say("These questions look related: %s." % ", ".join(hinted))
    return hinted


def new_game(term, a):
    content = Path(a.content)
    gid = a.id
    term.say("A new game page for Walnut Games. It starts as a draft: it stays off the site until the maintainer\n"
             "publishes it after its first played session. One question at a time; Enter takes the [default]\n"
             "or skips an optional one, ? explains the field. Ctrl-C stops.")
    try:
        while True:
            if not gid:
                gid = ask(term, "index", "id")
            if not ID_RE.match(gid):
                term.say("  An id is lower case letters, digits and dashes, at most 64 characters.")
                gid = None
                continue
            if (content / gid).exists():
                term.say("  %s already exists. Pick another id, or use `tools/gamedb/author todo %s` to add to it." % (content / gid, gid))
                gid = None
                continue
            break
        answers = {"index": {"id": gid}}
        term.say("\n--- The game's page (index.md) ---")
        answers["index"] = ask_kind(term, "index", {"id": gid}, skip=("id",))
        term.say("\n--- How it is built (build.toml) ---")
        answers["build"] = ask_kind(term, "build")
        if answers["build"].get("needs_data"):
            term.say("\nThe game needs data the player brings, so its page needs a guide and steps:")
            answers["index"] = ask_kind(term, "index", answers["index"], only=("data_guide", "data_steps"),
                                        others={"build": answers["build"]})
        term.say("\n--- How a session starts the game (rating/test.toml) ---")
        answers["test"] = ask_kind(term, "test")
        term.say("\n--- The Overview text ---")
        term.say("The notes on the game's page: what it is, what a player gets. Optional; free Markdown without a\n"
                 "title line. %s" % ("Type e to write it in your editor." if term.editor() else "One line here; edit index.md later for more."))
        body = ""
        while True:
            raw = term.read("  overview (Enter skips): ").strip()
            if raw.lower() == "e" and term.editor():
                body = term.edit() or ""
            else:
                body = raw
            break
        answers["body"] = body
        keys = sorted({k for kind in ("index", "build", "test") for k in question_keys(kind)})
        apt = None
        if a.apt_index:
            apt = set().union(*(check.apt_index(x) for x in a.apt_index))
        for attempt in range(30):
            write_files(content, gid, answers, term.today)
            found = game_problems(content, gid, apt)
            if not found:
                break
            show_problems(term, found, keys)
            try:
                pick = term.read("Which question do you want to answer again? (a name, or Enter to stop here): ").strip()
            except Ended:
                pick = ""
            if not pick:
                term.say("\nStopped. The files are in %s; fix them by hand, then run `python3 -I tools/gamedb/check.py`." % (content / gid))
                return 1
            kinds = [k for k in ("index", "build", "test") if pick in question_keys(k)]
            if not kinds:
                term.say("  %r is not one of the questions." % pick)
                continue
            kind = kinds[0]
            v = ask(term, kind, pick, answers[kind].get(pick))
            if v is None:
                answers[kind].pop(pick, None)
            else:
                answers[kind][pick] = v
        else:
            term.say("Still problems after 30 rounds; fix the files by hand and run `python3 -I tools/gamedb/check.py`.")
            return 1
    except Ended:
        term.say("\nThe input ended before the questions did. Nothing more was written.")
        return 2
    except KeyboardInterrupt:
        term.say("\nStopped.")
        return 2
    later = [k for kind in ("index", "build") for k in question_keys(kind)
             if need(kind, k) == "later" and k not in answers[kind]]
    term.say("")
    term.say("Done: %s passes the checks. Files written:" % gid)
    for rel in ("index.md", "build.toml", "todo.toml", "rating/test.toml"):
        if (content / gid / rel).is_file():
            term.say("  %s" % (content / gid / rel))
    if later:
        term.say("\nStill empty, needed before the game can be published: %s." % ", ".join(later))
    term.say("\nNext: run `python3 -I tools/gamedb/check.py` for the whole catalog, then commit the folder and open a\n"
             "pull request (CONTRIBUTING.md). The maintainer publishes the page after the first played session.")
    return 0


# ---- a todo entry -----------------------------------------------------------------------------------------

def todo_entry(term, a):
    content = Path(a.content)
    base = content / a.game
    if not (base / "index.md").is_file():
        eng = content.parent / "engines" / a.game
        if (eng / "engine.md").is_file():
            base = eng
        else:
            term.say("No game or engine called %r under %s. The games there: %s" % (
                a.game, content, ", ".join(sorted(p.name for p in content.iterdir() if p.is_dir())[:12]) + ", ..."))
            return 2
    path = base / "todo.toml"
    term.say("A new item for %s's backlog (%s). Enter takes the [default]; ? explains a field." % (a.game, path))
    answers = {}
    try:
        for key in ("kind", "text", "added"):
            answers[key] = ask(term, "todo", key, term.today if key == "added" else answers.get(key))
        for key in ("source", "order", "launcher", "pc"):
            if key in question_keys("todo") and (key == "source" or answers["kind"] == "session"):
                v = ask(term, "todo", key)
                if v is not None:
                    answers[key] = v
        for attempt in range(20):
            old = path.read_text() if path.exists() else ""
            new = old + ("" if not old or old.endswith("\n") else "\n") + ("\n" if old.strip() else "") + \
                "[[item]]\n" + tomlwrite.dumps(answers)
            try:
                data = tomllib.loads(new)
                found = [("todo.toml", e) for e in check.todo_errors(data)] + \
                        [("todo.toml", e) for e in schema.validate_text(new, "todo", path, REPO)]
            except tomllib.TOMLDecodeError as e:
                found = [("todo.toml", "the file doesn't parse: %s" % e)]
            if not found:
                path.write_text(new)
                term.say("\nAdded to %s (the file's comments are as they were)." % path)
                return 0
            show_problems(term, found, list(answers))
            try:
                pick = term.read("Which question do you want to answer again? (a name, or Enter to stop): ").strip()
            except Ended:
                pick = ""
            if not pick:
                term.say("Nothing was written.")
                return 1
            if pick not in answers:
                term.say("  %r is not one of the questions." % pick)
                continue
            answers[pick] = ask(term, "todo", pick, answers[pick])
    except Ended:
        term.say("\nThe input ended before the questions did. Nothing was written.")
        return 2
    except KeyboardInterrupt:
        term.say("\nStopped. Nothing was written.")
        return 2
    return 1


# ---- the played session's form (the fallback for a fetched session without a session.toml) ----------------

def load_session_form():
    """bench/harness/session-form.py: the questions the PS3's form asks, so the two stay one wording"""
    path = REPO / "bench" / "harness" / "session-form.py"
    spec = importlib.util.spec_from_file_location("session_form", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lstat_kind(p):
    try:
        m = os.lstat(p).st_mode
    except OSError:
        return None
    return "link" if stat.S_ISLNK(m) else "dir" if stat.S_ISDIR(m) else "file" if stat.S_ISREG(m) else "other"


def recorded_variant(d):
    """the variant bench.txt names, else base: read as untrusted (a regular file, 1 MB at most, never a link)"""
    p = Path(d) / "bench.txt"
    if lstat_kind(p) != "file":
        return "base"
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            text = f.read(1 << 20).decode("utf-8", "replace")
    except OSError:
        return "base"
    variant = "base"
    for line in text.splitlines():
        k, _, v = line.partition("=")
        if k.strip() == "variant" and submission_check.VARIANT_RE.match(v):
            variant = v
    return variant


def session_text(answers, notes, game, variant, now):
    form = load_session_form()
    data = {"form_version": form.FORM_VERSION}
    data.update({k: answers[k] for k, _, _, _ in form.QUESTIONS})
    controls = form.derived_controls(answers)
    if controls:
        data["controls"] = controls
    data.update({"notes": notes.strip(), "saved": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "form": "pc",
                 "game": game, "variant": variant})
    return "# the end-of-session form, filled in on a PC (tools/gamedb/author session)\n" + tomlwrite.dumps(data)


def write_session(d, text):
    """DIR/session.toml, written through a new file next to it and renamed over (a link there is refused)"""
    final, tmp = Path(d) / "session.toml", Path(d) / ".session.toml.new"
    if lstat_kind(final) == "link":
        raise OSError("session.toml is a link; it is not followed")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, final)
    finally:
        if lstat_kind(tmp):
            os.unlink(tmp)


def session_problems(d, games):
    """[(file, problem)] of a session folder: its session.toml against the form schema, then the submission check"""
    found = []
    f = Path(d) / "session.toml"
    if lstat_kind(f) == "file":
        try:
            text = f.read_text()
        except (OSError, UnicodeDecodeError) as e:
            return [("session.toml", "can't be read: %s" % e)]
        try:
            found += [("session.toml", e) for e in schema.validate_text(text, "form", "gamedb/games/g/rating/sessions/s/form.toml", REPO)]
        except RecursionError:
            found.append(("session.toml", "is nested too deeply to be a form"))
    try:
        submission_check.check_folder(d, submission_check.games_dir_exists(games))
    except submission_check.Refused as e:
        found += [("", submission_check.shown(r, 400)) for r in e.reasons]
    return found


def session_form(term, a):
    """exit 0 the folder passes, 1 problems remain, 2 usage"""
    d = Path(a.dir)
    kind = lstat_kind(d)
    if kind != "dir":
        term.say("%s is not a folder%s." % (submission_check.shown(a.dir), " (a link is not followed)" if kind == "link" else ""))
        return 2
    d = d.absolute()
    game, sid = d.parent.name, d.name
    games = Path(a.games)
    f = d / "session.toml"
    have = lstat_kind(f)
    try:
        if have == "link" or (have not in (None, "file")):
            term.say("session.toml is not a plain file; it is not followed.")
            return 1
        if have is None or a.again:
            term.say("The form for %s/%s, the session you played on the PS3. Answer as you remember it; Enter takes\n"
                     "the [default]; ? explains a question." % (game, sid))
            form = load_session_form()
            answers = {}
            for key, question, options, dflt in form.QUESTIONS:
                answers[key] = ask_choice(term, key, question, options, dflt)
            notes = ask(term, "form", "notes")
            variant = recorded_variant(d)
            for attempt in range(6):
                write_session(d, session_text(answers, notes, game, variant, datetime.datetime.now(datetime.timezone.utc)))
                found = session_problems(d, games)
                mine = [x for x in found if x[0] == "session.toml" or x[1].startswith("session.toml:")]
                if not mine:
                    break
                show_problems(term, found, ["notes"])
                term.say("The notes are the free text, so that is what to change.")
                notes = ask(term, "form", "notes")
        else:
            term.say("%s/%s has its session.toml already; checking it (--again asks the questions again)." % (game, sid))
    except Ended:
        term.say("\nThe input ended before the questions did.")
        return 2
    except KeyboardInterrupt:
        term.say("\nStopped.")
        return 2
    except OSError as e:
        term.say("Could not write session.toml: %s" % e)
        return 1
    found = session_problems(d, games)
    if found:
        term.say("")
        term.say("The folder doesn't pass the check yet:")
        for rel, p in found:
            term.say("  - %s%s" % (rel + ": " if rel else "", p))
        return 1
    term.say("\nThe folder %s/%s passes the check." % (game, sid))
    return 0


def ask_choice(term, key, question, options, dflt):
    """one of a form's choices by number or word; the value"""
    term.say("")
    term.say(question)
    for i, (v, lab) in enumerate(options, 1):
        term.say("  %d) %s%s" % (i, lab, "  [default]" if v == dflt else ""))
    while True:
        raw = term.read("  %s%s: " % (key, " [%s]" % dflt if dflt else "")).strip().lower()
        if raw == "?":
            explain(term, "form", key)
            continue
        if not raw and dflt:
            return dflt
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1][0]
        for v, lab in options:
            if raw and (raw == v or lab.lower().startswith(raw)):
                return v
        term.say("  Type one of the numbers above.")


# ---- the command line ---------------------------------------------------------------------------------------

DESCRIPTION = """\
Add to Walnut Games' database (gamedb/) by answering questions instead of writing TOML by hand.

  author new [ID]            a new game: index.md, build.toml, rating/test.toml and todo.toml in gamedb/games/ID/
  author todo GAME           one more item for a game's (or an engine's) backlog, todo.toml
  author session DIR         the played session's form, for a session folder fetched from the PS3 that has no
                             session.toml (tools/gamedb/rate fetch calls this); DIR is the folder, whose
                             parent's name is the game (submissions/<game>/<id>)

You need Python 3.11 or newer and a clone of the repository; nothing else. Run it from anywhere.
"""

EPILOG = """\
How to add a game, start to finish
  1. Run:  tools/gamedb/author new
  2. Answer each question. Enter takes the value in [brackets] or skips an optional question; `?` explains
     the question and lists the allowed values; a long text can be typed in your editor when $EDITOR is set
     (type `e`). Ctrl-C stops.
  3. The tool writes the folder gamedb/games/<id>/ as a draft (draft = true in index.md) and runs the real
     checks. It lists every problem in plain words and offers to ask the related question again, until
     nothing is left. Type the question's name to answer it again, or press Enter to stop and fix a file by hand.
  4. Run  python3 -I tools/gamedb/check.py  for the whole catalog.
  5. Commit the new folder and open a pull request (CONTRIBUTING.md). The page stays off the site until the
     maintainer publishes it, which happens when the game's first played session is accepted
     (docs/GAMEDB-REVIEW.md).

A game that runs on an engine in gamedb/engines/ also needs `engine` in build.toml and the game listed in the
engine's engine.md; the checks say so when it is missing, and the files are plain text to edit.

Exit status: 0 done and clean, 1 problems remain (the files are written and the problems listed), 2 a usage
error or input that ended early.
"""


def parser():
    ap = argparse.ArgumentParser(prog="author", description=DESCRIPTION, epilog=EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="new|todo|session")
    n = sub.add_parser("new", help="a new game (a draft)", formatter_class=argparse.RawDescriptionHelpFormatter,
                       description="Ask for a new game's fields and write its folder as a draft, then run the checks.\n" + EPILOG)
    n.add_argument("id", nargs="?", help="the game's id (asked when left out)")
    n.add_argument("--content", default=str(CONTENT), help="the games directory (default gamedb/games)")
    n.add_argument("--apt-index", metavar="FILE|URL", action="append",
                   help="also check that the packages exist: a Debian Packages file or its URL (needs the network "
                        "for a URL; check.py's option)")
    t = sub.add_parser("todo", help="append an item to a backlog", description="Ask for a backlog item and append it to "
                       "the game's todo.toml as text, so the file's comments stay as they are.")
    t.add_argument("game", help="a game's id (or an engine's)")
    t.add_argument("--content", default=str(CONTENT), help="the games directory (default gamedb/games)")
    s = sub.add_parser("session", help="the form of a fetched session", description="Fill in session.toml of a session "
                       "folder (submissions/<game>/<id>) that has none, then check the folder as the pull request's "
                       "check does. Exit 0: the folder passes; 1: problems remain, listed; 2: usage.")
    s.add_argument("dir", help="the session folder, .../<game>/<id>")
    s.add_argument("--games", default=str(CONTENT), help="the games directory with <game>/rating/test.toml "
                   "(default gamedb/games)")
    s.add_argument("--again", action="store_true", help="ask the questions even when session.toml exists")
    return ap


def main(argv=None, inp=None, out=None, env=None, today=None):
    ap = parser()
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code not in (0, None) else 0
    term = Terminal(inp, out, env, today)
    if a.cmd == "new":
        return new_game(term, a)
    if a.cmd == "todo":
        return todo_entry(term, a)
    return session_form(term, a)

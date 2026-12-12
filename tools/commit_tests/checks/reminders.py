"""reminders: docs/reminders.toml lists dated reminders ([[reminder]] with due = "YYYY-MM-DD" and what = "...").
A warning for each one past its due date, never an error for a late one; a malformed file is an error.
WALNUT_TODAY=YYYY-MM-DD replaces today's date (the test uses it).
The warnings are the maintainer's own to-do list, so they only print in the maintainer's clone (the one with
walnut-private, tools/private_repo.py). WALNUT_REMINDERS=1 prints them anywhere, =0 never (the test uses it).
The schema check of the file runs everywhere."""
import datetime
import importlib.util
import os
from pathlib import Path
import tomllib

NAME = "reminders"
PATH = "docs/reminders.toml"
TARGETS = (PATH,)
SHARED_INPUTS = ()


def today():
    v = os.environ.get("WALNUT_TODAY")
    return datetime.date.fromisoformat(v) if v else datetime.date.today()


def show_warnings(ctx):
    v = os.environ.get("WALNUT_REMINDERS")
    if v in ("0", "1"):
        return v == "1"
    spec = importlib.util.spec_from_file_location("private_repo", str(Path(__file__).resolve().parents[2] / "private_repo.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.is_maintainer(ctx.root)


def select(ctx):
    """runs on every commit: the warning is the point, not a change to the file"""
    return True, None


def parse(data):
    """([(due date, text)], [schema problems])"""
    try:
        doc = tomllib.loads(data.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        return [], ["not valid TOML: %s" % e]
    bad, out = [], []
    for k in doc:
        if k != "reminder":
            bad.append("unknown top-level key %r (entries are [[reminder]])" % k)
    items = doc.get("reminder", [])
    if not isinstance(items, list):
        return [], bad + ["reminder must be an array of tables ([[reminder]])"]
    for i, e in enumerate(items, 1):
        if not isinstance(e, dict) or set(e) != {"due", "what"}:
            bad.append("entry %d: exactly the keys due and what" % i)
            continue
        what = e["what"]
        if not isinstance(what, str) or not what.strip():
            bad.append("entry %d: what must be a non-empty string" % i)
            continue
        due = e["due"]
        if not isinstance(due, str):
            bad.append("entry %d: due must be a quoted \"YYYY-MM-DD\" string" % i)
            continue
        try:
            out.append((datetime.date.fromisoformat(due), what))
        except ValueError:
            bad.append("entry %d: due %r is not a YYYY-MM-DD date" % (i, due))
    return out, bad


def run(ctx, files):
    data = ctx.read_bytes(PATH)
    if data is None:
        return
    entries, bad = parse(data)
    for b in bad:
        ctx.error(PATH, b)
    if not show_warnings(ctx):
        return
    now = today()
    for due, what in sorted(entries):
        if due <= now:
            ctx.warn(PATH, "reminder due %s (%d days ago): %s" % (due, (now - due).days, what))

#!/usr/bin/env python3
"""private_paths.py: the one list of what must never be public by its path. tools/public-export.sh (what it
drops from every commit), the commit check (tools/commit_tests/checks/private.py), the pre-push hook
(tools/hooks/pre_push.py) and CI all read it.

Two kinds of rule:
  - drops: private by where they are (after the switch, walnut-private tracks them; until then main does and
    the public export removes them): *.local.txt, packages/licensed/, gamedb/*/*/licensed/*, gamedb/**/raw/,
    the top-level private/ (security reviews and audits), and packages/*/<licensed name>/,
    packages/*/*/<licensed name>/. Matched exactly the way git filter-repo
    matches its --path, --path-glob and --path-regex (fnmatch's * crosses /; a glob not ending in * also
    matches as GLOB/*), so filter_repo_args() and dropped() can never disagree;
  - refusals by name: the top-level private/, backups/, firmware/ and .local/ at any depth, *.local.* (but *.example), flash dumps and
    disk images (.bin .img .pup .nor .nand), game data under a licensed package's directory (or game-data,
    quake-data), the game data formats of tools/game_data.py (unless the exact path is allowed in
    tools/game-data-allow.txt) and the leak globs of tools/licensed.py.

  reason(path, licensed_names, globs=(), data_allow=()) -> str | None   why path is private, or None
  dropped(path, licensed_names) -> str | None                          the drop rule path hits
  refusal(path) -> str | None                                          the commit check's by-name rules
  filter_repo_args(licensed_names) -> [str]                            the export's filter-repo arguments

  private_paths.py check [--repo DIR] [-z] [--no-data-allow]
                                                paths on stdin (one per line, or -z: NUL-separated); prints
                                                "PATH: reason" per hit, exit 1 on a hit, 2 when the licensed
                                                names or globs can't be read (fail closed); --no-data-allow:
                                                tools/game-data-allow.txt exempts nothing (the export)
  private_paths.py filter-repo-args NAME...     the export's arguments, one per line (no name: exit 2)
Run it as python3 -I tools/private_paths.py."""
import fnmatch
import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_ALLOW = "tools/game-data-allow.txt"

# --- drops (git filter-repo's --invert-paths list in tools/public-export.sh) -------------------------
DROP_FIXED = (("--path-glob", "*.local.txt"), ("--path", "packages/licensed/"),
              ("--path-glob", "gamedb/*/*/licensed/*"), ("--path-regex", "^gamedb/(.+/)?raw/"),
              ("--path", "private/"))   # the top-level private/: security reviews and audits (walnut-private's)
DROP_PER_NAME = ("packages/*/%s/*", "packages/*/*/%s/*")

# --- refusals by name (the commit check's, and every clone's) -----------------------------------------
PRIVATE_DIRS = ("backups/", "firmware/", ".local/")
LOCAL_RE = re.compile(r"(^|/)[^/]*\.local\.[^/]*$")
DUMP_RE = re.compile(r"\.(bin|img|pup|nor|nand)$", re.I)
MSG_PRIVATE_DIR = "a private path (%s never go into the repository)" % ", ".join(PRIVATE_DIRS)
MSG_LOCAL = ("a private local file (*.local.*: the replace list, the NOR fingerprint and the like are untracked "
             "on purpose; git add -f does not make them committable)")
MSG_DUMP = "a flash dump or disk image by its name (the public export refuses .bin, .img, .pup, .nor, .nand)"
MSG_PRIVATE_TOP = "the top-level private/ (security reviews and audits): walnut-private's, never main's"
# game data inside a licensed package's directory (or game-data-packager's output directories)
LICENSED_DATA_DIRS = ("game-data", "quake-data")
LICENSED_ANY_DEPTH = re.compile(r"^gamedb/(.+/)?licensed/")
LICENSED_DATA_EXT = re.compile(r"\.(pk3|ogz|cfg|dat|zip|ogg|wav|png|jpg)$", re.I)


def filter_repo_args(licensed_names):
    """the --path* arguments tools/public-export.sh passes git filter-repo (with --invert-paths)"""
    out = []
    for opt, val in DROP_FIXED:
        out += [opt, val]
    for n in licensed_names:
        for g in DROP_PER_NAME:
            out += ["--path-glob", g % n]
    return out


def _fr_match(opt, val, path):
    """git filter-repo's own matching (newname() and filename_matches() in git_filter_repo.py)"""
    if opt == "--path":
        n = len(val)
        return path.startswith(val) and (val.endswith("/") or len(path) == n or path[n:n + 1] == "/")
    if opt == "--path-glob":
        if fnmatch.fnmatchcase(path, val):
            return True
        # filter-repo adds GLOB/* (GLOB* when it ends in /) for a glob not ending in *
        return not val.endswith("*") and fnmatch.fnmatchcase(path, val + ("*" if val.endswith("/") else "/*"))
    if opt == "--path-regex":
        return re.search(val, path) is not None
    raise ValueError(opt)


def dropped(path, licensed_names):
    """the drop rule path hits ("--path-glob *.local.txt"), or None"""
    args = filter_repo_args(licensed_names)
    for i in range(0, len(args), 2):
        if _fr_match(args[i], args[i + 1], path):
            return "%s %s" % (args[i], args[i + 1])
    return None


def refusal(path):
    """the commit check's by-name refusal for path (its message), or None"""
    if path.startswith("private/"):
        return MSG_PRIVATE_TOP
    if any(("/" + path).find("/" + d) >= 0 for d in PRIVATE_DIRS):
        return MSG_PRIVATE_DIR
    if LOCAL_RE.search(path) and not path.endswith(".example"):
        return MSG_LOCAL
    if DUMP_RE.search(path):
        return MSG_DUMP
    return None


def _load(name):
    spec = importlib.util.spec_from_file_location(name, str(HERE / ("%s.py" % name)))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_game_data = None


def game_data():
    global _game_data
    if _game_data is None:
        _game_data = _load("game_data")
    return _game_data


def licensed_data(path, licensed_names):
    """game data (by extension) in a directory named for a licensed package, or None"""
    parts = path.lower().split("/")
    dirs = {n.lower() for n in licensed_names} | set(LICENSED_DATA_DIRS)
    if LICENSED_DATA_EXT.search(path) and any(d in dirs for d in parts[:-1]):
        return "game data under a licensed package's directory"
    return None


def reason(path, licensed_names, globs=(), data_allow=()):
    """why path must never be public, or None (the drops and refusals in any case, and gamedb/**/licensed/ at
    any depth, beyond what filter-repo drops). licensed_names: tools/licensed.py names; globs: its leak globs;
    data_allow: the exact paths of tools/game-data-allow.txt (our own files in a game data format)"""
    low = path.lower()
    d = dropped(path, licensed_names) or dropped(low, [n.lower() for n in licensed_names])
    if d:
        return "private by where it is (%s): walnut-private's, never main's" % d
    if LICENSED_ANY_DEPTH.search(low):
        return "private by where it is (a licensed/ directory under gamedb/): walnut-private's, never main's"
    r = refusal(path) or refusal(low) or licensed_data(path, licensed_names)
    if r:
        return r
    if path not in data_allow:
        g = game_data().match(path)
        if g:
            return "game data by its name (%s, in any case)" % g
    if globs:
        lic = _load("licensed")
        g = lic.glob_hit(path, globs)
        if g:
            return "licensed game data (tools/licensed.py leak glob %s)" % g
    return None


def read_data_allow(repo):
    p = Path(repo) / DATA_ALLOW
    out = set()
    if p.is_file():
        for line in p.read_text().splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                out.add(line)
    return out


def main(argv):
    if not argv or argv[0] not in ("check", "filter-repo-args"):
        print(__doc__, file=sys.stderr)
        return 2
    if argv[0] == "filter-repo-args":
        if len(argv) < 2:
            print("private_paths: filter-repo-args: no licensed names (tools/licensed.py names)", file=sys.stderr)
            return 2
        print("\n".join(filter_repo_args(argv[1:])))
        return 0
    repo, zero, no_allow, rest = HERE.parent, False, False, argv[1:]
    while rest:
        a = rest.pop(0)
        if a == "--repo" and rest:
            repo = Path(rest.pop(0))
        elif a == "-z":
            zero = True
        elif a == "--no-data-allow":
            no_allow = True
        else:
            print("private_paths: check: unknown argument %s" % a, file=sys.stderr)
            return 2
    try:
        lic = _load("licensed")
        names = sorted(lic.names(repo))
        globs = lic.globs(repo)
    except Exception as e:  # licensed.Error, OSError: fail closed
        print("private_paths: the licensed names or globs can't be read: %s" % e, file=sys.stderr)
        return 2
    allow = set() if no_allow else read_data_allow(repo)
    data = sys.stdin.buffer.read().decode("utf-8", "surrogateescape")
    paths = data.split("\0") if zero else data.splitlines()
    hit = 0
    for p in dict.fromkeys(paths):      # each path once, in order
        if not p:
            continue
        r = reason(p, names, globs, allow)
        if r:
            print("%s: %s" % (p, r))
            hit = 1
    return hit


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

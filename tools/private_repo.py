#!/usr/bin/env python3
"""private_repo.py: the maintainer's private repository (walnut-private) beside a clone of the public one.

The played sessions' raw files (gamedb/**/raw/), the licensed packages' sources (gamedb/<games|engines>/<id>/
licensed/) and the private lists (tools/*.local.txt) are tracked by a second git directory over the same work
tree: <the main repository's .git>/walnut-private. The maintainer's .git/info/exclude lists those paths (not
.gitignore: walnut-private reads that too, and couldn't see them), so main's own git never sees them. Only the maintainer's main clone has that directory; every other checkout (a
contributor's clone, a linked worktree, a CI checkout) is a "contributor clone", and tools give the same
output there as on the maintainer's clone wherever their output is published.

  private_repo.py mode                       prints "maintainer" or "contributor"
  private_repo.py gitdir [--disk]            prints walnut-private's git directory (exit 1 in a contributor clone);
                                             --disk: only the one beside the git dir, the test switches ignored
  private_repo.py ls-files [-o] [-z] [-- PATHSPEC...]
                                             the files git tracks, from both repositories in the maintainer's
                                             clone (-o: also the untracked ones neither repository ignores)
  private_repo.py setup [--check] [--test]   in the maintainer's clone (make hooks runs it): main's info/exclude
                                             has MAIN_EXCLUDE (missing lines are appended), walnut-private's
                                             info/exclude is PRIVATE_EXCLUDE and its info/attributes
                                             PRIVATE_ATTRIBUTES (written when they have no rule; a file with other
                                             rules is reported, never rewritten); warns about a tools/*.local.txt
                                             walnut-private doesn't track. --check writes nothing. Exit 1 when
                                             something is still wrong; nothing to do in a contributor clone.
                                             It looks for walnut-private on the disk only: the test switches below
                                             count only with --test, and even then never main's own git dir.

The environment: WALNUT_CONTRIBUTOR_MODE=1 makes any clone a contributor clone (tests, and to check what a
contributor sees); WALNUT_PRIVATE_GIT=DIR names walnut-private's git directory (tests; it still counts only in a
main worktree). setup and install.sh (make hooks) ignore both unless given --test: a stale export would otherwise
make setup write walnut-private's rules into the wrong git dir, or --check pass without checking anything.
tools/private-git runs git commands in walnut-private.
Run it as python3 -I tools/private_repo.py."""
import os
import subprocess
import sys
from pathlib import Path

GITDIR_NAME = "walnut-private"
# the two-repository setup (docs/PACKAGING.md "The maintainer's clone and walnut-private"), one list for make hooks
# (setup) and its test against tools/private_paths.py's drops (tools/test_private_paths.py):
# main's .git/info/exclude hides walnut-private's paths from main (not .gitignore, which walnut-private reads too)
MAIN_EXCLUDE = ("gamedb/**/raw/", "gamedb/*/*/licensed/", "tools/*.local.txt", "/private/", "packages/licensed/",
                "/CLAUDE.local.md")
MAIN_EXCLUDE_COMMENT = "# walnut-private's files (the maintainer's clone only; tools/private_repo.py, docs/PACKAGING.md)"
# walnut-private's info/exclude: a whitelist (order matters; every directory on the way down is re-included)
PRIVATE_EXCLUDE = ("*", "!gamedb/", "!gamedb/**/", "!gamedb/**/raw/**", "!gamedb/*/*/licensed/**", "!packages/",
                   "!packages/licensed/", "!packages/licensed/**", "!tools/", "!tools/*.local.txt", "!private/",
                   "!private/**",
                   "!/CLAUDE.local.md")
PRIVATE_EXCLUDE_COMMENT = ("# walnut-private tracks only the private paths (whitelist; every directory on the way "
                           "down is re-included)")
# walnut-private's info/attributes: plain files, never LFS
PRIVATE_ATTRIBUTES = ("* -filter -diff -merge -text",)
GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
           "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")


def _git(root, *args):
    r = subprocess.run(["git", "-C", str(root)] + list(args), capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def toplevel(root="."):
    """the work tree's top directory, or None outside a git work tree"""
    t = _git(root, "rev-parse", "--show-toplevel")
    return Path(t) if t else None


TEST_SWITCHES = ("WALNUT_CONTRIBUTOR_MODE", "WALNUT_PRIVATE_GIT")


def private_gitdir(root=".", test_env=True):
    """walnut-private's git directory when root is in the maintainer's main worktree and it exists, else None.
    test_env=False: the test switches (TEST_SWITCHES) are ignored, only the directory beside the git dir counts"""
    if test_env and os.environ.get("WALNUT_CONTRIBUTOR_MODE") == "1":
        return None
    top = toplevel(root)
    common = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if top is None or common is None:
        return None
    common = Path(common)
    # a linked worktree (its common dir is another checkout's .git) has none of the private files
    if common.resolve() != (top / ".git").resolve():
        return None
    d = Path((test_env and os.environ.get("WALNUT_PRIVATE_GIT")) or common / GITDIR_NAME)
    return d if (d / "HEAD").is_file() else None


def is_maintainer(root="."):
    return private_gitdir(root) is not None


def private_git_cmd(root=".", test_env=True):
    """the argv prefix that runs git in walnut-private over root's work tree (ValueError in a contributor clone)"""
    d = private_gitdir(root, test_env=test_env)
    if d is None:
        raise ValueError("no walnut-private here (a contributor clone)")
    # git variables inherited from a hook or another git command (GIT_INDEX_FILE above all) would point this
    # command at main's index or objects: clear them, so it only ever reads and writes walnut-private
    unset = [a for v in GIT_ENV for a in ("-u", v)]
    return ["env"] + unset + ["git", "--git-dir=%s" % d, "--work-tree=%s" % toplevel(root)]


def ls_files(root=".", pathspecs=(), others=False):
    """the tracked files under pathspecs (relative to the top), sorted; in the maintainer's clone walnut-private's
    files too. others: also the untracked files the repository in question doesn't ignore."""
    top = toplevel(root)
    if top is None:
        raise ValueError("%s is not in a git work tree" % root)
    extra = ["--others", "--exclude-standard"] if others else []
    cmds = [["git", "-C", str(top)]]
    if is_maintainer(root):
        cmds.append(private_git_cmd(root) + ["-C", str(top)])
    out = set()
    for c in cmds:
        r = subprocess.run(c + ["ls-files", "-z", "--cached"] + extra + ["--"] + list(pathspecs),
                           capture_output=True)
        if r.returncode:
            raise ValueError("git ls-files failed: %s" % r.stderr.decode(errors="replace").strip())
        out.update(x for x in r.stdout.decode("utf-8", "surrogateescape").split("\0") if x)
    return sorted(out)


def rules(path):
    """the rule lines of an exclude or attributes file (no comments, no blank lines), [] when it is missing"""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="surrogateescape")
    except FileNotFoundError:
        return []
    return [ln.rstrip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def _append(path, comment, lines):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_bytes() if path.exists() else b""
    with open(path, "ab") as f:
        if old and not old.endswith(b"\n"):
            f.write(b"\n")
        f.write(("\n".join(([comment] if comment else []) + list(lines)) + "\n").encode())


def setup(root=".", write=True, out=sys.stdout, test_env=False):
    """checks (and with write, completes) the maintainer's two-repository setup; True when it is right. The test
    switches count only with test_env (setup --test)"""
    def say(s):
        print(s, file=out)

    if not test_env:
        ignored = [v for v in TEST_SWITCHES if os.environ.get(v)]
        if ignored:
            say("private_repo: setup ignores %s (test switches; setup --test honours them)" % " and ".join(ignored))
    d = private_gitdir(root, test_env=test_env)
    if d is None:
        return True
    top = toplevel(root)
    common = Path(_git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    ok = True
    if d.resolve() == common.resolve():
        say("!! %s is main's own git dir, not walnut-private: nothing written (WALNUT_PRIVATE_GIT?)" % d)
        return False

    main_ex = common / "info" / "exclude"
    have = rules(main_ex)
    missing = [ln for ln in MAIN_EXCLUDE if ln not in have]
    if missing and write:
        text = main_ex.read_text(errors="surrogateescape") if main_ex.exists() else ""
        _append(main_ex, None if MAIN_EXCLUDE_COMMENT in text.splitlines() else MAIN_EXCLUDE_COMMENT, missing)
        say(">> %s: added walnut-private's paths (%s), so main doesn't see them" % (main_ex, " ".join(missing)))
    elif missing:
        say("!! %s lacks walnut-private's paths %s: main's git status shows the private files (make hooks adds them)"
            % (main_ex, " ".join(missing)))
        ok = False
    for path, want, comment, what in ((d / "info" / "exclude", PRIVATE_EXCLUDE, PRIVATE_EXCLUDE_COMMENT, "whitelist"),
                                      (d / "info" / "attributes", PRIVATE_ATTRIBUTES, None, "attributes")):
        have = rules(path)
        if have == list(want):
            continue
        if not have and write:
            _append(path, comment, want)
            say(">> %s: walnut-private's %s written" % (path, what))
        elif not have:
            say("!! %s has no rules: walnut-private's %s is missing (make hooks writes it)" % (path, what))
            ok = False
        else:
            say("!! %s is not walnut-private's %s (left alone; docs/PACKAGING.md): its rules should be exactly:\n   %s"
                % (path, what, "\n   ".join(want)))
            ok = False
    # main's .gitignore lists some tools/*.local.txt, which hides a new one from walnut-private: add -f it
    r = subprocess.run(private_git_cmd(root, test_env=test_env) + ["-C", str(top), "ls-files", "-z", "--", "tools/"],
                       capture_output=True)
    tracked = set(r.stdout.decode("utf-8", "surrogateescape").split("\0")) if r.returncode == 0 else set()
    for f in sorted((top / "tools").glob("*.local.txt")):
        rel = "tools/" + f.name
        if f.is_file() and rel not in tracked:
            say("!! %s is not in walnut-private (main's .gitignore hides it from walnut-private's status): "
                "tools/private-git add -f %s, then commit it there" % (rel, rel))
    return ok


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "mode":
        print("maintainer" if is_maintainer() else "contributor")
        return 0
    if cmd == "gitdir":
        if rest not in ([], ["--disk"]):
            print("private_repo: gitdir [--disk]", file=sys.stderr)
            return 2
        d = private_gitdir(test_env=not rest)
        if d is None:
            print("private_repo: no walnut-private here (a contributor clone)", file=sys.stderr)
            return 1
        print(d)
        return 0
    if cmd == "ls-files":
        others = zero = False
        specs = []
        while rest:
            a = rest.pop(0)
            if a == "-o":
                others = True
            elif a == "-z":
                zero = True
            elif a == "--":
                specs = rest
                break
            else:
                print("private_repo: ls-files: unknown option %s" % a, file=sys.stderr)
                return 2
        try:
            files = ls_files(".", specs, others)
        except ValueError as e:
            print("private_repo: %s" % e, file=sys.stderr)
            return 2
        sys.stdout.write("".join(f + ("\0" if zero else "\n") for f in files))
        return 0
    if cmd == "setup":
        if any(a not in ("--check", "--test") for a in rest):
            print("private_repo: setup [--check] [--test]", file=sys.stderr)
            return 2
        return 0 if setup(".", write="--check" not in rest, test_env="--test" in rest) else 1
    print("private_repo: unknown command %s" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

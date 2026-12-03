#!/usr/bin/env python3
"""private_repo.py: the maintainer's private repository (walnut-private) beside a clone of the public one.

The played sessions' raw files (gamedb/**/raw/), the licensed packages' sources (gamedb/<games|engines>/<id>/
licensed/) and the private lists (tools/*.local.txt) are tracked by a second git directory over the same work
tree: <the main repository's .git>/walnut-private. The maintainer's .git/info/exclude lists those paths (not
.gitignore: walnut-private reads that too, and couldn't see them), so main's own git never sees them. Only the maintainer's main clone has that directory; every other checkout (a
contributor's clone, a linked worktree, a CI checkout) is a "contributor clone", and tools give the same
output there as on the maintainer's clone wherever their output is published.

  private_repo.py mode                       prints "maintainer" or "contributor"
  private_repo.py gitdir                     prints walnut-private's git directory (exit 1 in a contributor clone)
  private_repo.py ls-files [-o] [-z] [-- PATHSPEC...]
                                             the files git tracks, from both repositories in the maintainer's
                                             clone (-o: also the untracked ones neither repository ignores)

The environment: WALNUT_CONTRIBUTOR_MODE=1 makes any clone a contributor clone (tests, and to check what a
contributor sees); WALNUT_PRIVATE_GIT=DIR names walnut-private's git directory (tests; it still counts only in a
main worktree). tools/private-git runs git commands in walnut-private.
Run it as python3 -I tools/private_repo.py."""
import os
import subprocess
import sys
from pathlib import Path

GITDIR_NAME = "walnut-private"
GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
           "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")


def _git(root, *args):
    r = subprocess.run(["git", "-C", str(root)] + list(args), capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def toplevel(root="."):
    """the work tree's top directory, or None outside a git work tree"""
    t = _git(root, "rev-parse", "--show-toplevel")
    return Path(t) if t else None


def private_gitdir(root="."):
    """walnut-private's git directory when root is in the maintainer's main worktree and it exists, else None"""
    if os.environ.get("WALNUT_CONTRIBUTOR_MODE") == "1":
        return None
    top = toplevel(root)
    common = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if top is None or common is None:
        return None
    common = Path(common)
    # a linked worktree (its common dir is another checkout's .git) has none of the private files
    if common.resolve() != (top / ".git").resolve():
        return None
    d = Path(os.environ.get("WALNUT_PRIVATE_GIT") or common / GITDIR_NAME)
    return d if (d / "HEAD").is_file() else None


def is_maintainer(root="."):
    return private_gitdir(root) is not None


def private_git_cmd(root="."):
    """the argv prefix that runs git in walnut-private over root's work tree (ValueError in a contributor clone)"""
    d = private_gitdir(root)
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


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "mode":
        print("maintainer" if is_maintainer() else "contributor")
        return 0
    if cmd == "gitdir":
        d = private_gitdir()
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
    print("private_repo: unknown command %s" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

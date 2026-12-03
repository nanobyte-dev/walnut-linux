"""gitfiles.py: directory listings that skip git-ignored files (editor swap and backup files, see .gitignore)."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import private_repo  # noqa: E402


def not_ignored(paths):
    """the paths (Path objects) git does not ignore; all of them when git cannot tell (no repository)"""
    paths = list(paths)
    if not paths:
        return paths
    try:
        r = subprocess.run(["git", "-C", str(paths[0].parent), "check-ignore", "-z", "--stdin"],
                           input="\0".join(str(p.absolute()) for p in paths) + "\0", capture_output=True, text=True)
        if r.returncode not in (0, 1):
            return paths
    except OSError:
        return paths
    bad = set(x for x in r.stdout.split("\0") if x)
    bad -= _private(paths[0].parent, [p for p in paths if str(p.absolute()) in bad])
    return [p for p in paths if str(p.absolute()) not in bad]


def _private(root, paths):
    """the absolute names of those ignored paths that walnut-private tracks (a session's raw/ folder, once the main
    repository ignores it): listings keep them on the maintainer's clone. Empty in a contributor clone"""
    if not paths or not private_repo.is_maintainer(root):
        return set()
    try:
        top = private_repo.toplevel(root)
        files = private_repo.ls_files(root, [":(literal)" + str(p.absolute().relative_to(top)) for p in paths if p.absolute().is_relative_to(top)], others=True)
    except (ValueError, OSError):
        return set()
    return {str(p.absolute()) for p in paths
            if any(str(top / f) == str(p.absolute()) or str(top / f).startswith(str(p.absolute()) + "/") for f in files)}


def iterdir(d):
    """Path(d).iterdir() without the git-ignored entries"""
    return not_ignored(Path(d).iterdir())

"""private: nothing private gets into a commit (it can't be skipped). It reads the added lines
(`git diff --cached -U0`; --all: every tracked file) and the commit message, and refuses
  - a match of the private patterns: tools/public-replace.local.txt (untracked; a linked worktree reads the
    main worktree's file when it has none of its own: the text the public export
    replaces; $WALNUT_PUBLIC_REPLACE adds its list to it, as tools/public-export.sh reads it) plus, when it exists, the
    untracked tools/commit-private.local.txt; both in git filter-repo's --replace-text syntax (one per
    line: literal text, literal:TEXT, regex:RE or glob:G, each optionally followed by ==>REPLACEMENT).
    The replace list is required in the maintainer's clone (walnut-private in the common git dir: the main
    clone and its linked worktrees), with at least one pattern: without it nothing can be checked, so every
    commit is refused. A clone with neither the list nor walnut-private is a contributor's (or CI's): the
    private-text part is skipped with a notice, since the maintainer's pre-push guard checks private text
    before anything reaches main. No environment variable changes which kind of clone it is. A list that
    exists is always used. Binary files are scanned as bytes (up to 64 MB each).
    A finding names the list and its line, never the text it matched;
  - a match of tools/commit-warn.local.txt (untracked, same syntax; the developer's LAN addresses, MAC and disk
    serial): a warning for now, moved to commit-private.local.txt to make it an error;
  - secrets: private key blocks, GitHub, GitLab, AWS, Slack, Google and Anthropic/OpenAI API tokens;
  - the NOR dump by content: a blob (or a .gz/.xz/.bz2/.zst/.zip/.tar member of one, two levels deep, up to
    64 MB out) whose hashed windows or SHA-256 match tools/nor-fingerprint.local.txt (untracked, mode 600, made
    by tools/nor_fingerprint.py make; hashes only). Without that file a warning says the content check is off;
  - new paths under backups/ (the NOR dump), firmware/ or .local/ (at any depth), *.local.* files, and files the
    public export refuses by name (.bin, .img, .pup, .nor, .nand: flash dumps and disk images): the rules are
    tools/private_paths.py's refusal(), one list with the export, the pre-push hook and CI;
  - walnut-private's paths (gamedb/**/raw/, gamedb/*/*/licensed/, *.local.txt: tools/private_paths.py's drops)
    staged in main, in every clone (tools/private_repo.py: they belong to walnut-private);
  - images under gamedb/games/**/rating/ committed as files instead of Git LFS pointers;
  - paths of licensed game data (tools/licensed.py file: the leak globs, matched case-insensitively), and the
    game data formats the gamedb's licensed and data_setup games use (tools/game_data.py: WAD, MPQ, AGG, PK3, PAK, GRP, the
    SCUMM files, ...) by name in any case, and by magic bytes (IWAD/PWAD, MPQ, Quake's PACK), unless the exact
    path is in tools/game-data-allow.txt (our own files)."""
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path, PurePath

NAME = "private"
TARGETS = ("**",)
SHARED_INPUTS = ()
REPLACE = "tools/public-replace.local.txt"
FINGERPRINT = "tools/nor-fingerprint.local.txt"
DATA_ALLOW = "tools/game-data-allow.txt"
MIN_CONTENT = 64 << 10     # smaller files can't hold a dump, or an archive of one
LOCAL = "tools/commit-private.local.txt"
GITDIR_NAME = "walnut-private"     # tools/private_repo.py's: the maintainer's private repository, in the common git dir
WARN_LIST = "tools/commit-warn.local.txt"   # untracked, same syntax: the LAN identifiers (addresses, MAC, serial); a match warns
SCISSORS = "# ------------------------ >8 ------------------------"
# tools/licensed.py beside this check's own tools/ (the pinned copy when the hook runs it), never the checkout's
LICENSED_PY = Path(__file__).resolve().parents[2] / "licensed.py"


def _private_paths():
    """tools/private_paths.py, found beside this check's own tools/: the private-path rules, one list with the
    public export, the pre-push hook and CI"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("private_paths", str(Path(__file__).resolve().parents[2] / "private_paths.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LFS_IMAGES = ("gamedb/games/**/rating/**/*.jpg", "gamedb/games/**/rating/**/*.jpeg", "gamedb/games/**/rating/**/*.png",
              "gamedb/games/**/rating/sessions/**/shots/**")
DASH5 = "-" * 5
SECRETS = (
    ("a private key block", re.compile(DASH5 + "BEGIN ([A-Z0-9]+ )*PRIVATE KEY( BLOCK)?" + DASH5)),
    ("a GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b")),
    ("a GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b")),
    ("an AWS access key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("a Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("a Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("an Anthropic or OpenAI API key", re.compile(r"\bsk-(ant-|proj-|svcacct-|admin-)[A-Za-z0-9_-]{20,}|\bsk-[A-Za-z0-9]{40,}")),
    ("a password in a URL", re.compile(r"\b[a-z][a-z0-9+.-]*://[A-Za-z0-9._~%-]+:[^\s/@$]{3,}@")),
    ("a netrc or apt auth.conf login", re.compile(r"\bmachine\s+\S+\s+login\s+[^\s%<$]\S*\s+password\s+[^\s%<$\"'{]\S*")),
)


def glob_to_regex(g):
    """git filter-repo's glob: fnmatch without the anchors"""
    rx = fnmatch.translate(g)
    for end in (r")\Z", r")\z"):
        if rx.startswith("(?s:") and rx.endswith(end):
            return rx[4:-len(end)]
    return rx


def select(ctx):
    """always: the message is scanned even when nothing is staged (--allow-empty, a merge)"""
    return True, [c for c in ctx.changes]


def load_patterns(path, label):
    """[(label:line, compiled regex)] of a replace-text file, filter-repo's way (rsplit on ==>)"""
    out = []
    with open(path, "rb") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip(b"\r\n").rstrip(b"\r")
            if b"==>" in line:
                line = line.rsplit(b"==>", 1)[0]
            if line.startswith(b"regex:"):
                rx = re.compile(line[6:])
            elif line.startswith(b"glob:"):
                rx = re.compile(glob_to_regex(line[5:].decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape"))
            else:
                if line.startswith(b"literal:"):
                    line = line[8:]
                if not line:
                    continue
                rx = re.compile(re.escape(line))
            out.append(("%s line %d" % (label, n), rx))
    return out


def main_worktree(ctx):
    """the root of the main worktree when ctx.root is a linked one (git worktree add), else None: the
    untracked pattern lists live in the main worktree only"""
    try:
        r = subprocess.run(["git", "-C", str(ctx.root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    common = Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None
    if common is None or common.name != ".git":
        return None
    main = common.parent
    try:
        if main.resolve() == Path(ctx.root).resolve():
            return None
    except OSError:
        return None
    return main


def private_list(ctx, rel):
    """the path of the untracked list REL: this worktree's, else the main worktree's (a linked worktree has
    none of its own); None when neither has it"""
    if ctx.exists(rel):
        return str(ctx.path(rel))
    main = main_worktree(ctx)
    if main is not None and (main / rel).is_file():
        return str(main / rel)
    return None


def replace_lists(ctx):
    """[(path, what)] of the replace lists that exist: the untracked default (this worktree's, else the main
    worktree's) and $WALNUT_PUBLIC_REPLACE, which adds to it (a clone without the default points at the real list
    that way; it never replaces the default: a stale variable must not shrink what is checked)"""
    out = []
    default = private_list(ctx, REPLACE)
    if default:
        out.append((default, REPLACE))
    extra = os.environ.get("WALNUT_PUBLIC_REPLACE")
    if extra and os.path.isfile(extra) and not (default and os.path.samefile(default, extra)):
        out.append((extra, "$WALNUT_PUBLIC_REPLACE"))
    return out


def walnut_private_here(ctx):
    """True when walnut-private's git dir is in this clone's common git dir (the maintainer's clone, or a linked
    worktree of it), and when that can't be told (fail closed). Read from the disk only: the git variables are
    cleared (git resolves the repository from ctx.root) and no WALNUT_* variable counts, so nothing in the
    environment can turn the maintainer's clone into a contributor's (tools/private_repo.py's is_maintainer()
    honours WALNUT_CONTRIBUTOR_MODE and says no in a linked worktree: not usable here)"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        r = subprocess.run(["git", "-C", str(ctx.root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.SubprocessError):
        return True
    common = r.stdout.strip()
    if r.returncode or not common or not os.path.isabs(common):
        return True
    # any walnut-private entry counts, a broken one (no HEAD) too: only its absence makes a contributor clone
    return os.path.lexists(os.path.join(common, GITDIR_NAME))


def patterns(ctx):
    """the private patterns (in a contributor clone, which has no list: only tools/commit-private.local.txt's, if
    any; the secrets are looked for anyway), or None when the maintainer's clone can't be checked (an error says so)"""
    lists = replace_lists(ctx)
    if not lists:
        if not walnut_private_here(ctx):
            ctx.notice(None, "no %s and no walnut-private: a contributor clone, so private text isn't checked here "
                       "(the maintainer's pre-push guard checks it before anything reaches main)" % REPLACE)
            local = private_list(ctx, LOCAL)
            return load_patterns(local, LOCAL) if local else []
        ctx.error(None, "no %s (the private replace list, untracked): nothing can be checked for private text, so "
                  "nothing is committed. Copy it from your private notes (tools/public-export.sh reads it too)" % REPLACE)
        return None
    pats = []
    for path, label in lists:
        pats += load_patterns(path, label)
        if os.stat(path).st_mode & 0o077:
            ctx.warn(None, "%s is readable by others (mode %o): chmod 600, it names what the public export hides"
                     % (label, os.stat(path).st_mode & 0o777))
    if not pats:
        ctx.error(None, "%s has no pattern: nothing can be checked for private text, so nothing is committed" % REPLACE)
        return None
    local = private_list(ctx, LOCAL)
    if local:
        pats += load_patterns(local, LOCAL)
    return pats


def scan(ctx, pats, where, lines):
    """lines: [(line number, bytes)]"""
    for n, line in lines:
        for label, rx in pats:
            if rx.search(line):
                ctx.error(where, "line %s: matches a private pattern (%s)" % (n, label))
        s = line.decode("utf-8", "replace")
        for what, rx in SECRETS:
            if rx.search(s):
                ctx.error(where, "line %s: looks like %s" % (n, what))


def added_lines(ctx):
    """{path: [(line number, bytes)]} of the lines the changes add"""
    if ctx.mode == "all":
        out = {}
        for p in ctx.tracked():
            b = ctx.read_bytes(p)
            if b is None or b"\0" in b[:8192] or len(b) > 8 << 20:
                continue
            out[p] = list(enumerate(b.split(b"\n"), 1))
        return out
    if ctx.mode == "hook":
        args = ["diff", "--cached", ctx.base or "4b825dc642cb6eb9a060e54bf8d69288fbee4904"]
    else:
        args = ["diff", ctx.base, ctx.head]
    r = subprocess.run(["git", "-C", str(ctx.root), "-c", "core.quotepath=off", *args, "-U0", "--no-color",
                        "--no-ext-diff", "--no-textconv", "-M", "--src-prefix=a/", "--dst-prefix=b/"],
                       capture_output=True, check=True)
    out, cur, n, prev = {}, None, 0, b""
    for line in r.stdout.split(b"\n"):
        if line.startswith(b"+++ ") and prev.startswith(b"--- "):   # a file header (an added "++ x" line is no header)
            cur = unquote(line[4:])
            cur = cur[2:] if cur and cur.startswith("b/") else None
        elif line.startswith(b"diff --git "):
            cur = None
        elif line.startswith(b"@@"):
            m = re.match(rb"@@ -\S+ \+(\d+)", line)
            n = int(m[1]) if m else 0
        elif cur and line.startswith(b"+"):
            out.setdefault(cur, []).append((n, line[1:]))
            n += 1
        prev = line
    # binary files: git shows no lines, so their bytes (as they will be committed) are scanned whole
    for c in ctx.changes:
        if c.status in ("A", "M", "R") and c.path not in out:
            b = ctx.staged_bytes(c.path)
            if b and b"\0" in b[:8192] and len(b) <= 64 << 20:
                out[c.path] = [("(binary)", b)]
    return out


def unquote(b):
    """a diff header's path: git's C-style quoting ("b/a\"b") undone"""
    if not b.startswith(b'"'):
        return b.decode("utf-8", "surrogateescape")
    body, out, i = b[1:-1] if b.endswith(b'"') else b[1:], bytearray(), 0
    esc = {b"n": b"\n", b"t": b"\t", b'"': b'"', b"\\": b"\\", b"a": b"\a", b"b": b"\b", b"f": b"\f", b"r": b"\r", b"v": b"\v"}
    while i < len(body):
        ch = body[i:i + 1]
        if ch == b"\\" and i + 1 < len(body):
            nx = body[i + 1:i + 2]
            if nx in esc:
                out += esc[nx]; i += 2  # noqa: E702
                continue
            if body[i + 1:i + 4].isdigit():
                out.append(int(body[i + 1:i + 4], 8)); i += 4  # noqa: E702
                continue
        out += ch
        i += 1
    return bytes(out).decode("utf-8", "surrogateescape")


def licensed_hits(ctx, paths):
    if not paths:
        return []
    r = subprocess.run([sys.executable, "-I", str(LICENSED_PY), "--repo", str(ctx.root), "file", *paths], cwd=ctx.root,
                       capture_output=True, text=True)
    hits = [ln.rsplit(" ", 1) for ln in r.stdout.splitlines() if " " in ln]
    # exit 1 is "a path matched"; a crash exits 1 too (a traceback, no hit printed): that is a failure
    if r.returncode not in (0, 1) or (r.returncode == 1 and not hits) or "Traceback" in r.stderr:
        ctx.error(None, "tools/licensed.py file failed (exit %d): %s" % (r.returncode, r.stderr.strip()[-300:]))
        return []
    return hits


def nor_module():
    """tools/nor_fingerprint.py, found beside this check's own tools/ (a scratch repository has none)"""
    import importlib.util
    path = Path(__file__).resolve().parents[2] / "nor_fingerprint.py"
    spec = importlib.util.spec_from_file_location("nor_fingerprint", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def dump_present(ctx):
    """backups/ (this worktree's, else the main worktree's) holds a file of 1 MiB or more"""
    dirs = [Path(ctx.root) / "backups"]
    main = main_worktree(ctx)
    if main is not None:
        dirs.append(main / "backups")
    for d in dirs:
        try:
            if any(f.is_file() and f.stat().st_size >= 1 << 20 for f in d.iterdir()):
                return True
        except OSError:
            pass
    return False


def fingerprints(ctx):
    """(module, [fingerprints]): this worktree's (else the main worktree's) list and $WALNUT_NOR_FINGERPRINT;
    ([], warns) when there is none"""
    nf = nor_module()
    paths = []
    own = private_list(ctx, FINGERPRINT)
    if own:
        paths.append(own)
    extra = os.environ.get("WALNUT_NOR_FINGERPRINT")
    if extra and os.path.isfile(extra) and not (own and os.path.samefile(own, extra)):
        paths.append(extra)
    fps = []
    for path in paths:
        try:
            fps.append(nf.load(path))
        except (OSError, ValueError) as e:
            ctx.error(None, "the NOR fingerprint list can't be read: %s" % e)
    if not fps and dump_present(ctx):
        ctx.warn(None, "backups/ holds a file of 1 MiB or more (the NOR dump?) but no NOR fingerprint loads (%s): the "
                 "content guard is OFF on this machine. python3 -I tools/nor_fingerprint.py make backups/<dump>" % FINGERPRINT)
    elif not paths:
        ctx.notice(None, "no %s: the NOR dump is only recognised by its path and extension, not by its content "
                 "(python3 -I tools/nor_fingerprint.py make backups/<dump>)" % FINGERPRINT)
    return nf, fps


def data_allowed(ctx):
    out = set()
    if ctx.exists(DATA_ALLOW):
        for line in ctx.read(DATA_ALLOW).splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                out.add(line)
    return out


def game_data_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("game_data", str(Path(__file__).resolve().parents[2] / "game_data.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lfs_dir(ctx):
    r = subprocess.run(["git", "-C", str(ctx.root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       capture_output=True, text=True)
    return os.path.join(r.stdout.strip(), "lfs", "objects") if r.returncode == 0 and r.stdout.strip() else None


def content_of(ctx, nf, path, b):
    """the bytes to look at for path: an LFS pointer is followed to the local object (None: not there)"""
    oid = nf.lfs_oid(b)
    if oid is None:
        return b
    d = lfs_dir(ctx)
    obj = nf.lfs_read(d, oid) if d else None
    if obj is None:
        ctx.warn(path, "a Git LFS pointer whose object is not in this clone's LFS store (or is over 64 MB): its content was not looked into")
    return obj


def data_checks(ctx, files, nf=None, fps=()):
    """game data formats: by name (new paths), by first bytes (new and changed files, LFS objects followed), and
    inside archives (member names and first bytes); the exact paths of tools/game-data-allow.txt are ours"""
    gd = game_data_module()
    nf = nf or nor_module()
    allow = data_allowed(ctx)
    for c in files:
        if c.status not in ("A", "R", "*", "M") or c.path in allow:
            continue
        if c.status != "M":
            g = gd.match(c.path)
            if g:
                ctx.error(c.path, "game data by its name (%s, in any case): never in the repository "
                          "(our own file: list the exact path in %s)" % (g, DATA_ALLOW))
                continue
        b = ctx.staged_bytes(c.path)
        if not b:
            continue
        b = content_of(ctx, nf, c.path, b)
        if not b:
            continue
        what = gd.magic(b[:1 << 20])
        if what:
            ctx.error(c.path, "%s by its first bytes: never in the repository (our own file: list the exact path in %s)"
                      % (what, DATA_ALLOW))
            continue
        if len(b) >= MIN_CONTENT and len(b) <= 64 << 20:
            hits, notes = nf.check_blob(list(fps), b, c.path, game_data=gd)
            for where, w, kind in hits:
                if kind == "data":
                    ctx.error(c.path, "%s: %s (our own file: list the exact path in %s)" % (where, w, DATA_ALLOW))
            for n in notes:
                ctx.warn(c.path, n)


def content_checks(ctx, files, nf, fps):
    if not fps:
        return
    for c in files:
        if c.status not in ("A", "M", "R", "*"):
            continue
        b = ctx.staged_bytes(c.path)
        if b is None:
            continue
        b = content_of(ctx, nf, c.path, b)
        if b is None or len(b) < MIN_CONTENT:
            continue
        if len(b) > 64 << 20:
            ctx.warn(c.path, "larger than 64 MB: not looked into for the NOR dump's content")
            continue
        hits, notes = nf.check_blob(fps, b, c.path)
        for where, what, kind in hits:
            if kind == "nor":
                ctx.error(c.path, "the NOR dump by content (%s: %s): it never goes into the repository" % (where, what))
        for n in notes:
            ctx.warn(c.path, n)


def run(ctx, files):
    nf, fps = fingerprints(ctx)
    data_checks(ctx, files, nf, fps)
    content_checks(ctx, files, nf, fps)
    warn_path = private_list(ctx, WARN_LIST)
    if warn_path:
        wp = load_patterns(warn_path, WARN_LIST)
        for path, lines in sorted(added_lines(ctx).items()):
            for n, line in lines:
                for label, rx in wp:
                    if rx.search(line):
                        ctx.warn(path, "line %s: has a LAN identifier (%s): use a documentation address "
                                 "(192.0.2.x, 198.51.100.x, 00:00:5e:00:53:xx) or read it from config" % (n, label))
    pats = patterns(ctx)
    if pats is not None:
        for path, lines in sorted(added_lines(ctx).items()):
            scan(ctx, pats, path, lines)
        if ctx.message:
            msg = ctx.message.split("\n" + SCISSORS, 1)[0]   # git commit -v: the diff below the line is not the message
            scan(ctx, pats, "the commit message", list(enumerate(msg.encode("utf-8", "surrogateescape").split(b"\n"), 1)))
    new = [c.path for c in files if c.status in ("A", "R", "*", "M")]
    pp = _private_paths()
    for p in new:
        why = pp.refusal(p)
        if why:
            ctx.error(p, why)
        if any(PurePath(p).full_match(g) for g in LFS_IMAGES):
            b = ctx.staged_bytes(p)
            if b is not None and nor_module().lfs_oid(b) is None:
                ctx.error(p, "a rating image or session file stored as a plain file, not a Git LFS pointer "
                          "(.gitattributes: is git-lfs installed? git add it again)")
    walnut_private_paths(ctx, pp, new)
    for p, g in licensed_hits(ctx, [c.path for c in files if c.status in ("A", "R", "*")]):
        ctx.error(p, "licensed game data (tools/licensed.py leak glob %s): never in the repository" % g)



def walnut_private_paths(ctx, pp, paths):
    """the paths walnut-private tracks (gamedb/**/raw/, gamedb/*/*/licensed/, *.local.txt: tools/private_paths.py's
    drops) are refused in main, in every clone: the maintainer's (in case .git/info/exclude lost its lines), a linked
    worktree, a contributor's (nobody adds them to main; CI refuses them too)"""
    if not paths:
        return
    r = subprocess.run([sys.executable, "-I", str(LICENSED_PY), "--repo", str(ctx.root), "names"], cwd=ctx.root,
                       capture_output=True, text=True)
    if r.returncode:
        ctx.error(None, "tools/licensed.py names failed (exit %d): walnut-private's paths can't be told apart: %s"
                  % (r.returncode, r.stderr.strip()[-300:]))
        return
    names = r.stdout.split()
    for p in paths:
        d = pp.dropped(p, names)
        if d:
            ctx.error(p, "walnut-private's file (%s), never main's: commit it with tools/private-git (is "
                      ".git/info/exclude missing the private paths?)" % d)

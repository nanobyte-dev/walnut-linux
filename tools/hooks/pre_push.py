#!/usr/bin/env python3
"""pre_push.py REMOTE URL < refs: git's pre-push hook. make hooks (tools/hooks/install.sh) copies this file and
everything it reads (the modules, the allow lists) from main's last commit into the common git dir
(<.git>/walnut-guard/) and installs .git/hooks/pre-push, a stub that runs that pinned copy: what a checked-out
branch or an uncommitted edit says the guard is never decides. With GitHub's main as the primary repository
nothing rewrites history any more, so this is the barrier: it fails closed.

The destination decides what runs, never a local file or setting. The URL is the one git passes (insteadOf
applied), normalised (scheme, user@, :port, host case, owner/repository case, trailing / and .git); the whole
repository path must match, never a prefix; anything odd in it (#, ?, an unusual character in the host) makes
it unknown:
  - private: git@git.tibich.com:chibicitiberiu/ps3-linux (the old private repository, which holds the private
    files until the switch, and read-only after it) and github.com/nanobyte-dev/walnut-linux-private
    (walnut-private's remote): allowed unscanned;
  - fork: github.com/<owner>/walnut-linux of any owner but nanobyte-dev (a contributor's fork);
  - upstream: github.com/nanobyte-dev/walnut-linux, and every URL that is none of the above (an ssh Host alias,
    a mirror, a local path, a fork under another name): it can't be told apart from upstream, so it is upstream.
The private lists (tools/public-replace.local.txt with at least one pattern, tools/nor-fingerprint.local.txt:
this worktree's and the main worktree's, both read when both exist) are required for upstream, and for any push
from the maintainer's clone (walnut-private beside it, or any list present: a fork is public too); without them
the push is refused. Then every commit being pushed is checked one by one: every object it adds (so a text added
and removed again inside the range is still found), the contents of the Git LFS objects its pointers name (read
the way git-lfs reads a pointer), file names, commit and tag messages, ref names, for
  - private paths (tools/private_paths.py: walnut-private's paths, backups/, dumps, game data, licensed globs),
  - the private replace list (and tools/commit-private.local.txt), the NOR dump by content, secrets,
  - the blobs of tools/public-strip-blobs.txt,
  - AI attribution trailers in commit and tag messages (the lines tools/commit_tests/run.py strips),
  - a change to .lfsconfig (it would send later LFS uploads elsewhere).
A fork push from a contributor clone (no lists, no walnut-private) runs the contributor checks: paths by name,
secrets and .lfsconfig.
What the destination already has is what it says it has (git ls-remote URL, the oids that exist here), never a
local remote-tracking ref (a renamed remote or a fetch into another remote's namespace can put private commits
there); when it can't be asked, the whole history being pushed is checked. Every git call runs with
GIT_NO_REPLACE_OBJECTS (git push ignores git replace, so the checks must too), and a push while refs/replace/ or
info/grafts exists is refused. An LFS endpoint set in git config or .lfsconfig (lfs.url, remote.*.lfsurl, and
their push forms) refuses every push, private ones too. When every check passes it runs Git LFS's own pre-push
(git lfs pre-push REMOTE URL, the same refs on stdin).

pre_push.py --private-repo REMOTE URL: walnut-private's own pre-push (tools/hooks/install.sh installs it in its
git dir): every URL that isn't one of the private ones above is refused.
Run it as python3 -I .../pre_push.py."""
import importlib.util
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
ZERO = "0" * 40
REPLACE = "tools/public-replace.local.txt"
FINGERPRINT = "tools/nor-fingerprint.local.txt"
LOCAL = "tools/commit-private.local.txt"
STRIP = "public-strip-blobs.txt"          # beside this copy of the tools (the pinned one)
SCAN_ALLOW = "public-scan-allow.txt"
MAX_SHOWN = 40
# the pinned guard (tools/hooks/install.sh copies these from main's last commit into <common dir>/walnut-guard/):
# this file, what it and the commit hooks import, the allow lists; GUARD_DIRS whole
GUARD = ("tools/hooks/pre_push.py", "tools/hooks/pre-commit", "tools/hooks/commit-msg", "tools/private_paths.py",
         "tools/public-scan.py", "tools/licensed.py", "tools/licensed-files.txt", "tools/game_data.py",
         "tools/nor_fingerprint.py", "tools/private_repo.py", "tools/public-scan-allow.txt",
         "tools/public-strip-blobs.txt", "tools/game-data-allow.txt")
GUARD_DIRS = ("tools/commit_tests",)
GUARD_OPTIONAL = ("tools/game-data-allow.txt",)
MAIN = "refs/heads/main"
EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

GITHUB_HOSTS = ("github.com", "www.github.com", "ssh.github.com")
UPSTREAM = ("github.com", "nanobyte-dev/walnut-linux")
UPSTREAM_OWNER = "nanobyte-dev"
FORK_REPO = "walnut-linux"
# allowed unscanned: they hold (or will hold) the private files on purpose
PRIVATE = (("git.tibich.com", "chibicitiberiu/ps3-linux"),     # origin until the switch, read-only after it
           ("github.com", "nanobyte-dev/walnut-linux-private"))  # walnut-private's remote
OWNER_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\Z")
SCHEME_RE = re.compile(r"([a-z][a-z0-9+.-]*)://(.*)\Z", re.I | re.S)
SCP_RE = re.compile(r"(?:[A-Za-z0-9._~%+-]*@)?([A-Za-z0-9.-]+):(.*)\Z", re.S)
AUTHORITY_RE = re.compile(r"[A-Za-z0-9._~%:@!$&'()*+,;=-]*\Z")
HOST_RE = re.compile(r"[a-z0-9.-]+\Z")
LFS_ENDPOINT_RE = r"^(lfs\.(push)?url|remote\..*\.lfs(push)?url)$"
TRANSPORTS = ("https", "ssh", "git+ssh", "ssh+git")   # encrypted only: http:// and git:// are unknown (upstream)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- the destination -----------------------------------------------------------------------------
def parse_url(url):
    """(host, repository path) of a git URL, normalised for comparison; None for anything else (a local path,
    file://, a transport helper, a URL whose host a client could read differently)"""
    url = url.strip()
    if not url or url.startswith("-") or "#" in url or "?" in url or any(c.isspace() or ord(c) < 32 for c in url):
        return None
    m = SCHEME_RE.match(url)
    if m:
        scheme, rest = m[1].lower(), m[2]
        if scheme not in TRANSPORTS:
            return None
        auth, _, path = rest.partition("/")
        if not AUTHORITY_RE.match(auth) or auth.count("@") > 1:
            return None
        host = auth.rsplit("@", 1)[-1].split(":", 1)[0]
        try:
            parsed = urllib.parse.urlsplit(url).hostname
        except ValueError:
            return None
        if (parsed or "").rstrip(".") != host.lower().rstrip("."):
            return None
    else:
        if "::" in url or "/" in url.split(":", 1)[0] or ":" not in url:   # git: a colon before any slash is scp-like
            return None
        m = SCP_RE.match(url)
        if not m:
            return None
        host, path = m[1], m[2]
    host = host.lower().rstrip(".")
    if not HOST_RE.match(host):
        return None
    path = path.strip("/")
    if path.lower().endswith(".git"):
        path = path[:-4]
    path = path.strip("/").lower()
    if not host or not path:
        return None
    return host, path


def classify(url):
    """"private", "fork", "upstream" (github.com/nanobyte-dev/walnut-linux) or "unknown" (treated as upstream)"""
    hp = parse_url(url)
    if hp is None:
        return "unknown"
    host, path = hp
    if host in GITHUB_HOSTS:
        host = "github.com"
    if (host, path) in PRIVATE:
        return "private"
    if (host, path) == UPSTREAM:
        return "upstream"
    if host == "github.com":
        parts = path.split("/")
        if len(parts) == 2 and parts[1] == FORK_REPO and parts[0] != UPSTREAM_OWNER and OWNER_RE.match(parts[0]):
            return "fork"
    return "unknown"


def shown(url):
    """url without a user:password@ (a token in an https URL never reaches the terminal or a log)"""
    return re.sub(r"^([a-z][a-z0-9+.-]*://)[^/]*@", r"\1", url, flags=re.I)


# --- git -------------------------------------------------------------------------------------------
def git(root, *args, inp=None, check=True):
    r = subprocess.run(["git", "-C", str(root), *args], input=inp, capture_output=True)
    if check and r.returncode:
        raise OSError("git %s: %s" % (" ".join(args[:3]), r.stderr.decode("utf-8", "replace").strip()))
    return r.stdout


def common_dir(root):
    return Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())


def main_worktree(root):
    """the main worktree's top when root is a linked worktree, else None"""
    common = common_dir(root)
    if common.name != ".git" or common.parent.resolve() == Path(root).resolve():
        return None
    return common.parent


def private_lists(root, rel):
    """the untracked list rel: this worktree's and the main worktree's (both when both exist: a stale copy in a
    linked worktree must not shrink what is checked)"""
    out = []
    for top in (Path(root), main_worktree(root)):
        if top is not None and (top / rel).is_file() and not any(os.path.samefile(top / rel, o) for o in out):
            out.append(top / rel)
    return out


def maintainer_clone(root):
    """walnut-private is beside this clone's git dir (a linked worktree of the maintainer's clone counts too;
    WALNUT_CONTRIBUTOR_MODE doesn't make it a contributor clone here)"""
    if (common_dir(root) / "walnut-private" / "HEAD").is_file():
        return True
    d = os.environ.get("WALNUT_PRIVATE_GIT")
    return bool(d) and (Path(d) / "HEAD").is_file()


def existing(root, oids):
    """the oids of oids that exist in this repository"""
    if not oids:
        return set()
    out = git(root, "cat-file", "--batch-check", inp="".join(o + "\n" for o in oids).encode()).decode()
    return {ln.split()[0] for ln in out.splitlines() if ln and not ln.endswith(" missing")}


def remote_bases(root, url, kind):
    """(what the destination has that exists here, None) from git ls-remote URL; (set(), why) when it can't be
    asked, or when its answer may not be what push sees: only GitHub (upstream, a fork) is asked, and only when
    git ls-remote would talk to the URL itself (no insteadOf rewrite, no remote of that name). Then nothing
    counts as already there"""
    if kind not in ("upstream", "fork"):
        return set(), "only GitHub's answer is trusted"
    if url.startswith("-") or "::" in url:
        return set(), "a transport helper URL"
    r = subprocess.run(["git", "-C", str(root), "ls-remote", "--get-url", "--end-of-options", url], capture_output=True)
    if r.returncode or r.stdout.decode("utf-8", "surrogateescape").strip() != url:
        return set(), "git ls-remote would ask another URL"
    try:
        r = subprocess.run(["git", "-C", str(root), "ls-remote", "--end-of-options", url], capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=180, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except (OSError, subprocess.SubprocessError) as e:
        return set(), str(e)
    if r.returncode:
        return set(), r.stderr.decode("utf-8", "replace").strip()[-200:]
    oids = {ln.split()[0] for ln in r.stdout.decode("utf-8", "replace").splitlines()
            if ln and re.match(r"[0-9a-f]{40}\s", ln)}
    return existing(root, oids), None


def rewrite_rules(root):
    """[(key, value)] of every url.<base>.insteadOf and pushInsteadOf in git config"""
    out = git(root, "config", "-z", "--get-regexp", r"^url\..*\.(push)?insteadof$", check=False).decode(
        "utf-8", "surrogateescape")
    return [tuple(e.split("\n", 1)) for e in out.split("\0") if "\n" in e]


def push_destination(root, remote, url):
    """why git lfs pre-push could upload somewhere other than url (None when it can't): it always uploads to the
    named remote's last push URL, so a remote must have exactly one, and it must be the URL git passed; and it
    rewrites URLs its own way (pushInsteadOf even on an explicit pushurl, which git doesn't), so no rewrite rule
    may match the URL being pushed to"""
    urls, raw = [url], []
    if remote != url:
        r = subprocess.run(["git", "-C", str(root), "remote", "get-url", "--all", "--push", "--end-of-options", remote],
                           capture_output=True)
        if r.returncode == 0:      # a named remote (whatever its name holds: spaces, dots; a .git/remotes file too)
            urls = [u for u in r.stdout.decode("utf-8", "surrogateescape").split("\n") if u]
            raw = [u for u in git(root, "config", "--get-all", "remote.%s.pushurl" % remote, check=False).decode(
                "utf-8", "surrogateescape").split("\n") if u]
    for key, value in rewrite_rules(root):
        hit = [u for u in set(urls + raw + [url]) if value and u.startswith(value)]
        if hit:
            return ("a URL rewrite rule (%s) matches the URL being pushed to: git lfs pre-push rewrites URLs on its own "
                    "terms and could upload elsewhere. Remove the rule or use the URL it gives directly" % key)
    if remote == url or len(urls) == 1 and urls[0] == url and not raw[1:]:
        return None
    if len(urls) != 1:
        return ("the remote %s has %d push URLs: git lfs pre-push uploads to the last one whatever push is being "
                "checked. Give it one (git remote set-url --push), push to each remote separately" % (shown(remote), len(urls)))
    if urls[0] != url:
        return "the URL being pushed to isn't the remote %s's push URL (%s)" % (shown(remote), shown(urls[0]))
    return None


def hidden_history(root):
    """why git could show the checks other objects than push sends: refs/replace/ (also off through
    GIT_NO_REPLACE_OBJECTS) and info/grafts; None when neither exists"""
    if git(root, "for-each-ref", "--count=1", "refs/replace/").strip():
        return ("refs/replace/ has refs (git replace): git push sends the original objects, not the replacements. "
                "Remove them (git replace -d, or git for-each-ref refs/replace/) before pushing")
    if (common_dir(root) / "info" / "grafts").exists():
        return "info/grafts exists: grafts change what history looks like to the checks. Remove it before pushing"
    return None


def lfs_endpoints(root):
    """the LFS endpoint settings git lfs pre-push would follow instead of the remote's own: git config's and the
    work tree's .lfsconfig"""
    out = []
    r = git(root, "config", "--get-regexp", LFS_ENDPOINT_RE, check=False).decode().splitlines()
    out += ["%s (git config)" % ln.split()[0] for ln in r if ln]
    # git-lfs reads .lfsconfig from the work tree, else the index, else HEAD; any of them may hold an endpoint
    lfsconfig = Path(root) / ".lfsconfig"
    sources = [(["-f", str(lfsconfig)], ".lfsconfig")] if lfsconfig.is_file() else []
    for blob, label in ((":.lfsconfig", "the index's .lfsconfig"), ("HEAD:.lfsconfig", "HEAD's .lfsconfig")):
        if subprocess.run(["git", "-C", str(root), "cat-file", "-e", blob], capture_output=True).returncode == 0:
            sources.append((["--blob", blob], label))
    for args, label in sources:
        r = git(root, "config", *args, "--get-regexp", LFS_ENDPOINT_RE, check=False).decode().splitlines()
        out += ["%s (%s)" % (ln.split()[0], label) for ln in r if ln]
    return out


def guard_list(root):
    """the files the pinned guard holds, from main's last commit: GUARD (but an optional one main lacks) and every
    file under GUARD_DIRS; OSError when main lacks a required one"""
    if not git(root, "rev-parse", "-q", "--verify", MAIN + "^{commit}", check=False).strip():
        raise OSError("no branch main: the guard is pinned from main's last commit")
    tracked = set(git(root, "ls-tree", "-r", "-z", "--name-only", MAIN, "--", *GUARD, *GUARD_DIRS).decode(
        "utf-8", "surrogateescape").split("\0")) - {""}
    missing = [f for f in GUARD if f not in tracked and f not in GUARD_OPTIONAL]
    if missing:
        raise OSError("main has no %s" % ", ".join(missing))
    return sorted(tracked)


def guard_stale(root):
    """why the pinned copy this file belongs to isn't main's last commit (None when it is): a guard fix on main
    counts only after make hooks"""
    pin = TOOLS.parent
    want = guard_list(root)
    have = sorted(str(p.relative_to(pin)) for p in pin.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    if set(have) != set(want):
        return "the pinned files aren't main's list (%s)" % ", ".join(sorted(set(have) ^ set(want))[:5])
    out = git(root, "cat-file", "--batch", inp="".join("%s:%s\n" % (MAIN, f) for f in want).encode())
    i = 0
    for f in want:
        nl = out.index(b"\n", i)
        size = int(out[i:nl].split()[2])
        if out[nl + 1:nl + 1 + size] != (pin / f).read_bytes():
            return "%s differs from main's" % f
        i = nl + 1 + size + 1
    return None


# --- the checks ------------------------------------------------------------------------------------
class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def error(self, where, what):
        self.errors.append((where, what))

    def warn(self, where, what):
        self.warnings.append((where, what))


def commit_paths(root, revs):
    """{path: first commit} of every path a commit in revs adds or changes, against each parent (-m) and for root
    commits too: a private path whose blob is already public never shows in the object list"""
    raw = git(root, "-c", "core.quotepath=off", "log", "-z", "--format=%x01%H", "-m", "--root", "--no-renames",
              "--name-only", "--diff-filter=AMTCR", *revs, "--")
    out, cur, after_head = {}, None, False
    for tok in raw.decode("utf-8", "surrogateescape").split("\0"):
        if tok.startswith("\x01"):
            cur, after_head = tok[1:].strip(), True
            continue
        if after_head and tok.startswith("\n"):
            tok = tok[1:]
        after_head = False
        if tok:
            out.setdefault(tok, cur)
    return out


def messages(root, revs, tips):
    """[(what, message)] of the commits in revs and the annotated tags among the tips (and the tags they point at)"""
    raw = git(root, "log", "-z", "--format=%H%n%B", *revs, "--").decode("utf-8", "surrogateescape")
    out = []
    for ent in raw.split("\0"):
        if ent:
            sha, _, msg = ent.partition("\n")
            out.append(("commit %s" % sha[:10], msg))
    for t in tips:
        seen = set()
        while t not in seen and git(root, "cat-file", "-t", t).decode().strip() == "tag":
            seen.add(t)
            body = git(root, "cat-file", "tag", t).decode("utf-8", "surrogateescape")
            head, _, msg = body.partition("\n\n")
            out.append(("tag %s" % t[:10], msg))
            t = next((ln[7:].strip() for ln in head.splitlines() if ln.startswith("object ")), t)
    return out


def licensed_sets(root, tips):
    """tools/licensed.py's names and leak globs: the union of the work tree's, main's last commit's and each pushed
    tip's (a checked-out branch can't shrink them; a new licensed package counts at once)"""
    lic = _load("licensed", TOOLS / "licensed.py")
    names, globs = set(lic.names(root)), list(lic.globs(root))
    revs = list(tips)
    if git(root, "rev-parse", "-q", "--verify", "refs/heads/main^{commit}", check=False).strip():
        revs.append("refs/heads/main")
    for t in revs:
        c = git(root, "rev-parse", "-q", "--verify", t + "^{commit}", check=False).decode().strip()
        if not c:
            continue
        tree = lic.Tree(root, c)
        names |= set(lic.names_of(tree))
        globs += [g for g in lic.globs_of(tree) if g not in globs]
    return sorted(names), globs


def check(root, tips, bases, refs, full, lists):
    """the findings (Report) for the objects of tips not in bases"""
    rep = Report()
    revs = list(tips) + ["--not"] + sorted(bases)
    pp = _load("private_paths", TOOLS / "private_paths.py")
    scanner = _load("public_scan", TOOLS / "public-scan.py")
    private = scanner.load_private()
    nor = scanner.load_nor()
    # 1. paths, commit by commit
    names, globs = licensed_sets(root, tips)
    allow_data = pp.read_data_allow(TOOLS.parent)
    for path, sha in sorted(commit_paths(root, revs).items()):
        why = pp.reason(path, names, globs, allow_data)
        if why:
            rep.error("%s (commit %s)" % (path, sha[:10]), why)
        elif path == ".lfsconfig":
            rep.error("%s (commit %s)" % (path, sha[:10]), "a change to .lfsconfig (it decides where git lfs uploads): "
                      "never through a push; the owner changes it by hand")
    # 2. content: every object, LFS contents, names, commit and tag messages
    patterns, fps = [], []
    if full:
        for path, label in lists["replace"]:
            patterns += private.load_patterns(str(path), label)
        for path in lists["local"]:
            patterns += private.load_patterns(str(path), LOCAL)
        fps = [nor.load(str(p)) for p in lists["fingerprint"]]
    lfs = scanner.lfs_dir(str(root))
    allow = scanner.read_allow(str(TOOLS / SCAN_ALLOW))
    for where, what, kind in sorted(set(scanner.scan(str(root), patterns, private.SECRETS, allow, nor, fps, lfs, tuple(revs)))):
        if not full and what.startswith("not looked into"):
            rep.warn(where, what)
        else:
            rep.error(where, what)
    if full:
        # 3. ref names
        for ref in refs:
            for label, rx in patterns:
                if rx.search(ref.encode("utf-8", "surrogateescape")):
                    rep.error("a ref name being pushed", "matches a private pattern (%s)" % label)
        # 4. the stripped blobs
        ids = set(re.findall(r"^[0-9a-f]{40}", (TOOLS / STRIP).read_text(), re.M))
        for sha, path in scanner.objects(str(root), tuple(revs)):
            if sha in ids:
                rep.error(path or sha[:10], "a blob of tools/%s (left out of the public history)" % STRIP)
        # 5. attribution trailers, in commit and tag messages
        run = _load("commit_tests_run", TOOLS / "commit_tests" / "run.py")
        for what, msg in messages(root, revs, tips):
            if any(run.TRAILER_RE.match(ln) for ln in msg.split("\n")):
                rep.error(what, "an AI attribution line in the message (Co-Authored-By: Claude..., Claude-Session:, "
                          "Generated with [Claude Code])")
    return rep


def find_lists(root):
    """{"replace": [(path, label)], "fingerprint": [path], "local": [path]}, and the problems that make them
    unusable for a push that needs them"""
    probs = []
    defaults = private_lists(root, REPLACE)
    replace = [(p, REPLACE) for p in defaults]
    extra = os.environ.get("WALNUT_PUBLIC_REPLACE")
    if extra and os.path.isfile(extra) and not any(os.path.samefile(p, extra) for p in defaults):
        replace.append((Path(extra), "$WALNUT_PUBLIC_REPLACE"))
    if not defaults:
        probs.append("no %s (the private replace list)" % REPLACE)
    else:
        priv = _load("private", TOOLS / "commit_tests" / "checks" / "private.py")
        if not any(priv.load_patterns(str(p), REPLACE) for p in defaults):
            probs.append("%s has no pattern" % REPLACE)
    fps = private_lists(root, FINGERPRINT)
    if not fps:
        probs.append("no %s (the NOR fingerprint)" % FINGERPRINT)
    nf = _load("nor_fingerprint", TOOLS / "nor_fingerprint.py")
    for fp in fps:
        try:
            nf.load(str(fp))
        except (OSError, ValueError) as e:
            probs.append("%s can't be read: %s" % (fp, e))
    extra_fp = os.environ.get("WALNUT_NOR_FINGERPRINT")
    if extra_fp and os.path.isfile(extra_fp) and not any(os.path.samefile(p, extra_fp) for p in fps):
        fps.append(Path(extra_fp))
    if not (TOOLS / STRIP).is_file():
        probs.append("no tools/%s in the guard's pinned copy (make hooks)" % STRIP)
    return {"replace": replace, "fingerprint": fps, "local": private_lists(root, LOCAL)}, probs


def say(*lines):
    for ln in lines:
        print("pre-push: " + ln, file=sys.stderr)


def lfs_upload_check(root, argv, stdin, full, lists):
    """the objects git lfs pre-push would upload (its own range, from --dry-run), read from the local store and
    checked like every other object: a hit, or an object that can't be read, refuses (findings: [(where, what)])"""
    r = subprocess.run(["git", "lfs", "pre-push", "--dry-run", *argv], input=stdin, capture_output=True, cwd=str(root))
    if r.returncode:
        return [("git lfs pre-push --dry-run", "failed (exit %d): %s" % (
            r.returncode, r.stderr.decode("utf-8", "replace").strip()[-200:]))]
    scanner = _load("public_scan", TOOLS / "public-scan.py")
    private, nor = scanner.load_private(), scanner.load_nor()
    patterns = []
    fps = []
    if full:
        for path, label in lists["replace"]:
            patterns += private.load_patterns(str(path), label)
        for path in lists["local"]:
            patterns += private.load_patterns(str(path), LOCAL)
        fps = [nor.load(str(p)) for p in lists["fingerprint"]]
    lfs = scanner.lfs_dir(str(root))
    out = []
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        m = re.fullmatch(r"push ([0-9a-f]{64}) => (.*)", line)
        if not m:      # an output this check doesn't understand: nothing it lists is trusted
            out.append(("git lfs pre-push --dry-run", "an output line this check can't read: %r" % line[:80]))
            continue
        oid, name = m[1], m[2]
        if oid == EMPTY_SHA256:     # git-lfs lists every empty file; there is nothing in it to upload or check
            continue
        where = "LFS object %s (%s)" % (oid[:10], name)
        body = nor.lfs_read(lfs, oid)
        if body is None:
            out.append((where, "not looked into: not in the local LFS store, or over 64 MB"))
            continue
        for label, rx in patterns:
            if rx.search(body):
                out.append((where, "matches a private pattern (%s)" % label))
        text = body.decode("latin-1")
        for what, rx in private.SECRETS:
            if rx.search(text):
                out.append((where, "looks like %s" % what))
        if fps and len(body) >= 64 << 10:
            hits, notes = nor.check_blob(fps, body, where)
            out += [(where, "the NOR dump by content (%s: %s)" % (w, h)) for w, h, _ in hits]
            out += [(where, "not looked into: " + n) for n in notes]
    return out


def chain_lfs(argv, stdin):
    """Git LFS's own pre-push, with the same refs on stdin (it uploads the LFS objects)"""
    try:
        return subprocess.run(["git", "lfs", "pre-push", *argv], input=stdin).returncode
    except OSError as e:
        say("git lfs pre-push can't run (%s): nothing is pushed" % e)
        return 1


def private_repo_hook(argv):
    """walnut-private's pre-push: only the private repositories"""
    if len(argv) < 2:
        say("usage: pre_push.py --private-repo REMOTE URL")
        return 2
    sys.stdin.buffer.read()
    if classify(argv[1]) == "private":
        return 0
    say("refused: walnut-private (the private files) goes only to %s; %s is not one of them" % (
        " or ".join("%s:%s" % p for p in PRIVATE), shown(argv[1])))
    return 1


def main(argv):
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"   # every git below, and every module's, sees what push sends
    if argv[:1] == ["--private-repo"]:
        return private_repo_hook(argv[1:])
    if argv[:1] == ["--guard-list"]:     # install.sh: what to pin, from main's last commit
        try:
            print("\n".join(guard_list(".")))
        except OSError as e:
            say(str(e))
            return 1
        return 0
    if len(argv) < 2:
        say("usage: pre-push REMOTE URL (git runs it, with the refs being pushed on stdin)")
        return 2
    remote, url = argv[0], argv[1]
    stdin = sys.stdin.buffer.read()
    remote_shown, url_shown = shown(remote), shown(url)
    root = Path(git(".", "rev-parse", "--show-toplevel").decode().strip())
    kind = classify(url)
    try:
        stale = guard_stale(root)
    except (OSError, ValueError) as e:
        stale = str(e)
    if stale:
        say("refused: the pinned push guard isn't main's last commit (%s): run make hooks, then push again" % stale)
        return 1
    dest = push_destination(root, remote, url)
    if dest:
        say("refused: " + dest)
        return 1
    endpoints = lfs_endpoints(root)
    if endpoints:
        say("refused: an LFS endpoint is configured (%s): git lfs pre-push would upload there instead of %s. "
            "Unset it, then push again" % (", ".join(endpoints), url_shown))
        return 1
    if kind == "private":
        say("%s is a private repository (%s): pushed unscanned" % (url_shown, remote_shown))
        return chain_lfs(argv, stdin)
    tips, refs = [], []
    for line in stdin.decode("utf-8", "surrogateescape").splitlines():
        f = line.split()
        if len(f) != 4:
            say("an unexpected line on stdin: nothing is pushed")
            return 1
        lref, loid, rref, roid = f
        refs += [lref, rref]
        if loid != ZERO:
            tips.append(loid)
    lists, probs = find_lists(root)
    maint = maintainer_clone(root)
    has_lists = bool(private_lists(root, REPLACE) or private_lists(root, FINGERPRINT))
    need = kind in ("upstream", "unknown") or maint or has_lists
    if need and probs:
        if kind == "fork":
            why = "a fork is public too, and this is the maintainer's clone (walnut-private or a private list is here)"
        elif kind == "upstream":
            why = "%s is upstream (nanobyte-dev/walnut-linux)" % url_shown
        else:
            why = "%s is not a known fork or private repository, so it counts as upstream" % url_shown
        say("refused: %s, and the private lists a push there is checked against aren't usable:" % why,
            *["  " + p for p in probs],
            "a contributor pushes to their fork (github.com/<you>/walnut-linux) and opens a pull request")
        return 1
    if not tips:
        return chain_lfs(argv, stdin)    # only deletions: nothing new leaves this clone
    hidden = hidden_history(root)
    if hidden:
        say("refused: " + hidden)
        return 1
    bases, why = remote_bases(root, url, kind)
    if why:
        say("note: %s isn't asked what it has (%s): the whole history being pushed is checked" % (url_shown, why))
    try:
        rep = check(root, tips, bases, refs, need, lists)
    except Exception as e:  # a crash is a refusal: nothing unchecked leaves
        say("refused: the checks failed to run (%s: %s)" % (type(e).__name__, e))
        return 1
    for where, what in rep.warnings:
        say("warning: %s: %s" % (where, what))
    what = "full checks" if need else "contributor checks (no private lists here: paths and secrets only)"
    if rep.errors:
        say("refused (%s to %s, %s):" % (remote_shown, url_shown, what))
        for where, w in rep.errors[:MAX_SHOWN]:
            say("  %s: %s" % (where, w))
        if len(rep.errors) > MAX_SHOWN:
            say("  ... and %d more" % (len(rep.errors) - MAX_SHOWN))
        say("nothing was pushed. These commits can't go out as they are (a later commit that removes the text does",
            "not help: every commit is pushed). An agent stops here and reports; it never amends, rebases or resets.")
        return 1
    try:
        lfs_hits = lfs_upload_check(root, argv, stdin, need, lists)
    except Exception as e:  # noqa: BLE001 - a crash is a refusal
        lfs_hits = [("git lfs pre-push --dry-run", "the check failed to run (%s: %s)" % (type(e).__name__, e))]
    if lfs_hits:
        say("refused: what git lfs would upload (its range is its own, not the hook's):")
        for where, w in lfs_hits[:MAX_SHOWN]:
            say("  %s: %s" % (where, w))
        return 1
    say("%s: %s passed" % (url_shown, what))
    return chain_lfs(argv, stdin)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

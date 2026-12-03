#!/usr/bin/env python3
"""public-scan.py REPO [--replace FILE] [--allow FILE] [--enforce] [--range REV...]: the public export's post-scan,
and the pre-push hook's content scan. It reads every object of every ref in REPO (--range: the objects git
rev-list --objects REV... lists, e.g. --range HEAD --not --remotes=github: what a push would send) (blobs of any
kind, binary ones too, the contents of the Git LFS objects their pointers name, file and directory names,
commit and tag messages) and looks for what must never be public: the NOR dump by content (tools/nor-fingerprint.local.txt, made by tools/nor_fingerprint.py: hashed windows and
the SHA-256 of the dump, looked for in every blob and inside .gz/.xz/.bz2/.zst/.zip/.tar members, binary blobs
filter-repo never rewrites included; --fingerprint FILE, $WALNUT_NOR_FINGERPRINT adds one; none: a note on stderr),
a match of the private replace list (tools/public-replace.local.txt,
the same patterns the commit hook reads, tools/commit_tests/checks/private.py load_patterns) and a secret
(the hook's SECRETS: key blocks, tokens, passwords in URLs, netrc logins).

A finding names the object's path (or the commit), the kind and the list line, never the text. Paths
listed in the allow file (default tools/public-scan-allow.txt: one exact repository path per line, # comments;
a pattern is refused) are skipped for SECRETS only, and only when every path the blob was ever added at
is listed: the files that hold the patterns themselves and the fixtures that plant fake secrets. A
private-list match is never allowed. File and directory names are scanned too.

Exit status: 0 clean, or findings in the default warn-only mode (printed as WARN); 1 for a NOR dump found by content
in any mode (the dump is never uploaded), and for any finding with
--enforce; 2 the repository or a list can't be read. tools/public-export.sh passes --enforce when
WALNUT_EXPORT_SCAN=enforce.
Run it as python3 -I tools/public-scan.py.
"""
import argparse
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_BLOB = 64 << 20


def load_private():
    spec = importlib.util.spec_from_file_location("private", os.path.join(HERE, "commit_tests", "checks", "private.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_nor():
    spec = importlib.util.spec_from_file_location("nor_fingerprint", os.path.join(HERE, "nor_fingerprint.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_allow(path):
    """the exact blob paths whose secret-like text is allowed (never a pattern: a broad line would switch
    the secret checks off for everything it matches)"""
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            if any(c in line for c in "*?[]") or line.startswith("/") or ".." in line.split("/"):
                raise ValueError("%s line %d: only exact repository paths are allowed, not a pattern" % (path, n))
            out.append(line)
    return out


def blob_paths(repo, revs=("--all",)):
    """{blob sha: every path it was added at}: rev-list --objects names a blob once, but the same bytes can
    sit at several paths and only a path-by-path look keeps an allowed path from covering another"""
    out = {}
    raw = git(repo, "log", *revs, "-m", "--raw", "--no-abbrev", "--no-renames", "--format=", "-z", "--")
    parts = raw.split(b"\0")
    i = 0
    while i < len(parts):
        meta = parts[i]
        if meta.startswith(b":"):
            f = meta.split()
            if len(f) >= 5 and i + 1 < len(parts):
                out.setdefault(f[3].decode(), set()).add(parts[i + 1].decode("utf-8", "surrogateescape"))
            i += 2
        else:
            i += 1
    return out


def tree_names(data):
    """the entry names of a raw tree object"""
    names, i = [], 0
    while i < len(data):
        sp = data.index(b" ", i)
        nul = data.index(b"\0", sp)
        names.append(data[sp + 1:nul])
        i = nul + 21
    return names


def git(repo, *args, inp=None):
    """git in repo, with GIT_NO_REPLACE_OBJECTS: refs/replace/ would show the scan other objects than git push
    sends (pack-objects ignores replacements)"""
    r = subprocess.run(["git", "-C", repo, *args], input=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       env=dict(os.environ, GIT_NO_REPLACE_OBJECTS="1"))
    if r.returncode:
        raise OSError("git %s: %s" % (" ".join(args), r.stderr.decode("utf-8", "replace").strip()))
    return r.stdout


def objects(repo, revs=("--all",)):
    """[(sha, path or None)] of every object reachable from any ref (revs: from what those rev-list arguments name)"""
    out = []
    for line in git(repo, "rev-list", "--objects", *revs, "--").decode("utf-8", "surrogateescape").splitlines():
        sha, _, path = line.partition(" ")
        out.append((sha, path or None))
    return out


def batch(repo, shas):
    """(sha, type, data) for each sha, through one cat-file --batch"""
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         env=dict(os.environ, GIT_NO_REPLACE_OBJECTS="1"))
    import threading

    def feed():
        for s in shas:
            p.stdin.write(s.encode() + b"\n")
        p.stdin.close()
    t = threading.Thread(target=feed)
    t.start()
    for _ in shas:
        head = p.stdout.readline().split()
        if len(head) != 3:
            raise OSError("git cat-file: unexpected answer %r" % head)
        size = int(head[2])
        data = p.stdout.read(size)
        p.stdout.read(1)
        yield head[0].decode(), head[1].decode(), data
    t.join()
    p.wait()


def scan(repo, patterns, secrets, allow, nor=None, fps=(), lfs=None, revs=("--all",)):
    """[(where, what, kind)]; kind: "nor" (the dump), "secret", "private" (a private pattern, or an object that
    could not be looked into)"""
    findings = []
    seen = set()
    objs = objects(repo, revs)
    paths = {}
    for sha, path in objs:
        paths.setdefault(sha, path)
    where_added = blob_paths(repo, revs)
    for sha, typ, data in batch(repo, list(paths)):
        if sha in seen:
            continue
        seen.add(sha)
        if typ == "tree":
            # file and directory names: the replace list does not rewrite paths
            for name in tree_names(data):
                for label, rx in patterns:
                    if rx.search(name):
                        findings.append(("a file or directory name in tree %s" % sha[:10],
                                         "matches a private pattern (%s)" % label, "private"))
                text = name.decode("latin-1")
                for what, rx in secrets:
                    if rx.search(text):
                        findings.append(("a file or directory name in tree %s" % sha[:10], "looks like %s" % what, "secret"))
            continue
        where = paths[sha] or ("%s %s" % (typ, sha[:10]))
        if len(data) > MAX_BLOB:
            findings.append((where, "skipped: larger than 64 MB", "private"))
            continue
        # a Git LFS pointer: the object is what gets pushed, so its content is scanned as well
        bodies = [data]
        oid = nor.lfs_oid(data) if nor else None
        if oid is not None:
            body = nor.lfs_read(lfs, oid) if lfs else None
            if body is None:
                findings.append((where, "not looked into: a Git LFS pointer whose object is not in the LFS store "
                                 "(or is over 64 MB)", "private"))
            else:
                bodies.append(body)
        elif nor and lfs:
            # not a pointer by git-lfs's rules, but it names LFS objects: those in the store are read too
            for o in nor.lfs_oids_loose(data):
                body = nor.lfs_read(lfs, o)
                if body is not None:
                    bodies.append(body)
                elif os.path.isfile(os.path.join(lfs, o[:2], o[2:4], o)):   # there, but over the cap: unread
                    findings.append((where, "not looked into: it names a Git LFS object over 64 MB", "private"))
        for label, rx in patterns:
            if any(rx.search(b) for b in bodies):
                findings.append((where, "matches a private pattern (%s)" % label, "private"))
        if fps:
            for body in bodies:
                if len(body) >= 64 << 10:
                    hits, notes = nor.check_blob(fps, body, where)
                    for w, h, _ in hits:
                        findings.append((where, "the NOR dump by content (%s: %s)" % (w, h), "nor"))
                    for n in notes:
                        findings.append((where, "not looked into: " + n, "private"))
        every = set(where_added.get(sha, ())) | ({paths[sha]} if paths[sha] else set())
        if every and all(q in allow for q in every):
            continue
        for b in bodies:
            text = b.decode("latin-1")
            for what, rx in secrets:
                if rx.search(text):
                    findings.append((where, "looks like %s" % what, "secret"))
    return findings


def lfs_dir(repo):
    """the Git LFS object store of repo (its common git dir's, so a linked worktree finds the main one's)"""
    return os.path.join(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip(), "lfs", "objects")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("repo")
    ap.add_argument("--replace", default=os.environ.get("WALNUT_PUBLIC_REPLACE") or os.path.join(HERE, "public-replace.local.txt"))
    ap.add_argument("--allow", default=os.path.join(HERE, "public-scan-allow.txt"))
    ap.add_argument("--fingerprint", default=None, help="the NOR fingerprint (default: tools/nor-fingerprint.local.txt)")
    ap.add_argument("--lfs", default=None, help="the Git LFS object store to follow pointers into (default: SRC's .git/lfs/objects)")
    ap.add_argument("--enforce", action="store_true")
    ap.add_argument("--range", nargs=argparse.REMAINDER, default=None, metavar="REV",
                    help="scan only what git rev-list --objects REV... lists (the rest of the line)")
    a = ap.parse_args(argv)
    revs = tuple(a.range) if a.range else ("--all",)
    try:
        private = load_private()
        if not os.path.isfile(a.replace):
            raise OSError("no private replace list: %s" % a.replace)
        patterns = private.load_patterns(a.replace, "the private replace list")
        if not patterns:
            raise OSError("the private replace list has no pattern")
        nor = load_nor()
        fpaths = [a.fingerprint or os.path.join(HERE, "nor-fingerprint.local.txt")]
        extra = os.environ.get("WALNUT_NOR_FINGERPRINT")
        if extra and extra not in fpaths:
            fpaths.append(extra)
        fps = [nor.load(q) for q in fpaths if os.path.isfile(q)]
        bdir = os.path.join(os.path.dirname(HERE), "backups")
        if not fps and os.path.isdir(bdir) and any(os.path.getsize(os.path.join(bdir, f)) >= 1 << 20
                                                   for f in os.listdir(bdir) if os.path.isfile(os.path.join(bdir, f))):
            print("WARNING public-scan: backups/ holds a file of 1 MiB or more (the NOR dump?) but no NOR fingerprint "
                  "loads: the content guard is OFF (python3 -I tools/nor_fingerprint.py make backups/<dump>)", file=sys.stderr)
        elif not fps:
            print("public-scan: note: no NOR fingerprint (tools/nor-fingerprint.local.txt): the dump is not looked for by content",
                  file=sys.stderr)
        lfs = a.lfs or (lfs_dir(a.repo) if a.range else os.path.join(os.path.dirname(HERE), ".git", "lfs", "objects"))
        findings = scan(a.repo, patterns, private.SECRETS, read_allow(a.allow), nor, fps, lfs, revs)
    except (OSError, ValueError) as e:  # ValueError: a bad allow file
        print("!! public-scan: %s" % e, file=sys.stderr)
        return 2
    fatal = [f for f in findings if f[2] == "nor"]   # the dump is never uploaded: not an E-switch
    for where, what, kind in sorted(set(findings)):
        print("%s %s: %s" % ("FOUND" if a.enforce or kind == "nor" else "WARN", where, what))
    print("public-scan: %d object(s) read, %d finding(s)%s" % (len(set(o for o, _ in objects(a.repo, revs))), len(set(findings)),
                                                               "" if a.enforce or not findings else " (warn-only)"))
    return 1 if (findings and a.enforce) or fatal else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

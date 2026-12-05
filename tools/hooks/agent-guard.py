#!/usr/bin/env python3
"""PreToolUse hook for Bash (see .claude/settings.json). Reads the hook JSON on stdin, splits
tool_input.command into commands (on ; && || | & newline and parentheses) and refuses, with exit 2
and a reason on stderr:
  - git commit --no-verify, or -n alone or bundled in short flags (-an, -nm)
  - git push --no-verify (push -n is --dry-run and stays allowed)
  - git -c core.hooksPath=..., git config core.hooksPath ..., and the same through the environment:
    GIT_CONFIG_KEY_<n>=core.hooksPath or a GIT_CONFIG_PARAMETERS naming it (before a command, after env, in export)
  - rm, mv, unlink or chmod of .git/index.lock or .git/hooks/*
  - git clean -x or -X (alone or bundled: -fdx): main ignores walnut-private's files, so they would be deleted;
    git clean -e/--exclude '!PATTERN' (a command-line exclude outranks info/exclude: it un-ignores them);
    any git clean in walnut-private (tools/private-git clean, git --git-dir=<...>/walnut-private clean, GIT_DIR=
    <...>/walnut-private git clean), where every main file is untracked
  - git stash -a / --all (bare, push or save): it moves walnut-private's files into a main stash commit
  - gh pr merge --admin: it skips the required checks and the review rule
  - gh api writes (-X/--method other than GET/HEAD, or a POST implied by -f/-F/--input) to a repository's
    contents, git/refs, merges, pulls/<n>/merge, rulesets or branches/<b>/protection (repos/<o>/<r>/..., with
    {owner}/{repo}, a leading /, a full URL or repositories/<id>/...; and orgs/<o>/rulesets): commits, merges and
    rule changes on GitHub that never pass the pre-push guard
  - gh api graphql with "mutation" in a field, or with its query from a file or stdin (-F key=@file, --input),
    which the guard can't read
Only the parsed commands are looked at, never the text of a message. Wrappers (env, sudo, timeout, nice, ...)
and their options are skipped to find the command; bash/sh -c strings are parsed too, and sh SCRIPT ARGS is
read as SCRIPT ARGS. A command it can't parse is parsed again without heredoc bodies and # comments, and refused if it still
can't be parsed and names a guarded operation. It is a backstop for honest mistakes, not a shell parser.
Run as python3 -I."""
import re
import fnmatch
import json
import posixpath
import shlex
import sys

SEPARATORS = {";", "&&", "||", "|", "&", "|&", "(", ")", "\n", ";;", "`"}
WRAPPERS = {"env", "sudo", "command", "nice", "ionice", "time", "exec", "nohup", "builtin", "stdbuf", "timeout"}
# wrapper options that take a value (the next word, or the rest of the word): skipped with it
WRAPPER_VALUES = {
    "env": (set("uCS"), {"--unset", "--chdir", "--split-string"}),
    "sudo": (set("ugCDhprtTUR"), {"--user", "--group", "--close-from", "--chdir", "--host", "--prompt", "--role",
                                  "--type", "--command-timeout", "--other-user", "--chroot"}),
    "timeout": (set("sk"), {"--signal", "--kill-after"}),
    "nice": (set("n"), {"--adjustment"}),
    "ionice": (set("cnpPu"), {"--class", "--classdata", "--pid", "--pgid", "--uid"}),
    "stdbuf": (set("ioe"), {"--input", "--output", "--error"}),
    "time": (set("fo"), {"--format", "--output"}),
    "exec": (set("a"), set()),
}
DECLARE = {"export", "declare", "typeset", "local", "readonly"}
SHELLS = {"bash", "sh", "zsh", "dash"}
# git commit / push options that take their value as the next word
COMMIT_VALUE_LONG = {"--message", "--file", "--author", "--date", "--cleanup", "--template", "--reuse-message",
                     "--reedit-message", "--fixup", "--squash", "--gpg-sign-key", "--pathspec-from-file"}
COMMIT_VALUE_SHORT = set("mFCct")      # a letter that takes a value ends a bundle: -nm msg, -mfoo
PUSH_VALUE_LONG = {"--repo", "--push-option", "--receive-pack", "--exec", "--force-with-lease-x"}
GIT_VALUE_OPTS = {"-C", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix"}
STASH_VALUE_SHORT = set("m")            # git stash push -m MESSAGE
STASH_VALUE_LONG = {"--message", "--pathspec-from-file"}
# gh api: options that take a value
GH_API_VALUE_SHORT = set("XfFHqtp")
GH_API_VALUE_LONG = {"--method", "--raw-field", "--field", "--header", "--input", "--jq", "--template", "--hostname",
                     "--cache", "--preview"}
GH_API_REPO = r"(?:repos/[^/?]+/[^/?]+|repositories/\d+)"
GH_API_GUARDED = re.compile(r"(?:^|/)(?:%s/(?P<what>pulls/[^/?]+/merge|rulesets|branches/.+/protection|merges|contents|"
                            r"git/refs)|orgs/[^/?]+/(?P<org>rulesets))(?:/|\?|$)" % GH_API_REPO, re.I)
GH_GRAPHQL = re.compile(r"(?:^|/)graphql(?:\?|$)", re.I)


def refuse(why):
    sys.stderr.write("agent-guard: refused: %s (see AGENTS.md, Git)\n" % why)
    sys.exit(2)


def split_commands(cmd):
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|()`\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    out, cur = [], []
    for tok in lex:
        if tok and set(tok) <= set(";&|()`\n"):
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        out.append(cur)
    return out


def is_assignment(a):
    return "=" in a and not a.startswith("-") and a.split("=", 1)[0].replace("_", "a").isalnum()


def check_assignment(a):
    """a VAR=value word: refuse one that sets core.hooksPath through git's environment config"""
    name, _, val = a.partition("=")
    if re.fullmatch(r"GIT_CONFIG_KEY_\d+", name) and hooks_key(val):
        refuse("%s=core.hooksPath (that is git -c core.hooksPath)" % name)
    if name == "GIT_CONFIG_PARAMETERS" and "core.hookspath" in val.lower():
        refuse("GIT_CONFIG_PARAMETERS with core.hooksPath (that is git -c core.hooksPath)")


def strip_wrappers(argv, env):
    """argv without the VAR=value words and wrappers (with their options) in front of the command; the assignments
    are checked and collected into env"""
    while argv:
        if is_assignment(argv[0]):
            check_assignment(argv[0])
            env[argv[0].split("=", 1)[0]] = argv[0].split("=", 1)[1]
            argv = argv[1:]
            continue
        w = posixpath.basename(argv[0])
        if w not in WRAPPERS:
            break
        short, long_ = WRAPPER_VALUES.get(w, (set(), set()))
        argv = argv[1:]
        options = True
        while argv:
            a = argv[0]
            if options and a == "--":
                options = False
                argv = argv[1:]
            elif options and a.startswith("--"):
                name, eq, val = a.partition("=")
                argv = argv[1:]
                if name in long_ and not eq:
                    val, argv = (argv[0], argv[1:]) if argv else ("", [])
                if w == "env" and name == "--split-string":
                    argv = split_words(val) + argv
            elif options and a.startswith("-") and len(a) > 1:
                argv = argv[1:]
                for k, c in enumerate(a[1:]):
                    if c in short:
                        val = a[k + 2:]
                        if not val:
                            val, argv = (argv[0], argv[1:]) if argv else ("", [])
                        if w == "env" and c == "S":
                            argv = split_words(val) + argv
                        break
            elif is_assignment(a):
                check_assignment(a)
                env[a.split("=", 1)[0]] = a.split("=", 1)[1]
                argv = argv[1:]
            elif w == "timeout":
                argv = argv[1:]             # timeout's DURATION; the command follows
                break
            elif a.lstrip("-").isdigit():
                argv = argv[1:]
            else:
                break
    return argv


def split_words(s):
    try:
        return shlex.split(s)
    except ValueError:
        return []


def is_prefix_of_no_verify(a):
    return a.startswith("--no-v") and "--no-verify".startswith(a)


def check_commit(args):
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return
        if a.startswith("--"):
            if is_prefix_of_no_verify(a):
                refuse("git commit --no-verify")
            if a in COMMIT_VALUE_LONG:
                i += 1
        elif a.startswith("-") and len(a) > 1:
            for k, c in enumerate(a[1:]):
                if c == "n":
                    refuse("git commit -n (that is --no-verify)")
                if c in COMMIT_VALUE_SHORT:
                    if k == len(a) - 2:
                        i += 1       # the value is the next word
                    break
        i += 1


def check_push(args):
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return
        if a.startswith("--"):
            if is_prefix_of_no_verify(a):
                refuse("git push --no-verify")
            if a in PUSH_VALUE_LONG:
                i += 1
        i += 1


def short_flags(args, value_short, value_long):
    """the short option letters of args (bundles split: -fdx is f, d, x) and the long options (--name, without
    =VALUE), up to --; a value an option takes (the next word, or the rest of a bundle) is skipped"""
    letters, longs = [], []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            break
        if a.startswith("--"):
            name = a.split("=", 1)[0]
            longs.append(name)
            if name in value_long and "=" not in a:
                i += 1
        elif a.startswith("-") and len(a) > 1:
            for k, c in enumerate(a[1:]):
                letters.append(c)
                if c in value_short:
                    if k == len(a) - 2:
                        i += 1
                    break
        i += 1
    return letters, longs


def check_clean(args):
    letters, excludes = [], []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
            if len(name) > 2 and "--exclude".startswith(name):     # git takes a unique prefix: --ex
                if not eq:
                    val = args[i + 1] if i + 1 < len(args) else ""
                    i += 1
                excludes.append(val)
        elif a.startswith("-") and len(a) > 1:
            for k, c in enumerate(a[1:]):
                if c == "e":                # -e PATTERN, -ePATTERN, -fde PATTERN
                    val = a[k + 2:]
                    if not val:
                        val = args[i + 1] if i + 1 < len(args) else ""
                        i += 1
                    excludes.append(val)
                    break
                letters.append(c)
        i += 1
    if "x" in letters or "X" in letters:
        refuse("git clean -x/-X (it deletes walnut-private's files, which main ignores)")
    if any(v.startswith("!") for v in excludes):
        refuse("git clean -e '!...' (a command-line exclude that un-ignores walnut-private's files, which main ignores)")


def check_stash(args):
    if args and not args[0].startswith("-"):
        if args[0] not in ("push", "save"):
            return
        args = args[1:]
    letters, longs = short_flags(args, STASH_VALUE_SHORT, STASH_VALUE_LONG)
    if "a" in letters or any(len(x) > 2 and "--all".startswith(x) for x in longs):
        refuse("git stash -a/--all (it takes walnut-private's files, which main ignores, out of the work tree)")


def check_gh(args):
    if args[:1] == ["pr"] and "merge" in args[1:]:     # gh pr -R o/r merge ...: a flag may come first
        if any(a == "--admin" or a.startswith("--admin=") for a in args[args.index("merge", 1) + 1:]):
            refuse("gh pr merge --admin (it skips the required checks and the review rule)")
    elif args[:1] == ["api"]:
        check_gh_api(args[1:])


def check_gh_api(args):
    method, fields, has_input, words = None, [], False, []
    i = 0
    while i < len(args):
        a = args[i]
        nxt = args[i + 1] if i + 1 < len(args) else ""
        if a == "--":
            words += args[i + 1:]
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
            if name in GH_API_VALUE_LONG and not eq:
                val = nxt
                i += 1
            if name == "--method":
                method = val
            elif name == "--raw-field":
                fields.append(("f", val))
            elif name == "--field":
                fields.append(("F", val))
            elif name == "--input":
                has_input = True
        elif a.startswith("-") and len(a) > 1:
            for k, c in enumerate(a[1:]):
                if c in GH_API_VALUE_SHORT:
                    val = a[k + 2:]
                    if not val:
                        val = nxt
                        i += 1
                    elif val.startswith("="):       # -X=PUT
                        val = val[1:]
                    if c == "X":
                        method = val
                    elif c in "fF":
                        fields.append((c, val))
                    break
        else:
            words.append(a)
        i += 1
    endpoints = [w.split("://", 1)[-1] for w in words]
    if any(GH_GRAPHQL.search(e) for e in endpoints):
        if has_input:
            refuse("gh api graphql --input (the query comes from a file or stdin, which the guard can't read)")
        for c, v in fields:
            if "mutation" in v.lower():
                refuse("gh api graphql with a mutation (a change on GitHub that never passes the pre-push guard)")
            if c == "F" and v.partition("=")[2].startswith("@"):
                refuse("gh api graphql -F key=@file (a query from a file or stdin, which the guard can't read)")
    method = (method or ("POST" if fields or has_input else "GET")).strip().upper()
    if method in ("GET", "HEAD"):
        return
    for e in endpoints:
        m = GH_API_GUARDED.search(e)
        if m:
            what = m.group("what") or "org " + m.group("org")
            refuse("gh api %s on a repository's %s (a change on GitHub that never passes the pre-push guard)"
                   % (method, what))


def hooks_key(s):
    return s.split("=", 1)[0].strip().lower() == "core.hookspath"


def in_walnut_private(path):
    return bool(path) and "walnut-private" in posixpath.normpath(path).split("/")


def check_git(args, env, private=False):
    gitdir = env.get("GIT_DIR", "")
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-c":
            if i + 1 < len(args) and hooks_key(args[i + 1]):
                refuse("git -c core.hooksPath")
            i += 2
        elif a.startswith("-c") and len(a) > 2 and hooks_key(a[2:]):
            refuse("git -c core.hooksPath")
        elif a.startswith("--config-env"):
            val = a.split("=", 1)[1] if "=" in a else (args[i + 1] if i + 1 < len(args) else "")
            if hooks_key(val):
                refuse("git --config-env core.hooksPath")
            i += 1 if "=" in a else 2
        elif a == "--git-dir":
            gitdir = args[i + 1] if i + 1 < len(args) else ""
            i += 2
        elif a.startswith("--git-dir="):
            gitdir = a.split("=", 1)[1]
            i += 1
        elif a in GIT_VALUE_OPTS:
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            break
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1:]
    if sub == "commit":
        check_commit(rest)
    elif sub == "push":
        check_push(rest)
    elif sub == "clean":
        if private or in_walnut_private(gitdir):
            refuse("git clean in walnut-private (every main file is untracked there: it deletes main's files)")
        check_clean(rest)
    elif sub == "stash":
        check_stash(rest)
    elif sub == "config":
        reading = any(x in ("--get", "--get-all", "--get-regexp", "--list", "-l") for x in rest)
        if not reading and any(hooks_key(x) for x in rest if not x.startswith("-")):
            refuse("git config core.hooksPath")


def protected(path):
    p = posixpath.normpath(path)
    parts = p.split("/")
    if ".git" not in parts:
        return False
    after = parts[parts.index(".git") + 1:]
    if not after:
        return False
    if after[0] == "hooks":
        return True
    last = after[-1]
    if last == "index.lock":
        return True
    return any(c in last for c in "*?[") and fnmatch.fnmatch("index.lock", last)


def check_command(argv, depth=0):
    env = {}
    argv = strip_wrappers(argv, env)
    if not argv:
        return
    name = posixpath.basename(argv[0])
    if name == "git":
        check_git(argv[1:], env)
    elif name == "private-git":
        check_git(argv[1:], env, private=True)
    elif name == "gh":
        check_gh(argv[1:])
    elif name in DECLARE:
        for a in argv[1:]:
            if is_assignment(a):
                check_assignment(a)
    elif name in ("rm", "chmod", "mv", "unlink"):
        for a in argv[1:]:
            if not a.startswith("-") and protected(a):
                refuse("%s of %s" % (name, a))
    elif name in SHELLS and depth < 4:
        j = 1
        while j < len(argv):
            a = argv[j]
            if a.startswith("-") and not a.startswith("--") and "c" in a:
                if j + 1 < len(argv):
                    check_string(argv[j + 1], depth + 1)
                return
            if a in ("-o", "+o", "-O", "+O"):
                j += 2
            elif a.startswith(("-", "+")):
                j += 1
            else:       # sh SCRIPT ARGS: a script run by the shell (sh tools/private-git clean ...)
                check_command(argv[j:], depth + 1)
                return


HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")
# what a command the guard can't parse must not name: the guarded operations, by word
GUARDED_WORDS = re.compile(r"--no-v|hooksPath|index\.lock|\bclean\b|\bstash\b|--admin|\bgh\b[^\n]*\bapi\b|"
                           r"GIT_CONFIG_|\bcommit\b[^\n]*\s-[a-zA-Z]*n|\.git/hooks|walnut-private")


def without_heredocs_and_comments(cmd):
    """the command with heredoc bodies and # comments taken out: an apostrophe in either ("it's") leaves the
    quotes unbalanced, though the shell runs the command fine"""
    lines, out, i = cmd.split("\n"), [], 0
    while i < len(lines):
        line = re.sub(r"(^|\s)#.*$", "", lines[i])
        out.append(line)
        m = HEREDOC.search(line)
        i += 1
        if m:
            while i < len(lines) and lines[i].strip() != m.group(2):
                i += 1
            i += 1
    return "\n".join(out)


def check_string(cmd, depth=0):
    try:
        cmds = split_commands(cmd)
    except ValueError:
        # unbalanced quotes: often an apostrophe in a comment or a heredoc, which bash accepts; never let that
        # switch the guard off: parse the command without them, and refuse what still can't be parsed if it
        # names a guarded operation
        cleaned = without_heredocs_and_comments(cmd)
        try:
            cmds = split_commands(cleaned)
        except ValueError:
            if GUARDED_WORDS.search(cleaned):
                refuse("a command the guard can't parse (unbalanced quotes) that names a guarded operation: "
                       "quote it so it parses, or split it")
            return
    for argv in cmds:
        check_command(argv, depth)


def main():
    try:
        data = json.load(sys.stdin)
        cmd = data["tool_input"]["command"]
    except (ValueError, KeyError, TypeError):
        return 0
    if isinstance(cmd, str):
        check_string(cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main())

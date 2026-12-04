#!/usr/bin/env python3
"""tools/hooks/agent-guard.py on allowed and refused commands (python3 -I tools/hooks/test_agent_guard.py)."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "agent-guard.py")

ALLOWED = [
    'git commit -m "mentions --no-verify"',
    "git commit -m 'use -n sparingly' -- tools/x.py",
    "git commit -am msg",
    "git commit -F msg.txt tools/x",
    "git commit -mnote",
    "git commit -m -n",
    "git push -n",
    "git push --dry-run origin main",
    "git push origin main",
    "echo git commit --no-verify",
    "git log -n 5",
    "git config user.name x",
    "git config --get core.hooksPath",
    "git -c user.name=x commit -m y",
    "ls .git/hooks",
    "rm -f build/tmp/x.lock",
    "chmod +x tools/hooks/agent-guard.py",
    "rm -rf build/tmp/a/.git/../x",
    "make test && git status",
    "nice -n 10 make -C x test",
    "",
    "git clean -fd",
    "git clean -qfd -e tools/public-replace.local.txt",
    "git clean -n -e x -- build/tmp",
    "git clean -fd -- x.txt",
    "git clean -e -x",
    "git clean -fdex",
    "git stash",
    "git stash -u",
    "git stash push -u -m 'all of it'",
    "git stash push -m -a",
    "git stash save 'about -a'",
    "git stash list --all",
    "git stash show -u",
    "git stash pop",
    "git stash push -- -a",
    "gh pr merge 12 --squash",
    "gh pr view 12 --json title",
    "gh pr list --admin",
    "gh api repos/nanobyte-dev/walnut-linux/contents/README.md",
    "gh api -X GET repos/o/r/contents/x -f ref=main",
    "gh api repos/o/r/pulls -f title=x",
    "gh api --method PATCH repos/o/r/issues/1 -f body=contents/x",
    "gh api -XPUT repos/o/r/topics -f names=x",
    "gh api repos/o/r/git/refs/heads/main",
    "gh api graphql -f query='{ viewer { login } }'",
]
REFUSED = [
    "git commit --no-verify -m x",
    "git commit -m x --no-verify",
    "git commit -n -m x",
    "git commit -an",
    "git commit -nm msg",
    "git commit --no-verif -m x",
    "git push --no-verify",
    "git push origin main --no-verify",
    "git -c core.hooksPath=/dev/null commit -m x",
    "git -c CORE.HOOKSPATH=/tmp/h commit -m x",
    "git -C sub -c core.hooksPath=x status",
    "git config core.hooksPath /tmp/h",
    "git config --global core.hookspath /tmp/h",
    "rm .git/index.lock",
    "rm -f /home/x/repo/.git/index.lock",
    "rm -f .git/index.*",
    "chmod -x .git/hooks/pre-commit",
    "rm -rf .git/hooks/*",
    "cd x && git commit --no-verify",
    "true; git commit -an",
    "false || git push --no-verify",
    "echo hi | git commit -n",
    "sudo git commit -n",
    "FOO=1 git commit -n",
    "bash -c 'git commit --no-verify'",
    "(git commit -n)",
    "git commit -m 'a\nb'\ngit commit -n",
    "git clean -x",
    "git clean -fdx",
    "git clean -fdX",
    "git clean -xfd",
    "git clean -f -d -x",
    "git clean -qfd -e tools/x -x",
    "git -C sub clean -fX",
    "make test; git clean -fdx",
    "git stash -a",
    "git stash --all",
    "git stash --al",
    "git stash push -a",
    "git stash push --all -m x",
    "git stash push -m x -ua",
    "git stash save -a msg",
    "git stash save --all",
    "git stash -ka",
    "gh pr merge 12 --admin",
    "gh pr merge --admin --squash 12",
    "gh pr merge 12 --admin=true",
    "gh pr -R o/r merge 12 --admin",
    "gh pr --repo o/r merge 12 --squash --admin",
    "gh api -X PUT repos/nanobyte-dev/walnut-linux/contents/README.md -f message=x -f content=eA==",
    "gh api --method PUT /repos/o/r/contents/a/b.md --input body.json",
    "gh api --method=DELETE repos/o/r/contents/x -f sha=1",
    "gh api -XPATCH repos/o/r/contents/x",
    "gh api -X put repos/o/r/contents/x",
    "gh api repos/o/r/contents/x -f message=x -f content=eA==",
    "gh api repos/o/r/contents/x -F message=@m.txt",
    "gh api repos/o/r/contents/x --raw-field message=x",
    "gh api repos/{owner}/{repo}/contents/docs/a.md -X PUT -f content=x",
    "gh api https://api.github.com/repos/o/r/contents/x -X PUT",
    "gh api REPOS/O/R/CONTENTS -X PUT",
    "gh api -H 'Accept: x' -X PUT repos/o/r/contents?ref=main",
    "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc",
    "gh api repos/o/r/git/refs -f ref=refs/heads/x -f sha=abc",
    "bash -c 'gh api -X PUT repos/o/r/contents/x'",
]


def run(cmd):
    p = subprocess.run([sys.executable, "-I", GUARD], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}),
                       capture_output=True, text=True)
    return p.returncode, p.stderr


def main():
    bad = 0
    for c in ALLOWED:
        rc, err = run(c)
        if rc != 0:
            bad += 1
            print("FAIL allowed but refused: %r: %s" % (c, err.strip()))
    for c in REFUSED:
        rc, err = run(c)
        if rc != 2 or not err.strip():
            bad += 1
            print("FAIL refused expected: %r: rc=%d" % (c, rc))
    for raw in ("not json", "{}", '{"tool_input": {"command": 5}}', '{"tool_input": {"command": "echo \\"x"}}'):
        p = subprocess.run([sys.executable, "-I", GUARD], input=raw, capture_output=True, text=True)
        if p.returncode != 0:
            bad += 1
            print("FAIL malformed input %r must pass: rc=%d" % (raw, p.returncode))
    print("%s: %d allowed, %d refused cases, %d failed" % ("ok" if not bad else "FAILED", len(ALLOWED), len(REFUSED), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

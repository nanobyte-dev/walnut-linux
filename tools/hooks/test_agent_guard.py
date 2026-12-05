#!/usr/bin/env python3
"""tools/hooks/agent-guard.py on allowed and refused commands (python3 -I tools/hooks/test_agent_guard.py)."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "agent-guard.py")

ALLOWED = [
    "echo hi # it's fine",
    "git status # don't worry",
    "git commit -F - <<'EOF'\nit's a fix for git clean -x and stash -a\nEOF",
    "cat > notes.txt <<EOF\nwalnut-private's files\nEOF\nls",
    "echo 'unbalanced",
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
    # M1: reads of the guarded endpoints stay allowed
    "gh api repos/o/r/pulls/5/merge",
    "gh api repos/o/r/rulesets",
    "gh api -X GET repos/o/r/rulesets/28782275",
    "gh api repos/o/r/branches/main/protection",
    "gh api --method HEAD /repos/o/r/branches/a/b/protection",
    "gh api repositories/123/contents/README.md",
    "gh api orgs/o/rulesets",
    "gh api repos/o/r/pulls/5 -X PATCH -f title=x",
    "gh api repos/o/r/merges-report -f x=1",
    "gh api graphql -f query='query { repository(owner: \"o\", name: \"r\") { id } }'",
    "gh api graphql -F owner=o -f query='query($owner: String!) { user(login: $owner) { id } }'",
    "gh api graphql --paginate -f query='{ viewer { repositories(first: 5) { nodes { name } } } }'",
    # L1: other excludes, and walnut-private's own commands other than clean
    "git clean -fd -e '\\!x'",
    "git clean -fd --exclude=build/",
    "tools/private-git status",
    "sh tools/private-git status",
    "bash tools/build.sh clean -fdx",
    "bash -o pipefail tools/x.sh",
    "bash -c",
    "tools/private-git add -f tools/a.local.txt",
    "git --git-dir=.git/walnut-private log",
    "git --git-dir=build/tmp/x/.git clean -fd",
    "GIT_DIR=build/tmp/x/.git git clean -fd",
    # L2: other git config through the environment
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=user.name GIT_CONFIG_VALUE_0=x git commit -m y",
    "export GIT_CONFIG_KEY_0=core.editor",
    "git commit -m 'GIT_CONFIG_KEY_0=core.hooksPath'",
    # the wrappers' own options
    "env -u GIT_DIR git status",
    "timeout 5s git push origin main",
    "sudo -u root git log",
]
REFUSED = [
    "git clean -fdx # don't",
    "git push --no-verify origin main # it's fine",
    "cat > f <<'EOF'\nwalnut-private's\nEOF\ngit clean -fdx",
    "echo 'unbalanced; git clean -fdx",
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
    # M1: merges, rulesets and branch protection through the REST API, in every endpoint form
    "gh api -X PUT repos/nanobyte-dev/walnut-linux/pulls/5/merge -f merge_method=squash",
    "gh api repos/o/r/pulls/5/merge -f merge_method=squash",
    "gh api --method PUT /repos/{owner}/{repo}/pulls/5/merge",
    "gh api -X PUT https://api.github.com/repos/o/r/pulls/5/merge",
    "gh api -X PUT repositories/123/pulls/5/merge",
    "gh api -X DELETE repos/nanobyte-dev/walnut-linux/rulesets/28782275",
    "gh api -X PUT repos/o/r/rulesets/1 -f enforcement=disabled",
    "gh api repos/o/r/rulesets -f name=x",
    "gh api -X=DELETE repositories/123/rulesets/1",
    "gh api -X DELETE orgs/o/rulesets/1",
    "gh api -X DELETE repos/o/r/branches/main/protection",
    "gh api -X PUT repos/o/r/branches/feature/x/protection --input p.json",
    "gh api -X DELETE repos/{owner}/{repo}/branches/{branch}/protection/required_status_checks",
    "gh api repos/o/r/merges -f base=main -f head=x",
    "gh api -X PUT repositories/123/contents/a -f message=x -f content=eA==",
    "gh api repositories/123/git/refs -f ref=refs/heads/x -f sha=abc",
    "gh api -X PUT //repos/o/r/contents/a",
    # M1: GraphQL mutations, and queries the guard can't read
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation{createCommitOnBranch(input:{}){commit{oid}}}'",
    "gh api graphql -fquery='mutation { updateRef(input: {}) { clientMutationId } }'",
    "gh api graphql --raw-field=query='mutation { deleteRef(input: {}) { clientMutationId } }'",
    "gh api graphql --field query='Mutation { x }'",
    "gh api /graphql -f query='mutation { x }'",
    "gh api https://api.github.com/graphql -f query='mutation { x }'",
    "gh api graphql -F query=@q.graphql",
    "gh api graphql --field=query=@-",
    "gh api graphql --input body.json",
    "gh api graphql -X GET -f query='mutation { x }'",
    # L1: an exclude that un-ignores, and any clean in walnut-private
    "git clean -fd -e '!*'",
    "git clean -fd --exclude='!gamedb/**/raw/'",
    "git clean -fd --exclude '!x'",
    "git clean -fd --ex='!x'",
    "git clean -fde'!x'",
    "git clean -fde '!x'",
    "git clean -n -e x -e '!y'",
    "tools/private-git clean -fdx",
    "tools/private-git clean -n",
    "/home/u/repo/tools/private-git -C x clean -fd",
    "sh tools/private-git clean -fdx",
    "bash -e -o pipefail /home/u/repo/tools/private-git clean -n",
    "git --git-dir=.git/walnut-private clean -fd",
    "git --git-dir .git/walnut-private/ --work-tree=. clean -fd",
    "git --git-dir=/home/u/repo/.git/walnut-private clean -n",
    "GIT_DIR=.git/walnut-private git clean -fd",
    "env -u GIT_INDEX_FILE git --git-dir=.git/walnut-private --work-tree=. clean -fd",
    "env -u GIT_DIR -u GIT_WORK_TREE GIT_DIR=.git/walnut-private git clean -fd",
    # L2: core.hooksPath through git's environment config
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null git push origin main",
    "env GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hookspath GIT_CONFIG_VALUE_0=/dev/null git commit -m x",
    "GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_1=CORE.HOOKSPATH make push",
    "GIT_CONFIG_PARAMETERS=\"'core.hooksPath'='/dev/null'\" git push",
    "env GIT_CONFIG_PARAMETERS=\"'core.hookspath'='x'\" git commit -m y",
    "export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null",
    "GIT_CONFIG_KEY_0=core.hooksPath",
    "bash -c 'GIT_CONFIG_KEY_0=core.hooksPath git push'",
    # the wrappers' options take values: the command after them is still seen
    "env -u GIT_DIR git commit -n",
    "env -C /tmp git commit -n",
    "env --unset GIT_DIR git commit -n",
    "env -S 'git commit -n'",
    "sudo -u root git commit -n",
    "timeout 5s git commit -n",
    "timeout -s KILL 5 git push --no-verify",
    "stdbuf -o L git commit -n",
    "nice -n 5 git commit -n",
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

#!/bin/bash
# install.sh [--check] [--test]: make hooks. Every hook runs a pinned copy of its code, never the checkout's: make hooks copies
# the guard (tools/hooks/pre_push.py's GUARD list: the commit hooks tools/hooks/pre-commit and commit-msg, all of
# tools/commit_tests/, the push guard tools/hooks/pre_push.py and what they import, the allow lists) from main's
# last commit (never the work tree) into <common git dir>/walnut-guard/, read-only, and writes
#  - .git/hooks/pre-commit and commit-msg: stubs that run the pinned tools/hooks/<name> (the commit tests);
#  - .git/hooks/pre-push: a stub that runs the pinned tools/hooks/pre_push.py (the push guard);
#  - in the maintainer's clone (walnut-private beside it: tools/private_repo.py), walnut-private's own pre-push,
#    which refuses every URL but the private repositories (pre_push.py --private-repo), and the two-repository
#    setup (tools/private_repo.py setup): main's .git/info/exclude gets walnut-private's paths (missing lines
#    appended), walnut-private's info/exclude whitelist and info/attributes are written when they have no rule
#    (other rules are reported with the fix, never rewritten), and a tools/*.local.txt walnut-private doesn't
#    track is reported.
# So a checked-out pull request, another branch or an uncommitted edit never decides what the hooks run. For a
# developer changing the commit checks or the guard: the hooks keep running main's last committed version until
# `make hooks` after the commit (make commit-tests runs the work tree's checks by hand meanwhile); the push guard
# refuses to run while its pin is older than main ("run make hooks"), and --check reports the drift.
# No core.hooksPath. Git LFS's hooks (post-checkout, post-commit, post-merge) are left alone; its pre-push is
# replaced only when it is exactly the hook `git lfs install` writes, since the guard runs it (git lfs pre-push)
# after its own checks. Any other hook that is there and isn't ours is not overwritten.
# --check (make test's commit-hooks suite): exit 1 unless the stubs are installed as this script writes them and
# the pinned copy is byte for byte main's last commit of the guard's list (and holds nothing else), and in the
# maintainer's clone that the two-repository setup is right (it writes nothing).
# walnut-private is looked for on the disk only (<common git dir>/walnut-private): the test switches
# WALNUT_PRIVATE_GIT and WALNUT_CONTRIBUTOR_MODE (tools/private_repo.py) count only with --test, so a stale export
# can't point the setup at another git dir or make --check skip it.
set -euo pipefail
check= test=
for a in "$@"; do
	case $a in
	--check) check=1 ;;
	--test) test=1 ;;
	*) echo "usage: install.sh [--check] [--test]" >&2; exit 2 ;;
	esac
done
cd "$(dirname "$0")/../.."
dir=$(git rev-parse --git-path hooks)
common=$(git rev-parse --path-format=absolute --git-common-dir)
pin=$common/walnut-guard
[ "$(git config --get core.hooksPath || true)" = "" ] ||
	{ echo "!! core.hooksPath is set ($(git config --get core.hooksPath)): git would not run $dir; unset it" >&2; exit 1; }
stub() {	# the stub for hook $1
	case $1 in
	pre-push)
		cat <<'STUB'
#!/bin/sh
# Installed by make hooks (tools/hooks/install.sh): runs the pinned copy of the push guard (main's
# tools/hooks/pre_push.py and what it reads, copied into the common git dir by make hooks), which runs Git LFS's
# pre-push after its checks. Don't edit.
g="$(git rev-parse --path-format=absolute --git-common-dir)/walnut-guard/tools/hooks/pre_push.py"
[ -f "$g" ] || { echo "pre-push: $g is missing: what is pushed can't be checked, so nothing is pushed (make hooks)" >&2; exit 1; }
command -v python3 >/dev/null || { echo "pre-push: no python3: nothing can be checked, so nothing is pushed" >&2; exit 1; }
exec python3 -I "$g" "$@"
STUB
		;;
	private-pre-push)
		cat <<STUB
#!/bin/sh
# Installed by make hooks (tools/hooks/install.sh) in walnut-private's git dir: the private files go only to the
# private repositories (the pinned push guard's --private-repo). Don't edit.
g="$pin/tools/hooks/pre_push.py"
[ -f "\$g" ] || { echo "pre-push: \$g is missing: nothing of walnut-private is pushed (make hooks)" >&2; exit 1; }
exec python3 -I "\$g" --private-repo "\$@"
STUB
		;;
	*)
		cat <<STUB
#!/bin/sh
# Installed by make hooks (tools/hooks/install.sh): runs the pinned copy of tools/hooks/$1 (main's last commit,
# copied into the common git dir by make hooks), never the checkout's. Don't edit.
h="\$(git rev-parse --path-format=absolute --git-common-dir)/walnut-guard/tools/hooks/$1"
[ -f "\$h" ] || { echo "commit-tests: \$h is missing: the commit tests can't run, so nothing is committed (make hooks)" >&2; exit 1; }
exec sh "\$h" "\$@"
STUB
		;;
	esac
}
lfs_pre_push() {	# the pre-push hook git lfs install writes (this git-lfs version's), made in a throwaway repository
	local t
	t=$(mktemp -d "${TMPDIR:-/tmp}/lfs-hook.XXXXXX")
	if git init -q "$t" && GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 git -C "$t" lfs install --local >/dev/null 2>&1 &&
		[ -f "$t/.git/hooks/pre-push" ]; then cat "$t/.git/hooks/pre-push"; fi
	rm -rf "$t"
}
guard_list() {	# the files to pin: main's pre_push.py says which (GUARD), from main's last commit
	local t rc=0
	t=$(mktemp "${TMPDIR:-/tmp}/guard-list.XXXXXX")
	if git cat-file blob refs/heads/main:tools/hooks/pre_push.py > "$t" 2>/dev/null; then
		python3 -I "$t" --guard-list || rc=1
	else
		echo "!! main has no tools/hooks/pre_push.py: the guard can't be pinned (commit it first)" >&2; rc=1
	fi
	rm -f "$t"
	return $rc
}
pinned_ok() {	# the pinned copy is main's last commit of the guard's list, and nothing else
	local f list
	list=$(guard_list) || return 1
	while IFS= read -r f; do
		if [ ! -f "$pin/$f" ] || ! git cat-file blob "refs/heads/main:$f" | cmp -s - "$pin/$f"; then
			echo "!! $pin/$f is not main's $f: make hooks"; return 1
		fi
	done <<< "$list"
	extra=$(cd "$pin" 2>/dev/null && find . -type f ! -path '*/__pycache__/*' | sed 's#^\./##' | sort | comm -23 - <(sort <<< "$list"))
	[ -z "$extra" ] || { echo "!! $pin holds files main's guard list doesn't: $extra (make hooks)"; return 1; }
}
pin_guard() {	# copy the guard from main's last commit into $pin (read-only files), replacing the old copy whole
	local f tmp list
	list=$(guard_list) || return 1
	tmp=$(mktemp -d "$common/walnut-guard.new.XXXXXX")
	while IFS= read -r f; do
		mkdir -p "$tmp/$(dirname "$f")"
		git cat-file blob "refs/heads/main:$f" > "$tmp/$f"
		chmod 444 "$tmp/$f"
	done <<< "$list"
	if [ -d "$pin" ]; then chmod -R u+w "$pin"; rm -rf "$pin"; fi
	mv "$tmp" "$pin"
	echo ">> $pin: the hooks' code, pinned from main $(git rev-parse --short refs/heads/main)"
}
if [ -n "$test" ]; then
	private_dir=$(python3 -I tools/private_repo.py gitdir 2>/dev/null || true)
	setup=(python3 -I tools/private_repo.py setup --test)
else
	private_dir=$(python3 -I tools/private_repo.py gitdir --disk 2>/dev/null || true)
	setup=(python3 -I tools/private_repo.py setup)
	for v in WALNUT_PRIVATE_GIT WALNUT_CONTRIBUTOR_MODE; do
		[ -z "${!v:-}" ] || echo "note: $v is ignored here (a test switch; install.sh --test honours it)" >&2
	done
fi
if [ -n "$private_dir" ] && [ "$(cd "$private_dir" && pwd -P)" = "$(cd "$common" && pwd -P)" ]; then
	echo "!! $private_dir is main's own git dir, not walnut-private (WALNUT_PRIVATE_GIT?): nothing written" >&2; exit 1
fi
hooks=(pre-commit commit-msg pre-push)
bad=0
if [ -n "$check" ]; then
	for h in "${hooks[@]}"; do
		f=$dir/$h
		if [ ! -x "$f" ] || [ "$(cat "$f")" != "$(stub "$h")" ]; then
			echo "!! $f is not the commit-tests stub: make hooks"; bad=1
		fi
	done
	pinned_ok || bad=1
	if [ -n "$private_dir" ]; then
		f=$private_dir/hooks/pre-push
		if [ ! -x "$f" ] || [ "$(cat "$f")" != "$(stub private-pre-push)" ]; then
			echo "!! $f is not walnut-private's guard: make hooks"; bad=1
		fi
		"${setup[@]}" --check || bad=1
	fi
	[ $bad = 1 ] || echo "commit hooks installed: pre-commit, commit-msg, pre-push (pinned from main)"
	exit $bad
fi
pin_guard || exit 1
for h in "${hooks[@]}"; do
	f=$dir/$h
	if [ -e "$f" ] && ! grep -q 'Installed by make hooks' "$f"; then
		lfs=
		[ "$h" != pre-push ] || lfs=$(lfs_pre_push)
		if [ -n "$lfs" ] && [ "$(cat "$f")" = "$lfs" ]; then
			echo ">> $f is Git LFS's own pre-push: replaced (the push guard runs git lfs pre-push after its checks)"
		else
			echo "!! $f exists and isn't ours: left alone (move it away, then make hooks)" >&2; bad=1; continue
		fi
	fi
	stub "$h" > "$f.tmp" && chmod 755 "$f.tmp" && mv "$f.tmp" "$f"
	echo ">> $f -> the pinned tools/hooks/${h/pre-push/pre_push.py}"
done
if [ -n "$private_dir" ]; then
	f=$private_dir/hooks/pre-push
	mkdir -p "$private_dir/hooks"
	if [ -e "$f" ] && ! grep -q 'Installed by make hooks' "$f"; then
		echo "!! $f exists and isn't ours: left alone (move it away, then make hooks)" >&2; bad=1
	else
		stub private-pre-push > "$f.tmp" && chmod 755 "$f.tmp" && mv "$f.tmp" "$f"
		echo ">> $f -> walnut-private's guard (private repositories only)"
	fi
	"${setup[@]}" || bad=1
fi
exit $bad

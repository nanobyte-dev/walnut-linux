#!/bin/bash
# public-export.sh DIR: the public GitHub copy of this repository (docs/release/ALPHA.md M8). Retired since
# GitHub became the main repository (make public-push refuses); kept for the archive's history only.
# A fresh clone of main into DIR (or $WALNUT_PUBLIC_DIR; one of the two is needed). DIR is deleted first, so
# it must be new, empty, or an earlier export (marked by its git setting walnut.publicExport); any other
# directory is refused, and so are this repository, a directory that holds it, and your home. Then its
# commit messages without the AI attribution trailers (exact lines only: "Co-Authored-By: Claude...",
# "Claude-Session: ...", "Generated with [Claude Code]..."), then a scan of the whole history that
# stops on anything that must never be public (tools/public-strip-blobs.txt lists blobs left out, e.g. a
# third-party image whose licence forbids redistribution; tools/public-replace.local.txt, untracked, text
# replaced in every file and every commit message of every commit, e.g. the console's NOR dump hash). It checks for backups/ or firmware/ paths,
# NOR/NAND dumps and disk images, licensed game data paths, private keys. The licensed packages' sources
# (packages/licensed/, gamedb/<games|engines>/<id>/licensed/, and as a second check any packages/**/<name>/
# of a licensed name: tools/licensed.py names) are left out of every commit, and so are the played sessions'
# raw files (gamedb/**/raw/**: the harness's logs and samples, scrubbed but private; tools/gamedb/evidence.py;
# the rules are tools/private_paths.py's),
# whose Git LFS objects then never reach GitHub either (make public-push pushes what the export's commits
# name). A commit that only touched left-out paths stays as an empty commit (--prune-empty never): the public
# history has exactly main's commits. The rewrite is deterministic: running it again on a
# longer main gives the same commit IDs for the old commits, so the public repository fast-forwards.
# tools/public-scan.py then reads every object (warn-only; WALNUT_EXPORT_SCAN=enforce stops on a finding).
# Nothing is pushed: the push to github.com/nanobyte-dev is the maintainer's step (printed at the end).
# Needs git-filter-repo (pip install --user git-filter-repo).
set -euo pipefail
DIR=${1:-${WALNUT_PUBLIC_DIR:-}}
[ -n "$DIR" ] || { echo "!! where should the export go? tools/public-export.sh DIR, or set WALNUT_PUBLIC_DIR" >&2; exit 2; }
DIR=$(realpath -m -- "$DIR")	# from where you are, before the cd below
cd "$(dirname "$0")/.."
SRC=$(pwd -P)
# DIR is deleted and made again below: never this repository or what holds it, only a new or empty
# directory, or an earlier export (marked when it was made)
home=$(realpath -m -- "${HOME:-/}")
case $SRC/ in "$DIR"/*) echo "!! $DIR is this repository, or holds it: give a directory of its own" >&2; exit 2 ;; esac
[ "$DIR" != "$home" ] && [ "$DIR" != / ] || { echo "!! $DIR is your home or /: give a directory of its own" >&2; exit 2; }
if [ -e "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null || echo x)" ] &&
	{ [ ! -f "$DIR/.git/config" ] || [ "$(git config --file "$DIR/.git/config" --get walnut.publicExport 2>/dev/null)" != true ]; }; then
	echo "!! $DIR isn't empty and isn't an earlier export: give a new or empty directory" >&2; exit 2
fi
command -v git-filter-repo >/dev/null || { echo "!! git-filter-repo is missing: pip install --user git-filter-repo" >&2; exit 2; }
# text to replace in every file of every commit: an untracked local file (it names what it hides, so
# it can't be published itself), one filter-repo expression per line (regex:...==>...)
# $WALNUT_PUBLIC_REPLACE adds its list to the default one (a stale variable must not shrink what is hidden); both
# are read into one private temporary file (mode 600), which filter-repo and the scan then use
DEFAULT_REPL=$SRC/tools/public-replace.local.txt
REPL=$(mktemp "${TMPDIR:-/tmp}/public-replace.XXXXXX")
trap 'rm -f "$REPL"' EXIT
have=0
for l in "$DEFAULT_REPL" "${WALNUT_PUBLIC_REPLACE:-}"; do
	[ -n "$l" ] || continue
	[ -r "$l" ] || { echo "!! no $l (a private replace list)" >&2; exit 2; }
	if [ -n "$(find "$l" -maxdepth 0 -perm /077)" ]; then echo "?? $l is readable by others: chmod 600" >&2; fi
	cat "$l" >> "$REPL"; echo >> "$REPL"
	have=1
done
[ $have = 1 ] || { echo "!! no $DEFAULT_REPL (the private replace list)" >&2; exit 2; }
# fail closed: an empty list hides nothing; a glob: entry, which filter-repo anchors to the end of the text on
# newer Pythons (it would replace nothing inside a line), is refused rather than trusted
grep -q '[^[:space:]]' "$REPL" || { echo "!! $REPL has no pattern" >&2; exit 2; }
! grep -q '^glob:' "$REPL" || { echo "!! $REPL: glob: entries aren't supported (write them as regex:)" >&2; exit 2; }
rm -rf --one-file-system "$DIR"
git clone -q --no-local --single-branch --branch main "$SRC" "$DIR"
cd "$DIR"
git config walnut.publicExport true	# the mark that lets a later export replace this directory
git remote remove origin
grep -Eo '^[0-9a-f]{40}' "$SRC/tools/public-strip-blobs.txt" > "$DIR/.git/strip-blobs" || true
# the licensed packages' directories, never public (a commit from before the 2026-10-26 layout has none);
# tools/licensed.py fails closed: no list, no export
licensed=$(python3 -I "$SRC/tools/licensed.py" names) && [ -n "$licensed" ] ||
	{ echo "!! tools/licensed.py names failed: nothing exported" >&2; exit 2; }
# what is dropped from every commit: tools/private_paths.py, the one list (the commit check, the pre-push hook
# and CI read it too); a crash or a short answer stops the export (an empty list would drop nothing)
# shellcheck disable=SC2086 # one argument per licensed name
args=$(python3 -I "$SRC/tools/private_paths.py" filter-repo-args $licensed) ||
	{ echo "!! tools/private_paths.py filter-repo-args failed: nothing exported" >&2; exit 2; }
mapfile -t drop <<< "$args"
want=$((10 + 4 * $(wc -w <<< "$licensed")))	# the five fixed rules and two globs per licensed name, two words each
[ ${#drop[@]} = $want ] || { echo "!! tools/private_paths.py gave ${#drop[@]} filter-repo arguments, not $want: nothing exported" >&2; exit 2; }
git filter-repo --quiet --force --prune-empty never --invert-paths "${drop[@]}" --strip-blobs-with-ids "$DIR/.git/strip-blobs" \
	--replace-text "$REPL" --replace-message "$REPL" --message-callback '
import re
lines = message.split(b"\n")
drop = re.compile(rb"^\s*(Co-Authored-By:\s*Claude.*|Claude-Session:.*|.*Generated with \[Claude Code\].*)$", re.I)
kept = [l for l in lines if not drop.match(l)]
out = b"\n".join(kept)
while out.endswith(b"\n\n"):
    out = out[:-1]
return out
'
bad=0
left=$(git log --all --format=%B | grep -ciE '^\s*(co-authored-by:\s*claude|claude-session:)|generated with \[claude code\]' || true)
[ "$left" = 0 ] || { echo "!! $left attribution lines left in commit messages"; bad=1; }
# every path of the new history against tools/private_paths.py (the drops, which must all be gone, and the
# refusals by name: backups/, firmware/, dumps, game data with no allow list, the licensed leak globs); a crash of
# the check stops the export (no hits is not "it did not run")
# (-z: a name git would quote, with a quote character, a tab or a newline, is read as it is)
rc=0; hits=$(git log --all -z --name-only --format= | python3 -I "$SRC/tools/private_paths.py" check -z --repo "$SRC" --no-data-allow) || rc=$?
case $rc in
0) ;;
1) echo "!! private or licensed paths in the history:"; printf '%s\n' "$hits" | head -40 | sed 's/^/   /'; bad=1 ;;
*) echo "!! tools/private_paths.py check failed: the paths were not checked"; bad=1 ;;
esac
for b in $(cat .git/strip-blobs); do
	git cat-file -e "$b" 2>/dev/null && { echo "!! stripped blob $b is still in the history"; bad=1; }
done
msgs=$(git log --all --format=%B)
while IFS= read -r e || [ -n "$e" ]; do	# every replaced pattern must be gone, from the files and from the messages
	e=${e%$'\r'}; e=${e%==>*}	# as filter-repo reads a line: CR dropped, the replacement after the last ==>
	case $e in regex:*) pat=${e#regex:} ;; *) pat=$(printf '%s' "${e#literal:}" | sed 's/[][\\.*^$+?(){}|]/\\&/g') ;; esac
	[ -z "$pat" ] || [ -z "$(git log --all -p -G "$pat" --format=%h | head -1)" ] || { echo "!! a replaced text is still in the history"; bad=1; }
	case $e in regex:*) mflag=-E ;; *) mflag=-F; pat=${e#literal:} ;; esac
	[ -n "$pat" ] || continue
	rc=0; grep -q "$mflag" -- "$pat" <<< "$msgs" || rc=$?	# 1: not there; 0 found, 2 a broken pattern: both stop
	[ $rc = 1 ] || { echo "!! a replaced text is still in a commit message (or its pattern doesn't compile)"; bad=1; }
done < "$REPL"
keys=$(git log --all -p -G '^[+-]?-----BEGIN [A-Z ]*PRIVATE KEY-----' --format=%h | head -5 || true)
[ -z "$keys" ] || { echo "!! private key text in commits: $keys"; bad=1; }
# every object of every ref (binary blobs too) for the private replace list and secrets: warn-only until the
# dry runs stay quiet; WALNUT_EXPORT_SCAN=enforce makes a finding stop the export
scanmode=(); [ "${WALNUT_EXPORT_SCAN:-warn}" != enforce ] || scanmode=(--enforce)
lfsdir=$(git -C "$SRC" rev-parse --path-format=absolute --git-common-dir)/lfs/objects
python3 -I "$SRC/tools/public-scan.py" "$DIR" --lfs "$lfsdir" --replace "$REPL" --allow "$SRC/tools/public-scan-allow.txt" "${scanmode[@]}" || bad=1
n=$(git rev-list --count main)
echo ">> $DIR: $n commits, $(git rev-parse --short main), attribution trailers removed"
if [ $bad = 1 ]; then echo "!! not ready to publish (see above)"; exit 1; fi
echo ">> history scan clean. To publish (the maintainer's step):"
echo "   git -C $DIR remote add origin git@github.com:nanobyte-dev/walnut-linux.git && git -C $DIR push -u origin main"

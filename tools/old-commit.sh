#!/bin/sh
# old-commit.sh ID...: the commit on GitHub's main that a commit ID from the old repository became. Until the
# switch to GitHub (2026-12-04) the project lived in a private repository and GitHub had an export of it with
# other commit IDs; the docs, notes and docs/TESTS.md still quote the old ones. A prefix of 7 or more hex
# digits works. The map is docs/archive/old-commit-map.txt.
set -eu
map=$(dirname "$0")/../docs/archive/old-commit-map.txt
[ $# -gt 0 ] || { echo "usage: tools/old-commit.sh OLD-ID..." >&2; exit 2; }
rc=0
for id in "$@"; do
	case $id in
	*[!0-9a-fA-F]* | "" ) echo "$id: not a commit ID" >&2; rc=1; continue ;;
	esac
	[ ${#id} -ge 7 ] || { echo "$id: give at least 7 hex digits" >&2; rc=1; continue; }
	id=$(printf '%s' "$id" | tr 'A-F' 'a-f')
	hits=$(grep -c "^$id" "$map" || true)
	case $hits in
	0) echo "$id: not an old commit ID (or already a new one)" >&2; rc=1 ;;
	1) grep "^$id" "$map" | { read -r old new; echo "$old -> $new"; } ;;
	*) echo "$id: ambiguous ($hits old commits start with it): give more digits" >&2; rc=1 ;;
	esac
done
exit $rc

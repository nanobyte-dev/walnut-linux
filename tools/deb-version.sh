#!/bin/bash
# deb-version.sh <pkg>: prints N for <pkg>'s "+ps3.N" version, the date and the short hash of that commit.
#
# Free packages: N = the commit count up to the last commit that touched the package's directory, the
# sources its package.conf VERSION_PATHS names, or the shared packaging tooling (deb-prepare.sh,
# deb-build.sh, deb-chroot.sh, build-containers/Dockerfile.deb), so versions only grow. Every commit on
# main adds one to the count (main's history is linear), so a later commit never gives a smaller N.
#
# Licensed packages (a package.conf under gamedb/<games|engines>/<id>/licensed/<name>/ or packages/licensed/): their sources
# are not in main's history but in walnut-private, the maintainer's second git directory over the same
# work tree (tools/private_repo.py), so N is the sum of two counts: walnut-private's commit count up to
# the last commit that touched this package (not its newest commit: a session import for another game
# must not move this version), plus main's commit count up to the last change to the shared packaging
# tooling or to the package's own directory there (before the switch). The date and hash lines come from whichever of the two commits is newer. walnut-private
# keeps its empty commits, so its count only grows. Before the switch (no walnut-private) a licensed
# package is counted like any free one, from main alone. The sum is at least what the
# pre-switch counting gives. With the files untracked in main and no walnut-private found it stops (exit 2).
#
# A clean build outside CI of a free package: "<N>~local" (docs/PACKAGING.md "Versions"). It sorts just below
# the official <N>, so the next official build replaces it and a local build never collides with a published
# version. Official (the plain N): CI (GITHUB_ACTIONS=true), a caller that asks for the official number
# (WALNUT_OFFICIAL_VERSION=1: github-ci/batch-publish.py computing what a commit's version must be), a
# licensed package (always built here, published to the licensed suite by apt-repo/licensed-publish.sh), the
# kernel (linux: its ABI name carries the number, so "~local" would make a separate kernel package that sorts above
# the official one of the same N in ps3-update-kboot's menu; a local and an official build of N share a name, as
# before ~local) and a BUILD=xcc package (built here, handed to CI by tools/prebuilt-upload.sh, whose sha256 pin CI compares with
# the version this script computes there, so nothing but the plain N passes). LINUX_VARIANT and a dirty tree
# are ~dev as before, in CI too.
#
# Dirty tree: "<N+1>~dev<stamp>", for make deploy only (no suite takes one). The check looks at the
# package's paths in main, and in walnut-private when it exists (a licensed package's own files live
# there), so uncommitted licensed sources are noticed. A free package's number never uses walnut-private,
# so it is the same on every clone, CI's too.
set -euo pipefail
PKG=$1
PD=$(tools/pkg-dir.sh "$PKG")
tooling=(tools/deb-prepare.sh tools/deb-build.sh tools/deb-chroot.sh build-containers/Dockerfile.deb)
paths=("$PD/" "${tooling[@]}")
# package.conf VERSION_PATHS: more sources the package carries (e.g. ps3-boot's initramfs, tools/ssdimg):
# a file, a directory, or a pattern read as GitHub's path filters read it (github-ci/gen-workflows.py
# passes the same strings): * within one path component, ** across them; so a pattern is a git
# :(glob) pathspec (plain git lets * cross /)
VERSION_PATHS=$(python3 -I tools/pkgconf.py words "$PKG" VERSION_PATHS)
vpaths=()
set -f	# the patterns reach git as they are, not expanded here
for v in $VERSION_PATHS; do
	case $v in *'*'*) vpaths+=(":(glob)$v") ;; *) vpaths+=("$v") ;; esac
done
set +f
paths+=("${vpaths[@]}")
# walnut-private's git command (empty in a contributor clone, in CI, and before the switch)
priv=()
if gd=$(python3 -I tools/private_repo.py gitdir 2>/dev/null); then
	priv=(git "--git-dir=$gd" "--work-tree=$PWD")
fi
licensed=
case $PD in gamedb/*/*/licensed/*|packages/licensed/*) licensed=1 ;; esac
# a licensed package whose files main doesn't track (they moved to walnut-private) and no walnut-private found
# (contributor mode still set, a .git that is a gitfile, a damaged walnut-private): counting main alone would give
# a lower number than the published one, so stop
if [ -n "$licensed" ] && [ ${#priv[@]} -eq 0 ] && [ -z "$(git ls-files -- "$PD/" | head -n 1)" ]; then
	echo "!! $PKG: licensed, its files are not in main and walnut-private was not found (WALNUT_CONTRIBUTOR_MODE set? python3 -I tools/private_repo.py gitdir): no version" >&2
	exit 2
fi
if [ -n "$licensed" ] && [ ${#priv[@]} -gt 0 ]; then
	plast=$("${priv[@]}" log -1 --format=%H -- "$PD/" "${vpaths[@]}")
	mlast=$(git log -1 --format=%H -- "$PD/" "${tooling[@]}" "${vpaths[@]}")
	pn=0 mn=0 pt=0 mt=0
	if [ -n "$plast" ]; then
		pn=$("${priv[@]}" rev-list --count "$plast")
		pt=$("${priv[@]}" log -1 --format=%ct "$plast")
	fi
	if [ -n "$mlast" ]; then
		mn=$(git rev-list --count "$mlast")
		mt=$(git log -1 --format=%ct "$mlast")
	fi
	n=$((pn + mn))
	# the newer commit gives the date and hash (on a tie, main's)
	if [ -n "$plast" ] && [ "$pt" -gt "$mt" ]; then
		date=$("${priv[@]}" log -1 --format=%cD "$plast")
		hash=$("${priv[@]}" log -1 --format=%h "$plast")
	else
		date=$(git log -1 --format=%cD "$mlast")
		hash=$(git log -1 --format=%h "$mlast")
	fi
else
	last=$(git log -1 --format=%H -- "${paths[@]}")
	n=$(git rev-list --count "$last")
	date=$(git log -1 --format=%cD "$last")
	hash=$(git log -1 --format=%h "$last")
fi
# LINUX_VARIANT (the lockdep kernel, tools/linux-config.sh): always a test build, so the release names of its
# kernel packages and of the ps3rsx-modules built for it are its own, never those of the plain debug build of
# the same commit (a ps3rsx built for another kernel config must not load into it)
variant=
[ "$PKG" != linux ] || [ -z "${LINUX_VARIANT:-}" ] || variant=1
dirty=
[ -z "$(git status --porcelain -- "${paths[@]}")" ] || dirty=1
if [ ${#priv[@]} -gt 0 ] && [ -z "$dirty" ] &&
	[ -n "$("${priv[@]}" status --porcelain -- "${paths[@]}")" ]; then dirty=1; fi
if [ -n "$variant" ] || [ -n "$dirty" ]; then
	n="$((n + 1))~dev$(date -u +%Y%m%d%H%M%S)"
	date=$(date -uR)
else
	official=
	[ "${GITHUB_ACTIONS:-}" != true ] && [ "${WALNUT_OFFICIAL_VERSION:-}" != 1 ] || official=1
	[ -z "$licensed" ] || official=1
	[ -n "$official" ] || [ "$(python3 -I tools/pkgconf.py get "$PKG" BUILD 2>/dev/null || true)" != xcc ] || official=1
	# the kernel: "~local" would reach the ABI name (.local, tools/deb-prepare.sh), a different package that installs
	# next to the official kernel of the same N and outranks it in the boot menu; a local kernel is the plain N
	[ "$PKG" != linux ] || official=1
	[ -n "$official" ] || n="$n~local"
fi
echo "$n"
echo "$date"
echo "$hash"	# the commit the version stands for (dirty trees: plus changes)

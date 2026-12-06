#!/bin/bash
# Builds the PS3 root filesystem image: the package layer (build/rootfs/base.tar, from
# build-rootfs.sh) plus our configuration (system/image/customize.sh) and our own packages from
# build/debs/* (kernels, RSX driver, Mesa, games, SPU tools: make packages) or WALNUT_SUITE. Takes a
# minute or two, so a config change doesn't reinstall the Debian packages. Runs as root in the
# builder container. Inputs (env): ROOTFS_CUSTOMIZE SOURCE_DATE_EPOCH BOOT_ROOT_ARGS
# BOOT_EXTRA_ARGS WALNUT_SUITE WALNUT_APT WALNUT_KEYRING OWNER PROFILE (dev or public), and for the dev
# profile PS3_USER (the developer's user on the PS3, from config.local.mk)
# Output: build/rootfs/debian-ppc64.tar, byte-for-byte the same from the same inputs
set -euo pipefail
{

OUT=build/rootfs
PROFILE="${PROFILE:-dev}"
# The dev profile's user: checked before the long work (customize.sh checks it again where it uses it)
if [ "$PROFILE" != "public" ] && ! LC_ALL=C bash -c '[[ $1 =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]' - "${PS3_USER:-}"; then
	echo "!! PS3_USER='${PS3_USER:-}' is not a user name: set PS3_USER in config.local.mk (the dev image's user), or build PROFILE=public"
	exit 1
fi
R="$(mktemp -d /tmp/ps3root.XXXXXX)"
trap 'umount "$R/proc" "$R/sys" 2>/dev/null || true; rm -rf --one-file-system "$R"' EXIT

# The build host's SELinux labels (Docker's overlay on Fedora) ride along in base.tar's xattrs:
# they mean nothing on the PS3 and make the image depend on the host, so they're dropped
tar -xpf "$OUT/base.tar" --numeric-owner --xattrs --xattrs-include='*' \
	--xattrs-exclude='security.selinux' -C "$R"
mount -t proc proc "$R/proc"
mount -t sysfs sysfs "$R/sys"

export SOURCE_DATE_EPOCH
# The installation's settings our packages' scripts read: the boot menu (ps3-boot writes
# /etc/kboot.conf from it when the kernel package goes in) and the desktop's autologin user
if [ "$PROFILE" = "public" ]; then
	BOOT_EXTRA_ARGS_CLEAN=$(echo "${BOOT_EXTRA_ARGS:-}" | sed -E 's/netconsole=[^ ]*//g; s/video=[^ ]*//g; s/ip=dhcp//g' | xargs)
	cat > "$R/etc/default/ps3-boot" <<EOF
# Petitboot boot menu settings (ps3-update-kboot writes /etc/kboot.conf from them)
PS3_ROOT_ARGS="$BOOT_ROOT_ARGS"
PS3_EXTRA_ARGS="$BOOT_EXTRA_ARGS_CLEAN"
# the release kernel boots by default; the debug one is in the menu next to it
PS3_DEFAULT_FLAVOUR=release
EOF
	# Public image: no default desktop user (walnut-firstboot creates the user on first boot)
	printf '%s\n' '# The user that gets the desktop on tty1 (ps3-desktop; empty: a normal login prompt)' \
		'PS3_DESKTOP_USER=' > "$R/etc/default/ps3-desktop"
else
	cat > "$R/etc/default/ps3-boot" <<EOF
# Petitboot boot menu settings (ps3-update-kboot writes /etc/kboot.conf from them)
PS3_ROOT_ARGS="$BOOT_ROOT_ARGS"
PS3_EXTRA_ARGS="video=ps3fb:mode:133 $BOOT_EXTRA_ARGS"
# the release kernel boots by default; the debug one is in the menu next to it
PS3_DEFAULT_FLAVOUR=release
EOF
	printf '%s\n' '# The user that gets the desktop on tty1 (ps3-desktop; empty: a normal login prompt)' \
		"PS3_DESKTOP_USER=$PS3_USER" > "$R/etc/default/ps3-desktop"
fi
# DNS for apt while the packages go in (customize.sh points it at the kernel's DHCP afterwards)
rm -f "$R/etc/resolv.conf" && cp /etc/resolv.conf "$R/etc/resolv.conf"

# Our packages, installed by apt from a local flat repository of our debs (build/debs/*) or,
# with WALNUT_SUITE, a suite on walnut.nanobyte.dev; pinned above Debian's, with
# the base's snapshot source for anything new. The pin file sorts first: apt takes the first pin
# that matches a release, and ps3-system's own (walnut) come in with it. Our Mesa replaces Debian's as an upgrade (auto marks kept); then whatever only
# Debian's Mesa needed (LLVM, z3, sensors) is autoremoved.
if [ -n "${WALNUT_SUITE:-}" ]; then
	# a suite on walnut.nanobyte.dev (the release image: stable), checked against its key
	# (WALNUT_KEYRING); the exact versions go in the release's manifest
	echo ">> our packages from $WALNUT_APT, suite $WALNUT_SUITE"
	# the keyring where ps3-system puts it: once its walnut.sources is in, apt refuses the same
	# source with another Signed-By
	mkdir -p "$R/tmp/ps3-repo" "$R/usr/share/keyrings"
	# A nightly (testing) takes stable too, at the same pin: the higher version wins (stable is built
	# fresh by hand and can be ahead of a package's last testing build)
	suites=$WALNUT_SUITE; [ "$WALNUT_SUITE" = testing ] && suites="testing stable"
	: > "$R/etc/apt/sources.list.d/zz-image.list"; : > "$R/etc/apt/preferences.d/00-image"
	for s in $suites; do
		k=$(dirname "$WALNUT_KEYRING")/$([ $s = testing ] && echo testing || echo archive)-keyring.gpg
		ring=/usr/share/keyrings/walnut-$(basename "$k")
		cp "$k" "$R$ring"
		echo "deb [signed-by=$ring] $WALNUT_APT $s main" >> "$R/etc/apt/sources.list.d/zz-image.list"
		printf 'Package: *\nPin: release o=Walnut, n=%s\nPin-Priority: 1001\n\n' $s >> "$R/etc/apt/preferences.d/00-image"
	done
else
	# this checkout's build outputs, as a flat repository
	mkdir -p "$R/tmp/ps3-repo"
	find build/debs -mindepth 2 -maxdepth 2 ! -path "build/debs/.*" -name "*.deb" -exec cp -t "$R/tmp/ps3-repo/" {} +
	rm -f "$R"/tmp/ps3-repo/*-dbgsym_*.deb	# debug symbols
	if [ "$PROFILE" = "public" ]; then
		# No debug kernel or debug ps3rsx in public image
		rm -f "$R"/tmp/ps3-repo/*-debug*.deb
		# No licensed debs in the flat repo: tools/leak-check.py (tools/licensed.py's answer) verifies each package
		python3 -I tools/licensed.py names >/dev/null || { echo "!! tools/licensed.py failed"; exit 1; }
		for d in "$R"/tmp/ps3-repo/*.deb; do
			[ -e "$d" ] || continue
			if ! python3 tools/leak-check.py debs "$d" >/dev/null 2>&1; then
				rm -f "$d"
			fi
		done
	fi
	(cd "$R/tmp/ps3-repo" && apt-ftparchive packages . > Packages)
	echo 'deb [trusted=yes] file:/tmp/ps3-repo ./' > "$R/etc/apt/sources.list.d/zz-image.list"
	printf 'Package: *\nPin: origin ""\nPin-Priority: 1001\n' > "$R/etc/apt/preferences.d/00-image"
fi
# man-db: no database rebuild on every package install (slow and RAM-hungry on the PS3; its daily
# timer still updates it), and none in the image (index.db isn't reproducible)
echo "man-db man-db/auto-update boolean false" | chroot "$R" debconf-set-selections
# our packages (system/image/packages-ours.txt); public: no debug kernel, nothing licensed
# (tools/licensed.py) or needing licensed data (tools/image-packages.sh); no games in either
PKGS=$(tools/image-packages.sh "$([ "$PROFILE" = public ] && echo public || echo dev)")
APT="chroot $R env DEBIAN_FRONTEND=noninteractive apt-get -q -y -o Dpkg::Use-Pty=0 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
$APT update > /dev/null
$APT --no-remove upgrade > /dev/null
$APT --no-remove install $PKGS > /dev/null
$APT autoremove --purge | grep "^Removing " | cut -d" " -f2 | paste -sd' ' | sed 's/^/>> autoremoved: /'
chroot "$R" dpkg-query -W -f='${Package} ${Version}\n' mesa-libgallium libgbm1 | sed 's/^/>> /'
# (the output goes to a variable: `cmd | grep -q` under pipefail fails open when grep stops reading early)
llvm=$(chroot "$R" dpkg-query -W -f='${Package}\n' 'libllvm*' 'libz3-*' 2>/dev/null || true)
if [ -n "$llvm" ]; then
	echo "!! LLVM or z3 still installed"; exit 1
fi
# An image from testing (a nightly) follows testing: its source on, at stable's priority (the
# higher version wins, and testing's builds are the newer ones). Its pin file sorts before
# ps3-system's walnut: for the same release apt takes the first pin that matches (walnut-nightly,
# after it, left testing at 1 on the first nightly)
if [ "${WALNUT_SUITE:-}" = testing ]; then
	sed -i '/Suites: testing/,/^$/s/^Enabled: no$/Enabled: yes/' "$R/etc/apt/sources.list.d/walnut.sources"
	testing_on=$(grep -A3 'Suites: testing' "$R/etc/apt/sources.list.d/walnut.sources" | grep -x 'Enabled: yes' || true)
	[ -n "$testing_on" ] || { echo "!! testing not enabled in walnut.sources"; exit 1; }
	printf '%s\n' '# a nightly image: testing as the default (ps3-system walnut.pref has it at 1 otherwise)' \
		'Package: *' 'Pin: release o=Walnut, n=testing' 'Pin-Priority: 990' > "$R/etc/apt/preferences.d/00-walnut-nightly"
fi
# The release this image becomes (WALNUT_RELEASE, from github-ci/release-id.sh: VERSION's A.B and the
# next C, or a nightly's id), for bug reports; a file of its own, which updates never change
if [ -n "${WALNUT_RELEASE:-}" ]; then
	printf '%s\n' '# the Walnut release this system was installed from (written by the image build)' \
		"BUILD_ID=$WALNUT_RELEASE" "SUITE=${WALNUT_SUITE:-}" > "$R/etc/walnut-image"
fi
# Public profile: no video= (the mode follows Petitboot's, which works on any TV). Kernel packages
# carry none from +ps3.747 on (packages/patched/kernel/linux/flavours/*.args; the dev profile sets its 1080p in
# PS3_EXTRA_ARGS above); older ones still in a suite had the dev console's mode:133, stripped here
if [ "$PROFILE" = "public" ]; then
	for argf in "$R"/usr/lib/ps3/boot/*.args; do
		[ -e "$argf" ] || continue
		sed -i -E 's/video=ps3fb:mode:[0-9]+ *//g' "$argf"
	done
	chroot "$R" ps3-update-kboot > /dev/null 2>&1 || true
fi
# The PS3's own apt configuration (Debian live plus ours, pinned) is ps3-system's; the build's
# temporary sources go (ps3-system set the snapshot sources.list aside)
rm -r "$R/tmp/ps3-repo" "$R/etc/apt/sources.list.d/zz-image.list" "$R/etc/apt/preferences.d/00-image"
rm -f "$R/etc/apt/sources.list" "$R/etc/apt/sources.list.ps3-snapshot"
chroot "$R" apt-get clean
rm -rf "$R"/var/lib/apt/lists/* && mkdir -p "$R/var/lib/apt/lists/partial"
chroot "$R" ldconfig

# The installation's own settings: hostname, user, SSH key, locale (system/image/customize.sh)
PROFILE="$PROFILE" PS3_USER="${PS3_USER:-}" PUBKEY_FILE="$PWD/$OUT/authorized_keys" bash "$ROOTFS_CUSTOMIZE" "$R"

umount "$R/proc" "$R/sys"
# What mmdebstrap's cleanup removes for reproducibility; the chroot commands above write some of
# it again
rm -f "$R"/var/log/dpkg.log "$R"/var/log/apt/history.log "$R"/var/log/apt/term.log \
	"$R"/var/log/alternatives.log "$R"/var/cache/ldconfig/aux-cache "$R"/var/log/apt/eipp.log.xz \
	"$R"/var/lib/dbus/machine-id
[ ! -e "$R/etc/machine-id" ] || : > "$R/etc/machine-id"
rm -rf "$R"/var/cache/man/*
find "$R/run" "$R/tmp" -mindepth 1 -delete

# Packed the way mmdebstrap packs its tarballs
tar --sort=name --mtime="@$SOURCE_DATE_EPOCH" --clamp-mtime --numeric-owner --one-file-system \
	--format=pax --pax-option=exthdr.name=%d/PaxHeaders/%f,delete=atime,delete=ctime --xattrs \
	--xattrs-exclude='security.selinux' \
	-C "$R" -cf "$OUT/debian-ppc64.tar.tmp" .

# The public image holds no user account, home, key or unpackaged sudoers file, no licensed content path
# and no licensed package (tools/image-check.py)
if [ "$PROFILE" = "public" ]; then
	python3 -I tools/image-check.py "$OUT/debian-ppc64.tar.tmp" || { rm -f "$OUT/debian-ppc64.tar.tmp"; echo "!! the public image failed tools/image-check.py"; exit 1; }
fi

# The previous image is kept as one backup (images are ephemeral: AGENTS.md "The shell")
[ ! -e "$OUT/debian-ppc64.tar" ] || mv "$OUT/debian-ppc64.tar" "$OUT/debian-ppc64.prev.tar"
mv "$OUT/debian-ppc64.tar.tmp" "$OUT/debian-ppc64.tar"
chown "$OWNER" "$OUT" "$OUT/debian-ppc64.tar"
exit
}

#!/bin/bash
# The image's per-installation settings (tools/build-image.sh runs it after our packages are in):
# $1 is the target root. Everything else (networking, swap, the desktop, ...) comes from the
# ps3-system and ps3-desktop packages.
# Environment: PROFILE (dev or public). The dev profile also takes PS3_USER (the developer's user on the
# PS3, from config.local.mk) and PUBKEY_FILE (an SSH public key that user accepts, if the file exists).
set -euo pipefail
R="$1"
PROFILE="${PROFILE:-dev}"

HOSTNAME="walnut"
echo "$HOSTNAME" > "$R/etc/hostname"
printf '127.0.0.1\tlocalhost\n127.0.1.1\t%s\n' "$HOSTNAME" > "$R/etc/hosts"

# Root is NFS, mounted by the kernel (root=/dev/nfs), so fstab has no root entry (the USB-root
# installer writes its own)
cat > "$R/etc/fstab" <<'EOF'
tmpfs          /tmp  tmpfs  defaults,size=64M 0 0
EOF

# SSH host keys are random, so they're not baked into the image (keeps builds reproducible):
# ps3-system's ssh-hostkeys.service makes them on first boot
rm -f "$R"/etc/ssh/ssh_host_*

if [ "$PROFILE" = "public" ]; then
	# Public profile: root locked, no default user (first-run wizard walnut-firstboot sets up
	# the first user), no authorized_keys, no passwordless sudo (tools/image-check.py checks each)
	chroot "$R" passwd -l root
	# DNS and the wired port: NetworkManager (ps3-system's 00-ps3.conf)
	ln -sf /run/NetworkManager/resolv.conf "$R/etc/resolv.conf"
	# SSH stays off until the first-run setup is asked to turn it on (walnut-firstboot's SSH step): the links
	# `systemctl disable ssh.service ssh.socket` removes (openssh-server's and ps3-system's postinsts enable the
	# service when they are first installed). Only links: a real unit file of that name stays.
	for l in "$R/etc/systemd/system/multi-user.target.wants/ssh.service" "$R/etc/systemd/system/sshd.service" \
	         "$R/etc/systemd/system/sockets.target.wants/ssh.socket"; do
		[ ! -L "$l" ] || rm -f "$l"
	done
else
	# Dev profile: the user PS3_USER with key-only SSH login and passwordless sudo (a test box on the
	# LAN; docs/DEV-SETUP.md explains what each grants); input: games read gamepads (the DualShock 3)
	# directly from /dev/input through SDL. The name goes into a path and a sudoers line, so it must be a
	# plain user name (a name with a dot would also make sudo skip the file); walnut-firstboot's rule is
	# stricter still: a letter first, at least two characters.
	U=${PS3_USER:-}
	if ! LC_ALL=C bash -c '[[ $1 =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]' - "$U"; then
		echo "!! customize.sh: PS3_USER='$U' is not a user name: set PS3_USER in config.local.mk, or build PROFILE=public" >&2
		exit 1
	fi
	# a package's own rules (walnut-games, ps3-desktop) stay as the package ships them
	if [ -e "$R/etc/sudoers.d/$U" ] || [ -L "$R/etc/sudoers.d/$U" ]; then
		echo "!! customize.sh: the image already has /etc/sudoers.d/$U (a package's rules): pick another PS3_USER" >&2
		exit 1
	fi
	chroot "$R" useradd -m -s /bin/bash -G sudo,video,render,audio,input "$U"
	chroot "$R" passwd -l "$U"
	if [ -n "${PUBKEY_FILE:-}" ] && [ -f "$PUBKEY_FILE" ]; then
		# the owner as numbers from the image's own passwd: install would look the name up on the build host
		uid=$(chroot "$R" id -u "$U")
		gid=$(chroot "$R" id -g "$U")
		install -d -m 700 -o "$uid" -g "$gid" "$R/home/$U/.ssh"
		install -m 600 -o "$uid" -g "$gid" "$PUBKEY_FILE" "$R/home/$U/.ssh/authorized_keys"
	fi
	printf '%s ALL=(ALL) NOPASSWD:ALL\n' "$U" > "$R/etc/sudoers.d/$U"
	chmod 440 "$R/etc/sudoers.d/$U"

	# Root without a password, for recovery at the console: anyone there, and any program running as a
	# user (su), can become root (docs/DEV-SETUP.md says so; the public profile locks root)
	chroot "$R" passwd -d root

	# DNS from NetworkManager, which runs the wired port too (ps3-system's 00-ps3.conf); an NFS root
	# boot uses the kernel's /proc/net/pnp (ps3-nfsroot-network.service; install-nfs-root.sh links it)
	ln -sf /run/NetworkManager/resolv.conf "$R/etc/resolv.conf"
fi

# A real locale (only C existed: Qt complained, Enlightenment's language list was empty)
echo "en_US.UTF-8 UTF-8" > "$R/etc/locale.gen"
chroot "$R" locale-gen
echo "LANG=en_US.UTF-8" > "$R/etc/default/locale"

# The image's build date, for the first-run setup's clock check (walnut-firstboot: the clock is behind when it is
# earlier, and the date offered is this one): the newest of the snapshot's date and our packages' own (their
# changelogs carry their commit's date, and dpkg keeps the files' times), so the same inputs give the same file
if [ -n "${SOURCE_DATE_EPOCH:-}" ]; then
	newest=$SOURCE_DATE_EPOCH
	for t in $(stat -L -c %Y "$R"/usr/share/doc/*/changelog*.gz 2>/dev/null || true); do
		[ "$t" -le "$newest" ] || newest=$t
	done
	mkdir -p "$R/etc/walnut"
	echo "$newest" > "$R/etc/walnut/build-date"
fi

# console-setup (the setup's keyboard step puts the layout on the text console): the kernel's own console font
# stays, so no font is loaded at boot and the console looks as before
if [ -f "$R/etc/default/console-setup" ]; then
	sed -i -E 's/^(FONTFACE|FONTSIZE|FONT)=.*/\1=""/' "$R/etc/default/console-setup"
fi

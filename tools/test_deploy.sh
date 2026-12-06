#!/bin/bash
# Host test of tools/deploy.sh: no PS3, no Docker, no network. Stand-ins for ssh, scp, docker, curl and the
# HTTP server on the PC side; the "PS3" side is the very script deploy.sh sends, run here by the ssh stand-in
# with its paths moved into a temporary directory and stand-ins for sudo, apt-get, dpkg and the desktop's
# commands, which log what they were asked. Checks: the default upgrades everything of ours (simulated
# first); ONLY=1 installs only the named package (simulated first) and upgrades nothing else, nor stops the
# desktop for an installed Mesa it doesn't touch; DRY_RUN=1 only simulates; a bench session, a bad ONLY, an
# ONLY=1 without packages and a name that isn't a package name stop it before apt runs.
set -u
root=$(cd "$(dirname "$0")/.." && pwd)
. "$root/tools/lib/t.sh"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export XDG_RUNTIME_DIR=$T/run; mkdir -p "$XDG_RUNTIME_DIR"
unset PS3_LEASE ONLY DRY_RUN KERNELS AUTOREMOVE STOP_DESKTOP
B=$T/bin R=$T/remote-bin
mkdir -p "$B" "$R" "$T/shm" "$T/work"

# --- the PC side --------------------------------------------------------------------------------------
# ssh [options] DEST COMMAND...: runs COMMAND here, with the PS3's paths moved under $T
cat > "$B/ssh" <<EOS
#!/bin/bash
while [ \$# -gt 0 ]; do case \$1 in -o|-R|-i|-p|-L) shift 2 ;; -*) shift ;; *) break ;; esac; done
echo "ssh \$1" >> "$T/ssh.log"; shift
cmd="\$*"
cmd=\${cmd//\/var\/tmp\/ps3-deploy/$T/remote}
cmd=\${cmd//\/dev\/shm\/ps3-bench.lock/$T/shm/ps3-bench.lock}
cmd=\${cmd//\/usr\/lib\/ps3\/sbin\/ps3-migrate-home/$R/ps3-migrate-home}
PATH="$R:\$PATH" exec bash -c "\$cmd"
EOS
# scp [options] FILE DEST:DIR/
cat > "$B/scp" <<EOS
#!/bin/bash
args=(); while [ \$# -gt 0 ]; do case \$1 in -o|-i|-P) shift 2 ;; -*) shift ;; *) args+=("\$1"); shift ;; esac; done
d=\${args[1]#*:}; cp "\${args[0]}" "\${d/\/var\/tmp\/ps3-deploy/$T/remote}"
EOS
# docker run ... -w /work/DIR ... sh -c '...': the flat repository's Packages, one stanza per .deb
cat > "$B/docker" <<'EOS'
#!/bin/bash
while [ $# -gt 0 ]; do case $1 in -w) w=$2; shift 2 ;; *) shift ;; esac; done
cd "$PWD/${w#/work/}" || exit 1
for f in *.deb; do n=${f%%_*}; printf 'Package: %s\nVersion: 1\n\n' "$n"; done > Packages
echo "Suite: walnut-deploy" > Release
EOS
printf '#!/bin/sh\nexit 0\n' > "$B/curl"
printf '#!/bin/sh\nexec sleep 60\n' > "$B/python3"	# the HTTP server: only alive, never asked

# --- the PS3 side -------------------------------------------------------------------------------------
cat > "$R/sudo" <<'EOS'
#!/bin/sh
exec env "$@"
EOS
# apt-get: logs the call; -s prints Inst/Remv for the named packages, a real install "Setting up"
cat > "$R/apt-get" <<EOS
#!/bin/bash
echo "apt-get \$*" >> "$T/apt.log"
sim=0 inst=0 pk=()
while [ \$# -gt 0 ]; do
	case \$1 in
	-o|-t) shift 2; continue ;;
	-s) sim=1 ;;
	install) inst=1 ;;
	-*) ;;
	*) [ \$inst = 1 ] && pk+=("\$1") ;;
	esac
	shift
done
for p in "\${pk[@]}"; do
	case \$p in
	*-) [ \$sim = 1 ] && echo "Remv \${p%-}" || echo "Removing \${p%-}" ;;
	*) [ \$sim = 1 ] && echo "Inst \$p (1 walnut-deploy)" || echo "Setting up \$p (1)" ;;
	esac
done
exit 0
EOS
cat > "$R/dpkg-query" <<EOS
#!/bin/sh
cat "$T/installed"
EOS
printf '#!/bin/sh\nexit 0\n' > "$R/dpkg"
cat > "$R/pidof" <<EOS
#!/bin/sh
[ -e "$T/x-running" ]
EOS
for c in systemctl loginctl chvt ps3-migrate-home; do printf '#!/bin/sh\necho "%s $*" >> "%s/desk.log"\n' "$c" "$T" > "$R/$c"; done
chmod +x "$B"/* "$R"/*

# --- the builds and the installed packages -------------------------------------------------------------
for p in walnut-dev ps3-desktop mesa-libgallium linux-image-ps3; do
	mkdir -p "$T/work/build/debs/$p"; : > "$T/work/build/debs/$p/${p}_1_all.deb"
done
printf '%s\n' ps3-desktop mesa-libgallium linux-image-ps3 > "$T/installed"

deploy() {	# deploy VAR=VALUE... -- PKG...: one run of deploy.sh from $T/work; output in $T/out
	local env=()
	while [ "$1" != -- ]; do env+=("$1"); shift; done; shift
	rm -f "$T/apt.log" "$T/desk.log" "$T/ssh.log"; touch "$T/apt.log" "$T/desk.log"
	(cd "$T/work" && env PATH="$B:$PATH" PS3=u@192.0.2.1 SSH=ssh SCP=scp REPO_BUILDER_TAG=stand-in \
		"${env[@]}" bash "$root/tools/deploy.sh" "$@") > "$T/out" 2>&1
}
first() { grep -n -m1 -e "$1" "$T/apt.log" | cut -d: -f1; }	# the line number of the first apt-get call matching $1
before() { local a b; a=$(first "$1"); b=$(first "$2"); [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]; }
real_install() { grep -v -e ' -s ' "$T/apt.log" | grep -e " install $1\$"; }

# the default: everything of ours upgraded around the install, each step simulated first
deploy -- walnut-dev; rc=$?
ok "the default deploy runs" test $rc = 0
ok "it simulates the upgrade" grep -q -e '-s --no-remove install --only-upgrade mesa-libgallium ps3-desktop' "$T/apt.log"
ok "then upgrades every installed package of ours (kernels apart)" grep -q -e '-q --no-remove install --only-upgrade mesa-libgallium ps3-desktop$' "$T/apt.log"
ok "the install is simulated before it runs" before ' -s install walnut-dev' ' -q --no-remove install walnut-dev'
ok "ps3-migrate-home ran" grep -q '^ps3-migrate-home ' "$T/desk.log"

# ONLY=1: the named package and nothing else
touch "$T/x-running"
deploy ONLY=1 -- walnut-dev; rc=$?
ok "ONLY=1 runs" test $rc = 0
no "ONLY=1 upgrades nothing else (no --only-upgrade at all)" grep -q -e '--only-upgrade' "$T/apt.log"
ok "ONLY=1 says so" grep -q 'ONLY=1: only walnut-dev' "$T/out"
ok "ONLY=1 simulates the install first" before ' -s install walnut-dev' ' -q --no-remove install walnut-dev'
ok "ONLY=1 installs it" real_install walnut-dev
no "ONLY=1 installs nothing it wasn't asked for" bash -c "grep -v -e ' -s ' '$T/apt.log' | grep -e ' install ' | grep -v -e ' install walnut-dev\$'"
no "ONLY=1 leaves the desktop running (the installed Mesa isn't touched)" grep -q 'systemctl stop' "$T/desk.log"
# the same with the default: the upgrade would take Mesa, so the desktop stops for it
deploy -- walnut-dev
ok "the default stops the desktop for the Mesa upgrade" grep -q 'systemctl stop getty@tty1' "$T/desk.log"
ok "and starts it again" grep -q 'systemctl start getty@tty1' "$T/desk.log"
rm -f "$T/x-running"
deploy ONLY=1 -- linux-image-ps3; rc=$?
ok "ONLY=1 with a kernel named installs it" bash -c "test $rc = 0 && grep -q -e '-q --no-remove install linux-image-ps3\$' '$T/apt.log'"

# DRY_RUN=1 with ONLY=1: simulations only
deploy ONLY=1 DRY_RUN=1 -- walnut-dev; rc=$?
ok "ONLY=1 DRY_RUN=1 runs" test $rc = 0
ok "it simulates the install" grep -q -e ' -s install walnut-dev' "$T/apt.log"
no "and installs nothing" bash -c "grep -v -e ' -s ' -e ' update' '$T/apt.log' | grep -q install"

# refusals, all before apt-get runs on the PS3
touch "$T/shm/ps3-bench.lock"
deploy ONLY=1 -- walnut-dev; rc=$?
ok "a bench session stops it" test $rc = 1
ok "and says why" grep -q 'a bench session runs on the PS3' "$T/out"
ok "before apt ran" test ! -s "$T/apt.log"
rm -f "$T/shm/ps3-bench.lock"
for bad in "ONLY=2 -- walnut-dev" "ONLY=yes -- walnut-dev" "ONLY=1 --"; do
	# shellcheck disable=SC2086  # the words are deploy's arguments
	deploy $bad; rc=$?
	ok "refused: $bad" test $rc = 2
	ok "  before any ssh" test ! -e "$T/ssh.log"
done
for bad in 'walnut-dev;reboot' '$(reboot)' 'Walnut' '-o' 'a b' "x'y"; do
	deploy -- "$bad"; rc=$?
	ok "not a package name: $bad" bash -c "test $rc = 2 && grep -q 'is not a package name' '$T/out'"
	ok "  before any ssh" test ! -e "$T/ssh.log"
done
deploy -- 'walnut-dev=0.12~dev1+ps3.4' 'old-thing-'; rc=$?
ok "name=version and name- (a removal) are package arguments" test $rc = 0
# someone else's lease: stops before any ssh (tools/test_ps3_lease.sh covers the lease itself)
C=$("$root/tools/ps3" lock --note "someone else")
deploy ONLY=1 -- walnut-dev; rc=$?
ok "another's lease stops it" bash -c "test $rc = 1 && grep -q 'someone else' '$T/out' && test ! -e '$T/ssh.log'"
"$root/tools/ps3" unlock "$C" >/dev/null
done_tests

#!/bin/bash
# Host test of `tools/ps3 doctor` (the PC's connection to the PS3, docs/DEV-SETUP.md); no PS3, no network.
# It runs in a copy of the few files it needs (tools/ps3, tools/lib, tools/config-get.sh, config.mk: a clone
# without config.local.mk), with stand-ins for ssh-keyscan, ssh-keygen and ssh. The ssh stand-in runs the
# script doctor sends, here, with /etc/os-release and /etc/walnut-image moved under the test's directory and
# stand-ins for sudo and dpkg-query. Each step is checked in order, each failure for its fix and the guide's
# section, and that a failure stops the steps after it (no login when SSH or the host key is missing).
set -u
root=$(cd "$(dirname "$0")/.." && pwd)
. "$root/tools/lib/t.sh"
command -v make >/dev/null || skip "no make (tools/config-get.sh reads config.mk with it)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export XDG_RUNTIME_DIR=$T/run; mkdir -p "$XDG_RUNTIME_DIR"
unset PS3_LEASE PS3_IP PS3_USER PS3_SSH_KEY PS3_TIMEOUT
C=$T/clone B=$T/bin R=$T/remote-bin
mkdir -p "$C/tools/lib" "$C/build" "$B" "$R" "$T/etc"
cp "$root/tools/ps3" "$root/tools/config-get.sh" "$C/tools/"
cp "$root/tools/lib/common.sh" "$root/tools/lib/ps3.sh" "$C/tools/lib/"
cp "$root/config.mk" "$C/"
IP=192.0.2.1 KEY=$T/id_ps3 KH=$C/build/ps3_known_hosts
# the commands doctor's fixes give for by hand: only build/ps3_known_hosts trusted, nothing forwarded
LOGIN="ssh -a -x -o ClearAllForwardings=yes -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile=build/ps3_known_hosts -i $KEY dev@$IP true"
COPY="ssh-copy-id -i $KEY.pub -o ForwardAgent=no -o ForwardX11=no -o ClearAllForwardings=yes -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile=build/ps3_known_hosts dev@$IP"

cat > "$B/ssh-keyscan" <<EOS
#!/bin/sh
echo "ssh-keyscan \$*" >> "$T/calls"
[ -e "$T/sshd-up" ] && echo "$IP ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIStandIn"
exit 0
EOS
cat > "$B/ssh-keygen" <<EOS
#!/bin/sh
# ssh-keygen -F HOST -f FILE: is HOST in FILE
echo "ssh-keygen \$*" >> "$T/calls"
[ "\$1" = -F ] && [ "\$3" = -f ] && grep -q "^\$2 " "\$4"
EOS
# ssh OPTIONS USER@HOST SCRIPT: $T/login says how the login ends (ok, denied, changed, timeout); ok runs SCRIPT here
cat > "$B/ssh" <<EOS
#!/bin/bash
echo "ssh \$*" >> "$T/calls"
case \$(cat "$T/login") in
denied) echo "dev@$IP: Permission denied (publickey,password)." >&2; exit 255 ;;
changed) printf '%s\n' '@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@' \
	'@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @' 'Host key verification failed.' >&2; exit 255 ;;
timeout) echo "ssh: connect to host $IP port 22: Connection timed out" >&2; exit 255 ;;
esac
cmd=\${!#}
cmd=\${cmd//\/etc\/os-release/$T/etc/os-release}
cmd=\${cmd//\/etc\/walnut-image/$T/etc/walnut-image}
PATH="$R:\$PATH" exec bash -c "\$cmd"
EOS
cat > "$R/sudo" <<EOS
#!/bin/sh
[ "\$*" = "-n true" ] && [ -e "$T/nopasswd" ]
EOS
cat > "$R/dpkg-query" <<'EOS'
#!/bin/sh
[ "$*" = '-W -f=${Version} ps3-system' ] && printf '0.1234'
EOS
chmod +x "$B"/* "$R"/*
walnut() {
	printf '%s\n' 'PRETTY_NAME="Walnut 0.1 (alpha)"' 'NAME="Walnut"' 'ID=walnut' 'ID_LIKE=debian' > "$T/etc/os-release"
	printf '%s\n' '# the Walnut release this system was installed from' 'BUILD_ID=0.1.0' 'SUITE=stable' > "$T/etc/walnut-image"
}
all_well() {	# everything set up as the guide says
	walnut; touch "$T/sshd-up" "$T/nopasswd" "$KEY"; echo ok > "$T/login"
	echo "$IP ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIStandIn" > "$KH"
}
doctor() {	# doctor [VAR=VALUE...]: one run; output in $T/out, the probes in $T/calls; returns its exit status
	rm -f "$T/calls"; touch "$T/calls"
	env PATH="$B:$PATH" PS3_IP=$IP PS3_USER=dev PS3_SSH_KEY="$KEY" "$@" "$C/tools/ps3" doctor > "$T/out" 2>&1
}
has() { grep -qF -- "$1" "$T/out"; }
called() { grep -q "^$1" "$T/calls"; }

all_well
doctor; rc=$?
ok "all set up: exit 0" test $rc = 0
ok "every step passes, in the guide's order" bash -c "grep -c '^ok ' '$T/out' | grep -qx 7 &&
	grep '^ok ' '$T/out' | cut -c6-20 | tr '\n' '|' | grep -qx 'the lease: free|the settings: d|SSH answers at |the host key: i|the login with |passwordless su|the system: Wal|'"
ok "the version line" has "ok   the system: Walnut 0.1 (alpha), installed from 0.1.0, ps3-system 0.1234"
ok "it says it's ready" has "The PS3 is ready for the tools."
ok "one login" test "$(grep -c '^ssh ' "$T/calls")" = 1
ok "with the key, only the repository's known_hosts, BatchMode, nothing forwarded" grep -qF -- "ssh -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes -o UpdateHostKeys=no -o ForwardAgent=no -o ForwardX11=no -o ClearAllForwardings=yes -o Tunnel=no -i $KEY -o UserKnownHostsFile=$C/build/ps3_known_hosts -o BatchMode=yes -o ConnectTimeout=10 dev@$IP" "$T/calls"
ok "doctor doesn't take the lease" env -u PS3_LEASE "$C/tools/ps3" status

# each failure: its line, the fix, the guide's section, and nothing after it that needs it
no "no passwordless sudo: exit 1" bash -c "rm -f '$T/nopasswd'; env PATH='$B:$PATH' PS3_IP=$IP PS3_USER=dev PS3_SSH_KEY='$KEY' '$C/tools/ps3' doctor > '$T/out' 2>&1"
ok "  says sudo asks for a password" has "FAIL passwordless sudo: sudo asks dev for a password"
ok "  that playing and rating never need it" has "playing and rating games never do"
ok "  points to the guide's step" has "docs/DEV-SETUP.md#passwordless-sudo"
ok "  still reports the system" has "ok   the system: Walnut 0.1 (alpha)"
no "  and isn't ready" has "is ready"
touch "$T/nopasswd"

printf '%s\n' 'PRETTY_NAME="Debian GNU/Linux forky/sid"' 'ID=debian' > "$T/etc/os-release"; rm -f "$T/etc/walnut-image"
doctor; rc=$?
ok "not Walnut: exit 1, said so" bash -c "test $rc = 1 && grep -q \"FAIL the system: the PS3 runs 'Debian GNU/Linux forky/sid', not Walnut\" '$T/out'"
walnut

echo denied > "$T/login"
doctor; rc=$?
ok "key not accepted: exit 1" test $rc = 1
ok "  says so" has "FAIL the login: the PS3 doesn't accept the key $KEY for dev"
ok "  with ssh-copy-id, only build/ps3_known_hosts trusted, nothing forwarded" has "Copy it there (asks for dev's password once): $COPY"
ok "  and the guide's step" has "docs/DEV-SETUP.md#ssh-key"
no "  no sudo step after a failed login" has "passwordless sudo"

echo changed > "$T/login"
doctor; rc=$?
ok "a changed host key: exit 1" test $rc = 1
ok "  says so, with the fix" bash -c "grep -q \"FAIL the login: the PS3's host key is not the one in build/ps3_known_hosts\" '$T/out' && grep -qF 'ssh-keygen -R $IP -f build/ps3_known_hosts' '$T/out'"
ok "  and the guide's step" has "docs/DEV-SETUP.md#the-host-key"
ok "  how to see the new fingerprint on the PS3, compared before yes" bash -c "grep -qF 'ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub' '$T/out' && grep -qF 'answer yes only if ssh shows the same fingerprint: $LOGIN' '$T/out'"

echo timeout > "$T/login"
doctor; rc=$?
ok "another login failure: exit 1, ssh's own last line" bash -c "test $rc = 1 && grep -q 'FAIL the login failed (exit 255): ssh: connect to host' '$T/out'"

rm -f "$KEY"; echo denied > "$T/login"
doctor; rc=$?
ok "no key file: exit 1, how to make one" bash -c "test $rc = 1 && grep -qF 'FAIL the login: there is no SSH key at $KEY' '$T/out' && grep -qF 'ssh-keygen -t ed25519 -f $KEY; $COPY' '$T/out'"
all_well

: > "$KH"
doctor; rc=$?
ok "host key not recorded: exit 1" test $rc = 1
ok "  says so, with the one login by hand" bash -c "grep -q 'FAIL the host key: build/ps3_known_hosts has no key for $IP' '$T/out' && grep -qF 'answer yes only if ssh shows the same one: $LOGIN' '$T/out'"
ok "  and the guide's step" has "docs/DEV-SETUP.md#the-host-key"
ok "  how to see the fingerprint on the PS3, compared before yes" bash -c "grep -qF 'ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub' '$T/out' && grep -q 'answer yes only if ssh shows the same one' '$T/out'"
no "  no login without it" called "ssh "
all_well

rm -f "$T/sshd-up"
doctor; rc=$?
ok "SSH not answering: exit 1" test $rc = 1
ok "  says so, with the command that turns it on" bash -c "grep -q 'FAIL SSH: nothing answers at $IP, port 22' '$T/out' && grep -qF 'sudo systemctl enable --now ssh' '$T/out'"
ok "  and the guide's step" has "docs/DEV-SETUP.md#turn-on-ssh"
no "  no host key check, no login" bash -c "grep -q -e '^ssh-keygen' -e '^ssh ' '$T/calls'"
all_well

# the settings: a clone without config.local.mk (config-get.sh reads the copied config.mk)
: > "$T/calls"
env -u PS3_IP -u PS3_USER -u PS3_SSH_KEY PATH="$B:$PATH" "$C/tools/ps3" doctor > "$T/out" 2>&1; rc=$?
ok "no config.local.mk: exit 1" test $rc = 1
ok "  says what to set" bash -c "grep -q 'FAIL the settings: PS3_IP or PS3_USER is empty' '$T/out' && grep -qF 'cp config.local.mk.example config.local.mk' '$T/out'"
ok "  and the guide's step" has "docs/DEV-SETUP.md#before-you-start"
no "  nothing probed" test -s "$T/calls"
printf '%s\n' "PS3_IP := $IP" "PS3_USER := dev" "PS3_SSH_KEY := $KEY" > "$C/config.local.mk"
env -u PS3_IP -u PS3_USER -u PS3_SSH_KEY PATH="$B:$PATH" "$C/tools/ps3" doctor > "$T/out" 2>&1; rc=$?
ok "the settings from config.local.mk" bash -c "test $rc = 0 && grep -qF 'ok   the settings: dev@$IP, key $KEY' '$T/out'"
rm -f "$C/config.local.mk"

# someone else's lease: the first step, and nothing after it
L=$("$C/tools/ps3" lock --owner agentB --note "a bench batch")
doctor; rc=$?
ok "another's lease: exit 1" test $rc = 1
ok "  says who holds it" bash -c "grep -q 'FAIL the lease: someone else is using the PS3' '$T/out' && grep -q 'a bench batch' '$T/out'"
no "  nothing probed" test -s "$T/calls"
doctor PS3_LEASE="$L"; rc=$?
ok "the holder's own lease is fine" test $rc = 0
"$C/tools/ps3" unlock "$L" >/dev/null
done_tests

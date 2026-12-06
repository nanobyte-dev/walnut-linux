#!/bin/bash
# secret.sh [--prompt] [--quiet] NAME: prints one of the maintainer's secrets on stdout, for the scripts
# that publish the licensed suite or set up the server. Nothing a contributor runs needs a secret:
# builds, tests, deploys to your own PS3 and pull requests all work without any of these.
#
# NAME is one of:
#   WALNUT_LICENSED_PASS    the licensed suite's password (apt-repo/licensed-auth.sh, the server's deploy.sh)
#   WALNUT_CCACHE_AUTH      the shared ccache's login, user:password (tools/ccache-remote.sh, deploy.sh)
#   WALNUT_SIGN_KEY         the archive signing key, ASCII-armored (apt-repo/licensed-publish.sh)
#   WALNUT_SIGN_PASSPHRASE  that key's passphrase (licensed-publish.sh)
#
# The secret comes from the first of these that has it:
#   1. config.local.mk: NAME := the secret itself (not for WALNUT_SIGN_KEY), or NAME_FILE := a file that
#      holds it. The file must be yours and readable by you only (chmod 600 FILE); any other file is
#      refused and the script stops. So is a value in a config.local.mk others can read, and a value make
#      would change as it reads the file (one with # or $ in it, or ending in a space or a backslash).
#      The build containers mount the whole work tree, config.local.mk included: keep a secret in a
#      NAME_FILE outside the tree, or behind WALNUT_SECRET_CMD, rather than as a value here.
#   2. WALNUT_SECRET_CMD in config.local.mk: a command that prints a secret when it is given the secret's
#      name, such as your password manager's "show" command or a script of your own. It is split into
#      words at spaces (no quotes, no ~ and no $VARIABLES: write full paths) and run directly, without a
#      shell, with the name as one more argument: NAME_SECRET from config.local.mk, or else NAME in lower
#      case with dashes (walnut-licensed-pass, walnut-ccache-auth, walnut-sign-key,
#      walnut-sign-passphrase). Its first line of output is the secret (all of it for WALNUT_SIGN_KEY).
#      If it fails or prints nothing, the next way is tried.
#   3. With --prompt, and only when stdin is a terminal: a question, the answer not shown (not for
#      WALNUT_SIGN_KEY).
# A variable set in the environment wins over config.local.mk (tools/config-get.sh); CI passes its
# secrets that way. The secret is only ever printed to stdout, and never to a terminal: pipe it into
# the program that needs it.
# --quiet: no message when none of the ways has the secret (for an optional one).
# Exit status: 0 printed; 3 none of the ways has it; 2 a refused file or a usage error.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
prompt='' quiet=''
while [ $# -gt 1 ]; do
	case $1 in
	--prompt) prompt=1 ;;
	--quiet) quiet=1 ;;
	*) break ;;
	esac
	shift
done
usage() { echo "usage: tools/secret.sh [--prompt] [--quiet] NAME (the names are in this script's header)" >&2; exit 2; }
[ $# = 1 ] || usage
name=$1
case $name in
WALNUT_LICENSED_PASS) what="the licensed suite's password" whole= ;;
WALNUT_CCACHE_AUTH) what="the shared ccache's login (user:password)" whole= ;;
WALNUT_SIGN_KEY) what="the archive signing key" whole=1 ;;
WALNUT_SIGN_PASSPHRASE) what="the archive key's passphrase" whole= ;;
*) usage ;;
esac
refuse() { echo "!! $*" >&2; exit 2; }
[ ! -t 1 ] || refuse "secret.sh won't print a secret to a terminal: pipe it into the program that needs it"
config() { "$here/config-get.sh" "$1"; }
found() {	# found VALUE: print the secret (its first line unless the whole output is the secret) and stop
	local v=$1
	[ -n "$whole" ] || v=${v%%$'\n'*}
	v=${v%$'\r'}
	printf '%s\n' "$v"
	exit 0
}

cfg=$here/../config.local.mk
as_written() {	# refuse a value of NAME that make would change as it reads config.local.mk: it ends a value at #,
	# expands $, joins the next line to one ending in \, and keeps trailing spaces; the line is read as written
	local line val pre='^[[:space:]]*((override|export)[[:space:]]+)*'
	local set_re="${pre}${name}[[:space:]]*(:::=|::=|:=|\?=|\+=|!=|=)(.*)\$" define_re="${pre}define[[:space:]]+${name}([[:space:]]|\$)"
	local use="put the secret in a file only you can read and name it with ${name}_FILE, or use WALNUT_SECRET_CMD (tools/secret.sh)"
	while IFS= read -r line || [ -n "$line" ]; do
		[[ ! $line =~ $define_re ]] || refuse "$name is set with define in config.local.mk: $use"
		[[ $line =~ $set_re ]] || continue
		val=${BASH_REMATCH[4]}
		val=${val#"${val%%[![:space:]]*}"}
		if [[ $val == *[\#\$]* || $val == *\\ || $val =~ [[:space:]]$ ]]; then
			refuse "$name in config.local.mk holds a # or a \$, or ends in a space or a \\, which make would change as it reads the file: $use"
		fi
	done < "$cfg"
}

# 1. the value, or a file named in config.local.mk
if [ -z "$whole" ]; then
	from_env=${!name:-}
	[ -n "$from_env" ] || [ ! -f "$cfg" ] || as_written
	v=$(config "$name")
	if [ -n "$v" ]; then
		if [ -z "$from_env" ] && [ -e "$cfg" ] && (( (8#$(stat -L -c %a "$cfg") & 8#077) != 0 )); then
			refuse "config.local.mk holds $name and others can read it: chmod 600 config.local.mk"
		fi
		found "$v"
	fi
fi
f=$(config "${name}_FILE")
if [ -n "$f" ]; then
	[ -f "$f" ] || refuse "${name}_FILE: $f is not a file"
	exec {fd}< "$f" || refuse "${name}_FILE: can't read $f"
	# the checks are made on the file that was opened, so a file swapped in meanwhile can't pass them
	meta=$(stat -L -c '%u %a' /dev/stdin <&"$fd") || refuse "${name}_FILE: can't stat $f"
	uid=${meta% *} mode=${meta#* }
	[ "$uid" = "$(id -u)" ] || refuse "${name}_FILE: $f belongs to someone else; a secret file must be yours"
	(( (8#$mode & 8#077) == 0 )) || refuse "${name}_FILE: others can read or change $f (mode $mode): chmod 600 $f"
	v=$(cat <&"$fd")
	exec {fd}<&-
	[ -n "$v" ] || refuse "${name}_FILE: $f is empty"
	found "$v"
fi

# 2. WALNUT_SECRET_CMD, run without a shell: its words, then the secret's name
cmd=$(config WALNUT_SECRET_CMD)
if [ -n "$cmd" ]; then
	read -r -a words <<< "$cmd"
	[ ${#words[@]} -gt 0 ] || refuse "WALNUT_SECRET_CMD has no command in it"
	sname=$(config "${name}_SECRET")
	if [ -z "$sname" ]; then
		sname=${name,,}
		sname=${sname//_/-}
	fi
	rc=0
	v=$("${words[@]}" "$sname") || rc=$?
	[ "$rc" != 0 ] || [ -z "$v" ] || found "$v"
	echo "-- WALNUT_SECRET_CMD gave nothing for $sname (exit $rc): trying the next way" >&2
fi

# 3. a question, only on a terminal
if [ -n "$prompt" ] && [ -z "$whole" ] && [ -t 0 ]; then
	IFS= read -r -s -p "${what^}: " v || v=
	echo >&2
	[ -z "$v" ] || found "$v"
fi
if [ -z "$quiet" ]; then
	ways="$name or ${name}_FILE (a file only you can read)"
	[ -z "$whole" ] || ways="${name}_FILE (a file only you can read)"
	echo "!! ${what^} isn't set: put $ways, or WALNUT_SECRET_CMD, in config.local.mk (tools/secret.sh explains each)" >&2
fi
exit 3

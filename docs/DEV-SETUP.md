# Setting up a PS3 for development

**In short:** This guide connects a PC that has this repository to a PS3 running Walnut, so the PC's tools
can install your builds (`make deploy`), run the bench harness and copy results back. You only need it for
development. You do each step by hand, because two of them open the console up: you turn on SSH, add an
SSH key, record the console's host key, optionally turn password logins off, give your user passwordless
sudo, and optionally install `walnut-dev`. Each section says what it grants and how to undo it. At the end
`tools/ps3 doctor` on the PC checks all of it and reports "The PS3 is ready for the tools."

Last updated: 2026-12-06.

Playing games, installing them from Walnut Games, and recording and rating a played session all work
without any of this.

Every step here is done by hand, on purpose. Two of them open the console up (SSH logins from the network,
and root without a password), so each section says what the step grants, why the tools need it, and how to
undo it. No Walnut package makes these changes for you, and the images we publish for players never contain
them.

Commands are marked with where they run:

- **On the PC**: in a terminal, in the repository's top directory.
- **On the PS3**: in a terminal on the console (the desktop's terminal), logged in as your own user. Once SSH
  works, you can also run them from the PC over SSH.

When you're done, `tools/ps3 doctor` on the PC checks every step ([below](#check-the-connection)).

## Before you start

You need:

- A PS3 with Walnut installed ([INSTALL.md](INSTALL.md)) and the user account its first-run setup made. That
  account is the one the tools log in as.
- A Linux PC with this repository. `make doctor` checks that the PC has what the build and the tools need.
- The PS3's address on your network. On the PS3, `hostname -I` prints it. Ask your router to always give the
  console the same address (a DHCP reservation), or the setting below goes stale.

Then tell the tools where the console is. On the PC:

```
cp config.local.mk.example config.local.mk
```

and set these two lines in `config.local.mk` (the file stays on your PC; git ignores it):

```
PS3_IP              := 192.168.1.50
PS3_USER            := yourname
```

`PS3_SSH_KEY` is the SSH key the tools use, `~/.ssh/id_ps3` unless you set another one.

## Turn on SSH

**On the PS3:**

```
sudo systemctl enable --now ssh
```

If you answered yes to the SSH question in the first-run setup, it's on already (`systemctl is-active ssh`
says `active`).

- **What it grants:** anyone on your network can try to log in to the PS3's user accounts with their
  password. Root can't log in over SSH (Walnut's SSH settings forbid it). Use a password nobody can guess, or
  turn password logins off once the key works ([below](#password-logins-off-optional)).
- **Why:** every PC tool reaches the console over SSH.
- **Undo:** `sudo systemctl disable --now ssh` on the PS3.

## SSH key

The tools log in with a key instead of a password, because they run without a terminal to type one into.

**On the PC**, make a key (skip this if `~/.ssh/id_ps3` exists):

```
ssh-keygen -t ed25519 -f ~/.ssh/id_ps3
```

The tools run `ssh` with `BatchMode`, so they can't ask for the key's passphrase. Either leave the
passphrase empty, or give it one and load the key into your SSH agent (`ssh-add ~/.ssh/id_ps3`) before you
use the tools.

Then copy the public half to the PS3, with your own user name and the PS3's address:

```
mkdir -p build
ssh-copy-id -i ~/.ssh/id_ps3.pub -o ForwardAgent=no -o ForwardX11=no -o ClearAllForwardings=yes \
    -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile=build/ps3_known_hosts yourname@192.168.1.50
```

The `-o` options make it trust only `build/ps3_known_hosts`, the file the tools read (a key for that address
in your PC's system-wide list would otherwise let it skip recording one there), and hand nothing of your PC's
to the console: no SSH agent, no X display, no port forwards. The tools use the same settings, except that
`make deploy` forwards one port of its own (the tunnel apt fetches the packages through).

It first shows the PS3's host key and asks whether to trust it: read [the next section](#the-host-key)
before you answer. Then it asks for your PS3 password once and adds the key to `~/.ssh/authorized_keys` on
the PS3.

- **What it grants:** whoever has the file `~/.ssh/id_ps3` can log in to the PS3 as you, with no password.
  Keep it on your PC and don't copy it anywhere else.
- **Why:** the tools log in many times in a row, without a terminal.
- **Undo:** on the PS3, open `~/.ssh/authorized_keys` (`nano ~/.ssh/authorized_keys`) and delete the line
  that ends with the key's comment (your PC user and host name); on the PC, `rm ~/.ssh/id_ps3 ~/.ssh/id_ps3.pub`.

## The host key

The PS3's SSH server proves which machine it is with its host key, which Walnut makes on the console's
first boot. The tools keep the key they trust in `build/ps3_known_hosts`, separate from your own
`~/.ssh/known_hosts`. Because they never ask questions, a missing or changed key makes them stop instead.

The `ssh-copy-id` command above records it. When it asks "Are you sure you want to continue connecting",
compare the fingerprint it shows with the console's own before you type `yes`. **On the PS3:**

```
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

If the two match, you're talking to your PS3 and not to something else on the network.

If you recorded it some other way, or `build/ps3_known_hosts` was deleted, log in once by hand and answer
`yes` once the fingerprint matches. **On the PC:**

```
ssh -a -x -o ClearAllForwardings=yes -o GlobalKnownHostsFile=/dev/null \
    -o UserKnownHostsFile=build/ps3_known_hosts -i ~/.ssh/id_ps3 yourname@192.168.1.50 true
```

After you reinstall Walnut, the console has a new host key and the tools refuse it ("REMOTE HOST
IDENTIFICATION HAS CHANGED"). Check the new fingerprint on the PS3 as above, then forget the old key and log
in once by hand with the command above. **On the PC:**

```
ssh-keygen -R 192.168.1.50 -f build/ps3_known_hosts
```

- **What it grants:** nothing on the PS3. It's how the PC recognises the console.
- **Why:** without it, anyone on your network could pretend to be the PS3, and `make deploy` would hand them
  your packages and run as you.
- **Undo:** `rm build/ps3_known_hosts` on the PC.

## Password logins off (optional)

Once the key works (`tools/ps3 ssh true` returns without asking anything), you can stop the PS3 from
accepting passwords over SSH, so nobody on the network can guess one. Logins at the console itself still use
your password. **On the PS3:**

```
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\n' | sudo tee /etc/ssh/sshd_config.d/10-keys-only.conf >/dev/null
sudo systemctl reload ssh
```

`sudo sshd -T | grep -i passwordauthentication` then says `no`.

- **What it grants:** nothing; it takes password logins away.
- **Why:** with SSH on, a weak password is the easiest way into the console.
- **Undo:** `sudo rm /etc/ssh/sshd_config.d/10-keys-only.conf && sudo systemctl reload ssh` on the PS3. If
  you lose the key, do this at the console.

## Passwordless sudo

`make deploy` installs packages with `apt-get` as root over SSH, and the bench harness stops the desktop,
drops caches and starts profilers as root. Over SSH from a tool there is nobody to type your password, so
these need `sudo` to work without one.

**On the PS3**, open a new rules file named after your user:

```
sudo visudo -f /etc/sudoers.d/yourname
```

and type this one line in the editor, with your own user name, then save and quit:

```
yourname ALL=(ALL) NOPASSWD: ALL
```

`visudo` checks the line before it saves it, so a typo can't break `sudo`. Check it worked:
`sudo -k; sudo -n true && echo works`.

- **What it grants:** any program that runs as your user can become root without asking you: a game, the
  browser, a script you downloaded. With SSH on, anyone who logs in as you is root too. Set it up only on a
  console you use for development, on a network you trust.
- **Why:** the deploy and the bench run as root without a terminal.
- **Not needed for:** playing, installing games from Walnut Games, or recording and rating sessions with
  `walnut-rate`. Those use small helpers that do a fixed set of things, each allowed by its own package's
  sudo rule.
- **Undo:** `sudo rm /etc/sudoers.d/yourname` on the PS3.

## The walnut-dev package (optional)

`walnut-dev` installs the Debian tools that the bench harness and the PC's tools run on the console: the
profiler (`linux-perf`), the debugger (`gdb`), `strace`, `rsync`, `zstd`, the screenshot and window tools,
scripted input (`evemu-tools`) and `ps3-gpu-tools`. Most of them are in Walnut's image already; the package
makes sure they stay installed and adds the few that aren't (`rsync`, for one). It grants nothing: no key, no sudo rule, no service, no changed setting.

**On the PS3:**

```
sudo apt install walnut-dev
```

If your apt sources don't have it yet, build it on the PC and install it from there (this needs the steps
above): `make walnut-dev-deb`, then `make deploy PKGS=walnut-dev ONLY=1`.

- **Undo:** `sudo apt remove walnut-dev`, then `sudo apt autoremove` to remove the tools it brought in.

## Check the connection

**On the PC:**

```
tools/ps3 doctor
```

It checks, in this order, and stops at the first step the others depend on:

1. the lease: that nobody else is using the console right now (`tools/ps3 lock`, [RULES.md](RULES.md#sharing-the-console));
2. the settings in `config.local.mk` ([Before you start](#before-you-start));
3. that SSH answers at `PS3_IP` ([Turn on SSH](#turn-on-ssh));
4. that `build/ps3_known_hosts` has the console's host key ([The host key](#the-host-key));
5. a login with the key ([SSH key](#ssh-key));
6. passwordless sudo ([Passwordless sudo](#passwordless-sudo));
7. which Walnut the console runs.

It logs in once. Each problem comes with the command that fixes it and the section of this guide to read.
When everything is in place it ends with "The PS3 is ready for the tools.":

```
ok   the lease: free, or yours
ok   the settings: yourname@192.168.1.50, key /home/you/.ssh/id_ps3
ok   SSH answers at 192.168.1.50
ok   the host key: in build/ps3_known_hosts
ok   the login with the key, as yourname
ok   passwordless sudo
ok   the system: Walnut 0.1 (alpha), installed from 0.1.0, ps3-system 0.1795
The PS3 is ready for the tools.
```

## Undoing it all

| Step | Undo, on the PS3 unless it says otherwise |
|---|---|
| Turn on SSH | `sudo systemctl disable --now ssh` |
| SSH key | delete its line from `~/.ssh/authorized_keys`; on the PC, `rm ~/.ssh/id_ps3 ~/.ssh/id_ps3.pub` |
| The host key | on the PC, `rm build/ps3_known_hosts` |
| Password logins off | `sudo rm /etc/ssh/sshd_config.d/10-keys-only.conf && sudo systemctl reload ssh` |
| Passwordless sudo | `sudo rm /etc/sudoers.d/yourname` |
| walnut-dev | `sudo apt remove walnut-dev && sudo apt autoremove` |

The maintainer's own development image (`make rootfs PROFILE=dev`) makes the user `PS3_USER` with the key
`SSH_PUBKEY` names and passwordless sudo already in place, as this guide does. It goes one step further: root
has no password, so that a broken system can be repaired at the console. That means anyone at the console can
log in as root, and any program running on the PS3 can become root with `su`, without a password. Use it only
on a console that is a test machine and nothing else; `sudo passwd -l root` turns it off. The published images
have none of this (no user, no key, no passwordless sudo, root locked), and the release build checks that
(`tools/image-check.py`).

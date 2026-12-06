+++
title = "How to help"
summary = "Play a game on your Walnut PS3 and send us the session from a PC: what you need, how it works, what is sent, and how you are credited."
# a draft until the maintainer decides to show it (PLAN 5.12): Hugo leaves drafts out of the site, and no menu links
# here yet. Sessions arrive as GitHub pull requests.
draft = true
+++

**Every rating on this site comes from someone playing the game on a PS3.** If you have a PS3 running
Walnut, you can be that someone. Ten minutes of play gives a game one more session, and a game with
several sessions from different consoles has a rating that rests on more than our one console.

## What you need

On the PS3:

- Walnut, with its desktop running, and a TV at 1080p.
- The rating tool: `sudo apt install walnut-rate` in a terminal on the PS3.
- A game that has a test, installed (Walnut Games installs it). `walnut-rate list` on the PS3 shows which
  games have one.
- About fifteen minutes in which nobody uses the console for anything else.

On a PC, the usual way to send a session:

- Python 3.11 or newer, git and SSH. Any Linux distribution has them; on Debian or Ubuntu,
  `sudo apt install python3 git openssh-client`.
- A GitHub account, a fork of [nanobyte-dev/walnut-linux](https://github.com/nanobyte-dev/walnut-linux)
  (press **Fork** there) and a clone of your fork:
  `git clone https://github.com/YOUR-LOGIN/walnut-linux.git`.
- An SSH key that logs in to the PS3 as the user who is logged in on its desktop, and the PS3's host key
  recorded in the clone. The [setup guide](https://github.com/nanobyte-dev/walnut-linux/blob/main/docs/DEV-SETUP.md)
  walks through it once: SSH turned on, the key copied, one login by hand. The guide also describes
  passwordless sudo; rating doesn't need it, so you can skip that step.

No PC with git? A USB stick and a web browser work too:
[without git](#without-git-a-usb-stick-and-a-web-browser) below.

## Playing a session

In your clone on the PC, start the game on the PS3:

```
tools/gamedb/rate start GAME --host USER@ADDRESS
```

`USER` is the user logged in on the PS3's desktop, and `ADDRESS` the PS3's address on your network
(`hostname -I` in a terminal on the PS3 prints it). If you put `PS3_USER` and `PS3_IP` in
`config.local.mk` (copy `config.local.mk.example`), you can leave `--host` out.

`rate` first checks the PS3 and shows you what it finds: nothing else may be running (no browser, no
second game, no other SSH login, nothing busy), and the console must not be too warm. If something is in
the way, it names it and stops; `--close` asks those windows and programs to close. Then it starts the
game on the PS3's desktop and logs out.

Play on the TV, the way a new player would: your own settings for the game are put aside and come back
afterwards. Play for ten minutes or more and quit the game from its own menu. Alt+F12 on the keyboard, or
Select+Start on the gamepad, takes a screenshot of anything odd you want us to see. Don't log in to the
PS3 while you play, from this PC or any other: a login counts as a disturbance, and a disturbed session
can't be rated.

When the game is over, a short form appears on the TV in large type. It asks what only you can tell: did
you hear the sound and the music, did anything look wrong, how did the gamepad work. Answer it with the
PS3's keyboard and mouse; it takes under a minute. A last message follows; press OK.

You can also play without the PC: in a terminal on the PS3's desktop, `walnut-rate play GAME` runs the
same check and session, and asks the form in that terminal.

## Sending it

Back on the PC, in the same clone:

```
tools/gamedb/rate fetch --host USER@ADDRESS
```

It first asks whether the game is over, and connects to the PS3 only on your yes: even a short login
while the game runs would spoil the session. Then it shows what publishing means
([what you agree to](#what-you-agree-to)) and asks for your yes and a nickname (or none: the site then
says "a tester").

On the PS3, `walnut-rate export` writes the session as one folder, `submissions/<game>/<id>/`, scrubbed of
the PS3's user name, host name and network addresses, and lists its files. `rate` copies the folder to the
PC, scrubs this PC's names out of it too, checks it the same way the pull request's check will, and
commits it on a new branch of your clone, `session-<game>-<id>`. Your own branch and files are left as
they are. If the form wasn't filled in on the TV, it offers the same questions on the PC first.

The commit's author name and e-mail address become public. Give `rate` your GitHub noreply address,
`ID+LOGIN@users.noreply.github.com` (shown at [github.com/settings/emails](https://github.com/settings/emails)),
with `--noreply ADDRESS` or when it asks, and the commit is made as your GitHub login and that address.
Otherwise it shows the name and e-mail address from your git settings that would be public, and asks
first. Either way the commit gets exactly the name and address shown, whatever else your git settings
say, and `rate` checks what git recorded before it makes the branch.

`rate` never pushes anything. It ends by printing the command that sends the branch to your fork. In a
clone of your fork made as above, your fork is the remote `origin`:

```
git push origin session-<game>-<id>
```

Git prints a link; open it and press **Create pull request**. If your clone's remotes are named
differently, `rate` prints the command with the right name, and if none of them is your fork, the
`git remote add` line for it first.

Two checks run on the pull request, once a maintainer has approved them to run:

- **walnut: validate submission** looks only at the folder: the file names and sizes, that the
  screenshots are pictures, that your consent is there, and that no user name, host name or address was
  left in. It must pass; if it fails, its log says why.
- **submission: import, don't merge** is always red, and that is expected. A session is never merged: we
  import it with our own tools instead, so the red check is there to stop a merge by mistake.

### Without git: a USB stick and a web browser

On the PS3, with a USB stick plugged in:

```
walnut-rate export last /media/$USER/STICK
```

It asks for your nickname and your yes, as `rate fetch` does, writes the folder to the stick as
`submissions/<game>/<id>/`, and prints these steps:

1. Take the stick to a PC and sign in to [github.com](https://github.com).
2. Open [nanobyte-dev/walnut-linux](https://github.com/nanobyte-dev/walnut-linux) and press **Fork**, then
   **Create fork**.
3. In your fork, press **Add file**, then **Upload files**, and drag the stick's `submissions` folder onto
   the page, with only this session in it. GitHub keeps the folders inside it. It takes up to 100 files at
   once; a session has about 20.
4. Under the files, choose "Create a new branch for this commit and start a pull request", then press
   **Propose changes** and **Create pull request**.

The same two checks run on it.

## What you agree to

A session you send is public. It goes to GitHub as a pull request, where anyone can read its files: the
logs, the game's own settings, your answers and the screenshots. The commit's name and e-mail address, and your GitHub account
name, show on it too. Once we accept it, the session is published on this site and committed to the
repository under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), credited to your nickname, or
to "a tester" when you give none.

If you want a session removed, say so on its pull request, or write to admin@nanobyte.dev. We take it off
the site and out of the repository's current files. Copies stay in the repository's history and in the
pull request on GitHub, and we can't delete those.

## What is sent

The frame times, sound dropouts, memory and temperatures the recorder measured, the screenshots, the
game's log, which controllers the game opened and when buttons were pressed (never which keys, never
anything you typed), your form, the list of installed package versions, and the game's own settings
files as the session left them. A saved online login in those settings, an account name or a password,
is blanked, and a game console's typed history is left out. Before anything leaves the
PS3, your user name, your full name, the console's host name and every network address of the console are
replaced in every text file, and the tool stops if anything of them is left.

## What happens next

We look at every session before it counts: the screenshots next to the same game on a PC, the numbers,
your answers. A session we accept is imported: its record and screenshots are added to the repository,
and it appears on the game's Test runs tab, credited to your nickname (or "a tester"), and counts in the
game's rating like one of our own. We say so on your pull request and close it. The raw log files stay
in your pull request and are not copied into the public repository. A session we can't use gets a
comment with the reason, and the pull request is closed too. A disturbed session (the check saw another
program start while you played) can't be rated, but it can still show us a problem.

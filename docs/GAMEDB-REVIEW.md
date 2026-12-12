# Reviewing a GameDB session

**In short:** This is the maintainer's guide for a played GameDB session that arrives as a pull request.
- A session is never merged: you import it with `tools/gamedb/submissions.py` and close the pull request.
- The page lists what to look at, when to accept or ask for another run, and how to answer the
  review questionnaire.
- It also says how the numbers become a score and a medal, what a game's first session publishes, and
  how to take a session down again.

Last updated: 2026-12-06.

It is written for a person who has not done this before. The
background is in [GAMEDB.md](GAMEDB.md) (how a game is tested and rated) and
[games/SUITE.md](games/SUITE.md) ("Played sessions"); [REVIEWING.md](REVIEWING.md) covers every other kind
of pull request.

A session is never merged. The pull request adds one folder, `submissions/<game>/<id>/`, and the
required check "submission: import, don't merge" stays red on purpose: merging would publish the
session's raw files. You import it with `tools/gamedb/submissions.py`, which writes the session into
`gamedb/games/<game>/rating/sessions/`, and then close the pull request.

## The steps

Run these on the maintainer's own clone. Nothing in the pull request is run or checked out: the tool
reads the files as data.

1. `python3 tools/gamedb/submissions.py list` shows the open pull requests that add a session, with the
   result of their automatic check.
2. `python3 tools/gamedb/submissions.py show N` fetches pull request N, runs the same check again, and
   writes the session out as an ordinary run directory under `build/tmp/submissions/pr-N/`. Read what
   it prints (the nickname, the file list) and the files named below.
3. If the game has no reference picture from a PC yet, make one (`make bench-ref GAME=<game>`), so the
   review sheet has something to compare with.
4. `python3 tools/gamedb/review.py build/tmp/submissions/pr-N/<run>` writes `shots-vs-pc.png`,
   `review-text.png` and `REVIEW.md` into the run directory. Open the two pictures, then answer every
   line of `REVIEW.md` by looking. The questions are explained [below](#the-review-questionnaire).
5. `python3 tools/gamedb/submissions.py accept N` imports the run. It commits the session folder (the
   raw evidence goes into walnut-private, the rest into main), then asks before it comments on the pull
   request and closes it. To refuse instead: `python3 tools/gamedb/submissions.py reject N "reason"`.
6. Check what you are about to publish: `git log origin/main..HEAD` should hold only reviewed commits.
   Then `git push`, and `tools/private-git push` for the raw files. A push that touches `gamedb/` rebuilds
   the site on its own ([Taking a session down](#taking-a-session-down) says how to start that by hand).

## What to look at

The check that ran on the pull request already refuses a wrong file layout, a missing consent, a
home path or host name the scrub left behind, and a game with no played test. It does not judge the
session. You do.

- **The words.** `session.toml` holds the tester's notes, and `submitter.toml` the nickname. Both become
  public under the tester's name. Refuse a session whose notes or nickname hold abuse, advertising,
  someone's contact details or anything else that does not belong on a game's page.
- **Was it a played session of this game?** In `bench.txt`: `kind=session`, the right `game=` and
  `variant=`, a plausible `play_seconds`, and `ended` (a crash is a result, see below). In `versions`:
  the game's package version and the Walnut release. The ratings describe the current release, so a
  session from an old one is a reason to ask for a new run.
- **Was the console undisturbed?** `bench.txt` says `interfered=0`. `clean-check.txt`, `watch.log` and
  `processes-check.txt` list what else was running (a browser, a second game, an SSH login). The importer
  refuses a session marked as disturbed or stopped by the temperature limit.
- **Does the picture show the game?** Open `shots-vs-pc.png`. A run whose pictures are black, or show only
  the desktop, tells you nothing about the game.
- **Do the form and the numbers agree?** The tester said the sound worked, and `xruns.tsv` has no dropouts:
  fine. The tester said the sound was fine and `bench.txt` says the sound device wedged: ask.
- **The game's own page.** If this is the game's first session, see [A game's first session](#a-games-first-session).

## When to accept and when to ask for another run

**Accept** when the check passes, the words are fit to publish, the console was undisturbed, the pictures
show the game, and the session reached play and ran for a few minutes after it. A session in which the
game crashed, froze, had no sound or looked wrong is an accepted session: that is what the rating is
for. Do not ask for a second run because the first one went badly.

**Ask for another run** (`reject` with a reason that tells the tester what to change) when the session
cannot say how the game runs:

- it was disturbed, or stopped by the temperature limit;
- the screenshots are black or missing, or show the desktop and not the game;
- it never reached play, though the tester says they played (the play mark never appeared);
- there is under a few minutes of play after the load, so the numbers rest on the warm-up the tool cuts away;
- the game or the variant is the wrong one, or the Walnut release is old;
- the form contradicts the recording and the notes do not explain it.

**Refuse without a rerun** when the words are the problem (above), or when the folder was made by hand and
does not match what the recorder writes.

Say it kindly and say what to do. The tester gave up an hour of play time. If only `session.toml` is
missing (the tester fetched the run from a PC and had no form), they can fill it in with
`tools/gamedb/author session <folder>`; no new run is needed.

## The review questionnaire

`review.py` writes `REVIEW.md` with every answer `?`; the importer refuses one left that way. You judge by
looking at the pictures, never by pixel measurements.

| Line | What to answer |
|---|---|
| `verdict:` | `ok` when the PS3's pictures match the PC reference, `wrong` when they do not (then name a defect), `unclear` when you cannot tell, then a few words |
| `stretched:` | `no`, or `yes: where`. Circles and characters out of proportion. Black bars around the right shape are fine |
| `text_px:` | the height in pixels (at 1080p) of the smallest menu or HUD text, read off the ruler in `review-text.png`: `18: main menu`, or `none` |
| `pointer:` | `visible` or `hidden`: a mouse pointer over the game. The tool pre-fills what it measured; confirm or change it |
| `garbage:`, `missing:`, `colours:`, `flicker:`, `lighting:`, `softer:`, `minor:` | one line per defect category: `no`, or `pc: where` (the PC reference shows it too, so it is the game's own) or `ps3: where` (Walnut only). Repeat a line for a second place |
| `broken:` | `none`, or `<item> <pc or ps3>: <what>` for anything broken on screen or in the notes (a menu, a mode, saves, the pad) |

If the tester marked screenshots during play (the first rows of the sheet), look at those first: they
show what the tester wanted you to see. Optional lines (`check: <item> yes|partly|no|na`, `defect: ...`)
are listed in [games/SUITE.md](games/SUITE.md#played-sessions).

## How scores and medals come out

You do not compute anything. The importer stores raw numbers and your answers in the session's
`result.toml`, and the catalog scores them whenever the site is built, with the current rules.

- Each of nine aspects gets 0 to 100: frame rate (weight 22), smoothness (18), sound (12), picture (12),
  stability (12), controls (10), display (6), features (5) and load (3).
- The medal comes from the weighted mean: Platinum from 90, Gold from 75, Silver from 55, Bronze from 35.
- **Your answers decide the picture and display scores.** Each defect category takes a fixed number of
  points off the picture (garbage textures 60, a missing element 25, wrong colours 25, flicker 15,
  lighting 10, softer 5, minor 5). A stretched picture, a visible pointer and text under 18 pixels take
  points off the display score. These are the numbers your lines move, so keep the `pc` and `ps3`
  labels honest: they tell a player whose problem it is.
- **Rust** replaces the medal when a core part is broken, whatever the mean: garbage textures, no sound,
  a median under 20 fps, a freeze over 5 seconds, or a crash less than an hour into play.
  **Scrap** is for a game that cannot be played: it will not start, crashes at startup or in most sessions,
  or runs under 5 fps.
- Several sessions of one game are merged (medians) when they were measured the same way. Each launcher of
  a game is rated on its own. A session the page cannot merge stays listed as a test run.

The full tables, the formulas and the meaning of each medal are in [GAMEDB.md](GAMEDB.md) ("How a game is
rated", "The medals"). To see the result before you push, build the site on your own PC:
`tools/gamedb/build.sh --preview build/tmp/site`, then `python3 -m http.server -d build/tmp/site 8000`.

## A game's first session

A game that has no session yet is a draft: `draft = true` in its `index.md`, and its page is not on the
site. **Importing the first accepted played session of a draft removes that line**, and the page goes
public, even if the game is broken; the score and the verdict say so. (A status of `candidate` or `tried`
becomes `tested`.)

So before you run `accept`, make sure the page is complete, because a published page needs more than a
draft does: a summary, licence, homepage, tags with a genre and a controller badge in `index.md`, a
`build.toml` with packages, suite and `needs_data`, and a `technical.md`. `tools/gamedb/author new` asks for
all of these except `technical.md`, and `python3 -I tools/gamedb/check.py` tells you what is missing. If the page is not complete, the
importer leaves the draft in place, prints what is missing, and you finish the page and delete the
`draft = true` line yourself.

`accept` commits the changed `index.md` in the same commit as the session folder.

## Taking a session down

A tester can ask for their session to be removed, and you may need to remove one that should not have
been accepted. The consent text the tester agreed to says what this does: the session leaves the site and
the current files, while copies stay in the repository's history and in the pull request on GitHub. Say
that when you answer.

1. Find the session. The folder is `gamedb/games/<game>/rating/sessions/<session>/`; its
   `raw/import.toml` names the pull request it came from.
2. **In walnut-private**, delete its raw evidence and publish the deletion:
   ```
   tools/private-git rm -r -- gamedb/games/<game>/rating/sessions/<session>/raw
   tools/private-git commit -m "GameDB: remove the <game> session <session>" -- gamedb/games/<game>/rating/sessions/<session>/raw
   tools/private-git push
   ```
3. **In main**, delete the rest of the folder in one commit:
   ```
   git rm -r -- gamedb/games/<game>/rating/sessions/<session>
   git commit -m "GameDB: remove the <game> session <session>" -- gamedb/games/<game>/rating/sessions/<session>
   ```
   Check `git show --stat HEAD` lists only that folder, check `git log origin/main..HEAD`, then `git push`.
4. **Rebuild the site.** The push changes `gamedb/`, so the "Walnut site" workflow starts by itself and
   publishes (a run by someone on the publishers list goes straight through; anyone else's waits for a
   reviewer). To start it by hand: `gh workflow run walnut-site.yml`. The game's medal is computed again
   from the sessions that remain; a game left with none shows as untested. If it should leave the site
   altogether, put `draft = true` back in its `index.md` in the same commit.
5. Tell the person who asked, in the pull request or the issue, when the page no longer shows it.

If the reason is a leaked address, name or key, stop and follow [SECURITY.md](../SECURITY.md) first:
deleting the folder does not remove it from history.

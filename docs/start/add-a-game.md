# Add a game

You'd like Walnut to have a game it doesn't have yet. This page takes you from that idea to a pull request
with the game's folder, and for most of it you need no PS3. At the end the game is in the database as a
draft, with its packages and a benchmark recipe if it needs them. Terms such as RSX, `+ps3.N` and
same-boot A/B are in the [glossary](../GLOSSARY.md).

## What a game is in this repository

A game is a folder, `gamedb/games/<id>/`, called its bundle. Everything about the game lives there: the
player's page (`index.md`), how it is installed and built (`build.toml`), its technical state
(`technical.md`), its open work (`todo.toml`), the played test (`rating/test.toml`), our source packages
for it (`packages/`), its benchmark recipe (`benchmark/`) and, later, the sessions people played
(`rating/sessions/`). The Walnut Games app on the console and the GameDB site,
https://walnut.nanobyte.dev/gamedb/, are both built from these folders.
[gamedb/README.md](../../gamedb/README.md) lists every file and every key.

A new game starts as a draft (`draft = true` in `index.md`). A draft is neither on the site nor in the app.
Its page goes public when the first played session of it is accepted, even if the game turns out broken:
the page then shows the low medal it earned.

## Step 1: write the bundle with `author`

`tools/gamedb/author new` needs Python 3.11 or newer and a clone of the repository, nothing else. It asks
one question at a time: title, summary, licence, home page, tags, controller support, which packages
install the game, and so on. Press Enter to take the value in brackets or to skip an optional question, and
type `?` to see what a question means and which values are allowed. When it has written the folder, it runs
the real checks, lists each problem in plain words and offers to ask the related question again. You don't
write any TOML by hand. `tools/gamedb/author --help` has the whole walkthrough.

Two answers can't be skipped and need the game started once, on a PC with Linux if you have no PS3: its
process name (start the game, then pick it from `ps -eo comm | sort -u`) and the folders under your home
where it keeps its settings, such as `.config/<game>`. Find them before you start.

If the game runs on one of the engine folders in `gamedb/engines/`, `engine` goes into `build.toml` and the
game into the engine's `engine.md`; the checks tell you when one is missing. A game that needs the player's
own data needs more: see [the data rule](#game-data-is-never-ours-to-publish) below.

## Step 2: package it, if it needs our changes

Many games are plain Debian packages, and `build.toml` just names them. When a game needs a patch (a crash
on the PS3's big-endian CPU, the fullscreen and controller defaults every Walnut game gets, a library fix),
we carry its source package under `gamedb/games/<id>/packages/<pkg>/`.
[change-a-package.md](change-a-package.md) walks through changing a package, and
[PACKAGING.md](../PACKAGING.md) has the detail. Two rules matter here:

- Our version is the original one plus `+ps3.N`, never an epoch or a version number of our own.
- A free package never depends on a licensed one.

From here on you need more than `author` does. The builds, the git hooks and `make test` need Python 3.13
or newer, and the builds also Docker and qemu-user: `make doctor` checks all of it and gives the fix for
each gap ([dev-setup.md](dev-setup.md)). `make game-debs GAME=<id>` then builds every package in the game's
folder.

## Step 3: a benchmark recipe

The recipe lets the maintainer, or you, measure the game on a console. It is a small bash file,
`gamedb/games/<id>/benchmark/recipe.sh`, that names the command, how a run ends and where the result is
printed. Copy the nearest existing one (`gamedb/games/bomberclone/benchmark/recipe.sh` has 15 lines) and
read [the suite doc](../games/SUITE.md), sections "Recipes" and "Adding a game". The order there is: get
the game, smoke run it, fix what stops it, then benchmark.

Measuring needs a console, and the rules in [RULES.md](../RULES.md#measuring) apply: same-boot A/B, 60
seconds of warm-up and at least 120 measured, no logins to the PS3 during a run, and a look at every run's
screenshots. If you have no console, say so in your pull request; the maintainer may be able to run it. With
one, once [dev-setup.md](dev-setup.md) is done, `make bench-push` puts the harness and your recipe on it,
and [test-a-change.md](test-a-change.md) shows how to run a smoke run (`./run.sh smoke GAME`) and a
benchmark (`./run.sh bench GAME base 3`, three rounds of the recipe as written) without spoiling them.

## Game data is never ours to publish

If the game needs files you bought (a CD, a Steam or GOG install), those files never go into the
repository, a pull request, an issue, a CI log or a package anyone else can download
([RULES.md](../RULES.md#licensed-game-data-is-never-public)). The player makes the data package from their
own copy, with Walnut Games or `walnut-data import`. In the bundle that means `needs_data = true` in
`build.toml`, plus `data_guide` (a link) and `data_steps` (the steps, in sentences) in `index.md`. If
`build.toml` names a data package in `[data_setup]` or `[[licensed]]`, also run
`python3 github-ci/gen-workflows.py` and commit what it rewrites: the pull request guard has those names
written in, and `make test` fails until it is up to date.

Guards hold the line at each step. `check.py` refuses a licensed package name in `build.toml`'s
`packages`. The commit checks refuse known game data files. A pull request that adds a `licensed/` folder
or another private path fails the check "submission: import, don't merge". `tools/licensed.py` is the one
place that knows which names and paths count as licensed. If you're unsure whether something counts, ask
in the pull request before you commit it.

## Step 4: checks before the pull request

Run the catalog check first. It reads every bundle and takes a few seconds:

```bash
python3 -I tools/gamedb/check.py
```

Then run `make hooks` once in the clone, if you haven't. After that every `git commit` runs the commit
checks that CI runs too, and refuses a bad file, a private path or a stale generated block
(`make commit-tests` runs them by hand). Before you push, run the test suites that cover GameDB
(`make test ONLY=...`, listed at the end). A whole `make test` runs every suite, as CI does on the pull
request; [review-and-publish.md](review-and-publish.md#the-checks-on-your-pull-request) says what to expect
from it on your PC. Commit only your own files, by path, on a branch of your fork, with a subject of at most 72
characters and the reason in the body.

## Step 5: open the pull request

Push your branch to your fork and open a pull request against `main` ([CONTRIBUTING.md](../../CONTRIBUTING.md)).
Say which game it is, where you read its licence, and whether you ran it on a console. What happens next,
from the checks to the merge, is in [review-and-publish.md](review-and-publish.md).

## The commands in one place

```bash
tools/gamedb/author new                 # write the bundle by answering questions
tools/gamedb/author todo GAME           # add an item to a game's backlog
make game-debs GAME=<id>                # build the game's source packages
python3 -I tools/gamedb/check.py        # check the whole catalog
make hooks                              # once per clone: the commit checks
make commit-tests                       # the commit checks by hand, on what you staged
make test ONLY=gamedb-schema            # the GameDB suites, one at a time
make test ONLY=gamedb-authoring
make test ONLY=gamedb
make test ONLY=licensed
make bench-push                         # with a console and the lease: the harness and recipes to it
```

# Change a package: build it, put it on your PS3, send it

Almost everything Walnut ships is a Debian package built from a directory in this repository. If you want
to change one, this page follows a change from the source to a pull request, with `xmoto`, a small game
package, as the example; any other package works the same way. You end with a built package that runs
on your console and a pull request for it. Do [dev-setup.md](dev-setup.md) first. Terms like `+ps3.N` are
in the [glossary](../GLOSSARY.md).

Make your change on a branch of your fork, not on `main` (`git switch -c xmoto-fix`).

## Where a package lives, and what kind it is

Every package is a directory with a `package.conf`, and the directory's name is the package's name.
`tools/pkg-dir.sh xmoto` finds it: `gamedb/games/xmoto/packages/xmoto`. Where it lives follows what it is
([LAYOUT.md](../LAYOUT.md#layout) has the whole tree):

- A game's own packages are in its folder, `gamedb/games/<id>/packages/`; an engine's are in
  `gamedb/engines/<engine>/packages/`.
- Everything else is under `packages/`: `walnut/` is our own code, `patched/` is Debian's (or an
  upstream's) source with our patches, `repackaged/` is an upstream release as it is.

`TYPE` in `package.conf` says which of three kinds it is
([PACKAGING.md](../PACKAGING.md#kinds-of-source-packages) has the details). A `native` package is our own
code: its directory is the source, so you edit the files and rebuild. A `debsrc` package is Debian's
source with a series of our patches. An `upstream` package starts from an upstream tarball that its
`upstream.mk` pins by version, URL and checksum.

## Changing a patch

For a `debsrc` package the repository keeps only our patch series. You change it in a throwaway git tree
that `make xmoto-work` makes in `build/work/xmoto`: Debian's source as one commit, then one commit per patch
of ours. Use plain git in it: edit, `git commit`, `git rebase -i`, fixups. A commit that touches only
`debian/` becomes a packaging patch and any other a source patch; one that touches both is refused, so
split it. The commit message becomes the patch's description. Back in the repository's top folder,
`make xmoto-patches` writes the commits back as patch files. `git status` shows a new patch (it is a new
file, so `git diff` alone misses it) and `git diff` the changed ones.

A new patch also needs an entry in the patch register, `gamedb/patches/<slug>/patch.md`, which says what
the patch does, whether a switch turns it off and how it was tested. Copy an entry of the same package and
change it; `gamedb/schemas/patch.toml` lists the keys, and `make test ONLY=patch-register` names any patch
that has no entry.

The Makefile runs `tools/pkg-work.sh` and `tools/pkg-export.sh` for these two steps, in a container.
`make xmoto-work` refuses to replace a tree whose commits aren't exported yet, and `FORCE=1` would throw
them away: such a tree is unsaved source, so don't force it. When a newer Debian version comes,
`make xmoto-rebase VERSION=<debver>` moves your commits onto it.
[PACKAGING.md](../PACKAGING.md#changing-patches) has the rest. A kernel, driver or Mesa change has
stricter rules: open an issue first and agree on the approach ([CONTRIBUTING.md](../../CONTRIBUTING.md)).

## The version is not yours to write

You never type a package version. The build counts main's commits up to the last one that touched the
package or the shared build tools (`tools/deb-*.sh`, `build-containers/`), and that count is N:

- a package we patch or repackage is `<original version>+ps3.N` (Debian's full version, or upstream's with
  `-1`): never an epoch, a bumped Debian revision or a number of our own;
- our own code, under a name nobody else uses, is `0.N`;
- N only grows, because main's history is linear.

A build outside CI says so in its version. A clean tree gives `N~local`, which sorts just below the
official `N`, so the next official build replaces it. A tree with uncommitted changes gives
`N+1~dev<stamp>`, which only `make deploy` installs and no suite ever takes. [RULES.md](../RULES.md#versions)
gives the reason for each rule. The `VERSION` in a `debsrc` package's `package.conf` is Debian's version: it
changes only when you move to a newer Debian release (`-rebase` does it).

## Build it

`make xmoto-deb` builds the package into `build/debs/xmoto`, for the PS3's PowerPC, under qemu in a
container, so a big package takes a while. The first build on a PC also makes two Docker images (about
1.8 GB) and a ppc64 chroot (1.7 GB): allow about 5 GB and some extra time for it. The warnings about an
unsandboxed download and an unverified source signature are expected: `package.conf` pins the source by
its SHA-256. Builds stop when the disk has less than 10% free: `make du`
shows the use and `make clean-ephemeral` frees space. For a game, `make game-debs GAME=<id>` builds every
package in its folder. A new package also needs its CI workflow: run `python3 github-ci/gen-workflows.py`
and commit what it writes.

## Put it on your PS3

Take the lease first, with `PS3_LEASE` exported in this shell
([dev-setup.md](dev-setup.md#the-lease-one-driver-at-a-time)), and check that nobody is playing. Then run
`make deploy` with `DRY_RUN=1` to see what it would do, and again without it.

`make deploy` serves your builds to the PS3 over an SSH tunnel and installs them with apt; nothing is
published. `DRY_RUN=1` runs only apt's simulations on the PS3. `ONLY=1` installs just the packages you name,
with whatever of ours they need that is missing, and upgrades nothing else. Without it, every installed
package of ours that has a newer build in `build/debs` is upgraded too, which keeps Mesa's packages (or a
kernel and its ps3rsx modules) at matching versions. Kernels go on only with `KERNELS=1` or by name, and
kernel and Mesa installs stop the desktop first. A Debian package your change newly depends on must be
installed from Debian on the PS3 first; apt names it. The header of `tools/deploy.sh` and
[PACKAGING.md](../PACKAGING.md#deploying-and-the-image) have the rest.

`PKGS` takes binary package names, the `.deb` files' names: xmoto builds a package called `xmoto`, but a
library's source often builds several with other names (`ls build/debs/<pkg>` lists them).

Two traps. `make deploy` reads everything in `build/debs`, so delete the `.deb` files of builds you don't
want installed. A build leaves what it writes under `build/` owned by you; only a tree built before that
was fixed can hold root-owned folders, which you remove with
`docker run --rm -v "$PWD/build:/b" debian:stable-slim rm -rf /b/debs/<pkg>`. And
a clean `N~local` build won't replace an installed official `N` of the same commit: keep a change
uncommitted (a `~dev` build installs) or deploy a newer commit.

## Test it, then send it

Run the host tests, which need no PS3 (`make test`), then try the package on the console as
[test-a-change.md](test-a-change.md) describes. Commit by explicit path, so nothing else in your work tree
goes in, and check with `git show --stat HEAD` that the commit holds exactly your files. Keep the subject
to 72 characters and put the reason, what you measured and what is left in the body. No `Co-Authored-By`
line naming an AI and no "Generated with" line. Never amend, rebase or force-push a commit you have pushed;
fix it with a new commit.

Push the branch to your fork and open a pull request against `main` ([CONTRIBUTING.md](../../CONTRIBUTING.md)).
Say in it what you tested on the PS3. Only the maintainer merges into `main` and publishes to the `stable`
suite, and only after the package is proven on a console; [review-and-publish.md](review-and-publish.md)
follows it from there. A change to a maintainer script (`postinst` and the like), a systemd unit, a sudoers,
polkit or udev rule, a root helper, the kernel, ps3rsx, Mesa or a patched system library gets a security
review: say so in the pull request (the full list is in review-and-publish.md). Never put a suspected
security hole in an issue or a pull request; see [SECURITY.md](../../SECURITY.md).

## The commands in one place

```bash
tools/pkg-dir.sh xmoto                           # where the package lives
make xmoto-work                                  # a debsrc package: the git tree in build/work/xmoto
make xmoto-patches                               # its commits back as patches
git status -- gamedb/games/xmoto/packages/xmoto    # a new patch is a new file
git diff -- gamedb/games/xmoto/packages/xmoto
make xmoto-deb                                   # the build, into build/debs/xmoto
make deploy PKGS="xmoto" ONLY=1 DRY_RUN=1        # with the lease: what apt would do on the PS3
make deploy PKGS="xmoto" ONLY=1                  # the install
make test                                        # the host tests
git add -- gamedb/games/xmoto/packages/xmoto
git commit -m "xmoto: what changed, in 72 characters at most" -- gamedb/games/xmoto/packages/xmoto
git show --stat HEAD
git push origin xmoto-fix
```

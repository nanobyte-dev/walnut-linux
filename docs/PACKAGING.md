# Packaging and the apt repository

This is how our software becomes Debian packages, how those packages reach the PS3, and the rules that keep that safe. Everything we ship is a `.deb` built from a source package, served from walnut.nanobyte.dev's apt repository (published by GitHub Actions; licensed data from this PC to a password-protected suite), and installed on the console with apt. The base system, the compilers and the build images are described first, then the package kinds, the repository, deploys, kernels and the boot splash.

For terms see the [glossary](README.md#glossary). The 2026-10-18 release plan for the retired LAN repository is archived in [archive/RELEASE-CANDIDATES-2026-10-19.md](archive/RELEASE-CANDIDATES-2026-10-19.md); a fresh image against the live system is in [IMAGE-DIFF.md](IMAGE-DIFF.md).

## Base and toolchain

Decided 2026-10-15, with the packaging plan of 2026-10-16.

**Base.** The base is a pinned Debian sid snapshot (`DEBIAN_SNAPSHOT` in `config.mk`, now `20261013T000000Z`, taken from snapshot.debian.org's debian-ports archive). Debian has no stable release for ppc64 (big-endian), only debian-ports unstable, so a frozen snapshot is the closest thing to an LTS. It moves on purpose, at the latest when Debian 14 is released, and never piecemeal.

When the snapshot date is next refreshed (`DEBIAN_SNAPSHOT` in `config.mk`, and the copies in `tools/ssdimg/upstream.mk` and the builder image), take polkit 128 or later: 127 has two CVEs that 128 fixes. Confirm the version in the built image.

**One compiler version everywhere: GCC 16.2,** the snapshot's system compiler.

- PPE side (kernel, Mesa, ps3rsx, games): Debian's `gcc-16-powerpc64-linux-gnu` 16.2.0-3cross1, from the amd64 sid snapshot of the same date.
- SPU side: our port of the SPU backend to GCC 16.2 (`packages/patched/toolchain/spu/gcc/`, see [SPU-GCC.md](SPU-GCC.md)).
- binutils 2.47 for the SPU, with one gas patch (`packages/patched/toolchain/spu/binutils/`): gas took `nop 127` for the `.nop` directive, which broke branch hints (the `hbrr` regression).
- newlib 4.6.0 for the SPU, with seven patches (`packages/patched/toolchain/spu/newlib-4.6/`).
- On the SPEs (2026-10-15) 1629 of 1677 execute tests pass, the same tests one by one as with binutils 2.33.1 and newlib 1.20.
- A PPE miscompile to know about (2026-10-20): GCC 16.2's loop vectorizer at `-O3` with `-mcpu=cell` (AltiVec without VSX; `-mcpu=970` and `-mcpu=power6 -maltivec` too, `-O2` not) gets stb_image_resize's 4-channel horizontal downsampling loop wrong, and the result is near-black, transparent images. It needs `-DNDEBUG`, because the asserts inside the loop stop the vectorizer. Warzone 2100 is fixed (its patch 0007: [warzone2100](../gamedb/games/warzone2100/)). Any other package that builds stb_image_resize, or other float accumulation loops like it, at `-O3 -mcpu=cell` can hit the same bug (most CMake Release builds use `-O3`). A minimal C reproducer is still missing, so nothing has gone upstream yet.

**Kernel.** 6.12 LTS (supported to December 2028), from Debian's `linux` source (6.12.115-2, the security archive's point release of 2026-11-02; kernel.org's newest 6.12.y that day was 6.12.115) with our patches. Two flavours, named 2026-10-16:

- the release kernel `6.12.115+ps3.N`: 8.7 MB more `MemTotal` on the PS3 than the debug one (222704 kB against 213992 kB; vmlinux 11.9 MB against 21.2 MB, task #14);
- debug kernels `6.12.115+ps3.N-debug<stamp>`, each build its own release so they sit side by side.

**Mesa.** Debian's source package of the snapshot's release, rebuilt with our patches (`packages/patched/graphics/mesa/`, version `26.2.4-1+ps3.N`).

**Walnut Linux** is the distribution's name and look (decided 2026-10-16). The logo is a stand-in after the owner's reference (`packages/walnut/system/ps3-splash/art/make-logos.py`; a better one before any release). The walnut is the kernel's boot logo, there is a Plymouth splash (the logo and a progress bar with the walnut rolling along it, on the desktop's blue), and the wallpapers are the owner's photos of the walnut tree (CC BY-NC 4.0). The splash is under "The boot splash" below.

**Build images.** Everything builds in pinned Docker images under `build-containers/`:

- `Dockerfile`: the toolchain and mmdebstrap (kernel and rootfs, under qemu-user);
- `Dockerfile.deb`: Debian's packaging tools (the deb builder; aptly is still in it, unused since the LAN repository went);
- `Dockerfile.games`: [ClassiCube](../gamedb/games/classicube/)'s sound conversion and game-data-packager;
- `Dockerfile.spu`: the spu-elf toolchain.

The builder image is pinned by digest (`BUILDER_BASE`) with apt on the same snapshot. Every build (images, chroots, the image, the few direct downloads) fetches the snapshot through walnut.nanobyte.dev's cache of it, `SNAPSHOT_URL` in `config.mk` (`walnut-aptcache`, servers/walnut.nanobyte.dev/aptcache): snapshot.debian.org throttles bulk downloads with `503 TooManyRequests`, and a pinned snapshot never changes, so each file is fetched from it once. `SNAPSHOT_URL=http://snapshot.debian.org` bypasses the cache. Outputs go to `build/`, which is ephemeral. SPU toolchain experiments build side by side (`SPU_OUT=build/tmp/spu-<name>`). The tree is organised by package kind (docs/LAYOUT.md).

## Kinds of source packages

Each package is a directory with a `package.conf`. A game's own packages live in its gamedb bundle, `gamedb/games/<id>/packages/`, its licensed data packages in `gamedb/games/<id>/licensed/`, an engine's in `gamedb/engines/<e>/packages/` (gamedb/README.md); everything else under `packages/`: `walnut/<area>/` (ours), `patched/<area>/` (Debian's or upstream's with our patches), or `repackaged/` (upstream releases as they are) (docs/LAYOUT.md). It is named by its directory alone (`make xmoto-deb`, `build/debs/xmoto`); `tools/pkg-dir.sh <name>` finds the directory for `tools/deb-*.sh` and `tools/pkg-*.sh`, `tools/pkg-dir.sh --all` lists them all (the Makefile's `PKG_DIRS`, CI's workflows) and `--order` in build order (`LOCAL_DEPS` first, linux first, ps3rsx last). Two packages of one name anywhere stop all of them with an error.

| `TYPE` | What it is | Examples | Version |
|---|---|---|---|
| `debsrc` | Debian's source package at the snapshot, plus our quilt series (`<pkg>/patches`, added as `debian/patches/ps3/`) and changes to `debian/` itself (`<pkg>/packaging`) | `mesa`, `linux`, `plymouth`, the games and libraries we patch (README.md) | `<debver>+ps3.N` |
| `native` | Our own code: the directory is the source, `debian/` inside | `ps3-boot`, `ps3-gpu-tools`, `ps3-spu`, `ps3rsx`, `ps3-system`, `ps3-desktop`, `ps3-games` (its one binary `ps3-games-integration`, packed from gamedb, `COPY_IN`), `ps3-splash` | `0.N` (`ps3rsx`: `0.N+k<kernel release>`, its `-` as `.`) |
| `upstream` | Software Debian lacks: an upstream tarball plus component tarballs | `classicube`, `zlib-ng`, `warzone2100` | `<upver>-1+ps3.N` |

**Our version never changes the original's (the user, 2026-10-26).** A package we patch or repackage is versioned `<original version>+ps3.N`: Debian's full version when Debian has the package (`26.2.4-1+ps3.N`), else upstream's with `-1`. Dpkg reads only the last `-` as the revision, so `+ps3.N` keeps the original whole: it sorts above that exact original and below the original's next version or revision, so neither side ever outranks a newer release of the other by accident. Never an epoch, a higher revision or a bigger upstream number of our own. `0.N` is only for code that is ours alone, under a name no Debian or upstream package uses.

**Upstream tarballs (`upstream.mk`, `orig.mk`).** A package that starts from an upstream tarball pins it in `<pkg dir>/upstream.mk` (version, URL, sha256; the Makefile includes every one) and has its recipe in `<pkg dir>/orig.mk`: the rule that fetches the tarball (`$(call fetch,URL,SHA256)`, a checked download into `build/downloads`) or makes it ([ClassiCube](../gamedb/games/classicube/)'s `+dfsg` repack leaves out the paths its `dfsg-exclude.txt` lists, [OpenRCT2](../gamedb/games/openrct2/)'s `+ds` one drops upstream's `debian/`, the licensed data packages pack theirs), the `<pkg>-src` prerequisites, and `ORIG_VARS += X_ORIG` for each variable naming a tarball: the Makefile passes every one to the package tools (`DEB_ENV`'s `-e X_ORIG=...`), where `package.conf` uses it (`ORIG=$CC_ORIG`, `COMPONENTS="objects:$ORCT2_OBJECTS ..."`). The Makefile includes the `orig.mk` files in two passes, the free packages' first, then the licensed ones' (`gamedb/*/*/licensed/*`): a licensed recipe may use a free package's variables (classicube-data packs ClassiCube's `CC_AUDIO`), never the reverse, and the public copy, which has no licensed directory, has every free recipe. Both files sit in the package's directory, so they are part of its version and its CI filter. Today: `darkplaces-gl2`, `zlib-ng`, `tk-html3`, `tkinterweb`, `badwolf` (signed by upstream with signify; checked once by hand, the sha256 pins it), `warzone2100`, `openrct2` (and its four asset zips), `classicube` (also `make classicube-audio`), and the licensed `classicube-data`, `sauerbraten-nonfree-data` and `sauerbraten-data` (which shares the [Sauerbraten](../gamedb/games/sauerbraten/) release download of the first).

A `debsrc` package from outside Debian's main sets `COMPONENT`. `yquake2` and `game-data-packager` use `COMPONENT=contrib`, since debian-ports builds nothing from contrib. The deb builder's apt sources are main only, so `tools/deb-fetch.sh` (and `pkg-rebase.sh fetch`) add that component's deb-src lines inside the throwaway container for the one fetch; `build-containers/Dockerfile.deb` and the builder's tag stay as they are. Build dependencies still come from main.

A native Debian source (format `3.0 (native)`, no orig tarball: `game-data-packager`) works the same way: our quilt series is pushed onto the tree, the changelog entry is `<version>+ps3.N` (`dch --preserve` keeps the tree's name), and the new source package is the patched tree itself (without quilt's `.pc`), `debian/patches/ps3/` riding along as the record.

**Versions.** N is the commit count up to the last commit that touched the package's directory, the sources its `package.conf` `VERSION_PATHS` names, or the shared packaging tools (`tools/deb-version.sh`), so versions only grow. A `VERSION_PATHS` entry is a file, a directory or a pattern read the way GitHub reads its workflows' path filters (`github-ci/gen-workflows.py` passes the same strings): `*` within one path component, `**` across them. A build from a tree with uncommitted changes is a dev build, `N+1~dev<stamp>`: it sorts above the current release and below the next one, and only `make deploy` installs it (no suite takes one). A clean build outside CI of a free package is `N~local` (for example `0.1610~local`): it sorts just below the official `N`, so the next official build replaces it and a local build never collides with a published version. These stay plain `N`: CI (`GITHUB_ACTIONS=true`), `github-ci/batch-publish.py` computing what a commit's version must be (`WALNUT_OFFICIAL_VERSION=1`), licensed packages (under `gamedb/<games|engines>/<id>/licensed/` or `packages/licensed/`; always built here and published by `make publish`), `BUILD=xcc` packages (built here and handed to CI by `tools/prebuilt-upload.sh`, whose sha256 pin CI compares with the version it computes itself) and the kernel (`linux`): the kernel's ABI name carries the number, so a `.local` kernel would be a separate package listed above the official one of the same N; a local kernel is the plain N and shares its name with the official build of that N. A dirty tree stays `N+1~dev<stamp>`, in CI too. So `make deploy` won't replace an installed official `N` with the same commit's `N~local`; uncommitted changes (`~dev`) still install. A consequence: any commit to `tools/deb-*.sh` or `build-containers/Dockerfile.deb` shifts the N of every package. Every commit on main adds one to the count (main's history is linear), so a later commit never gives a smaller N; `tools/test_version_floor.py` checks that no package's computed N is below the one in `tools/version-floor.txt` (the numbers published so far; the network is not needed; `--update` raises the table after a publish).

A licensed package's sources are not in main's history but in walnut-private (the maintainer's second git directory over the same work tree, `tools/private_repo.py`), so its N is the sum of two counts: walnut-private's commit count up to the last commit that touched that package (not its newest commit, or every session import would bump every licensed version), plus main's commit count up to the last change to the shared packaging tools. The date and hash come from the newer of those two commits. walnut-private keeps its empty commits, so its count only grows, and the sum never falls below the +ps3.1484 already published. A dirty tree counts walnut-private's uncommitted changes too (`N+1~dev`, which `make publish` refuses). Before the switch, with no walnut-private, a licensed package is counted from main like any other. A free package never looks at walnut-private, so its N is the same on every clone and in CI.

**Where it builds.** `BUILD` in `package.conf` says:

- `native`: in a ppc64 chroot under qemu-user. `make chroot` makes `build/chroot/sid-ppc64.tar`; build dependencies are cached per `debian/control` as `build/chroot/<pkg>-deps-<hash>.tar`; ccache is in `build/ccache`. Before each build the chroot's ccache links (`/usr/lib/ccache/gcc`, `cc`, ...) are refreshed with `update-ccache-symlinks` and listed in the log; `cc` is the compiler a plain Makefile's `$(CC)` defaults to, and without its link such a package compiles cold on every run. Mesa takes about 25 minutes cold, 12 warm.
- `indep`: architecture-independent packages, in the amd64 deb builder.
- `split`: `-A` in the deb builder (with `INDEP_PATH`, e.g. our spu-elf toolchain), `-B` in the chroot.
- `cross`: cross-built in the deb builder (`ps3rsx` against our kernel tree).
- `xcc`: a native build like `native`, except that the compilers are x86-64 programs (`tools/xcc-build.sh`). Debian's ppc64 cross compiler (`g++-16-powerpc64-linux-gnu` 16.2.0-3cross1, the same GCC as the chroot's own) and ccache come from `build-containers/Dockerfile.xcc`, whose filesystem `make xcc-toolchain` exports to `$(XCC_ROOT)/x86-<tag>`; the build mounts it read-only at `/x86` in the chroot and links its loader, libraries and `powerpc64-linux-gnu-*` into the chroot (`/lib64/ld-linux-x86-64.so.2`, `/usr/lib/x86_64-linux-gnu`, `/usr/local/bin` first on `PATH`), so the kernel runs them natively while dpkg-buildpackage, cmake, the code generators and the debhelper tools run under qemu as in any native build, and freshly built ppc64 helpers still run. `CC`/`CXX` name the cross compiler; nothing else in the package changes. One heavy C++ file compiles in 2 s this way against 22 s under qemu. The chroot, the build-dependency tarball and a separate ccache (20 GB, `XCC_CCACHE_SIZE`) live in `XCC_ROOT` (default `build/xcc`; `config.local.mk` here puts it on the overflow disk, `/mnt/data_linux/Temp/ps3/xcc`). For packages too big for a qemu build; today only `webkit2gtk` ([Built on the dev PC](#built-on-the-dev-pc)).

**Commands.** `make <pkg>-src` fetches and prepares the source package in `build/src/<pkg>`. `make <pkg>-deb` builds into `build/debs/<pkg>`. `make packages` builds everything, the kernel first and `ps3rsx-modules` last. `build/debs/*/*.deb` is what deploys, images and `make checksums` take; `make publish` takes the licensed ones.

The old pipeline (`make kernel` from a kernel.org tarball, `make debs` into `build/repo`, the `ps3-kernel-<release>` packages, the transitional `ps3-mesa`, `config.mk`'s `KERNEL_*`) was removed on 2026-10-16. Debian source packages replace all of it.

## Changing patches

For the Debian-source packages (`mesa`, `linux`) the repository stores only patch series. You change them in a disposable git tree:

    make mesa-work          # build/work/mesa: commit "Debian <version>" (tag base/<version>),
                            # then one commit per patch of ours (packaging first)
    cd build/work/mesa      # plain git: edit, commit, rebase -i, fixup, ...
    make mesa-patches       # writes the commits back to packages/patched/graphics/mesa/patches and packages/patched/graphics/mesa/packaging
    git diff -- mesa        # review; then make mesa-deb and test
    make mesa-rebase VERSION=<newer Debian version>   # our commits onto a new Debian release

- A commit that touches only `debian/` becomes a packaging patch (`<pkg>/packaging`), any other a source patch (`<pkg>/patches`). One touching both is refused: split it. The `Gbp-Pq: Topic` and `Gbp-Pq: Name` trailers keep subdirectories and file names (`packages/patched/kernel/linux/patches/ps3/`, `local/`); a new commit without them gets `NNNN-<subject>.patch`.
- Patches are git format-patch files without what changes on every export (commit ids, `index` lines, stats). A round trip (`-work`, then `-patches`) changes nothing, and the source package made from the series equals the work tree (both checked for Mesa and the kernel, 2026-10-16). The series files' leading comments are kept.
- `make <pkg>-work` refuses to replace a tree with commits not exported yet (`FORCE=1` discards them). `make <pkg>-patches` refuses a tree that `-work` didn't finish. A work tree with unexported commits is unsaved source: never discard it.
- Debian's kernel tree has a `.gitignore` that ignores everything. In `build/work/linux`, files you add need `git add -f`; changes to existing files commit normally.
- `-rebase` stops at a conflict. Resolve it in the work tree (`git status`, `git rebase --continue`), then run `make <pkg>-patches` and set `VERSION` and `DSC_SHA256` in `package.conf` (it prints the hash). Without a conflict it does both itself.

## The repository

Everything is served from walnut.nanobyte.dev (servers/walnut.nanobyte.dev/, docs/WALNUT-SERVER.md): the public suites under `/apt`, built and published by GitHub Actions, and the password-protected `licensed` suite under `/licensed`, published from this PC. No suite has a database: `apt-repo/walnut-repo.py` builds a suite's next state from its published, signed one, and walnut-watch on the server checks every upload before it switches the suite over.

| Suite | Holds | Signed by | Kept | Published by |
|---|---|---|---|---|
| `testing` | every push's build: release and debug kernels, their modules, everything else, sources | the CI key | newest 5 source versions | CI's one testing publisher, minutes after each build |
| `testing-debug` | testing's `-dbgsym` | the CI key | newest 5 | CI, with testing |
| `stable` | builds made for stable by hand, without the debug kernel and its modules | the archive key's signing subkey | every version | CI, "Run workflow" with the owner's approval |
| `stable-debug` | stable's `-dbgsym` | the archive key | newest 3 | CI, with stable |
| `licensed` | game data we may not redistribute, and the sources it is made from | the archive key | every version, files never change | `make publish`, from this PC only |

The old LAN repository on tibi-server (`http://198.51.100.10:8070`: suites `ps3`, `ps3-dev`, `ps3-dbgsym`, `ps3-licensed` and the `img-*` snapshots, published with aptly from `build/aptly`) was retired and deleted on 2026-10-26. Its whole tree and `build/aptly` are kept in `/mnt/data_linux/Temp/ps3/retired-tibi-server-20261026/` (tarballs with SHA256SUMS; `ps3-licensed-debs/` holds the ten licensed packages it published, ready for `make publish` if they should go to the licensed suite unchanged).

### The signing subkey

`stable` and `licensed` are signed by a signing subkey of the archive key; it expires on 2027-10-21, and clients refuse a Release signed after that. The commit check `keyexpiry` reads the expiry from the keyrings in the tree (`apt-repo/keyrings/`, and the copies in `packages/walnut/system/ps3-system/files/apt/`), warns from 120 days before and refuses the commit from 30 days before. To extend it: import the archive key into a throwaway keyring (`T=$(mktemp -d); tools/secret.sh WALNUT_SIGN_KEY | GNUPGHOME=$T gpg --import`: the key comes from where config.local.mk says, tools/secret.sh), then with `GNUPGHOME=$T` run `gpg --quick-set-expire <primary fingerprint> <new date> <subkey fingerprint>`, export the public key (`gpg --export`) over `apt-repo/keyrings/archive-keyring.gpg` and copy it to `packages/walnut/system/ps3-system/files/apt/walnut-archive-keyring.gpg`, then republish ps3-system (a new `+ps3.N`) so installed systems get the keyring. Put the extended secret key back where `WALNUT_SIGN_KEY` comes from. The check goes quiet once the new keyring is committed.

### Walnut's suites on GitHub Actions

- Every package except the licensed ones has `.github/workflows/pkg-<name>.yml` (from `github-ci/gen-workflows.py`; run it after adding, moving or removing a package). A push touching what a package's version counts builds it for testing. "Run workflow" builds it fresh for the suite picked there, testing or stable. Package runs never publish to testing themselves: a build stores its output (debs, `-dbgsym` debs, the source package) as a GitHub artifact kept 14 days, named `walnut-<suite>@<package>@<source>=<version>`, so the name alone says what it would add.
- **Trust tiers and names** (`github-ci/packages.toml`, read by `github-ci/walnut_lists.py`). Every package CI builds has an entry (a licensed package may have one too, and needs none: [the licensed suite](#licensed-packages-and-the-licensed-suite)): the binary names it may publish (`<name>-dbgsym` is implied; `@RELEASE@` and `@STAMP@` stand for a kernel release and a debug stamp, allowed only under a prefix the entry owns), the names it no longer builds (`retired`, still reserved), the foreign names its debs may Replace, Break, Conflict with or Provide (`relations`), and its tier. **Trusted** is a Debian source package from the pinned snapshot or our own code; **external** is an upstream tarball or repository or a build that downloads (badwolf, tk-html3, tkinterweb, zlib-ng, classicube, devilutionx, openrct2, warzone2100, darkplaces-gl2); **licensed** never builds in CI. An external build runs with a read-only contents token (the checkout; not kept on disk), no secret (no ccache login, no Actions cache) and uploads its artifact only; a trusted one gets the shared ccache's login and restores Actions caches only through keys salted with `WALNUT_CACHE_SALT`. `gen-workflows.py --check` refuses a package without a tier, a trusted one that is TYPE=upstream or whose build files fetch (webkit2gtk, built on the dev PC against a sha256 pin, is the one exception), any use of the secrets context in the external build, the release image's build and layer jobs or a step that runs package code (callers pass `secrets: inherit`, which is what brings the walnut-stable environment's keys to the publish job), a checkout that keeps the token without a reason, and a stable publish without a refs/heads/main check. `tools/ccache-remote.sh --for PKG` applies the same tier rule on the PC. The publisher's checks (names, Source, version, relations, `.dsc`, pins) run in a job without secrets, then again in the job with the keys on the same bytes; a build refused for what it contains is deleted from the artifacts.
- **testing has one publisher**, `.github/workflows/walnut-publish.yml` (`github-ci/batch-publish.py`). It starts when any package workflow finishes and every 10 minutes, and runs one at a time: a running publish is never cancelled. GitHub keeps one more run waiting and cancels an older waiting one; that loses nothing, because each run takes everything ready when it starts and the waiting run starts after the running one. Its first job (no secrets) compares the artifacts with testing's signed index: per package the newest build wins (highest version, then the newest artifact), and it is skipped when testing already has that version or a newer one. Only when something is left does the second job (environment walnut-testing) download those artifacts and publish them all in one `walnut-repo.py add` and one upload through `github-ci/publish.sh`, split into bundles of at most 3 GiB of artifacts (one bigger artifact goes alone; walnut-watch takes 8 GiB). Nothing records "published" anywhere but the index, so a failed publish leaves its builds for the next run and nothing goes out twice. A refused bundle is tried package by package, so one bad build can't hold back the rest. After a linux build goes out it starts ps3rsx's build for testing (the GPU module is built against testing's kernel).
- So a successful build is in testing a few minutes after it finishes (the publish itself, plus the one running ahead of it). If its trigger is lost or the publish fails, the next run takes it: the next build to finish, or the schedule, nominally 10 minutes (GitHub may start a scheduled run late when it is busy).
- **stable** publishes from the package's own run, one package at a time. A dispatcher listed in the repository variable `WALNUT_STABLE_PUBLISHERS` (only the owner today) goes straight through; anyone else waits for a reviewer of the secret-free environment `walnut-stable-review` before the publish job (environment walnut-stable, the keys) runs, and that job checks the allowlist again itself, and stable is never built automatically, so there is nothing to batch and no other writer to race.
- Symbols go to `<suite>-debug` in the same upload, so both switch together. A console gets them with one more line, e.g. `deb https://walnut.nanobyte.dev/apt testing-debug main`.
- Each suite has its own pool (`pool/<suite>/main/...`): testing and stable are separate builds of one version.
- Each upload names the InRelease it was built on; walnut-watch refuses a stale one and `github-ci/publish.sh` makes it again on the new state (after a random pause, up to 8 times; each verdict is awaited up to 30 minutes). With one testing publisher that is rare. It deletes pool files no index names any more, 14 days after they were first seen unnamed (never in `licensed`).
- **Forks run nothing that holds a secret.** Every job with a secret, an environment or a write permission has `github.repository == 'nanobyte-dev/walnut-linux'` as a top-level `&&` term of its `if` (`gen-workflows.py --check` refuses one without it), so a fork's pushes build and publish nothing. Pull requests from forks run `walnut-tests.yml` (the suites, plus the commit checks over `HEAD^1..HEAD` of GitHub's merge commit, in contributor mode), `validate-submission.yml` and the submission guard; none of them holds a secret, and every outside contributor's run waits for a maintainer's "Approve and run".
- **The submission guard has the licensed names written in.** After adding a `[[licensed]]` or `[data_setup]` name, run `python3 github-ci/gen-workflows.py` (`--check` notices a missed run). The guard refuses everything `tools/private_paths.py` calls private by where it is, in any case.
- **When to publish to stable.** Only after the package is proven on the PS3, with the user's OK. Never a `~dev` version (CI builds from commits only).
- **One supported release.** stable carries the current Walnut release only (`VERSION`). When a new release ships, the old one's packages stay as they were, nothing more is published for it, and new builds are for the new release. A console moves on with `sudo apt full-upgrade`; `apt update` says so once a newer release is in the index (ps3-system's `Walnut-Release` field against `/etc/os-release`). Older releases get no fixes: there is nobody to backport them.

### Built on the dev PC

A free package too big for GitHub's runners (4 cores, 14 GB of disk, 6 hours a job) is built on the dev PC and published by CI from there; today that is `webkit2gtk` (`BUILD=xcc`: about an hour on 24 cores, a 15 GB tree; under qemu on a runner it would take days). Its workflow `pkg-<name>.yml` does not build: it starts when `github-ci/prebuilt/<name>.sha256` changes, and `github-ci/build-package.sh` downloads the files that file pins from the GitHub release it names, checks each sha256 and that the version is the one the commit gives the package, runs the leak check, and hands them on as the usual artifact. From there it is like any other package: testing's publisher takes it, "Run workflow" with stable publishes the same files to stable with the owner's approval. So the signing keys stay in CI, and the debs in a suite are byte for byte what was tested here.

1. Commit the package's changes, then `make <name>-deb` (a `~dev` build is refused below).
2. Test it on the PS3 (`make deploy`).
3. `tools/prebuilt-upload.sh <name>`: puts the debs, the `-dbgsym` debs and the source package in a release `prebuilt-<name>-<version>` of the public repository (`nanobyte-dev/walnut-linux`, with `gh`) and writes `github-ci/prebuilt/<name>.sha256`. It refuses a `~dev` build, debs of another version, licensed content and a release that exists already (published files never change).
4. Commit that file and `git push`: the package's workflow runs and testing gets it minutes later.

### The maintainer's clone and walnut-private

Main is GitHub's `nanobyte-dev/walnut-linux`. The private files (gamedb's `raw/` and `licensed/` folders,
`packages/licensed/`, the `tools/*.local.txt` lists, `private/`, the maintainer's untracked `CLAUDE.local.md`) are in walnut-private, a second git directory
at `.git/walnut-private` over the same work tree, pushed to the private `nanobyte-dev/walnut-linux-private`.
`tools/private-git ARGS` runs git there; `tools/private_repo.py mode` says which kind of clone this is.
Setting a clone up from the two repositories (done this way and checked on 2026-12-04):

1. `git clone git@github.com:nanobyte-dev/walnut-linux.git` and `make hooks` in it.
2. Append the private paths to main's `.git/info/exclude` (not `.gitignore`, which walnut-private reads too):
   `gamedb/**/raw/`, `gamedb/*/*/licensed/`, `packages/licensed/`, `tools/*.local.txt`, `/private/`,
   `/CLAUDE.local.md`. `make hooks`
   (step 5) appends any that are missing; the list is `MAIN_EXCLUDE` in `tools/private_repo.py`.
3. `git clone --bare git@github.com:nanobyte-dev/walnut-linux-private.git .git/walnut-private`, then
   `git --git-dir=.git/walnut-private config core.bare false`.
4. walnut-private's `info/exclude` whitelists its paths: `*`, then `!gamedb/`, `!gamedb/**/`,
   `!gamedb/**/raw/**`, `!gamedb/*/*/licensed/**`, `!packages/`, `!packages/licensed/`,
   `!packages/licensed/**`, `!tools/`, `!tools/*.local.txt`, `!private/`, `!private/**`, `!/CLAUDE.local.md`, one per line (every
   directory on the way down needs its own `!dir/`). Its `info/attributes` is `* -filter -diff -merge -text`:
   plain files, never LFS. `make hooks` writes both when they have no rules (`PRIVATE_EXCLUDE`,
   `PRIVATE_ATTRIBUTES` in `tools/private_repo.py`); a file with other rules is reported with the lines it
   should have, never rewritten.
5. `tools/private-git checkout -f main -- .`, `tools/private-git reset -q`, and `make hooks` again (it installs
   walnut-private's own pre-push guard, which pushes only to the private repositories, and completes steps 2
   and 4).
6. Check: `tools/private_repo.py mode` says `maintainer`, and `git status` and `tools/private-git status` are
   both clean. `make test`'s commit-hooks suite (`tools/hooks/install.sh --check`) checks the three files.
   `make hooks` and `private_repo.py setup` find walnut-private only at `.git/walnut-private`: the test switches
   `WALNUT_PRIVATE_GIT` and `WALNUT_CONTRIBUTOR_MODE` count there only with `--test`, and never for main's own git
   directory (`private_repo.py gitdir --disk` gives the on-disk answer).

`git clean -x` or `git stash -a` deletes walnut-private's files, since main ignores them (tools/hooks/agent-guard.py
refuses both). New `tools/*.local.txt` lists are ignored by main's `.gitignore` too: add them with
`tools/private-git add -f`; `make hooks` names any list walnut-private doesn't track.

A clone with neither walnut-private nor `tools/public-replace.local.txt` (a contributor's, CI's) commits without
the private-text scan, with a notice; secrets, private paths, the NOR dump and game data are still checked, and
the maintainer's pre-push guard scans private text before anything reaches main. The maintainer's clone and its
linked worktrees (walnut-private in the common git dir) refuse every commit without the list; no environment
variable changes that.

### Licensed packages and the licensed suite

A package is licensed when its Debian Section is `non-free/*` or `local/*` (game-data-packager marks non-redistributable data `local/`), or when its name is a licensed name. `tools/licensed.py` is the one place that answers it, and every guard below asks it: the names are every directory under `packages/licensed/` and `gamedb/*/*/licensed/`, the `[[licensed]]` entries of gamedb's `build.toml` files (every game's licensed data, also what has no directory of ours: game-data-packager's packages; in the public copy, which has no licensed directory, the names come from these), and the generic `ps3-games-licensed` (`GENERIC` in licensed.py: no game's, licensed in every checkout; the retired metapackage, below, whose published versions stay); the leak globs are `tools/licensed-files.txt` (the generic ones, Sony's `*.prx`/`*.sprx`) plus the `[[licensed]]` `leak_files` and every `dfsg-exclude.txt` entry. It fails closed: a list it can't read stops the guard. `licensed.py check` (in `make test`) wants every `gamedb/*/*/licensed/<pkg>/` declared in its own bundle's `build.toml`, no licensed name outside a licensed directory, a `local/*` or `non-free/*` Section on exactly the licensed packages of ours, and a checkout with all licensed directories or none; `check --since REV` that no name has left the set since REV. Today that is every package of the table in [Game data](#the-licensed-data-packages) and the retired metapackage `ps3-games-licensed`. A `[[licensed]]` entry's `builder` says how it is made: `source` (a source package of ours in `licensed/<pkg>/`), `script` (`licensed/<pkg>/<pkg>.sh` from the owner's own copy: `make licensed-data PKG=<pkg> INPUT=<the owner's CD image or archive>`) or `game-data-packager:<game>` (`make game-data`, below). `tools/gamedb/build-info.py` reads these for the Makefile.

- **Built here only.** CI never builds them: they have no workflow (`gen-workflows.py` skips every licensed name and directory), and `github-ci/build-package.sh` refuses them. GitHub has no game data.
- **Never public.** Their sources (`gamedb/*/*/licensed/`, `packages/licensed/`) are in walnut-private, never in main: the maintainer's `.git/info/exclude` hides them from main, and the commit check, the pre-push guard (`tools/hooks/pre_push.py`) and CI's submission guard refuse them, and any `packages/**/<name>/` of a licensed name, by path (`tools/private_paths.py`). The image's public profile leaves them out too (`tools/image-packages.sh`). `tools/leak-check.py` keeps licensed files out of every free package and source CI publishes.
- **`make publish [DEBS=...] [DRY_RUN=1]`** (`apt-repo/licensed-publish.sh`) publishes them to the `licensed` suite: by default every licensed `.deb` in `build/debs/*/` with its source from `build/src/`. It refuses a free package (CI publishes those), a `~dev` version, and a version already published with other bytes (`walnut-repo.py --strict`: the suite keeps every file forever, so a new file needs a new version). It signs with the archive key: from `WALNUT_SIGN_KEY_FILE` or `WALNUT_SECRET_CMD` (tools/secret.sh) into a throwaway keyring, else the key `WALNUT_SIGN_KEY_FPR` names in your own keyring; the passphrase from `WALNUT_SIGN_PASSPHRASE`, its `_FILE` or `WALNUT_SECRET_CMD`, else it is asked on the terminal (for a key in your own keyring, gpg-agent asks). It reads the suite with its login (`apt-repo/licensed-auth.sh`: `WALNUT_LICENSED_USER`, the password through tools/secret.sh, asked on the terminal when nothing has it), uploads through `servers/walnut.nanobyte.dev/walnut-upload.sh` (kind `licensed`, the deploy key `~/.ssh/walnut-deploy`) and waits for walnut-watch's verdict. Before the upload, `apt-repo/licensed-names.py` checks what the bundle adds: no new licensed package may have a name, or a name in its Provides, Replaces, Conflicts or Breaks, that is a package or Provides of Debian's index at the pinned snapshot (`DEBIAN_SNAPSHOT`, debian-ports unstable main, `Packages.xz` checked against its InRelease with the builder image's debian-ports keyring, kept in `build/downloads/debian-index/`) or of our stable and testing suites, or a name `packages.toml` gives another entry (binaries, reserved prefixes, relations: `ps3rsx-modules`, `ps3-mesa` and the like). Names a licensed package's own entry owns or lists in its `relations` pass, and so does a pair in `apt-repo/licensed-names-allow.txt` (`<package> <name>  # why`; empty today: tyrian-data and game-data-packager's names are in neither index). The server can't make this check (it has no Debian index); the console's pin below is the other half. A licensed package needs no entry in `github-ci/packages.toml`: the server takes a name no entry owns into the licensed suite when its Section is `local/*` or `non-free/*`, its Source is no entry's and not protected, and its relations name no protected or owned name; a name with a `licensed` entry goes into this suite only, and no other entry's name goes into it ([WALNUT-SERVER.md](WALNUT-SERVER.md#who-may-upload-what-and-what-the-server-checks)). `DRY_RUN=1` stops after the bundle (`build/tmp/licensed-bundle`).
- **Secrets stay outside the work tree.** The build containers (`make <pkg>-deb`, `make game-data`) mount the whole work tree, config.local.mk included, and an external package's build scripts run in them. So the publisher's and the server's secrets (the archive key and its passphrase, the licensed suite's and the shared ccache's logins) live in files outside the tree that only you can read (`NAME_FILE`, chmod 600) or behind `WALNUT_SECRET_CMD`, never as values in config.local.mk (`tools/secret.sh`).
- **On a console** (the owner's only), the suite is one more apt source with its login; nothing in a public package or image sets it up:

      # /etc/apt/sources.list.d/walnut-licensed.sources
      Types: deb
      URIs: https://walnut.nanobyte.dev/licensed
      Suites: licensed
      Components: main
      Signed-By: /usr/share/keyrings/walnut-archive-keyring.gpg

      # /etc/apt/auth.conf.d/walnut-licensed.conf (mode 600)
      machine walnut.nanobyte.dev/licensed login <user> password <password>

  The archive keyring is the one ps3-system already ships for `stable`, and ps3-system's pins put the suite at 100 (below).

## On the PS3

`ps3-system` ships the apt configuration (`packages/walnut/system/ps3-system/files/apt/`).

- **Sources.** Debian ports, live (`deb.debian.org/debian-ports`, unstable and unreleased): anything we don't build installs and upgrades from Debian. Walnut's `stable` from `https://walnut.nanobyte.dev/apt`, checked against the archive key (`/usr/share/keyrings/walnut-archive-keyring.gpg`); `testing` is in the same file (`/etc/apt/sources.list.d/walnut.sources`) with `Enabled: no`, checked against the CI key. The keyrings in `packages/walnut/system/ps3-system/files/apt/` are copies of `apt-repo/keyrings/*-keyring.gpg`: a key change goes into both.
- **Pins** (`/etc/apt/preferences.d/walnut`):
  - `stable` at 990, so our releases win over Debian's (500) whatever the versions, but an installed newer testing build is never downgraded (990 is below 1000): the next release, a higher version, takes over from it;
  - `testing` at 1: never chosen on its own, only with `apt install -t testing <pkg>`;
  - `licensed` at 100, as Debian pins backports. apt gives a version the highest priority of the sources that have it (the installed one also gets 100 from dpkg's status), takes the highest priority as the candidate, the higher version among equals, and never a version below the installed one under 1000. So a licensed package never wins over a package of its name from Debian (500) or stable (990), whatever the versions, while one only the licensed suite has installs (as a dependency too) and upgrades from it, and an installed one is never downgraded. The cost: a package Debian adds later under a licensed name takes over. Checked with apt in an offline debian:sid-slim (2026-11-15): Debian's libfoo 1.0 stays the candidate against a licensed 99 (99 without the pin), licensed-only tyrian-data installs, upgrades 2.1-2 to 2.1-3 and comes in as a stable package's dependency;
  - Debian's `linux-image-*`, `linux-headers-*`, `linux-kbuild-*`, `linux-support-*` and `src:mesa` at -1, so they are never candidates.
- **The owner's consoles** can add the licensed suite ("Licensed packages and the licensed suite" above). Consoles installed before the walnut.sources change (2026-10-23) keep the old `ps3.sources` and `preferences.d/ps3` (dpkg leaves a dropped conffile in place); dev images built before 2026-10-26 also have `ps3-lan.sources` and `preferences.d/ps3-lan` for the retired LAN repository, which make `apt update` fail on 198.51.100.10 until they are deleted.
- **`apt upgrade` is safe.** A Debian package that needs a newer Mesa than ours is kept back, and nothing is removed. Verified in the ppc64 chroot against live debian-ports (2026-10-16).
- Going back to an older version is explicit (`apt install pkg=<version>`).
- A rollback to Debian's Mesa means dropping the -1 pin by hand.
- New kernels arrive through meta packages (`linux-image-ps3` and `ps3rsx-modules-ps3`, the `-debug` ones for the debug kernel).

## Deploying and the image

`make deploy [PKGS=...] [AUTOREMOVE=1] [ONLY=1]` (`tools/deploy.sh`) does the following:

1. makes every local build (`build/debs/*`, debug symbols and licensed packages included) a flat apt repository in `build/tmp/deploy-repo` (suite `walnut-deploy`), serves it on this PC's loopback and opens an SSH reverse tunnel to it (`127.0.0.1:18071` on both ends, `DEPLOY_PORT`), so the PS3 fetches only what it installs and nothing is published anywhere;
2. refreshes only that repository's list on the PS3 (Debian's are about 100 MB);
3. with `-t walnut-deploy`, upgrades every installed package of ours that has a newer build, installs the named top-level packages, and upgrades again, each step simulated first, with `--no-remove` except removals named explicitly as `name-` in `PKGS` (then exactly those);
4. runs `ps3-migrate-home` once.

It brings its own sources, so it works whatever the PS3's apt configuration is. Only our builds are in view, so a Debian package that one of ours newly depends on must be installed from Debian first (apt names it; the LAN repository's `deps` component that used to carry them is gone). `DRY_RUN=1` runs only the simulations. Dev builds (`~dev`) install this way and nowhere else.

`ONLY=1` (with `PKGS` named) leaves out the two upgrades. apt installs the named packages and whatever of ours they need that isn't installed yet, or needs in a newer version (a versioned `Depends`), and nothing else changes; name a dependency in `PKGS` too to upgrade it anyway. Use it to try one package. It's an opt-in because upgrading everything is what keeps the console consistent: Mesa's packages, or a kernel and its ps3rsx modules, left at different versions break the graphics or the boot. A package argument is a name, `name=version` or `name-`; anything else is refused before the PS3 is contacted.

Rules, each with the reason it exists:

- **Apt never solves against Debian's full lists on the PS3.** Twice it stalled the machine for good (2026-10-16): the first time a packaging bug had disabled swap, the second time apt's own memory with about 60000 Debian packages. Hence "refreshes only our lists".
- **Kernels and ps3rsx modules go only with `KERNELS=1` or by name** in `PKGS` (`linux-image*`, `linux-headers*`, `linux-kbuild*`, `ps3rsx-modules*`). Since 2026-10-16 (df50edd): a deploy of two desktop packages installed an unfinished kernel build left in `build/debs`, without its ps3rsx modules, and that kernel had no graphics. A deploy picks up whatever is in `build/debs`.
- **A kernel install is** `make deploy KERNELS=1 PKGS="linux-image-ps3 ps3rsx-modules-ps3"`. Leave the debug kernel out unless it's wanted: one kernel unpacked at a time.
- **Kernel and Mesa installs stop the desktop first** (`make deploy` does it). Two kernels unpacked next to the desktop stalled the PS3 in swap on 2026-10-16 and needed a power cycle.
- **A Debian package can't ship its own config into another package's conffile** without ordering care (this bit Plymouth).
- **Every library a boot-time program loads costs seconds from the USB disk:** Pango for Plymouth's labels cost 10 to 11 s, an XKB keymap 3 s. Measure with `plymouth.debug=file:` (see the splash section).

**The image** (`tools/build-image.sh`) is made in layers:

1. the Debian-only base layer (`build/rootfs/base.tar`, dpkg under qemu, about 15 minutes, rebuilt only when `system/image/packages.txt` or the snapshot changes);
2. our packages installed by apt from a flat repository of our debs (`system/image/packages-ours.txt`: no games, only Walnut Games and `ps3-games-integration`, [below](#no-game-metapackages); the licensed debs sit in `build/debs` like the rest), with our Mesa replacing Debian's as an upgrade;
3. `autoremove --purge` (LLVM, z3 and sensors go);
4. `system/image/customize.sh` (hostname, fstab, locale; for the dev profile the user PS3_USER from config.local.mk with its key and passwordless sudo; the public profile has no user, and tools/image-check.py checks that).

The result is `build/rootfs/debian-ppc64.tar`. The image installs the same packages `make deploy` installs on the running PS3, so whatever is tried live is what the next image gets.

## Kernels

`make linux-deb` builds Debian's `linux` source with `packages/patched/kernel/linux/patches` and `packages/patched/kernel/linux/packaging`, using the full configs from `tools/linux-config.sh` (`ps3_defconfig` + `packages/patched/kernel/linux/config/ps3.config`, plus `ps3-release.config` for the release kernel). It is cross-built for ppc64, then `linux-kbuild` natively. The two kernels (decided 2026-10-16):

- **release:** release `6.12.115+ps3.N`, packages `linux-image-6.12.115+ps3.N` and `linux-headers-6.12.115+ps3.N`, metas `linux-image-ps3` and `linux-headers-ps3`;
- **debug:** release `6.12.115+ps3.N-debug<stamp>`, metas `linux-image-ps3-debug` and `linux-headers-ps3-debug`. The stamp (`YYYYMMDDHHMM`, UTC) is the date of the commit the version stands for (`tools/deb-version.sh`; a dirty tree uses the build time), so the same commit always gives the same release and every debug build installs next to the others.

**A kernel comes with its GPU driver.** ps3rsx is built for each kernel release after the kernel (CI starts it once the kernel is in testing), so for a while testing has a kernel without its module. The image metas depend on `ps3rsx-modules-<release>` (packaging patch 0003), so apt holds a kernel upgrade back until the matching module is published and installs the two together; and `ps3-update-kboot` lists kernels without their module after the others, so Petitboot never boots one first (ps3rsx's postinst and postrm rerun it). Before this, a console that upgraded in that window booted a kernel with no GPU driver and no desktop (2026-10-27).

Debian's flavours are `ps3` and `ps3-debug` (their names make the metas). A flavour's `localversion` in `defines.toml` replaces Debian's `-<flavour>` suffix of the release (`packages/patched/kernel/linux/packaging/0001-ps3-flavours.patch`, the stamp filled in by `tools/deb-prepare.sh`). Each image ships its kernel arguments as `/usr/lib/ps3/boot/<release>.args` (`packages/patched/kernel/linux/flavours/release.args`, `debug.args`). There is no initramfs (`ps3-no-initramfs` stands in for initramfs-tools).

`make ps3rsx-modules` builds the RSX driver for both kernels, natively against their headers packages: `ps3rsx-modules-<release>`, metas `ps3rsx-modules-ps3` (release) and `ps3rsx-modules-ps3-debug`.

**What is in which kernel (round 3, 2026-11-04).** The research drivers that let root reach the hypervisor and all memory (`CONFIG_PS3_LV1CALL`, `PS3_PHYSMEM`, `config/ps3-debug.config`) are modules of the debug kernel only; the release kernel has neither. `PS3_DISP_MANAGER` is off in both: it has a bus alias, so udev would load it at every boot. `tools/linux-config.sh` fails the configuration step when a fragment option didn't stick or when one of package.conf's `REQUIRE_SET` / `REQUIRE_UNSET` lists (the hardening options kept, the flash, storage-region and repository-write drivers and the isolated-SPU filesystems off, the research drivers per flavour) isn't met (`tools/linux-config-check.sh`, host test `packages/patched/kernel/linux/tests/config-check.sh`).

**The lockdep kernel.** `LINUX_VARIANT=lockdep make linux-deb` builds the debug flavour with `config/ps3-lockdep.config` on top (`CONFIG_PROVE_LOCKING`, the lock debugging options it selects; boot it with `slub_debug=FZPU`). It costs about 10 MB of RAM, is never the default and is never published; the build replaces `build/debs/linux`, so make it after the release kernels are published or from a copy, and run `make ps3rsx-modules` for it (the pairing rule). Its release name equals the plain debug build's of the same commit: don't install both.

**Source versions.** `package.conf`'s `SOURCE_SECURITY_SNAPSHOT` points `tools/deb-fetch.sh` at a debian-security snapshot for a point release the main archive doesn't have yet; its date goes into the server's list of pinned snapshots at the next deploy (`servers/walnut.nanobyte.dev/deploy.sh` reads it from package.conf), until then the fetch needs `http://snapshot.debian.org` as the snapshot URL. 6.12 is an LTS series supported by kernel.org until December 2028 (Debian's trixie follows it).

Before installing a new kernel, `make netboot-deb FLAVOUR=release|debug ROOT=nfs|usb` boots it from Petitboot without touching the disk, with the arguments its package ships.

**The boot menu.** `ps3-boot` writes `/etc/kboot.conf` from the kernel hooks (`ps3-update-kboot`). The default is the newest kernel, unless `/etc/default/ps3-boot` sets:

- `PS3_DEFAULT_FLAVOUR`: `release` is the newest kernel without a `-debug` suffix, `debug` the newest `-debug*` one (the old names `ps3` and `ps3-release` still mean debug and release);
- or `PS3_DEFAULT`: a release, which wins while it is installed.

The image sets `PS3_DEFAULT_FLAVOUR=release`. `PS3_UNDERSCAN=1` adds `ps3fb.fullscreen=0` to every kernel's and `/etc/kboot.d` entry, for a TV that crops the picture's edges: the console keeps ps3fb's inset instead of the full frame ([DRIVER.md](DRIVER.md) "Video modes"); unset or 0 is the full frame. `PS3_SPE_SHARED=0` adds `spu_base.enum_shared=0` to every entry, the 7th SPE's off switch ([SPU.md](SPU.md#the-7th-spe)); unset or 1 leaves each kernel's own args. `<release>-safe` (the default release's label) is the default kernel's entry again with ps3-boot's `/usr/share/ps3-boot/safe.args` at its end (conservative settings, today `spu_base.enum_shared=0`), the entry to pick after a failed boot; `ps3-hdd1-boot` writes it on dev_hdd1 as `walnut-safe`, with `walnut`'s kernel and initramfs, and the installers write it from the start (`stamp.py`: `walnut-safe`; `walnut-install usb`: `walnut-usb-safe`). The labels differ per menu because Petitboot keys its remembered entry on the label alone. `safe.args` words are limited to letters, digits and `_ . , : = / + -`; every writer leaves out any other word. The video mode itself is never written: it stays Petitboot's. Entries that aren't a kernel's (the SSD root's, [GAMEOS-HDD.md](GAMEOS-HDD.md) "Phase B") go in `/etc/kboot.d/*.conf`; `ps3-update-kboot` (0.498 on) appends them as written, leaving out one whose label is taken or whose image or `initrd=` is missing. The SSD root's initramfs is our own (`make initrd-ssd`), not initramfs-tools: kernels still boot without one, and only that entry passes `initrd=`.

**Caveat (2026-10-18, from the installed Petitboot's code, [GAMEOS-HDD.md](GAMEOS-HDD.md) "Petitboot's behaviour"):** this Petitboot ignores `default=`, `timeout` and `delay` in kboot.conf. Its default is the entry whose label matches the last one booted by hand (a hash kept in its OS-area settings), and its timeout comes from `ps3-bl-option`. The entry order still matters for the list. To be confirmed at the TV.

## The boot splash

Walnut Linux's splash is Plymouth with our theme, made to show early from the USB disk and to stay up until X draws (2026-10-16).

- **Plymouth.** `packages/patched/desktop/plymouth/` is Debian's `plymouth` 26.134.222-1 plus one patch, `0001-script-no-console-viewer.patch`. The script plugin's first full redraw called `ply_console_viewer_hide(NULL)` on a display without a console viewer, which is what you get without text rendering (no label plugin) or with `plymouth.prefer-fbcon`: the daemon died with SIGSEGV as the theme started. With the patch the theme needs no text rendering, so `plymouth-label` isn't installed. With it, loading Pango, Cairo and fonts took 10 to 11 s at boot from the USB disk.
- **The theme.** `ps3-splash` needs our Plymouth (`>= 26.134.222-1+ps3`) and provides the `walnut` script theme: the logo, a progress bar from small images, the walnut rotated live as it rolls.
  - Its preinst diverts Plymouth's DRM renderer (`renderers/drm.so`). That renderer can't drive ps3rsx at boot ("Could not initialize heads") and cost seconds of failed attempts before the framebuffer fallback (ps3fb). The diversion of `label-pango.so` that 0.180 made is removed on upgrade.
  - The postinst sets the theme and `DeviceTimeout=1` in `plymouthd.conf`. With udev, Plymouth waits 8 s for a DRM device before it takes the framebuffer. `plymouth.ignore-udev` instead showed nothing, since without udev it hands the framebuffer renderer the DRM device path.
  - Two drop-ins: `plymouth-start` runs with `XKB_CONFIG_ROOT=/nonexistent` (Plymouth compiled an XKB keymap for typed input, 3 s from the busy disk, and nothing types at boot), and `plymouth-quit` runs `plymouth quit --retain-splash`.
- **From the splash to the desktop.** The autologin getty on tty1 (`ps3-desktop`'s generator) has `TTYReset=no`, `TTYVHangup=no` and `TTYVTDisallocate=no`, so it leaves tty1 in graphics mode with the splash on it. (The reset switched back to text and showed the login for the seconds X takes to start.) The login shell switches tty1 back to text whenever no X runs on it. `ps3-session` puts the splash's last frame on X's root window (`ps3-splash` renders it, padded so `hsetroot -center` lands the logo where Plymouth drew it) and drops it once the desktop draws, freeing its 8 MB pixmap.
- **Which kernels.** Only kernels whose arguments contain `splash` show it: the release kernel (`packages/patched/kernel/linux/flavours/release.args`: `quiet splash`), not the debug one.
- **Debugging without text on tty1:** put `plymouth.debug=file:/var/log/plymouth-debug.log plymouth.debug=stream:/dev/null` on the kernel line. `file:` alone still printed the debug text on tty1; the second option sends the stream to `/dev/null`. For a test boot, append both to the one line of `/usr/lib/ps3/boot/<release>.args` and run `sudo ps3-update-kboot`. The file belongs to the kernel package, so the next upgrade of that package drops the change again.
- **pnmixer.** `packages/patched/desktop/pnmixer/` is Debian's `pnmixer` 0.7.2-3 (the tray's volume applet; upstream has been quiet since 2018) plus `0001-audio-don-t-crash-on-a-volume-change-without-a-sound.patch`. When it hooks no sound card it runs on with a NULL card, and a slider move, a scroll on the icon or a hotkey read the volume from it: SIGSEGV, and the tray had no volume icon on the first nightly. The three setters read the volume through `audio_get_volume`, which gives 0 without a card.

## Walnut Games' catalog and pages

`walnut-games` carries two things made on the host before its source package (`make walnut-games-src` runs
both; `package.conf` `COPY_IN` takes them in): `build/gamedb/catalog.tar` (`make gamedb-catalog`: catalog.json,
thumbnails, the gallery's screenshots) and `build/gamedb/app-pages.tar` (`make gamedb-app-pages`,
`tools/gamedb/pack-app-pages.py`), the site's pages for the app's Details view, made by
`tools/gamedb/build.sh --app`. Hugo runs in that host step, on a developer's PC or the CI runner (build.sh
downloads its pinned release and checks it), never in the PS3 build chroot, which has none. A picture the
catalog already has (every full-size screenshot and thumbnail, same path and bytes) goes into the pages'
tarball as a relative symlink to the catalog's copy, so the package holds each one once: the pages add
3.3 MB unpacked (2.1 MB of HTML, 0.9 MB of 352x198 screenshots, 2026-10-28), unpacked to
`/usr/share/walnut-games/pages/`. Its `VERSION_PATHS` name what the pages are made from (`website/gamedb`,
a game's technical.md, guides, investigations and benchmark folder, the engines, the research pages,
build.sh and the Hugo pin), so a change to the site makes a new walnut-games. walnut-games Recommends
`python3-tkinterweb` (and through it `tk-html3`), which shows the pages; without it Details opens the website.

## walnut-rate's harness

`walnut-rate` (played sessions for anyone, docs/games/SUITE.md "Played sessions") carries the session harness
as our own runs use it, never a copy kept in the repository: `make walnut-rate-src` first runs `make
walnut-rate-bench`, which packs the same tree `make bench-push` sends to the PS3 without `analysis/` and
`tests/` (`bench/harness`, `bench/lib`, each game's benchmark recipe, `analysis.toml`, `lib/` and `assets/`, its
played test and the `data.txt` that `tools/gamedb/build-info.py bench-data` makes from the build.toml files) into
`build/walnut-rate/bench.tar` (root-owned, sorted, dated by the last commit), and `COPY_IN` takes it and
`tools/gamedb/evidence.py` (the export's scrub) and `tools/gamedb/submission_check.py` (the pull request's check, run on
the folder before it leaves) in; debian/rules unpacks them into `/usr/lib/walnut-rate/`. Its
`VERSION_PATHS` name those sources, so a harness fix or a new game's test makes a new walnut-rate. It needs
ps3-gpu-tools with ps3-bench.sh's `BENCH_ROOT_HELPER` mode (Depends with a version), and installs
`/etc/sudoers.d/walnut-rate` (group sudo, no password, the helper's path only; `visudo -cf` at build and in
postinst), as walnut-games does for its helper.

## No game metapackages

There are none since 2026-10-28 (the user): no game is mandatory, a fresh image ships none (Walnut Games
and `ps3-games-integration` only), and players install games from Walnut Games. The `ps3-games` source
builds one binary, `ps3-games-integration`: our launchers (each one out of the menu until its game is
installed, `TryExec`), the games' config files, the diversions of their own menu entries and the
migrate-home list, from each bundle's `desktop/` (gamedb/README.md). `ps3-games` and `ps3-games-free` (the
same source) and `ps3-games-licensed` (`packages/licensed/`, the licensed suite) are built no more. Their
published versions stay in the repositories like everything we publish, and `ps3-games-licensed` stays a
licensed name (`tools/licensed.py` GENERIC).

Why: they installed the whole suite, hundreds of MB, wanted or not, and apt marked every game they pulled in
as automatic, so removing a metapackage left every game to the next `apt autoremove` (it nearly happened on
the PS3).

A console that has one keeps it: apt never removes a package by itself. Its `Depends: ps3-games-integration
(= its own version)` makes `apt upgrade` keep the new ps3-games-integration back until the metapackage goes
(`apt full-upgrade`, or `apt remove ps3-games-free`). ps3-games-integration declares no `Breaks` on it: that
exact-version `Depends` already settles it. Before it goes, its games must be marked manual, which
`walnut-games-helper adopt` does: every installed package of a catalog game (packages and data_setup names)
and every dependency of an old metapackage still installed (drafts and licensed data the catalog doesn't
list, and ps3-games-integration), when apt has it automatic. Walnut Games runs it at every start (`sudo -n`,
failures ignored; with nothing automatic it changes nothing). So: `apt upgrade`, open Walnut Games once (or
`sudo /usr/lib/ps3/sbin/walnut-games-helper adopt`), then remove the metapackage; `apt-get -s autoremove`
lists no game after that. Removing a game in Walnut Games still takes an old metapackage along, its other
dependencies marked manual first.

## Game data

Licensed data is packaged apart from the engines, and free packages never depend on it.

End users get their data from their own copy: Walnut Games (or `walnut-data import`) makes it into a
package on the console ("Data built on the console" below; the app side is in docs/GAMEDB.md). The
licensed data packages below are for our own machines.

### The rule: free packages never depend on licensed ones

Every free package (the engines, `ps3-games-integration`, `ps3-desktop`, ...) must be installable and distributable on its own. None of them has a `Depends` or `Recommends` on a licensed package (`tools/licensed.py names`, or one with a Section `non-free/*` or `local/*`); `Suggests` is fine. The user puts the data in the game directory (each game's docs say where and how to get it).

Our own machines get the data from the licensed suite one package at a time (`sudo apt install classicube-data`), or through Walnut Games' "Install from Walnut licensed" (a game's `[data_setup] present_any`). Personal use only. A new licensed data package gets a `[[licensed]]` entry in its game's `build.toml`. The metapackage `ps3-games-licensed`, which used to pull all of them in, is retired ([No game metapackages](#no-game-metapackages)).

### The licensed data packages

Each is declared by a `[[licensed]]` entry in its game's `build.toml` (gamedb/README.md); what it holds,
where its files come from and their licences are on the game's technical page.

<!-- gamedb:licensed-table -->
| Package | Game | Built by | Edition |
|---|---|---|---|
| `sauerbraten-nonfree-data` | [BananaBread](../gamedb/games/bananabread/) | `games/bananabread/licensed/sauerbraten-nonfree-data/` | full (2020_12_29) |
| `classicube-data` | [ClassiCube](../gamedb/games/classicube/) | `games/classicube/licensed/classicube-data/` | full |
| `roller-coaster-tycoon2-data` | [OpenRCT2](../gamedb/games/openrct2/) | game-data-packager, from the owner's copy (`make licensed-data`) | full |
| `rct2-data` | [OpenRCT2](../gamedb/games/openrct2/) | retired: its published versions stay, built no more | full |
| `tyrian-data` | [OpenTyrian](../gamedb/games/opentyrian/) | `games/opentyrian/licensed/tyrian-data/` | full (2.1) |
| `quake-shareware` | [QuakeSpasm](../gamedb/games/quakespasm/) | game-data-packager (`make game-data`) | shareware |
| `sauerbraten-data` | [Sauerbraten](../gamedb/games/sauerbraten/) | `games/sauerbraten/licensed/sauerbraten-data/` | full (2020_12_29) |
| `quake2-demo-data` | [Yamagi Quake II](../gamedb/games/yquake2/) | game-data-packager (`make game-data`) | demo |
<!-- /gamedb:licensed-table -->

A licensed package is built on our own PC, never by CI, and goes to the licensed suite only
(`make publish`), kept forever. Free packages only `Suggests` it (the rule above), and a package that
replaces data a free package used to bundle carries the `Breaks`/`Replaces` for that upgrade.

**What it holds.** Every new build carries the control fields the console's import writes ("Data built on
the console" below): `X-Walnut-Edition` (the Edition column: `[data_setup] editions`, else the
`[[licensed]]` entry's `edition`) and, when known, `X-Walnut-Release` (the entry's `release` for our own
source and script builds; for game-data-packager's, the release the import's manifest names for the files
it packed: `106` for Quake's shareware pak0, `demo`, `cd`). Source packages say them in `debian/control`'s
binary stanza as `XB-X-Walnut-Edition`/`XB-X-Walnut-Release` (dpkg-gencontrol strips the `XB-` and the
binary gets `X-Walnut-*`; checked with dpkg 1.23), `tyrian-data.sh` writes what `tools/gamedb/build-info.py
fields` prints, and `tools/game-data.sh` stamps gdp's deb afterwards (`tools/gamedb/stamp-data-deb.py`: only
the control member rewritten, the data member's bytes kept, the same input giving the same file). Versions
published before 2026-10-27 have no fields and are never rebuilt; the session harness then takes gamedb's
edition (docs/GAMEDB.md).

**Names.** Where game-data-packager makes a package, our licensed build uses its name and files:
`roller-coaster-tycoon2-data` (gdp from the owner's CD) replaces our own `rct2-data` from 2026-10-27.
`rct2-data`'s published versions stay (`builder = "retired"`), so licensed.py, the leak checks and
`check --since` still know the name, and the console counts either as the game's data (`present_any`);
`tools/play-pc.sh` mounts whichever deb it finds (build.toml `data` lists both).

### Built by game-data-packager

**Our game-data-packager.** `packages/patched/tools/game-data-packager/` is Debian's `game-data-packager` 89 from contrib (`89+ps3.N`; `NATIVE_PROFILES=pkg.game-data-packager.nowrappers` builds only `game-data-packager` and `game-data-packager-runtime`, not the quake/quake2/quake3 wrappers). Walnut Games imports the player's game data with it (PLAN 5.10): `--progress-fd FD` writes `step`, `file`, `generated` and one `error <kind>` line (`not-found`, `unknown-version`, `needs-download`, `no-space`, `failed`) to FD, `--no-launchers` keeps the Doom family's `.desktop` files and icons out (our launchers do that), the unpackers (innoextract, unshield, cabextract, 7zip, lhasa, unzip) are Recommends, and two early releases gdp marks unsuitable are accepted as the last alternative of the same file (0006): Doom II 1.666 (`doom2.wad?1.666`) and Heretic 1.0 (`heretic.wad?1.0`, episodes 1-3), since players with the original boxes have them and dsda-doom plays both (tested on the PS3, 2026-10-27). Hexen 1.0 stays refused: dsda-hexen says "The Hexen v1.0 IWAD is not supported", and gdp has no patching path to 1.1. `transport-tycoon-deluxe-music-fm` (0007) packages Transport Tycoon Deluxe's FM synthesizer music (`fm/9_tt*.fm`, Standard MIDI like the General MIDI `gm_tt*.gm` that `-music` takes and OpenTTD's `orig_win.obm` lists by MD5) into `baseset/fm/` with its own OpenTTD music set, `orig_win_fm.obm` (`original_windows_fm`), which gdp's new `ttd` plugin writes from the files' checksums; `generated_files()` gives its bytes, and `gdp-manifest.py` records them like a game file, so the helper checks the set file too. For the player's ScummVM games ([engines/scummvm](../gamedb/engines/scummvm/technical.md)): the Spanish VGA floppy release of The Secret of Monkey Island (0016, `secret-of-monkey-island-floppy-es-data`) and the Spanish EGA release of Loom (0017, `loom-ega-es-data`), from the owner's copies' sizes and checksums, and `--no-launchers` for the ScummVM games too (part of 0004: no `.desktop` link into game-data-packager-runtime, no icon, no Recommends on the runtime; the import refuses a link the manifest doesn't list). `make gdp-index` and `make gdp-manifest` read our gdp, not Debian's: the deb `make game-data-packager-deb` built, installed over Debian's in a throwaway games builder container. `make game-data` (the licensed suite's data) stays on Debian's own copy in `Dockerfile.games`, so its published files keep their versions.

`make game-data` (`tools/game-data.sh`, in the games builder with game-data-packager 89 from contrib, lhasa, unshield and innoextract) makes every `build.toml` `[[licensed]]` with `builder = "game-data-packager:<game>"` (`tools/gamedb/build-info.py game-data`) into `build/debs/game-data` (`build/debs/quake-data` before 2026-10-26, as `make quake-data`); the archives it downloads are kept in `build/downloads/game-data`. One with `input = true` is made from the owner's copy only: `make licensed-data PKG=roller-coaster-tycoon2-data INPUT=<the CD image, a folder or an installer>` mounts INPUT into the builder (an `.iso` unpacked with 7z into `build/tmp/licensed-input` first, removed afterwards) and writes `build/debs/<pkg>`; `make game-data` only takes its published file. Each file made is stamped with its `X-Walnut-*` fields. Deploys, images and `make publish` take the debs like any build.

game-data-packager's output isn't reproducible (the files' dates are the build time), and the kept suites never take a different file under a published version. So once a version is published, `make game-data` downloads that file from the licensed suite instead of making it again (with the suite's login from `apt-repo/licensed-auth.sh`, checked against the suite's SHA256). `REGEN=1` makes it anyway and refuses when the version it gets is already published. A new file only goes out under a new version (a newer game-data-packager).

### Data built on the console

A plain import (no `-p`) makes the game's base, its `required` packages (the user, 2026-10-28), and the
free-space check counts only those, plus what an installer or archive unpacks to (gdp unpacks it whole, whichever
packages were asked for): the sizes its listing adds up to, at least its own size (GOG's Quake Enhanced, 607 MB,
unpacks to 1137 MB; counted as its own size, Dimension of the Machine's import ran out of space inside gdp). The `optional` packages
(expansions, music) are add-ons: after the base, `walnut-data` prints `addon available PKG` for those the same source
holds (found by base name and size against the manifest: a folder is walked, a zip read, an installer listed with
`innoextract --list`, a BIN/CUE with audio tracks offers the music), and the app's "Also add: NAME" buttons run
`walnut-data import -p PKG <game> <same source>`.

`walnut-data import <game> <source>` (walnut-games, PLAN 5.10) makes the player's own data into packages
on the PS3 itself: our game-data-packager runs as the player and writes a deb, and only its file tree goes
to root, as `dpkg-deb --fsys-tarfile X.deb | sudo -n walnut-games-helper import-data <game> <pkg>`. The
helper builds the package again from scratch: the files that match the packaged manifest
(`tools/gamedb/gdp-manifest.json`, gamedb/README.md) and nothing else, its own `DEBIAN/control` and
`doc/copyright`, no maintainer scripts, `dpkg-deb --root-owner-group -Znone`.

- **Version.** gdp's own (`89`, or the package's `<version>+89`), as the manifest has it. These debs are
  exempt from the `+ps3.N` rule: they are not ours, never published, and must compare equal to the same
  package someone made with Debian's gdp. `Section: local/games`, so every licensed guard knows them.
- **Fields.** `X-Walnut-Edition` (`[data_setup] editions`: shareware, demo, full, expansion, music, remaster) and,
  when gdp names the versions of the files it accepts, `X-Walnut-Release` (the names of the versions the
  required files matched, `+`-joined: `1.9ud`, `cd`). Conflicts/Replaces only the manifest's same-game ones.
  Our licensed builds write the same two fields ("What it holds" above).
- **Checksums.** The manifest holds the strongest checksum game-data-packager has for each file: sha256
  where it has one, else sha1 or md5 (it has only md5 or sha1 for some of the old files). The helper
  accepts exactly that checksum; md5 and sha1 are weak against a crafted collision, which is acceptable
  here: the files come from the player's own copy on a single-player console, and the helper still
  admits only the listed paths and sizes, as regular files.
- **Music has no checksums.** CD audio ripped with cdparanoia or encoded from a BIN/CUE is different on
  every copy and every encoder, so the music packages (`quake-music`, `quake2-music`: the manifest's
  `tracks` entry) are checked more weakly: each track must be one of the manifest's exact paths (gdp's
  rip layout, `usr/share/games/quake/id1/music/track02.ogg` .. `track11.ogg`, always in a `music/`
  directory under `/usr/share/games/<game>`), at most 64 MB, and an Ogg Vorbis stream (first page `OggS`,
  beginning of stream, Vorbis identification header); all of them must be there. What the audio holds
  is not checked: root installs bounded, player-chosen bytes as 0644 files that only the game's Vorbis
  decoder reads. Free space for tracks is checked one by one from the stream's sizes.
- **Links.** gdp's own symlinks are the manifest's `symlinks` (`{path: relative target}`, placed as gdp's
  build places them): Quake III's `quake3-data` links its pk3s into `/usr/lib/quake3/base/baseq3/`, where
  ioquake3 also has its native game code, and Team Arena's into `/usr/lib/quake3/ta/`. The helper takes a
  link member only at a listed path with exactly the listed target, wants all of them, and makes them
  itself after every file is written. When the manifest is read, each target must be relative and resolve
  under `usr/`, and no file, track or other link may sit under a link's path, so nothing is ever written
  through one. A versioned Conflicts/Replaces (Team Arena's `quake3-data (<< 77~)`, about older gdp
  builds) is left out of the manifest: written without its version it would remove `quake3-data`.
- **Lifetime.** Installed with `apt-get install ./X.deb`, so manually installed: autoremove leaves it. A
  newer gdp never rebuilds it; importing again (`--reinstall`) does. `walnut-data remove <game>` removes it.

Sources `walnut-data` takes: a folder, an installer or archive, a mounted disc, the drive (`/dev/sr0`), an
`.iso`/`.img` (loop-mounted by udisks), and a **BIN/CUE** (the `.cue`, or the `.bin` next to it). gdp reads
no BIN/CUE, so walnut-data does it in pure Python: it parses the cue sheet (BINARY/MOTOROLA files, one or
several; MODE1/2352, MODE2/2352, MODE1/2048, MODE2/2336 and AUDIO tracks), writes the first data track's
2048-byte sectors to an ISO in `~/.cache/walnut-data/disc/` (opened like any ISO, removed after) and, when
a music package is asked for, streams the audio tracks as WAV into `oggenc` (vorbis-tools, its default
quality like gdp's own rips) laid out as gdp looks for ripped tracks (`id1/music/track02.ogg`,
`baseq2/music/02.ogg`), a folder gdp then gets as one more source. No bchunk: it isn't needed for a
few hundred lines of parsing and the WAV must stream into oggenc anyway. With the disc in the drive and
a music package asked for, walnut-data reads the disc's table of contents and, when it has audio tracks,
passes `/dev/sr0` to gdp, which rips with cdparanoia and oggenc (the player opens the drive through
logind's ACL). walnut-games Recommends vorbis-tools and cdparanoia.

**MDF/MDS** (Alcohol 120%: the `.mds`, or the `.mdf` with its `.mds` next to it) go the same way. What
walnut-data reads of the descriptor: version 1.x only (signature `MEDIA DESCRIPTOR`, then 1); every
session's track blocks (80 bytes each, points 1-99; the lead-in entries A0-A2 skipped); a track's mode
from its low four bits (9 audio, A mode 1, B and C mode 2 form 1), its sector size (2048, 2336, 2352, or
2448: 2352 bytes plus 96 of interleaved P-W subchannel, the usual "raw + subchannel" MDF), its start
offset in the `.mdf` (an MDF holds no pregaps) and its length from the extra block (a DVD's runs to the
file's end); the image file from the footer (`*.mdf`: the descriptor's own name). Refused, each with
its reason: version 2 descriptors, images split over several files (`.md0`, `.md1`), mode 2 form 2 and
unknown modes, other sector sizes. The first data track's 2048-byte user data becomes an ISO in the cache
as for a BIN/CUE (the subchannel bytes dropped, audio tracks encoded for a music package); a data track
of 2048-byte sectors at offset 0 is loop-mounted as it is, without a copy. An `.mdf` without its `.mds`
is sniffed: an ISO 9660 volume at sector 16 is a plain image, raw sectors (the sync pattern at the start
of sectors 0 and 1 says 2352 or 2448; mode 1 or 2 from the header) are one data track to the file's end,
cut at the volume's size; anything else asks for the `.mds`. The app lists `*.mdf` as disc images.
Checked on a real CD: Quake III Arena's ISO written as a 2448-byte MDF/MDS on the PC and extracted
again gave the ISO 9660 volume byte for byte.

A Quake CD needs our gdp's patch 0008: lhasa (Debian's `lha`) lists an MS-DOS archive's names in lower
case and extracts only exact matches, so the CD's `resource.1` gave neither pak to gdp, which asks for
`ID1/PAK0.PAK`; gdp now asks for each name in lower case too.

The helper's actions: `install`, `remove` and `status ID` (catalog games), `import-data ID PKG` (the
stream checked against the manifest, refused while a game runs, apt's simulation must install only PKG
and remove at most a manifest Conflicts/Replaces package), `remove-data ID` (the game's data packages:
its `[data_setup]` ones and its `data`/`[[licensed]]` names, simulated first) and `install-repo-data ID`
(the first of those the apt sources have, from the signed suite, the licensed-Section lock waived for
exactly those names). One flock (`/run/walnut-games/lock`) covers every action; a second is refused as
busy. sudo's `use_pty` (on by default since sudo 1.9.14) passes the binary stream intact (checked with
sudo 1.9.17, with and without a terminal), so the sudoers rule stays one line.

### Built from a source package or a script

A licensed source package lives in its game's bundle, `gamedb/games/<id>/licensed/<pkg>/` (licensed by its place: text only, never public); its `debian/control` gives the binary its `XB-X-Walnut-Edition` and `XB-X-Walnut-Release`, the same as build.toml (`check.py`). Its tarball is made by its `orig.mk` or the builder script there (the upstream archive downloaded once and checked, the listed files with a fixed owner and mtime, `gzip -n`), so the same files give the same deb for a given commit; `make <pkg>-src` and `make <pkg>-deb` (indep builder) build it. A builder script without a `package.conf` (`builder = "script"`) makes the deb itself from the owner's own copy. As with game-data-packager's output, once a version is published, never build it again under that version: take the published file.

## The old image scripts

`ps3-system` and `ps3-desktop` took over the files `system/image/customize.sh` and `image/desktop-setup.sh` used to write. Their preinsts once archived each legacy file that no package owned; that migration is removed, since every install starts from the 0.1.0 image or later. `ps3-migrate-home` still deletes home-directory copies identical to the packaged defaults and moves the rest to `~/.local/share/ps3-legacy/`.

## History

- 2026-10-16: the Debian-source-package pipeline replaced the old kernel.org tarball one; the repository got its `ps3` and `ps3-dev` suites; deploys got `KERNELS=1` after df50edd.
- 2026-10-17: `ps3-licensed` split off; [ClassiCube](../gamedb/games/classicube/)'s data split from the engine (`+ps3.366`).
- 2026-10-18: this Petitboot found to ignore `default=` in kboot.conf; the installed boot menu logic is in [GAMEOS-HDD.md](GAMEOS-HDD.md).
- 2026-10-21: walnut.nanobyte.dev's suites, built and published by GitHub Actions (docs/release/ALPHA.md M6).
- 2026-10-26: the LAN repository on tibi-server retired and deleted (its `make repo-snapshot` image snapshots and the `deps` component with it); licensed packages go to walnut.nanobyte.dev's `licensed` suite, `make deploy` serves `build/debs` itself. The tree reorganized: packages under `packages/` by kind (docs/LAYOUT.md).

Older versions and the dated history: [archive/PACKAGING.md](archive/PACKAGING.md), [archive/PLAN.md](archive/PLAN.md) ("Base and toolchain", "Build setup", "Earlier status (2026-10-16)").

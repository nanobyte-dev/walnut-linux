#!/usr/bin/env python3
"""gprefetch_fakecache.py: a made-up page cache for gprefetch-check.py.

The checks ask what ps3-game-prefetch does with residency (which ranges it lists, which pages it reads), not
whether the kernel keeps pages. The host's cache is never read here, so a busy desktop (memory pressure evicting
pages a check just read, an indexer or another process reading or holding them) cannot change an answer.
FakeCache stands in for the one place the program reads residency, mincore (Mapped.vec), and learns from what the
program itself reads (os.preadv). Seeded with pages a fake game is declared to have read, it also stands in for
the game's own reads, which no check can see.

As a script it runs the program under the fake, for the end-to-end checks that need a process of their own:
    gprefetch_fakecache.py SEED.json LOG ARGV...   (the program's own arguments, as ps3-game-prefetch takes them)
SEED.json: {"DEV:INO": [[first page, count], ...]} resident at the start. LOG gets one line "DEV INO first count" for
every read the program does."""
import json
import os
import sys
from pathlib import Path

LIBEXEC = Path(__file__).resolve().parent.parent / "files" / "libexec"


class FakeCache:
    def __init__(self, gp, seed=None, log=None):
        self.gp, self.log = gp, log
        self.pages = {}   # (st_dev, st_ino) -> set of resident page numbers
        for k, runs in (seed or {}).items():
            dev, ino = map(int, k.split(":"))
            for first, n in runs:
                self.add((dev, ino), first, n)
        self.saved = None

    @staticmethod
    def key(st):
        return (st.st_dev, st.st_ino)

    def add(self, key, first, n):
        self.pages.setdefault(key, set()).update(range(first, first + n))

    def __enter__(self):
        gp, fake = self.gp, self
        real_preadv, real_init = os.preadv, gp.Mapped.__init__
        real_vec = gp.Mapped.vec
        page = gp.PAGE

        def init(m, path):
            real_init(m, path)
            m.cache_key = fake.key(m.st)

        def vec(m, start=0, n=None):
            n = m.pages - start if n is None else min(n, m.pages - start)
            if n <= 0:
                return b""
            have = fake.pages.get(m.cache_key, ())
            return bytes(1 if start + i in have else 0 for i in range(n))

        def preadv(fd, bufs, offset, *a):
            got = real_preadv(fd, bufs, offset, *a)
            if got > 0:
                first = offset // page
                n = (offset + got - 1) // page - first + 1
                key = fake.key(os.fstat(fd))
                fake.add(key, first, n)
                if fake.log:
                    with open(fake.log, "a") as f:
                        f.write("%d %d %d %d\n" % (key[0], key[1], first, n))
            return got
        self.saved = (real_vec, real_preadv, real_init)
        gp.Mapped.vec, os.preadv, gp.Mapped.__init__ = vec, preadv, init
        return self

    def __exit__(self, *exc):
        self.gp.Mapped.vec, os.preadv, self.gp.Mapped.__init__ = self.saved


def read_log(log):
    """{(dev, ino): set of pages} the program read, from a LOG"""
    out = {}
    if os.path.exists(log):
        for line in open(log):
            dev, ino, first, n = map(int, line.split())
            out.setdefault((dev, ino), set()).update(range(first, first + n))
    return out


def main(argv):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(LIBEXEC))
    import ps3_game_prefetch as gp
    with open(argv[1]) as f:
        seed = json.load(f)
    FakeCache(gp, seed, argv[2]).__enter__()
    sys.exit(gp.main(["ps3-game-prefetch"] + argv[3:]))


if __name__ == "__main__":
    main(sys.argv)

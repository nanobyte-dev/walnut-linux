#!/usr/bin/env python3
"""test_version_floor.py: every package's computed version number is at or above its published one.

Published versions can't be read without the network (the apt suites are on walnut.nanobyte.dev; the old local
aptly pool is retired; build/debs holds only ephemeral local builds). So tools/version-floor.txt records, per
package, the N it had when last raised ("name N"), and this test runs tools/deb-version.sh for each and fails
when the computed N is lower. It runs in CI (free packages: a licensed package whose directory this clone doesn't
have is skipped) and locally (every package; the licensed ones need walnut-private for their rule).
A version computed from a history that lost commits (a rewritten main, a shallow clone, a squashed export) or a
rule that counts differently is what it catches.

  test_version_floor.py            the test (python3 -I tools/test_version_floor.py)
  test_version_floor.py --update   raise the table to the current numbers (never lowers an entry, adds new packages)
"""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLE = ROOT / "tools" / "version-floor.txt"


def read_table():
    out = {}
    for ln in TABLE.read_text().splitlines():
        ln = ln.split("#", 1)[0].strip()
        if ln:
            name, n = ln.split()
            out[name] = int(n)
    return out


def package_dirs():
    p = subprocess.run([str(ROOT / "tools" / "pkg-dir.sh"), "--all"], cwd=ROOT, capture_output=True, text=True, check=True)
    return {Path(d).name: d for d in p.stdout.split()}


def computed(pkg):
    # the official number (a clean build outside CI would say N~local): what the floor table records
    env = dict(os.environ, WALNUT_OFFICIAL_VERSION="1")
    p = subprocess.run([str(ROOT / "tools" / "deb-version.sh"), pkg], cwd=ROOT, capture_output=True, text=True, env=env)
    if p.returncode:
        raise RuntimeError("deb-version.sh %s: %s" % (pkg, p.stderr.strip()))
    m = re.match(r"(\d+)", p.stdout.split("\n", 1)[0])
    return int(m.group(1))   # a dirty tree's "N+1~dev..." counts as N+1: still no lower


def shallow():
    return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--is-shallow-repository"], capture_output=True,
                          text=True).stdout.strip() == "true"


class VersionFloor(unittest.TestCase):
    def test_not_below_published(self):
        self.assertFalse(shallow(), "a shallow clone: version numbers count the history (fetch-depth: 0)")
        dirs, low, checked = package_dirs(), [], 0
        for name, floor in sorted(read_table().items()):
            if name not in dirs:
                continue    # a licensed package in a clone without its directory, or a retired package
            checked += 1
            n = computed(name)
            if n < floor:
                low.append("%s: computes %d, below %d" % (name, n, floor))
        self.assertGreater(checked, 30, "too few packages checked: is the table or pkg-dir.sh broken?")
        self.assertEqual(low, [], "versions below the recorded floor:\n" + "\n".join(low))


def update():
    table, dirs = read_table(), package_dirs()
    for name in sorted(dirs):
        n = computed(name)
        if n > table.get(name, 0):
            table[name] = n
    head = [ln for ln in TABLE.read_text().splitlines() if ln.startswith("#")]
    TABLE.write_text("\n".join(head + ["%s %d" % (k, v) for k, v in sorted(table.items())]) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["--update"]:
        update()
    else:
        unittest.main()

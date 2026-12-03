#!/usr/bin/env python3
"""Upstream tag -> version name and Android version code, in ONE place (the workflow and the tests both use it).

Upstream tags are vX.Y.Z-N, or vX.Y.Z.W-N for a hotfix (UpdateCheck.TAG since 0.1.11).

  v0.1.11-1    ->  name 0.1.11,    code 1110001
  v0.1.11.1-1  ->  name 0.1.11.1,  code 1110101
  code = X*100,000,000 + Y*1,000,000 + Z*10,000 + W*100 + N        (W is 0 without a hotfix)

Every part must fit its slot (Y, Z, W and N below 100; X below 21, Android's limit being 2,100,000,000), or two
different tags could get the same code. Android only installs a code that is not lower than the installed one, so a
larger tag always gets a larger code.

Usage: version_code.py <tag>             prints "<name> <code>"
       version_code.py --max <tag> ...   prints the highest code among the tags that parse (0 if none)
Exit 2 for a tag that does not fit.
"""
import re
import sys

PATTERN = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?-(\d+)")


def parse(tag):
    m = PATTERN.fullmatch(tag)
    if not m:
        raise ValueError(f"'{tag}' does not look like vX.Y.Z-N or vX.Y.Z.W-N")
    major, minor, patch, build = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(5))
    hotfix = int(m.group(4)) if m.group(4) is not None else 0
    if major >= 21 or minor >= 100 or patch >= 100 or hotfix >= 100 or build >= 100:
        raise ValueError(f"'{tag}': the numbers must be below 100 (the first below 21), or two tags could share a version code")
    name = f"{major}.{minor}.{patch}" + (f".{hotfix}" if m.group(4) is not None else "")
    return name, major * 100000000 + minor * 1000000 + patch * 10000 + hotfix * 100 + build


def main(argv):
    if len(argv) >= 2 and argv[0] == "--max":
        best = 0
        for t in argv[1:]:
            try:
                best = max(best, parse(t)[1])
            except ValueError:
                pass
        print(best)
        return 0
    if len(argv) != 1:
        print(__doc__)
        return 2
    try:
        name, code = parse(argv[0])
    except ValueError as e:
        print(f"error: {e}")
        return 2
    print(name, code)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

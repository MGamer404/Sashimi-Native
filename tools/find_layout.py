#!/usr/bin/env python3
"""Where things are in an upstream checkout, because upstream moves them (0.2.3 moved the app, the version file, the scripts and
renamed the Java package). Everything that needs a path or the package name asks here instead of having it written in.

  find_layout.py --source upstream            prints NAME=value lines (for $GITHUB_ENV)
  from find_layout import layout              the same as a dict

Reads files only. Runs nothing from upstream.
"""
import argparse
import re
import sys
from pathlib import Path

DEFAULT_PACKAGE = "dev.nxnative.android"   # the package of every release before 0.2.3


def first(source, *candidates):
    """The first of these paths that exists under source (the last one when none does, so the error names it)"""
    for c in candidates:
        if (source / c).exists():
            return c
    return candidates[-1]


def layout(source):
    source = Path(source)
    app = first(source, "app/build.gradle", "android/app/build.gradle")[: -len("/build.gradle")]
    gradle = source / app / "build.gradle"
    text = gradle.read_text(encoding="utf-8", errors="replace") if gradle.is_file() else ""
    m = re.search(r"""\bnamespace\s*=?\s*['"]([A-Za-z0-9_.]+)['"]""", text)
    package = m.group(1) if m else DEFAULT_PACKAGE
    return {
        "SASHIMI_APP_DIR": app,
        "SASHIMI_VERSION_FILE": first(source, "VERSION", "peanuts/VERSION"),
        "SASHIMI_SCRIPTS": first(source, "scripts/ondevice-stage.sh", "peanuts/scripts/ondevice-stage.sh").rsplit("/", 1)[0],
        "SASHIMI_PKG": package,
        "SASHIMI_PKG_PATH": package.replace(".", "/"),
    }


def find_file(source, name, *folders):
    """A file of this name: in the folders where it has been, else anywhere in the checkout (a build folder is not looked in)"""
    source = Path(source)
    for f in folders:
        if (source / f / name).is_file():
            return source / f / name
    for p in source.rglob(name):
        if "build" not in p.relative_to(source).parts[:-1] and ".git" not in p.parts:
            return p
    return source / folders[0] / name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    a = ap.parse_args()
    for k, v in layout(a.source).items():
        print(f"{k}={v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

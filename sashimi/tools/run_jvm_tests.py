#!/usr/bin/env python3
"""Runs the Java tests that patches ship (patch.json "jvm_tests") against the PATCHED upstream source.

The tests compile and run upstream's own classes (FrameRateCaps, Profile ...), so this tool runs upstream code.
It therefore refuses to run anywhere but on a disposable CI machine (GITHUB_ACTIONS=true), unless --allow-local is given.

Usage: run_jvm_tests.py --source <patched upstream source> --variant <name>
Exit codes: 0 all passed (or nothing to run), 1 a test failed.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUB = "package dev.nxnative.android;\npublic final class BuildConfig { public static final String NX_PROFILES = \"\"; }\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--allow-local", action="store_true", help="run on this machine although it executes upstream code")
    a = ap.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true" and not a.allow_local:
        print("refusing: these tests execute upstream's code, so they run on the CI machine only (use --allow-local to override)")
        return 1
    if not (shutil.which("javac") and shutil.which("java")):
        print("no JDK found")
        return 1
    src = Path(a.source)
    variants = json.loads((ROOT / "variants.json").read_text(encoding="utf-8"))
    ids = next(v["patches"] for v in variants if v["name"] == a.variant)
    failed = ran = 0
    for pid in ids:
        patch = json.loads((ROOT / "patches" / pid / "patch.json").read_text(encoding="utf-8"))
        for t in patch.get("jvm_tests", []):
            ran += 1
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                (out / "BuildConfig.java").write_text(STUB, encoding="utf-8")
                srcs = [str(src / s) for s in t["sources"]] + [str(out / "BuildConfig.java"), str(ROOT / "patches" / pid / t["file"])]
                c = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(out), *srcs], capture_output=True, text=True)
                if c.returncode:
                    print(f"[{pid}] {t['class']}: DOES NOT COMPILE\n{c.stdout}{c.stderr}")
                    failed += 1
                    continue
                r = subprocess.run(["java", "-ea", "-cp", str(out), t["class"]], capture_output=True, text=True)
                if r.returncode or "ok" not in r.stdout:
                    print(f"[{pid}] {t['class']}: FAILED\n{r.stdout}{r.stderr}")
                    failed += 1
                else:
                    print(f"[{pid}] {t['class']}: passed")
    if not ran:
        print("no Java tests for this variant")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

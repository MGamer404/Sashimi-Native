#!/usr/bin/env python3
"""Checks a build of upstream's app that had our code plugged in (outside/sashimi.gradle), before the finished APK is
looked at (tools/verify_apk.py). It needs only the compiled Java classes and the merged manifest, so the daily check can
run it without building the whole app.

  * outside/tests/SashimiCheck.java (and each feature's test folder) asks the compiled classes what they DO
  * the merged manifest: the launch entry the shortcuts use, and the shortcut screen
  * one look at upstream's C source (the frame limiter is not Java): it must take any rate it is given

It runs upstream's code, so it refuses to run anywhere but on a disposable CI machine (GITHUB_ACTIONS=true), unless
--allow-local is given.

Usage: check_build.py --source <upstream> --variant <name> --version X.Y.Z --repo owner/name
Exit 0 all good, 1 a check failed.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from find_layout import find_file, layout   # noqa: E402  where upstream keeps things, and what its Java package is called
OUR_PACKAGE = "dev.peanuts.app"             # the package our own Java is written for (outside/sashimi.gradle gives it the app's real one)
ANDROID = "{http://schemas.android.com/apk/res/android}"

problems = []


def result(ok, what):
    print(("ok    " if ok else "FAIL  ") + what, flush=True)
    if not ok:
        problems.append(what)


def features_of(variant, report=None):
    variants = json.loads((ROOT / "variants.json").read_text(encoding="utf-8"))
    features = next(v["features"] for v in variants if v["name"] == variant)
    if report and Path(report).is_file():
        done = {e["patch"]: e["status"] for e in json.loads(Path(report).read_text(encoding="utf-8"))["patches"]}
        features = [f for f in features if done.get(f) != "upstream-has-it"]
    return features


def newest(app, pattern, what):
    hits = [p for p in app.glob(pattern)]
    if not hits:
        raise SystemExit(f"FAIL  {what} was not found under {app} ({pattern}): upstream's build is laid out differently now")
    return max(hits, key=lambda p: p.stat().st_mtime)


def check_manifest(path, features):
    root = ET.parse(path).getroot()
    result(root.get("package") == "dev.nxnative.android.sashimi", f"the app id is dev.nxnative.android.sashimi (found {root.get('package')})")
    shortcuts = [a for a in root.iter("action") if a.get(ANDROID + "name") == "android.intent.action.CREATE_SHORTCUT"]
    if "picker" not in features:
        return
    result(len(shortcuts) == 1, f"one screen answers 'create shortcut' (found {len(shortcuts)})")
    alias = [a for a in root.iter("activity-alias") if a.get(ANDROID + "name") == "dev.peanuts.launch.LaunchActivity"]
    result(bool(alias) and alias[0].get(ANDROID + "exported") == "true" and (alias[0].get(ANDROID + "targetActivity") or "").endswith(".FrontendLaunch"),
           "the launch entry the shortcuts start is still there, exported, and leads to FrontendLaunch")


def check_host(source):
    path = find_file(source, "hle_fpslock.c", "engine/host", "dm/host")
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    stores = re.search(r"\bnxhost_fps_limit_set\s*\(\s*int\s+(\w+)\s*\)\s*\{[^}]*?\batomic_store\s*\(\s*&g_fps_limit\s*,\s*"
                       r"(?:\1\s*>\s*0\s*\?\s*\1\s*:\s*0|\1)\s*\)", text)
    result(bool(stores), "the frame limiter still takes any rate it is given while the game runs (hle_fpslock.c)")
    reads = re.search(r"getenv\(\s*\"DM_FPS_LIMIT\"\s*\)[\s\S]{0,300}?\b(?:atoi|atol|strtol|strtoul)\s*\(", text)
    result(bool(reads), "the frame limiter still reads DM_FPS_LIMIT as a plain number at the start")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--report", help="what sashimi.gradle wrote about this build")
    ap.add_argument("--allow-local", action="store_true")
    a = ap.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true" and not a.allow_local:
        print("refusing: these checks execute upstream's code, so they run on the CI machine only (use --allow-local to override)")
        return 1
    source = Path(a.source)
    lay = layout(source)
    app = source / lay["SASHIMI_APP_DIR"]
    pkg = lay["SASHIMI_PKG"]
    features = features_of(a.variant, a.report)

    manifest = newest(app, "build/intermediates/merged_manifest*/release/**/AndroidManifest.xml", "the merged manifest")
    check_manifest(manifest, features)
    if "fps" in features:
        check_host(source)

    classes = newest(app, "build/intermediates/javac/release/**/classes", "the compiled classes")
    sdk = os.environ.get("ANDROID_SDK_ROOT") or os.environ.get("ANDROID_HOME") or ""
    compile_sdk = re.search(r"compileSdk\s*=?\s*(\d+)", (app / "build.gradle").read_text(encoding="utf-8"))
    android_jar = Path(sdk) / "platforms" / f"android-{compile_sdk.group(1) if compile_sdk else ''}" / "android.jar"
    if not android_jar.is_file():
        raise SystemExit(f"FAIL  {android_jar} is missing")
    with tempfile.TemporaryDirectory() as tmp:
        cp = os.pathsep.join([str(classes), str(android_jar)])
        tests = [ROOT / "outside" / "tests" / "SashimiCheck.java"]
        for f in features:   # only this variant's features: another feature's trouble must not stop it
            tests += sorted((ROOT / "outside" / "features" / f / "test").glob("*.java"))
        # our test files are written for OUR_PACKAGE: compile copies with the app's real one
        src, out = Path(tmp) / "src", Path(tmp) / "classes"
        src.mkdir(); out.mkdir()
        copies = []
        for t in tests:
            text = t.read_text(encoding="utf-8").replace(OUR_PACKAGE, pkg).replace(OUR_PACKAGE.replace(".", "/"), pkg.replace(".", "/"))
            (src / t.name).write_text(text, encoding="utf-8")
            copies.append(src / t.name)
        c = subprocess.run(["javac", "-encoding", "UTF-8", "-cp", cp, "-d", str(out), *map(str, copies)], capture_output=True, text=True)
        if c.returncode:
            result(False, "the test of the compiled app does not compile:\n" + c.stdout + c.stderr)
        else:
            r = subprocess.run(["java", "-ea", "-cp", os.pathsep.join([str(out), cp]), pkg + ".SashimiCheck",
                                ",".join(features), a.version, a.variant, a.repo], capture_output=True, text=True)
            print(r.stdout, end="")
            result(r.returncode == 0, "the compiled app does what each feature promises" + ("" if r.returncode == 0 else "\n" + r.stderr[-3000:]))

    print("\nBUILD CHECK FAILED" if problems else "\nBUILD CHECK OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for the patcher. Needs a copy of the upstream source: --upstream <dir>.

Only files are READ and COPIED from it; nothing from it is executed here (the Java tests of the fps patch run on the CI machine only)."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "sashimi_patch.py"
J = "android/app/src/main/java/dev/nxnative/android/"
EXTRA = ["dm/host/hle_fpslock.c", "android/app/build.gradle", "peanuts/scripts/ondevice-stage.sh"]
NEWFILE = J + "SashimiShortcutPicker.java"
FPS_FILES = [J + "FrameRateCaps.java", J + "Prefs.java", J + "Recommend.java"]
UPD_FILES = [J + "Updater.java", J + "UpdateCheck.java"]
PICK_FILES = ["android/app/src/main/AndroidManifest.xml"]
NODBG_FILES = ["android/app/build.gradle"]   # the like-the-release patch is in every variant
VARIANTS = {"standard": FPS_FILES + UPD_FILES + NODBG_FILES + PICK_FILES, "fps-only": FPS_FILES + UPD_FILES + NODBG_FILES, "shortcut-picker-only": UPD_FILES + NODBG_FILES + PICK_FILES}
fails = []


def check(name, cond, extra=""):
    print(("PASS  " if cond else "FAIL  ") + name + (("\n      " + extra.replace("\n", "\n      ")) if extra and not cond else ""))
    if not cond:
        fails.append(name)


_cache = {}


def tree(upstream):
    """Every file the tool may read: all Java and the manifest under android/app/src, and the few files named in EXTRA."""
    if "files" not in _cache:
        up = Path(upstream)
        rels = [p.relative_to(up).as_posix() for p in (up / "android/app/src").rglob("*.java")]
        rels += [p.relative_to(up).as_posix() for p in (up / "android/app/src/main").glob("AndroidManifest.xml")]
        rels += EXTRA
        _cache["files"] = (up, rels)
    return _cache["files"]


def fresh(upstream):
    up, rels = tree(upstream)
    d = Path(tempfile.mkdtemp(prefix="sashimi-test-"))
    for r in rels:
        (d / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(up / r, d / r)
    return d


def snap(d):
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file()}


def like_release(gr):
    """build.gradle ends with our block, and the block sets all three release settings (Gradle keeps the LAST value set)"""
    i = gr.rfind(b"def sashimiLikeTheRelease")
    tail = gr[i:] if i >= 0 else b""
    return (i >= 0 and gr.count(b"def sashimiLikeTheRelease") == 1 and b"buildConfigField 'boolean', 'NX_RELEASE', 'true'" in tail
            and b"release { debuggable false }" in tail and b"'NX_PEANUTS_ID'" in tail and b"nxPeanutsId.endsWith('-dev')" in tail
            and tail.rstrip().endswith(b"}") and b"\nandroid {" in tail)


def up_file(upstream, rel):
    return (Path(upstream) / rel).read_bytes()


def edit(d, rel, old, new):
    p = d / rel
    b = p.read_bytes()
    assert old.encode() in b, f"test setup: {old!r} not in {rel}"
    p.write_bytes(b.replace(old.encode(), new.encode(), 1))


def run(d, variant=None, *extra, patches=None, env=None, root=None):
    e = {**os.environ, "SASHIMI_REPO": "Someone/Sashimi-Test", "SASHIMI_APP_ID": "sashimi", "SASHIMI_VARIANT": variant or "x", **(env or {})}
    if root:
        e["SASHIMI_PATCHER_ROOT"] = str(root)
    sel = ["--patches", patches] if patches else ["--variant", variant]
    return subprocess.run([sys.executable, "-I", str(TOOL), "--source", str(d), *sel, *extra], capture_output=True, text=True, env=e)


def changed(before, after):
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream", required=True)
    a = ap.parse_args()
    up = a.upstream

    lint = subprocess.run([sys.executable, "-I", str(TOOL), "--lint"], capture_output=True, text=True)
    check("lint: patches are valid, anchors long enough, no shared files", lint.returncode == 0, lint.stdout)

    # ---- 1. each variant changes exactly what it should, and nothing more
    results = {}
    for v, want in VARIANTS.items():
        d = fresh(up); before = snap(d)
        r = run(d, v)
        after = snap(d); results[v] = after
        exp = sorted(want + ([NEWFILE] if v != "fps-only" else []))
        check(f"{v}: applies cleanly", r.returncode == 0, r.stdout + r.stderr)
        check(f"{v}: changes exactly its own files", changed(before, after) == exp, f"changed: {changed(before, after)}\nexpected: {exp}")

    # ---- 2. independence: a file touched by a patch looks the same in every variant that has the patch
    for f in FPS_FILES:
        check(f"fps files identical in standard and fps-only ({f.split('/')[-1]})", results["standard"][f] == results["fps-only"][f])
    for f in PICK_FILES + [NEWFILE]:
        check(f"picker files identical in standard and shortcut-picker-only ({f.split('/')[-1]})", results["standard"][f] == results["shortcut-picker-only"][f])
    check("fps-only has no shortcut screen", NEWFILE not in results["fps-only"] and b"SashimiShortcutPicker" not in results["fps-only"][PICK_FILES[0]])
    check("shortcut-picker-only has no 55/50", b"55, 50" not in results["shortcut-picker-only"][FPS_FILES[0]] and results["shortcut-picker-only"][FPS_FILES[0]] == snap(fresh(up))[FPS_FILES[0]])

    # ---- 3. what the patches actually do
    s = results["standard"]
    fr = s[FPS_FILES[0]].decode()
    check("menu has 55 and 50, in order", "{GAME_OWNED, 120, 90, 0, 55, 50, 45, 40, 30, 20}" in fr)
    check("normalize knows 55 and 50", "value >= 55 ? 55 : value >= 50 ? 50 : value >= 45 ? 45" in fr)
    check("PACE_CAPS appended, old values keep their place", "{0, 45, 40, 30, 20, 55, 50}" in s[FPS_FILES[1]].decode())
    check("Recommend.PACE appended", '{"60", "45", "40", "30", "20", "55", "50"}' in s[FPS_FILES[2]].decode())
    for v in VARIANTS:
        upd = results[v][UPD_FILES[0]].decode(); uc = results[v][UPD_FILES[1]].decode()
        check(f"{v}: updater points at our repository and app id", 'PEANUTS_REPO = "Someone/Sashimi-Test";' in upd and 'equals("dev.nxnative.android.sashimi")' in upd and "igawa6/peanuts-native" not in upd)
    check("each variant's updater picks only its own file", all(f'endsWith("-{v}.apk")' in results[v][UPD_FILES[1]].decode() for v in VARIANTS))
    man = s[PICK_FILES[0]].decode()
    check("manifest: one create-shortcut screen, exported, one closing tag", man.count("SashimiShortcutPicker") == 1 and man.count('<action android:name="android.intent.action.CREATE_SHORTCUT"') == 1 and man.count("</application>") == 1 and 'android:exported="true"' in man.split("SashimiShortcutPicker")[1].split("</activity>")[0])
    check("picker targets the exported alias, not FrontendLaunch", b'LAUNCH_ALIAS = "dev.peanuts.launch.LaunchActivity"' in s[NEWFILE])
    orig = snap(fresh(up))
    check("line endings and untouched bytes preserved", s[FPS_FILES[0]].count(b"\r") == orig[FPS_FILES[0]].count(b"\r"))

    # ---- 4. order does not matter
    d = fresh(up)
    r = run(d, None, patches="frontend-shortcut-picker,fps-limits-50-55,updater-own-repo", env={"SASHIMI_VARIANT": "standard"})
    check("reverse order gives the same files as standard", r.returncode == 0 and all(snap(d)[k] == results["standard"][k] for k in results["standard"] if k.startswith("android/app/src")), r.stdout)

    # ---- 5. second run and --check
    for v in VARIANTS:
        d = fresh(up); run(d, v); once = snap(d); r2 = run(d, v)
        check(f"{v}: second run changes nothing", r2.returncode == 0 and snap(d) == once, r2.stdout)
    d = fresh(up); b = snap(d); r3 = run(d, "standard", "--check")
    check("--check writes nothing", r3.returncode == 0 and snap(d) == b)

    # ---- 6. a broken patch stops ONLY the variants that contain it
    # 6a. upstream changed an fps anchor
    d = fresh(up); edit(d, J + "Prefs.java", "v >= 45 ? 45 :", "v >= 45 ? 46 :")
    b = snap(d)
    rs = {v: run(fresh_from(d), v) for v in VARIANTS}
    check("fps anchor changed: standard and fps-only stop (exit 2)", rs["standard"].returncode == 2 and rs["fps-only"].returncode == 2)
    check("fps anchor changed: shortcut-picker-only still builds", rs["shortcut-picker-only"].returncode == 0, rs["shortcut-picker-only"].stdout)
    check("fps anchor changed: message names patch and file", "[fps-limits-50-55]" in rs["standard"].stdout and "Prefs.java" in rs["standard"].stdout)
    d2 = fresh_from(d); run(d2, "standard")
    check("fps anchor changed: nothing written by the failed run", snap(d2) == b)

    # 6b. upstream renamed the exported launch entry (the picker would compile but not work)
    d = fresh(up); edit(d, "android/app/src/main/AndroidManifest.xml", 'android:name="dev.peanuts.launch.LaunchActivity"', 'android:name="dev.peanuts.launch.OtherName"')
    rs = {v: run(fresh_from(d), v) for v in VARIANTS}
    check("launch entry renamed: picker variants stop with ASSUMPTION BROKEN", rs["standard"].returncode == 2 and rs["shortcut-picker-only"].returncode == 2 and "ASSUMPTION BROKEN" in rs["standard"].stdout and "LaunchActivity" in rs["standard"].stdout)
    check("launch entry renamed: fps-only still builds", rs["fps-only"].returncode == 0)

    # 6c. upstream added a whitelist to the host's frame limiter (50/55 would be refused at run time)
    d = fresh(up); edit(d, "dm/host/hle_fpslock.c", "atomic_store(&g_fps_limit, fps > 0 ? fps : 0);", "atomic_store(&g_fps_limit, fps == 60 || fps == 30 ? fps : 0);")
    rs = {v: run(fresh_from(d), v) for v in VARIANTS}
    check("limiter whitelist added: fps variants stop with ASSUMPTION BROKEN", rs["fps-only"].returncode == 2 and rs["standard"].returncode == 2 and "frame limiter" in rs["fps-only"].stdout)
    check("limiter whitelist added: shortcut-picker-only still builds", rs["shortcut-picker-only"].returncode == 0)

    # 6d. upstream added another list of frame rates somewhere (50/55 would be missing there)
    d = fresh(up)
    (d / "android/app/src/main/java/dev/peanuts/NewCaps.java").write_text("package dev.peanuts;\nclass NewCaps { static int[] L = {120, 45, 40, 30, 20}; }\n", encoding="utf-8")
    rs = {v: run(fresh_from(d), v) for v in VARIANTS}
    check("new frame-rate list upstream: fps variants stop with UPSTREAM CODE CHANGED", rs["fps-only"].returncode == 2 and "UPSTREAM CODE CHANGED" in rs["fps-only"].stdout)
    check("new frame-rate list upstream: shortcut-picker-only still builds", rs["shortcut-picker-only"].returncode == 0)

    # 6e. upstream changed the tag format the updater understands: every variant has the updater, so all stop
    d = fresh(up); edit(d, J + "UpdateCheck.java", '(?:-\\\\d{1,4})?', '(?:\\\\.\\\\d{1,4})?')
    rs = {v: run(fresh_from(d), v) for v in VARIANTS}
    check("tag format changed: every variant stops", all(r.returncode == 2 for r in rs.values()) and "v0.1.12-1" in rs["standard"].stdout)

    # 6f. the build itself changed
    d = fresh(up); edit(d, "android/app/build.gradle", "providers.gradleProperty('nxVersionCode')", "providers.gradleProperty('nxOtherCode')")
    rs = {v: run(fresh_from(d), v) for v in VARIANTS}
    check("build flag removed upstream: every variant stops (baseline)", all(r.returncode == 2 for r in rs.values()) and "_baseline" in rs["standard"].stdout)

    # ---- 7. upstream got a feature itself: that patch is skipped, the rest still apply
    # 7a. upstream did only PART of it (50 in the menu, nothing else): that is NOT "upstream has it", so the build stops instead of shipping a half feature
    d = fresh(up); edit(d, J + "FrameRateCaps.java", "GAME_OWNED, 120, 90, 0, 45, 40, 30, 20}; }", "GAME_OWNED, 120, 90, 0, 50, 45, 40, 30, 20}; }")
    r = run(d, "standard")
    check("upstream did only part of the fps feature: stops, no silent skip", r.returncode == 2 and "upstream already has" not in r.stdout, r.stdout)
    check("upstream did only part of the fps feature: shortcut-picker-only unaffected", run(fresh_from(d), "shortcut-picker-only").returncode == 0)
    # 7b. upstream did ALL of it in its own way (every place has 50/55, our snippets are gone): skipped, the rest still apply
    d = fresh(up)
    run(d, None, patches="fps-limits-50-55")                               # a tree that has the feature everywhere ...
    edit(d, J + "FrameRateCaps.java", "{GAME_OWNED, 120, 90, 0, 55, 50, 45, 40, 30, 20}; }", "{GAME_OWNED, 120, 90, 0, 55, 50, 40, 30, 20}; }")   # ... but not in OUR exact form
    fp = {k: v for k, v in snap(d).items() if k in FPS_FILES}
    r = run(d, "standard")
    check("upstream has 50/55 everywhere: fps patch skipped, rest applied", r.returncode == 0 and ("upstream already has" in r.stdout or "[fps-limits-50-55] already applied" in r.stdout) and all(snap(d)[k] == fp[k] for k in FPS_FILES) and NEWFILE in snap(d), r.stdout)
    d = fresh(up); edit(d, "android/app/src/main/AndroidManifest.xml", "</application>", '<activity android:name=".X"><intent-filter><action android:name="android.intent.action.CREATE_SHORTCUT"/></intent-filter></activity></application>')
    r = run(d, "standard")
    check("upstream has a create-shortcut screen: picker skipped, rest applied", r.returncode == 0 and NEWFILE not in snap(d) and b"SashimiShortcutPicker" not in snap(d)["android/app/src/main/AndroidManifest.xml"], r.stdout)

    # ---- 8. other safety
    d = fresh(up); other = "// somebody else's file\n"; (d / NEWFILE).write_text(other, encoding="utf-8")
    r = run(d, "shortcut-picker-only")
    check("a different file with our file's name: stops, never overwritten", r.returncode == 2 and (d / NEWFILE).read_text(encoding="utf-8") == other)
    d = fresh(up); b = snap(d); r = run(d, "standard", env={"SASHIMI_REPO": ""})
    check("missing SASHIMI_REPO: stops, writes nothing", r.returncode != 0 and snap(d) == b and "SASHIMI_REPO" in r.stdout + r.stderr)
    d = fresh(up); (d / FPS_FILES[2]).unlink(); r = run(d, "standard")
    check("missing file: exit code 2", r.returncode == 2, r.stdout + r.stderr)

    # ---- 9. lint catches two patches sharing a file
    alt = Path(tempfile.mkdtemp(prefix="sashimi-root-"))
    shutil.copytree(ROOT / "patches", alt / "patches"); shutil.copyfile(ROOT / "variants.json", alt / "variants.json")
    shutil.copytree(alt / "patches" / "fps-limits-50-55", alt / "patches" / "dup")
    import json
    pj = alt / "patches" / "dup" / "patch.json"; o = json.loads(pj.read_text(encoding="utf-8")); o["id"] = "dup"; pj.write_text(json.dumps(o), encoding="utf-8")
    lr = subprocess.run([sys.executable, "-I", str(TOOL), "--lint"], capture_output=True, text=True, env={**os.environ, "SASHIMI_PATCHER_ROOT": str(alt)})
    check("lint: two patches editing the same file is an error", lr.returncode == 2 and "share a file" in lr.stdout, lr.stdout)

    # ---- 10. paths can never leave the source tree, and the shared-file check cannot be fooled by spelling
    alt = Path(tempfile.mkdtemp(prefix="sashimi-root-"))
    shutil.copytree(ROOT / "patches", alt / "patches"); shutil.copyfile(ROOT / "variants.json", alt / "variants.json")
    pj = alt / "patches" / "frontend-shortcut-picker" / "patch.json"; o = json.loads(pj.read_text(encoding="utf-8"))
    o["add_files"][0]["to"] = "../../outside.txt"; pj.write_text(json.dumps(o), encoding="utf-8")
    lr = subprocess.run([sys.executable, "-I", str(TOOL), "--lint"], capture_output=True, text=True, env={**os.environ, "SASHIMI_PATCHER_ROOT": str(alt)})
    check("lint: a path with '..' is an error", lr.returncode == 2 and "unsafe path" in lr.stdout, lr.stdout)
    d = fresh(up); b = snap(d)
    r = run(d, "shortcut-picker-only", root=alt)
    check("tool: a path with '..' stops the run, nothing written outside", r.returncode == 2 and snap(d) == b and not (d.parent.parent / "outside.txt").exists(), r.stdout + r.stderr)
    alt2 = Path(tempfile.mkdtemp(prefix="sashimi-root-"))
    shutil.copytree(ROOT / "patches", alt2 / "patches"); shutil.copyfile(ROOT / "variants.json", alt2 / "variants.json")
    shutil.copytree(alt2 / "patches" / "fps-limits-50-55", alt2 / "patches" / "dup")
    pj = alt2 / "patches" / "dup" / "patch.json"; o = json.loads(pj.read_text(encoding="utf-8")); o["id"] = "dup"
    for e in o["edits"]: e["file"] = "./" + e["file"]   # the same file, spelled differently
    pj.write_text(json.dumps(o), encoding="utf-8")
    lr = subprocess.run([sys.executable, "-I", str(TOOL), "--lint"], capture_output=True, text=True, env={**os.environ, "SASHIMI_PATCHER_ROOT": str(alt2)})
    check("lint: './file' and 'file' count as the same file", lr.returncode == 2 and "share a file" in lr.stdout, lr.stdout)

    # ---- 11. a patch's checks do not depend on which other patches are in the variant (they read upstream's original files)
    outs = {}
    for v in VARIANTS:
        outs[v] = run(fresh(up), v, "--check").stdout
    check("the checks give the same answer in every variant",
          all(("[_baseline] the build's own dependencies are as expected" in o) for o in outs.values()) and
          all(o.count("ASSUMPTION") == 0 for o in outs.values()))

    # ---- 12. an edit is not 'already applied' just because its replacement text appears somewhere else
    d = fresh(up)
    edit(d, J + "Recommend.java", 'static final String[] PACE = {"60", "45", "40", "30", "20"};', 'static final String[] PACE = {"60", "45", "40", "30", "20"};\n    // static final String[] PACE = {"60", "45", "40", "30", "20", "55", "50"};')
    r = run(d, "fps-only")
    text = (d / (J + "Recommend.java")).read_text(encoding="utf-8")
    check("replacement text elsewhere does not hide a missing edit", r.returncode == 0 and text.count('"20", "55", "50"}') == 2 and "PACE = {\"60\", \"45\", \"40\", \"30\", \"20\"};" not in text.replace("// static final", ""), r.stdout)

    # ---- 13. Windows line endings in an upstream file are kept exactly
    d = fresh(up)
    p = d / FPS_FILES[0]; crlf = p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"); p.write_bytes(crlf)
    r = run(d, "fps-only")
    out = p.read_bytes()
    check("CRLF file: still patched, every line ending still CRLF", r.returncode == 0 and b"55, 50, 45" in out and out.count(b"\n") == out.count(b"\r\n") and out.count(b"\r\n") == crlf.count(b"\r\n"), r.stdout)

    # ---- 14. version codes: one place, never two tags with one code, always rising (upstream tags: vX.Y.Z-N, hotfixes vX.Y.Z.W-N)
    vc = lambda *a: subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "version_code.py"), *a], capture_output=True, text=True)
    check("version code of v0.1.11-1", vc("v0.1.11-1").stdout.split() == ["0.1.11", "1110001"], vc("v0.1.11-1").stdout)
    check("version code of a hotfix v0.1.11.1-1", vc("v0.1.11.1-1").stdout.split() == ["0.1.11.1", "1110101"], vc("v0.1.11.1-1").stdout)
    tags = ["v0.1.9-1", "v0.1.9-2", "v0.1.10-1", "v0.1.11-1", "v0.1.11-2", "v0.1.11.1-1", "v0.1.11.2-1", "v0.1.12-1", "v0.2.0-1", "v1.0.0-1", "v20.99.99.99-99"]
    codes = [int(vc(t).stdout.split()[1]) for t in tags]
    check("version codes rise with the tag", codes == sorted(codes) and len(set(codes)) == len(codes), str(codes))
    check("every code fits Android's limit", max(codes) <= 2100000000, str(max(codes)))
    check("a tag that would overflow its slot is refused", all(vc(t).returncode == 2 for t in ["v0.1.100-1", "v0.1.10-100", "v0.1.11.100-1", "v21.0.0-1", "junk", "v0.1.11"]))
    check("highest published code", vc("--max", "v0.1.9-1", "v0.1.11-1", "not-a-tag").stdout.strip() == "1110001" and vc("--max", "nope").stdout.strip() == "0")

    # ---- 14b. the safety checks ignore comments and wording, but still see real changes
    d = fresh(up); p = d / (J + "Prefs.java"); p.write_bytes(p.read_bytes() + b"\n// a comment that mentions PACE_CAPS and paceOf( and {45, 40, 30, 20}\n/* fpsLimitSet( FrameRateCaps.menu() */\n")
    r = run(d, "standard")
    check("a new upstream comment does not stop anything", r.returncode == 0, r.stdout)
    d = fresh(up); (d / "android/app/src/jvmtest/java/X.java").parent.mkdir(parents=True, exist_ok=True)
    (d / "android/app/src/jvmtest/java/X.java").write_text("class X { Object a = FrameRateCaps.menu(); }\n", encoding="utf-8")
    check("a new upstream test file does not stop anything", run(d, "standard").returncode == 0)
    d = fresh(up); p = d / (J + "Prefs.java"); p.write_bytes(p.read_bytes() + b"\nclass Y { int[] z = PACE_CAPS; int[] m = FrameRateCaps.menu(); int r = paceOf(1); }\n")
    check("new upstream code that only USES the lists does not stop anything (it gets 50 and 55 by itself)", run(d, "standard").returncode == 0)
    d = fresh(up); p = d / (J + "Prefs.java"); p.write_bytes(p.read_bytes() + b"\nclass Y { static final int[] OTHER = {0, 45, 40, 30, 20}; }\n")
    r = run(d, "fps-only")
    check("a new HAND-WRITTEN list stops the fps variants (it would lack 50 and 55)", r.returncode == 2 and "UPSTREAM CODE CHANGED" in r.stdout, r.stdout)
    d = fresh(up); edit(d, J + "UpdateCheck.java", "(?:-\\\\d{1,4})?", "(?:-\\\\d{1,6})?")
    check("the tag pattern reworded but still reading our tags: nothing stops", run(d, "standard").returncode == 0)

    # ---- 15. every variant behaves like the official release (not debuggable, no open remote control, no -dev), and upstream doing part of it is fine
    for v in VARIANTS:
        gr = results[v]["android/app/build.gradle"]
        check(f"{v}: built like the release (our block is the last thing in build.gradle and sets all three)", like_release(gr))
        check(f"{v}: upstream's own lines in build.gradle are left as they were", gr.startswith(up_file(up, "android/app/build.gradle").rstrip(b"\r\n")))
    d = fresh(up); edit(d, "android/app/build.gradle", "debuggable !(nxLive || nxRelease)", "debuggable false")
    r = run(d, "standard")
    gr = (d / "android/app/build.gradle").read_bytes()
    check("upstream already turned debuggable off: the OTHER release settings are still applied", r.returncode == 0 and like_release(gr) and NEWFILE in snap(d), r.stdout)
    d = fresh(up); run(d, "standard"); once = (d / "android/app/build.gradle").read_bytes()
    r = run(d, "standard")
    check("running twice adds the block once", r.returncode == 0 and (d / "android/app/build.gradle").read_bytes() == once and once.count(b"def sashimiLikeTheRelease") == 1, r.stdout)
    d = fresh(up); edit(d, "android/app/build.gradle", "def nxPeanutsId", "def nxAppTag")
    check("the variable holding the app's own name was renamed: every variant stops (our block reads it)", all(run(fresh_from(d), v).returncode == 2 for v in VARIANTS))
    d = fresh(up); edit(d, "android/app/build.gradle", "'NX_PEANUTS_ID'", "'NX_APP_TAG'")
    check("the BuildConfig field for the app's own name was renamed: every variant stops", all(run(fresh_from(d), v).returncode == 2 for v in VARIANTS))
    d = fresh(up); edit(d, J + "Prefs.java", "AdbControl.allowed(BuildConfig.NX_PLAY || BuildConfig.NX_RELEASE,", "AdbControl.allowed(BuildConfig.NX_PLAY,")
    rs = {v: run(fresh_from(d), v) for v in VARIANTS}
    check("remote-control gate changed upstream: every variant stops", all(x.returncode == 2 for x in rs.values()) and "remote control" in rs["standard"].stdout)
    d = fresh(up); edit(d, "android/app/build.gradle", "environmentVariable('PN_PREWARM_SEEDS')", "environmentVariable('OTHER')")
    check("the way to pass the shader data changed: every variant stops", all(run(fresh_from(d), v).returncode == 2 for v in VARIANTS))

    # ---- 17. likely FUTURE upstream changes must patch cleanly (each is a change that does not affect what our patches mean)
    M = "android/app/src/main/AndroidManifest.xml"
    G = "android/app/build.gradle"
    FR, PR, RC, UC, UD = FPS_FILES[0], FPS_FILES[1], FPS_FILES[2], UPD_FILES[1], UPD_FILES[0]

    def future(name, changes, expect):
        d = fresh(up)
        for rel, old, new in changes:
            p = d / rel; b = p.read_bytes()
            assert old.encode() in b, f"test setup ({name}): {old!r} not in {rel}"
            p.write_bytes(b.replace(old.encode(), new.encode()))
        r = run(d, "standard")
        out = {k: v.decode("utf-8", "replace") for k, v in snap(d).items()}
        ok = r.returncode == 0 and expect(out)
        check(f"future change patches cleanly: {name}", ok, r.stdout[-900:])

    future("upstream adds a 144 fps choice", [(FR, "GAME_OWNED, 120, 90,", "GAME_OWNED, 144, 120, 90,")],
           lambda o: "{GAME_OWNED, 144, 120, 90, 0, 55, 50, 45, 40, 30, 20}" in o[FR])
    future("upstream adds values to the stored lists", [(PR, "PACE_CAPS = {0, 45, 40, 30, 20};", "PACE_CAPS = {0, 45, 40, 30, 20, 15};"), (RC, '"30", "20"};', '"30", "20", "15"};')],
           lambda o: "{0, 45, 40, 30, 20, 15, 55, 50}" in o[PR] and '"20", "15", "55", "50"}' in o[RC])
    future("upstream reformats a list", [(FR, "return new int[] {GAME_OWNED, 0, 45, 40, 30, 20};", "return new int[] {GAME_OWNED,0,45,40,30,20 };")],
           lambda o: "GAME_OWNED,0,55, 50, 45,40,30,20 }" in o[FR])
    future("upstream writes a comment about our spots", [(PR, "static final int[] PACE_CAPS", "// was: PACE_CAPS = {0, 45}; v >= 45 ? 45 : 50 55\n    static final int[] PACE_CAPS")],
           lambda o: "{0, 45, 40, 30, 20, 55, 50}" in o[PR] and "// was: PACE_CAPS = {0, 45}; v >= 45 ? 45 : 50 55" in o[PR])
    future("upstream renames its repository", [(UD, '"igawa6/peanuts-native"', '"someone-else/peanuts"')],
           lambda o: 'PEANUTS_REPO = "Someone/Sashimi-Test";' in o[UD])
    future("upstream rewrites the line that picks the APK", [(UC, 'if (!a.name.toLowerCase(Locale.ROOT).endsWith(".apk") || !allowedAsset(a.url, r.source)) continue;', 'String n = a.name.toLowerCase(Locale.ROOT);\n            if (!n.endsWith(".apk") || n.contains("debug") || !allowedAsset(a.url, r.source)) continue;')],
           lambda o: 'n.endsWith("-standard.apk") || n.contains("debug")' in o[UC])
    future("upstream changes when it is debuggable", [(G, "debuggable !(nxLive || nxRelease)", "debuggable !(nxLive || nxRelease || nxNightly)")],
           lambda o: like_release(o[G].encode()))
    future("upstream shortens the debuggable line to a single name (what v0.2.0-1 did)", [(G, "debuggable !(nxLive || nxRelease)", "debuggable !nxRelease")],
           lambda o: like_release(o[G].encode()))
    future("upstream moves debuggable into a variable", [(G, "debuggable !(nxLive || nxRelease)", "debuggable isDebuggableBuild()")],
           lambda o: like_release(o[G].encode()))
    future("upstream drops the debuggable line", [(G, "debuggable !(nxLive || nxRelease)", "")],
           lambda o: like_release(o[G].encode()))
    future("upstream rewrites the release switch's BuildConfig line", [(G, "buildConfigField 'boolean', 'NX_RELEASE', \"$nxRelease\"", "buildConfigField('boolean', 'NX_RELEASE', String.valueOf(nxRelease || nxNightly))")],
           lambda o: like_release(o[G].encode()))
    future("upstream rewrites how the -dev name is made", [(G, "+ (nxRelease ? '' : '-dev')", "+ (!nxRelease ? '-dev' : '')")],
           lambda o: like_release(o[G].encode()))
    future("upstream adds code at the end of build.gradle", [(G, "    // PEANUTS end\n}", "    // PEANUTS end\n}\ntasks.register('hello') { doLast { println 'hi' } }")],
           lambda o: like_release(o[G].encode()) and "tasks.register('hello')" in o[G])
    future("upstream reorders the launch entry's attributes", [(M, 'android:targetActivity=".FrontendLaunch"\n            android:exported="true" />\n        <!-- A .nup', 'android:exported="true"\n            android:targetActivity=".FrontendLaunch" />\n        <!-- A .nup')],
           lambda o: "SashimiShortcutPicker" in o[M])
    future("upstream renames parameters in the host's limiter", [("dm/host/hle_fpslock.c", "void nxhost_fps_limit_set(int fps) { atomic_store(&g_fps_limit, fps > 0 ? fps : 0);", "void nxhost_fps_limit_set(int hz) { atomic_store(&g_fps_limit, hz > 0 ? hz : 0);")],
           lambda o: "55, 50, 45" in o[FR])
    future("upstream changes its settings pickers' code around the menu", [(J + "GameSettings.java", "int[] choices = FrameRateCaps.menu(), allowed = Prefs.paceCaps(g.titleId);", "int[] choices = FrameRateCaps.menu();\n            int[] allowed = Prefs.paceCaps(g.titleId);")],
           lambda o: "55, 50, 45" in o[FR])
    # hardened after v0.2.0-1 (a rule that matched upstream's exact wording broke): each of these used to stop the build
    NORM = "return value <= 0 || value >= 60 ? 0 : value >= 45 ? 45 : value >= 40 ? 40 : value >= 30 ? 30 : 20;"
    future("upstream adds a value after 20 in the frame-limit lists", [(FR, "{GAME_OWNED, 0, 45, 40, 30, 20}", "{GAME_OWNED, 0, 45, 40, 30, 20, 15}")],
           lambda o: "{GAME_OWNED, 0, 55, 50, 45, 40, 30, 20, 15}" in o[FR] and "{0, 120, 90, 60, 45, 40, 30, 20, 15}" in o[FR])
    future("upstream adds a value between 45 and 20 in the frame-limit lists", [(FR, "{GAME_OWNED, 0, 45, 40, 30, 20}", "{GAME_OWNED, 0, 45, 40, 35, 30, 20}")],
           lambda o: "{GAME_OWNED, 0, 55, 50, 45, 40, 35, 30, 20}" in o[FR])
    future("upstream adds another frame-limit list (one more screen-rate step)", [(FR, "        return new int[] {GAME_OWNED, 0, 45, 40, 30, 20};", "        if (maximum >= 72) return new int[] {GAME_OWNED, 72, 0, 45, 40, 30, 20};\n        return new int[] {GAME_OWNED, 0, 45, 40, 30, 20};")],
           lambda o: "{GAME_OWNED, 72, 0, 55, 50, 45, 40, 30, 20}" in o[FR] and "{GAME_OWNED, 0, 55, 50, 45, 40, 30, 20}" in o[FR])
    future("upstream renames the variable in the rounding line", [(FR, NORM, NORM.replace("value", "fps"))],
           lambda o: "fps >= 55 ? 55 : fps >= 50 ? 50 : fps >= 45 ? 45 :" in o[FR])
    future("upstream renames the variable in paceOf", [(PR, "static int paceOf(int v) { return v <= 0 || v >= 60 ? 0 : v >= 45 ? 45 :", "static int paceOf(int rate) { return rate <= 0 || rate >= 60 ? 0 : rate >= 45 ? 45 :")],
           lambda o: "rate >= 55 ? 55 : rate >= 50 ? 50 : rate >= 45 ? 45 :" in o[PR])
    future("upstream logs in the host's limiter before storing", [("dm/host/hle_fpslock.c", "void nxhost_fps_limit_set(int fps) { atomic_store(", "void nxhost_fps_limit_set(int fps) { LOG(\"limit %d\", fps); atomic_store(")],
           lambda o: "55, 50, 45" in o[FR])
    future("upstream writes the class name before limitRate", [(J + "GameActivity.java", '"DM_FPS_LIMIT=" + limitRate(', '"DM_FPS_LIMIT=" + FrameRateCaps.limitRate(')],
           lambda o: "55, 50, 45" in o[FR])
    future("upstream turns round the app-id check", [(UD, 'BuildConfig.APPLICATION_ID.equals("dev.nxnative.android.peanuts")', '"dev.nxnative.android.peanuts".equals(BuildConfig.APPLICATION_ID)')],
           lambda o: '"dev.nxnative.android.sashimi".equals(BuildConfig.APPLICATION_ID)' in o[UD] and '"dev.nxnative.android.peanuts"' not in o[UD])
    future("upstream checks for .apk in a second place", [(UC, 'if (!a.name.toLowerCase(Locale.ROOT).endsWith(".apk")', 'if (a.name.endsWith(".apk") && a.size == 0) continue;\n            if (!a.name.toLowerCase(Locale.ROOT).endsWith(".apk")')],
           lambda o: '.endsWith(".apk")' not in o[UC] and o[UC].count('.endsWith("-standard.apk")') == 2)
    future("upstream reads title_id through a constant", [(J + "FrontendLaunch.java", 'getStringExtra("title_id")', 'getStringExtra(EXTRA_TITLE)'), (J + "FrontendLaunch.java", "public final class FrontendLaunch extends Activity {", 'public final class FrontendLaunch extends Activity {\n    static final String EXTRA_TITLE = "title_id";')],
           lambda o: "SashimiShortcutPicker" in o[M])

    # ---- 16. the APK checker reads real values from apkanalyzer's listing (sample taken from a real built APK), not line numbers
    sys.path.insert(0, str(ROOT / "tools"))
    from verify_apk import compare_kits, smali_values
    off = "# build kits\tformat 1\tapp 0.1.11\tcommit aaa\n0100\t1.0.0\tkit-0100-abc.zip\t5\t11\n0200\t1.0.0\tkit-0200-def.zip\t6\t22\n"
    check("kit lists naming the same files match (the commit line may differ)", compare_kits(off.replace("aaa", "bbb"), off) == [])
    check("a kit our app would ask for that the official does not have is caught", len(compare_kits(off.replace("kit-0200-def.zip", "kit-0200-zzz.zip"), off)) == 1)
    check("a missing game, or an unreadable official list, is caught", len(compare_kits(off.split("0200")[0], off)) == 1 and compare_kits(off, "") != [])
    menu = """.method static menu()[I
    .registers 1
    .line 55
    const/16 v0, 0xa
    new-array v0, v0, [I
    fill-array-data v0, :array_8
    return-object v0
    :array_8
    .array-data 4
        -0x2
        0x78
        0x5a
        0x0
        0x37
        0x32
        0x2d
        0x28
        0x1e
        0x14
    .end array-data
.end method"""
    check("reads the menu array (55 and 50 are there)", smali_values(menu) == {10, -2, 120, 90, 0, 55, 50, 45, 40, 30, 20}, str(sorted(smali_values(menu))))
    old = ".method static menu()[I\n    .registers 55\n    .line 50\n    const/16 v0, 0x2d\n.end method"
    check("line and register numbers are not values", smali_values(old) == {45}, str(smali_values(old)))
    check("reads const instructions", smali_values("    const/16 v0, 0x37\n    const/4 v0, 0x0\n    if-lt v1, v0, :cond_0\n    const-string v2, \"x, 50\"") == {55, 0})

    print(f"\n{len(fails)} failed" if fails else "\nall passed")
    return 1 if fails else 0


def snap_one(snapshot, key):
    return snapshot[key]


def fresh_from(d):
    c = Path(tempfile.mkdtemp(prefix="sashimi-copy-"))
    shutil.copytree(d, c, dirs_exist_ok=True)
    return c


if __name__ == "__main__":
    sys.exit(main())

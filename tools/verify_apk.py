#!/usr/bin/env python3
"""Checks a FINISHED APK against what its variant should contain, and what it must NOT contain.

For every feature in outside/checks.json: its checks must PASS when the feature is in the variant, and every one must FAIL
(the marker is absent) when it is not. The second half is what proves the variants are independent: the fps-only APK has no
shortcut screen, and the shortcut-picker-only APK has no 55/50 code. "_every_variant" holds what every APK must have.
Also checks the package name, the version code (the same in every variant, which is what lets one install over another)
and that the app is not debuggable.

Check types:
  manifest          {"text"}                         the text is in the decoded AndroidManifest.xml
  apk-entry         {"text"}                         the APK holds a file with exactly this path
  badging           {"text"}                         the text is in `aapt2 dump badging` (for example application-debuggable)
  dex-class         {"class"}                        the class is in the app's code
  dex-string        {"text"}                         the text is a string in the app's code
  dex-method-ints   {"class","method","values":[..]} every value is a number used by that method's code; "method" is the full
                                                     signature, for example menu()[I
  dex-method-calls  {"class","method","calls"}       that method's code calls it (for example Lpkg/Class;->name)
Options on a check:
  "present": false   the marker must be ABSENT when the feature is in the variant (and present when it is not)
  "exact": true      (dex-string) the text is a WHOLE string of the app's code, not only part of a longer one
  "generic": true    the check does not depend on OUR code, so it also holds when upstream built the feature itself.
                     When the build reported "upstream-has-it" for a feature (--report), only its generic checks run.

Usage: verify_apk.py --apk X --variant NAME --package P --code N --name X.Y.Z [--report report.json] [--identity-only]
       [--official-kits manifest.tsv]   when the official release downloads its game data
       --identity-only: only package, version number and code, and not-debuggable (the signing job uses it)
{{env:NAME}} in a check is filled from the environment. Exit 0 all good, 1 a check failed.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def expand(text):
    """{{env:NAME}} filled from the environment; an unset name stops everything (an empty marker would match anything)"""
    def value(m):
        v = os.environ.get(m.group(1))
        if not v:
            raise SystemExit(f"FAIL  the environment variable {m.group(1)} is not set")
        return v
    return re.sub(r"\{\{env:(\w+)\}\}", value, text)


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    return r.returncode, r.stdout + r.stderr


def find_tool(given, name, patterns):
    if given:
        return given
    sdk = os.environ.get("ANDROID_SDK_ROOT") or os.environ.get("ANDROID_HOME") or ""
    for pat in patterns:
        hits = sorted(Path(sdk).glob(pat), key=lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r"\D+", str(p))], reverse=True)
        for p in hits:
            if p.is_file():
                return str(p)
    return shutil.which(name) or name


def smali_values(text):
    """The numbers a method really uses, from apkanalyzer's smali listing: the value of every `const` instruction and every
    entry of an `.array-data` block (that is how `new int[] {...}` is stored). Line numbers (.line 55), register counts and
    labels are NOT values and are ignored."""
    out, in_array = set(), False
    number = re.compile(r"^(-?)(0x[0-9a-fA-F]+|\d+)[tsLf]?$")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(".array-data"):
            in_array = True
            continue
        if s.startswith(".end array-data"):
            in_array = False
            continue
        if in_array:
            tok = s.split("#")[0].strip()
        elif s.startswith("const") and "," in s and not s.startswith(("const-string", "const-class")):
            tok = s.split("#")[0].rsplit(",", 1)[1].strip()
        else:
            continue
        m = number.match(tok)
        if m:
            v = int(m.group(2), 16) if m.group(2).lower().startswith("0x") else int(m.group(2))
            out.add(-v if m.group(1) else v)
    return out


def kit_rows(manifest_text):
    """{title id: (file, sha256)} of a build-kit manifest (tab separated: title, version, file, size, sha256, ...)"""
    rows = {}
    for line in manifest_text.splitlines():
        c = line.split("\t")
        if line.startswith("#") or len(c) < 5:
            continue
        rows[c[0]] = (c[2], c[4])
    return rows


def compare_kits(ours, official):
    """Problems (empty: none). Our app asks the maintainer's download server for the files our list names, so the list must
    name exactly the files the official list does."""
    a, b = kit_rows(ours), kit_rows(official)
    if not b:
        return ["the official list of kits could not be read"]
    out = []
    for title in sorted(set(a) | set(b)):
        if a.get(title) != b.get(title):
            out.append(f"{title}: ours {a.get(title, ('missing',))[0]}, official {b.get(title, ('missing',))[0]}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--package", required=True)
    ap.add_argument("--code", required=True, type=int)
    ap.add_argument("--name", required=True, help="the version name: the same number as the upstream release")
    ap.add_argument("--report", help="the build's JSON report (outside/sashimi.gradle)")
    ap.add_argument("--identity-only", action="store_true")
    ap.add_argument("--official-kits", help="the official APK's assets/kits/manifest.tsv: ours must name the same files")
    ap.add_argument("--aapt2")
    ap.add_argument("--apkanalyzer")
    a = ap.parse_args()

    aapt2 = find_tool(a.aapt2, "aapt2", ["build-tools/*/aapt2"])
    analyzer = find_tool(a.apkanalyzer, "apkanalyzer", ["cmdline-tools/latest/bin/apkanalyzer", "cmdline-tools/*/bin/apkanalyzer"])
    variants = json.loads((ROOT / "variants.json").read_text(encoding="utf-8"))
    inside = next(v["features"] for v in variants if v["name"] == a.variant)
    checks_of = json.loads((ROOT / "outside" / "checks.json").read_text(encoding="utf-8"))
    statuses = {}
    if a.report:
        statuses = {e["patch"]: e["status"] for e in json.loads(Path(a.report).read_text(encoding="utf-8"))["patches"]}

    problems = []

    def result(ok, what):
        print(("PASS  " if ok else "FAIL  ") + what)
        if not ok:
            problems.append(what)

    rc, badging = sh([aapt2, "dump", "badging", a.apk])
    m = re.search(r"package: name='([^']+)' versionCode='(\d+)'", badging)
    result(bool(m) and m.group(1) == a.package, f"package is {a.package} (found {m.group(1) if m else badging[:120]!r})")
    result(bool(m) and int(m.group(2)) == a.code, f"version code is {a.code} in every variant (found {m.group(2) if m else '?'})")
    vn = re.search(r"versionName='([^']*)'", badging)
    result(bool(vn) and vn.group(1) == a.name, f"version number is {a.name}, the same as upstream's release (found {vn.group(1) if vn else '?'})")
    result("application-debuggable" not in badging, "the app is not debuggable (adb run-as cannot reach its data)")
    if a.identity_only:
        print("\nIDENTITY CHECK FAILED" if problems else "\nIDENTITY CHECK OK")
        return 1 if problems else 0

    rc, manifest = sh([aapt2, "dump", "xmltree", "--file", "AndroidManifest.xml", a.apk])
    if rc != 0:
        print(f"FAIL  the manifest could not be read:\n{manifest[:400]}")
        return 1
    with zipfile.ZipFile(a.apk) as z:
        entries = set(z.namelist())
        dex = b"".join(z.read(n) for n in entries if re.fullmatch(r"classes\d*\.dex", n))
    cache = {}

    def method_code(cls, method):
        """method is the FULL signature, as apkanalyzer wants it: menu()[I , paceOf(I)I. A lookup that fails stops the whole check:
        an unreadable method must never count as 'the value is absent'."""
        key = (cls, method)
        if key not in cache:
            rc2, out = sh([analyzer, "dex", "code", "--class", cls, "--method", method, a.apk])
            if rc2 != 0 or ".method" not in out:
                raise SystemExit(f"FAIL  could not read the code of {cls}.{method} (exit {rc2}): {out.strip()[:300]}")
            cache[key] = out
        return cache[key]

    def run_check(c):
        c = {k: (expand(v) if isinstance(v, str) else v) for k, v in c.items()}   # {{env:NAME}} may stand in any text of a check (the app's package, for one)
        t = c["type"]
        if t == "manifest":
            return expand(c["text"]) in manifest
        if t == "badging":
            return expand(c["text"]) in badging
        if t == "apk-entry":
            return expand(c["text"]) in entries
        if t == "dex-class":
            return ("L" + c["class"].replace(".", "/") + ";").encode() in dex
        if t == "dex-string":
            s = expand(c["text"])
            if c.get("exact"):
                # a whole string of the dex string table: its length (ULEB128, in UTF-16 units), the text, a closing 0 byte,
                # so "peanuts-native-1.0" does not pass for "peanuts-native-1.0-test"
                n, size = len(s.encode("utf-16-le")) // 2, b""
                while True:
                    size += bytes([(n & 0x7F) | (0x80 if n > 0x7F else 0)])
                    n >>= 7
                    if not n:
                        break
                return size + s.encode("utf-8") + b"\x00" in dex
            return s.encode("utf-8") in dex
        if t == "dex-method-ints":
            have = smali_values(method_code(c["class"], c["method"]))
            return all(v in have for v in c["values"])
        if t == "dex-method-calls":
            return c["calls"] + "(" in method_code(c["class"], c["method"])
        raise RuntimeError("unknown check type " + t)

    if a.official_kits:
        with zipfile.ZipFile(a.apk) as z:
            ours = z.read("assets/kits/manifest.tsv").decode("utf-8") if "assets/kits/manifest.tsv" in entries else ""
        diff = compare_kits(ours, Path(a.official_kits).read_text(encoding="utf-8"))
        result(not diff, f"game data downloads ask for exactly the official files ({len(kit_rows(ours))} games)" + ("" if not diff else f": {len(diff)} differ, e.g. " + "; ".join(diff[:3])))

    # what every APK must contain, whatever its features
    for c in checks_of["_every_variant"]:
        result(run_check(c) == c.get("present", True), c.get("why", c["type"]))

    for pid, checks in checks_of.items():
        if pid.startswith("_"):
            continue
        in_variant = pid in inside
        upstream_has = statuses.get(pid) == "upstream-has-it"
        for c in checks:
            if in_variant and upstream_has and not c.get("generic"):
                print(f"SKIP  {pid}: {c.get('why', c['type'])}  (upstream built this feature itself)")
                continue
            # without a feature, the method its checks read is upstream's own or gone: its dex-class, manifest and string
            # checks are what prove the absence
            if not in_variant and c["type"].startswith("dex-method"):
                continue
            got = run_check(c)
            want = in_variant == c.get("present", True)
            what = f"{pid}: {c.get('why', c['type'])}" + ("" if in_variant else "  (must be ABSENT in this variant)" if c.get("present", True) else "")
            result(got == want, what)

    print("\nAPK CHECK FAILED" if problems else "\nAPK CHECK OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

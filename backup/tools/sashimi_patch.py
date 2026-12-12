#!/usr/bin/env python3
"""Sashimi Native patch tool.

Applies small, independent patches to a copy of the upstream Peanuts Native source.

A patch is a folder  patches/<id>/patch.json  with these parts (all optional except id and edits/add_files):
  id, title, description
  skip_if   : [{"file", "regex"}]  When EVERY entry matches, upstream already has the feature:
              the whole patch is skipped (status "upstream-has-it"). List one entry per place the feature
              touches, so a half-done upstream feature does not count as done.
  assumes   : [{"file", "regex", "why"}] or [{"file", "java_pattern", "must_match", "why"}]
              Code the patch does NOT edit but depends on. Each regex must match (or the app's own Java
              Pattern must still accept every example), or the patch fails with "ASSUMPTION BROKEN: <why>". This is what catches the
              silent kind of breakage: the build would still compile, but the feature would not work.
  scan      : [{"glob", "regex", "count", "why"}]  The regex must occur exactly `count` times over all files
              matching the glob. A different number means upstream added (or removed) another copy of
              what the patch edits, so the patch may no longer be complete. In .java files comments are
              not counted.
  add_files : [{"from": file in the patch folder, "to": path in the source}]  A new file. Identical file
              already there: "already-applied". A DIFFERENT file with that name: failure.
  absent_before : [{"file", "regex", "why"}]  Must NOT match upstream's original file. It means upstream built PART of the
              feature itself (skip_if says it did not build all of it), so editing on top could duplicate or clash.
  edits     : two kinds.
              {"file", "regex", "replace", "done_if", "expect"}  preferred: targets just the spot that matters, so
              upstream can change the rest of the line freely. `expect` is the number of matches (default 1) or "1+"
              (change every match). `replace` may use \\1 groups. `done_if` matches when the change is already there.
              {"file", "find", "replace"}  `find` is an exact snippet (not a line number) that must
              occur exactly once. If the replacement is already there, the edit is "already-applied".
              {"file", "append", "done_if"}  adds `append` at the END of the file. It matches nothing upstream wrote, so
              no rewording upstream can break it; use it where a later setting wins (a Gradle block that overrides
              an earlier one). `done_if` (a regex, comments ignored) matches when it is already there.
  verify    : checks on the finished APK, read by tools/verify_apk.py.
  jvm_tests : Java tests run on the patched source, by tools/run_jvm_tests.py (CI only).
  {{env:NAME}} inside find / replace / add_files text is filled from the environment variable NAME.

`assumes`, `scan` and `skip_if` always look at upstream's ORIGINAL files, never at another patch's edits, so what one
patch decides never depends on which other patches are in the variant.

patches/_baseline.json has only "assumes" and "scan": what the BUILD depends on (flags, scripts, the app id).
It is checked for every variant.

Safety rules (so the build never ships a half-patched app):
  * Everything is worked out in memory first. Files are written ONLY if every check and edit of every
    chosen patch (and the baseline) succeeded.
  * Paths must stay inside the source tree (no absolute paths, no "..").
  * Any failure ends the run with exit code 2 and a message naming the patch, file and snippet.

Usage:
  sashimi_patch.py --source <upstream source dir> --variant <name>   (patch list from variants.json)
  sashimi_patch.py --source <dir> --patches a,b                      (explicit list)
  add --check to write nothing, --report FILE for a JSON report.
  sashimi_patch.py --lint     checks the patches themselves (valid, long enough anchors, safe paths, no two
                              patches touch the same file) and exits 2 on a problem.
Exit codes: 0 ok, 2 failed.
"""
import argparse
import json
import os
import posixpath
import re
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(os.environ.get("SASHIMI_PATCHER_ROOT") or Path(__file__).resolve().parent.parent)   # the override is for the tests
MIN_ANCHOR = 12   # a shorter snippet is too likely to match something else some day
RX = re.S | re.M


def die(msg):
    print(f"error: {msg}")
    sys.exit(2)


def safe_rel(p):
    """A path inside the source tree: relative, no '..', no drive letter."""
    if not isinstance(p, str) or not p:
        return False
    q = p.replace("\\", "/")
    pp = PurePosixPath(q)
    return not pp.is_absolute() and ".." not in pp.parts and not re.match(r"^[A-Za-z]:", q)


def norm(p):
    return posixpath.normpath(p.replace("\\", "/"))


def expand(s, as_regex=False):
    """{{env:NAME}} becomes the environment variable NAME (a repository name or an app id lives in ONE place,
    the workflow). A missing variable stops the run."""
    def sub(m):
        v = os.environ.get(m.group(1), "")
        if not v:
            die(f"patch text needs the environment variable {m.group(1)}, which is not set")
        return re.escape(v) if as_regex else v
    return re.sub(r"\{\{env:([A-Za-z0-9_]+)\}\}", sub, s)


# a Java string, a char literal, a // comment or a /* */ comment (literals are matched first so "https://x" is not a comment)
JAVA_TOKEN = re.compile(r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|//[^\n]*|/\*.*?\*/""", re.S)


def without_comments(text):
    """Java source with // and /* */ comments blanked (strings are kept): a reworded comment upstream must not stop a build."""
    return JAVA_TOKEN.sub(lambda m: m.group(1) or " ", text)


CODE_SUFFIXES = {".java", ".c", ".h", ".gradle"}


def code_view(rel, text):
    """The text with comments turned into spaces, same length and same lines, so a pattern found here sits at the same
    place in the real file. A comment upstream writes about our spot can then neither be edited nor counted."""
    if PurePosixPath(rel).suffix not in CODE_SUFFIXES:
        return text
    return JAVA_TOKEN.sub(lambda m: m.group(1) if m.group(1) else re.sub(r"[^\n]", " ", m.group(0)), text)


def edit_state(rel, edit, text, done_if):
    """For a regex edit: (how many spots still to change, whether the change is already there)"""
    view = code_view(rel, text)
    n = len(re.findall(edit["regex"], view, RX))
    done = bool(re.search(done_if, view, RX))
    if edit.get("expect", 1) == "1+":
        done = done and n == 0      # done only when no unchanged spot is left
    return n, done


def regex_replace(rel, rx, template, text):
    """re.sub, but spots are found in the code view and the \\1 groups are taken from the real text."""
    out, last = [], 0
    for m in re.finditer(rx, code_view(rel, text), RX):
        out.append(text[last:m.start()])
        out.append(re.sub(r"\\(\d)", lambda g: text[m.start(int(g.group(1))):m.end(int(g.group(1)))], template))
        last = m.end()
    out.append(text[last:])
    return "".join(out)


def java_pattern(text, name):
    """The regex of `Pattern <name> = Pattern.compile("...")` in Java source, as Python reads it, or None."""
    m = re.search(r'Pattern\s+' + re.escape(name) + r'\s*=\s*Pattern\.compile\(\s*"((?:\\.|[^"\\])*)"\s*\)', without_comments(text))
    if not m:
        return None
    return re.sub(r"\\(.)", r"\1", m.group(1))   # undo the Java string escapes (\\d -> \d)


def read(path):
    # bytes in, bytes out: line endings and encoding of upstream files stay exactly as they were
    return path.read_bytes().decode("utf-8", errors="surrogateescape")


def load_patch(pid):
    p = ROOT / "patches" / pid / "patch.json"
    if not p.is_file():
        die(f"no such patch '{pid}' ({p})")
    return json.loads(p.read_text(encoding="utf-8"))


def load_baseline():
    p = ROOT / "patches" / "_baseline.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {"id": "_baseline"}


def all_patch_ids():
    return sorted(d.name for d in (ROOT / "patches").iterdir() if (d / "patch.json").is_file())


# ---------------------------------------------------------------- lint
def lint():
    problems = []
    owner = {}   # normalised file -> patch ids
    for pid in all_patch_ids():
        try:
            p = load_patch(pid)
        except Exception as e:   # noqa: BLE001
            problems.append(f"{pid}: patch.json cannot be read: {e}")
            continue
        if p.get("id") != pid:
            problems.append(f"{pid}: id '{p.get('id')}' does not match its folder name")
        if not p.get("edits") and not p.get("add_files"):
            problems.append(f"{pid}: no edits and no add_files")
        for i, e in enumerate(p.get("edits", []), 1):
            need = ("file", "regex", "replace", "done_if") if "regex" in e else ("file", "append", "done_if") if "append" in e else ("file", "find", "replace")
            if not all(k in e for k in need):
                problems.append(f"{pid}: edit {i} needs {', '.join(need)}")
                continue
            if not safe_rel(e["file"]):
                problems.append(f"{pid}: edit {i}: unsafe path '{e['file']}'")
            if "append" in e:
                try:
                    rx = re.compile(re.sub(r"\{\{env:\w+\}\}", "x", e["done_if"]), RX)
                except re.error as err:
                    problems.append(f"{pid}: edit {i} has a bad regex: {err}")
                else:
                    if len(e["done_if"]) < MIN_ANCHOR:
                        problems.append(f"{pid}: edit {i} done_if is shorter than {MIN_ANCHOR} characters")
                    if not rx.search(code_view(e["file"], e["append"])):
                        problems.append(f"{pid}: edit {i}: done_if does not match its own appended text, so it would be added again on every run")
                owner.setdefault(norm(e["file"]), set()).add(pid)
                continue
            anchor = e.get("regex", e.get("find"))
            if len(anchor) < MIN_ANCHOR:
                problems.append(f"{pid}: edit {i} anchor is shorter than {MIN_ANCHOR} characters")
            if "regex" in e:
                try:
                    re.compile(e["regex"]), re.compile(re.sub(r"\{\{env:\w+\}\}", "x", e["done_if"]))
                except re.error as err:
                    problems.append(f"{pid}: edit {i} has a bad regex: {err}")
                if not (e.get("expect", 1) == "1+" or isinstance(e.get("expect", 1), int)):
                    problems.append(f"{pid}: edit {i}: expect must be a number or \"1+\"")
            elif e["find"] == e["replace"]:
                problems.append(f"{pid}: edit {i} changes nothing")
            owner.setdefault(norm(e["file"]), set()).add(pid)
        for i, f in enumerate(p.get("add_files", []), 1):
            if not safe_rel(f.get("to")) or not safe_rel(f.get("from")):
                problems.append(f"{pid}: add_files {i}: unsafe path")
                continue
            if not (ROOT / "patches" / pid / f["from"]).is_file():
                problems.append(f"{pid}: add_files {i}: '{f.get('from')}' is not in the patch folder")
            owner.setdefault(norm(f["to"]), set()).add(pid)
        for key in ("assumes", "scan", "skip_if", "absent_before"):
            for i, c in enumerate(p.get(key, []), 1):
                if key == "assumes" and "java_pattern" in c:
                    if not c.get("must_match") or not c.get("why") or not safe_rel(c.get("file")):
                        problems.append(f"{pid}: assumes {i} needs file, java_pattern, must_match and why")
                    continue
                try:
                    re.compile(c["regex"])
                except (re.error, KeyError) as e:
                    problems.append(f"{pid}: {key} {i} has a bad regex: {e}")
                    continue
                if not safe_rel(c.get("file") or c.get("glob")):
                    problems.append(f"{pid}: {key} {i}: unsafe path")
                if key != "skip_if" and not c.get("why"):
                    problems.append(f"{pid}: {key} {i} needs a 'why' (it is the message when it breaks)")
    for f, ids in owner.items():
        if len(ids) > 1:
            problems.append(f"patches {sorted(ids)} all edit {f}: patches must not share a file, or they are not independent")
    vs = json.loads((ROOT / "variants.json").read_text(encoding="utf-8"))
    for v in vs:
        for pid in v["patches"]:
            if pid not in all_patch_ids():
                problems.append(f"variant {v['name']}: unknown patch '{pid}'")
    if problems:
        print("LINT FAILED:\n  " + "\n  ".join(problems))
        return 2
    print(f"lint ok: {len(all_patch_ids())} patches, {len(vs)} variants, no shared files")
    return 0


# ---------------------------------------------------------------- apply
class Run:
    def __init__(self, src):
        self.src = src
        self.root = src.resolve()
        self.texts = {}       # file -> text AFTER edits, in memory until everything works
        self.disk = {}        # file -> upstream's original text (what checks look at)
        self.failed = False
        self.report = []

    def check_path(self, rel):
        if not safe_rel(rel) or not (self.root / rel).resolve().is_relative_to(self.root):
            die(f"path '{rel}' is outside the source tree")

    def original(self, rel):
        """Upstream's file as it is on disk, or None."""
        if rel not in self.disk:
            self.check_path(rel)
            f = self.src / rel
            self.disk[rel] = read(f) if f.is_file() else None
        return self.disk[rel]

    def get(self, rel):
        """The file as it is now: after the edits made so far."""
        if rel in self.texts:
            return self.texts[rel]
        t = self.original(rel)
        if t is not None:
            self.texts[rel] = t
        return t

    def say(self, pid, msg):
        print(f"[{pid}] {msg}")

    def fail(self, entry, pid, msg):
        self.failed = True
        entry["status"] = "failed"
        entry.setdefault("problems", []).append(msg)
        self.say(pid, "FAILED: " + msg)

    def checks(self, patch, entry):
        """assumes and scan, against upstream's ORIGINAL files"""
        pid = patch.get("id", "?")
        ok = True
        for c in patch.get("assumes", []):
            t = self.original(c["file"])
            if "java_pattern" in c:
                # behaviour, not wording: the app's own regex must still accept these examples
                rx = None if t is None else java_pattern(t, c["java_pattern"])
                bad = c["must_match"] if rx is None else [x for x in c["must_match"] if not re.fullmatch(rx, x)]
                if bad:
                    self.fail(entry, pid, f"ASSUMPTION BROKEN: {c['why']}  ({c['file']}: Pattern {c['java_pattern']} " + ("was not found" if rx is None else f"no longer accepts {bad}") + ")")
                    ok = False
                continue
            if t is None or not re.search(c["regex"], t, RX):
                self.fail(entry, pid, f"ASSUMPTION BROKEN: {c['why']}  (looked in {c['file']} for /{c['regex'][:90]}/)")
                ok = False
        for c in patch.get("scan", []):
            self.check_path(c["glob"].replace("**", "x").replace("*", "x"))
            n = 0
            for f in sorted(self.src.glob(c["glob"])):
                if f.is_file():
                    t = self.original(f.relative_to(self.src).as_posix())
                    if t is not None:
                        if f.suffix == ".java":
                            t = without_comments(t)
                        n += len(re.findall(c["regex"], t, RX))
            if n != c["count"]:
                self.fail(entry, pid, f"UPSTREAM CODE CHANGED: {c['why']}  (expected {c['count']} of /{c['regex'][:80]}/ in {c['glob']}, found {n})")
                ok = False
        return ok

    @staticmethod
    def _is_done(find, rep, t):
        """The edit is already in the text: the replacement is there and the old snippet is gone (or is part of the replacement)."""
        return rep != find and rep in t and (find not in t or find in rep)

    def already_applied(self, patch):
        edits, files = patch.get("edits", []), patch.get("add_files", [])
        if not edits and not files:
            return False
        for e in edits:
            t = self.original(e["file"])
            if t is None:
                return False
            if "append" in e:
                if not re.search(expand(e["done_if"], as_regex=True), code_view(e["file"], t), RX):
                    return False
            elif "regex" in e:
                if not edit_state(e["file"], e, t, expand(e["done_if"], as_regex=True))[1]:
                    return False
            elif not self._is_done(expand(e["find"]), expand(e["replace"]), t):
                return False
        for f in files:
            body = expand((ROOT / "patches" / patch["id"] / f["from"]).read_bytes().decode("utf-8"))
            if self.original(f["to"]) != body:
                return False
        return True

    def apply(self, patch):
        pid = patch["id"]
        entry = {"patch": pid, "status": "applied", "edits": []}
        self.report.append(entry)

        if self.already_applied(patch):
            entry["status"] = "already-applied"
            self.say(pid, "already applied: nothing to do")
            return

        skip = patch.get("skip_if", [])
        if skip and all((self.original(s["file"]) is not None and re.search(s["regex"], code_view(s["file"], self.original(s["file"])), RX)) for s in skip):
            entry["status"] = "upstream-has-it"
            self.say(pid, "upstream already has this feature: patch skipped")
            return

        for c in patch.get("absent_before", []):
            t = self.original(c["file"])
            if t is not None and re.search(c["regex"], code_view(c["file"], t), RX):
                self.fail(entry, pid, f"UPSTREAM ADDED PART OF THIS: {c['why']}  ({c['file']})")
                return

        if not self.checks(patch, entry):
            return   # the edits would be built on ground that moved: do not even try

        staged = {}   # edits of this patch, kept apart until all of them fit

        def cur(rel):
            return staged[rel] if rel in staged else self.get(rel)

        for i, e in enumerate(patch.get("edits", []), 1):
            f = e["file"]
            self.check_path(f)
            tag = f"edit {i} ({f})"
            t = cur(f)
            if t is None:
                entry["edits"].append({"n": i, "file": f, "result": "file-missing"})
                self.fail(entry, pid, f"{tag}: file not found")
                continue
            if "append" in e:
                if re.search(expand(e["done_if"], as_regex=True), code_view(f, t), RX):
                    res = "already-applied"
                else:
                    staged[f] = t.rstrip("\r\n") + "\n\n" + expand(e["append"]).strip("\n") + "\n"
                    res = "applied"
                entry["edits"].append({"n": i, "file": f, "result": res})
                self.say(pid, f"{tag}: " + ("ok (added at the end)" if res == "applied" else "already there"))
                continue
            rep = expand(e["replace"])
            rx = e.get("regex")
            find = rx if rx else expand(e["find"])
            if rx:
                expect = e.get("expect", 1)
                n, done = edit_state(f, e, t, expand(e["done_if"], as_regex=True))
                fits = n >= 1 if expect == "1+" else n == expect
            else:
                n = t.count(find)
                done = self._is_done(find, rep, t)
                fits = n == 1
            if done:
                res = "already-applied"
            elif fits:
                staged[f] = regex_replace(f, rx, rep, t) if rx else t.replace(find, rep, 1)
                res = "applied"
            elif n == 0:
                res = "anchor-not-found"
                self.fail(entry, pid, f"{tag}: the snippet to change is gone (upstream changed this code). Looked for: " + find[:140].replace("\n", "\\n"))
            else:
                res = "anchor-ambiguous"
                self.fail(entry, pid, f"{tag}: the snippet appears {n} times, so it is not safe to pick one: " + find[:140].replace("\n", "\\n"))
            entry["edits"].append({"n": i, "file": f, "result": res})
            if res in ("applied", "already-applied"):
                self.say(pid, f"{tag}: " + ("ok" if res == "applied" else "already there"))

        for j, nf in enumerate(patch.get("add_files", []), 1):
            self.check_path(nf["to"])
            body = expand((ROOT / "patches" / pid / nf["from"]).read_bytes().decode("utf-8"))
            have = cur(nf["to"])
            if have is None:
                staged[nf["to"]] = body
                res = "applied"
            elif have == body:
                res = "already-applied"
            else:
                res = "file-exists-different"
                self.fail(entry, pid, f"new file {j} ({nf['to']}): a different file with this name already exists (upstream added one)")
            entry["edits"].append({"n": f"file{j}", "file": nf["to"], "result": res})
            if res != "file-exists-different":
                self.say(pid, f"new file {j} ({nf['to']}): " + ("ok" if res == "applied" else "already there"))

        if entry["status"] != "failed":
            self.texts.update(staged)   # the patch fitted completely


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", help="folder holding the upstream source tree")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--patches", help="comma separated patch ids")
    g.add_argument("--variant", help="a variant name from variants.json")
    ap.add_argument("--check", action="store_true", help="test only, write nothing")
    ap.add_argument("--report", help="write a JSON report to this file")
    ap.add_argument("--lint", action="store_true", help="check the patches themselves")
    a = ap.parse_args()

    if a.lint:
        return lint()
    if not a.source or not (a.patches or a.variant):
        ap.error("--source and one of --variant / --patches are needed")

    src = Path(a.source)
    if a.variant:
        variants = json.loads((ROOT / "variants.json").read_text(encoding="utf-8"))
        match = [v for v in variants if v["name"] == a.variant]
        if not match:
            die(f"no variant '{a.variant}' in variants.json")
        ids = match[0]["patches"]
    else:
        ids = [x for x in a.patches.split(",") if x]

    run = Run(src)

    base = load_baseline()
    base["id"] = "_baseline"
    bentry = {"patch": "_baseline", "status": "ok", "edits": []}
    run.report.append(bentry)
    if run.checks(base, bentry):
        print("[_baseline] the build's own dependencies are as expected")

    for pid in ids:
        run.apply(load_patch(pid))

    if a.report:
        Path(a.report).write_text(json.dumps({"ok": not run.failed, "variant": a.variant, "patches": run.report}, indent=2), encoding="utf-8")

    if run.failed:
        print("\nRESULT: FAILED. Nothing was written.")
        return 2
    if a.check:
        print("\nRESULT: ok (check only, nothing written).")
        return 0
    written = 0
    for rel, text in run.texts.items():
        f = src / rel
        if not f.exists() or read(f) != text:
            run.check_path(rel)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(text.encode("utf-8", errors="surrogateescape"))
            written += 1
    print(f"\nRESULT: ok, {written} file(s) changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SASHIMI LAB: "Try a new game" on the phone. Makes the provisional profile of a game with no profile in dm/games from the game's own files, and finishes it after the split.
# The app runs this file IN-PROCESS (PackService: runpy.run_path with sys.argv set and run_name '__main__'), never as a subprocess. Nothing here starts one, and the modules it
# calls must not: pack_dump.clone runs `cp` through subprocess, so this file never calls pack_dump.exefs (its own copy is in _plain_exefs).
# Usage:
#   lab_profile.py survey <dump> <version> <root> <TITLEID> <name>
#       <dump>: a dump folder, a .nup file or an NSP-direct folder (scripts/pack_dump.py reads them all); <version>: the title version in decimal, "" = the newest one.
#       Writes <root>/<TITLEID>/: game.tsv and the empty shader tables (build_ipa_from_nsp.write_profile), row.tsv (shader count 0 until finish), lab.tsv
#       (state surveyed, verdict ok). A game the app cannot try (32-bit, no code, no RomFS) gets lab.tsv with a verdict and a sentence for the player; exit 0.
#       An unexpected error: lab.tsv verdict error, the traceback printed, exit 1.
#   lab_profile.py finish <root> <TITLEID> <split dir>
#       Copies the split's shader tables into the profile, counts its shader keys, rewrites row.tsv with the count, writes profile.bin
#       (dm/peanuts/profile/gen_runtime_profile.py) and sets lab.tsv state ready. No shaders: state failed, verdict no-shaders (exit 0). Error: exit 1.
# Both touch <root>/.generation after writing, so the launcher re-reads the rows. Formats: android/app/src/main/java/dev/peanuts/lab/Experimental.java and sashimi/LAB-DESIGN.md.
# Run in-process by the app; a failed try has no row.tsv (Experimental.java), so _fail removes it.
import os, re, shutil, sys, time, traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SEARCH = ['dm/games', 'dm/tools', 'scripts', 'dm/peanuts/profile']   # in-process imports: profile_guess, pack_dump, build_ipa_from_nsp (write_profile), gen_runtime_profile

S_SURVEYED, S_READY, S_FAILED = 'surveyed', 'ready', 'failed'
V_OK, V_32BIT, V_NO_CODE, V_NO_SHADERS, V_ERROR = 'ok', '32bit', 'no-code', 'no-shaders', 'error'
WHY_NO_CODE = 'This file has no game code the app can read.'
WHY_32BIT = 'This is a 32-bit game. Peanuts Native runs only 64-bit Switch games.'
WHY_NO_SHADERS = "The app found no shaders it can read in this game's files, so it cannot be tried yet."
WHY_READ = "The app could not read this game's files: "
WHY_FINISH = "The app could not finish this game's profile: "
# the shader tables the split writes (copied from the split dir); shader_map.tsv.conflicts.tsv only when the split made it
TABLES = ('shader_map.tsv', 'shader_facts.tsv', 'shader_pairs.tsv', 'pso_pairs.tsv', 'shader_map.tsv.conflicts.tsv')


class Stop(Exception):
    """The try ends with a verdict the player reads (lab.tsv why): not a crash, so exit 0"""
    def __init__(self, verdict, why):
        super().__init__(why); self.verdict, self.why = verdict, why


def _split(line):   # Groovy's String.split('\t'): trailing empty fields dropped (build.gradle reads game.tsv that way)
    parts = line.split('\t')
    while parts and parts[-1] == '': parts.pop()
    return parts


def _name(s):   # a name in row.tsv and game.tsv: no tabs, line breaks, backslashes or double quotes (build.gradle nxProfiles)
    return re.sub(r'[\t\r\n\\]', ' ', str(s).replace('"', ''))


def _value(s):   # a lab.tsv value: one line (Experimental.writeLab)
    return re.sub(r'[\t\r\n]', ' ', str(s))


def builds_field(game_tsv):
    """The builds field of a row.tsv, from a game.tsv's build rows as android/app/build.gradle buildsOf writes it: per build "<digits of the version>
    [@<display version, only when it is 1.2.3 like>] <module=build ID> ...", the builds joined by ';'"""
    out = []
    for line in game_tsv.splitlines():
        if not line.startswith('build\t'): continue
        c = _split(line)
        ver = c[1] if len(c) > 1 else ''
        m = re.search('[0-9]+', ver)
        head = m.group() if m else ver
        if len(c) > 2 and re.fullmatch(r'[0-9]+(\.[0-9]+)+', c[2]): head += ' @' + c[2]
        out.append(head + ' ' + ' '.join(c[3:]))
    return ';'.join(out)


def shader_keys(map_text):
    """The shader keys of a shader_map.tsv: the unique fourth column of its data lines (build.gradle shaderKeysOf; a game without shader_seen.tsv)"""
    keys = set()
    for line in map_text.splitlines():
        if not line or line.startswith('#') or line.startswith('package\t'): continue
        c = _split(line)
        if len(c) > 3: keys.add(c[3])
    return keys


def read_lab(folder):   # lab.tsv as a dict (empty when absent), read as Experimental.lab does
    out = {}
    try: text = (folder / 'lab.tsv').read_text(encoding='utf-8', errors='replace')
    except OSError: return out
    for line in text.split('\n'):
        t = line.find('\t')
        if t > 0: out[line[:t].strip()] = line[t + 1:].strip()
    return out


def _write(path, text):   # whole file at once (the launcher may read it meanwhile), '\n' line ends on every host
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(text.encode('utf-8'))
    os.replace(tmp, path)


def write_lab(folder, values):
    _write(folder / 'lab.tsv', ''.join(f'{k}\t{_value(v)}\n' for k, v in values.items()))


def write_row(folder, tid, name, shaders, builds):
    """row.tsv: one NX_PROFILES row (TITLEID, name, shader count, shader inputs, builds); the shader inputs stay 'unknown' as build.gradle's fallback"""
    _write(folder / 'row.tsv', f'{tid.upper()}\t{_name(name)}\t{shaders}\tunknown\t{builds}\n')


def touch(root):
    root.mkdir(parents=True, exist_ok=True)
    _write(root / '.generation', str(int(time.time() * 1000)))


def _short(e):   # the error in one line, for the player
    return ' '.join(str(e).split())[:200] or type(e).__name__


def _fail(root, folder, verdict, why, values):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'row.tsv').unlink(missing_ok=True)   # a failed try has no row (the launcher lists rows only)
    write_lab(folder, {'state': S_FAILED, 'verdict': verdict, 'why': why, **values})
    touch(root)


def _paths():
    for d in SEARCH:
        p = str(REPO / d)
        if p not in sys.path: sys.path.insert(0, p)


def _modules():   # survey's modules: pack_dump (the dump's layout), profile_guess (the guesses), build_ipa_from_nsp (write_profile, EMPTY_TABLES)
    _paths()
    import pack_dump, profile_guess, build_ipa_from_nsp
    return pack_dump, profile_guess, build_ipa_from_nsp


def _plain_exefs(exefs, dst, pack_dump):
    """The code modules as a plain folder: exefs itself, or (inside a NUP or NSP package) a copy of its files, which the reader takes as files"""
    if not pack_dump.in_nup(exefs / 'main'): return exefs
    dst.mkdir(parents=True, exist_ok=True)
    for f in sorted(exefs.iterdir()):
        if f.is_file() and not f.name.startswith('.'): (dst / f.name).write_bytes(f.read_bytes())
    return dst


def _survey(dump, version, root, folder, tid, name, values):
    pack_dump, pg, bi = _modules()
    folder.mkdir(parents=True, exist_ok=True)
    for stale in ('game.tsv', 'row.tsv'): (folder / stale).unlink(missing_ok=True)   # a new survey regenerates them
    survey_dir = folder / 'survey'
    shutil.rmtree(survey_dir, ignore_errors=True)
    if not pack_dump.nup.is_nup(dump) and not any((v / 'exefs/main.npdm').is_file() for v in [pack_dump.base_dir(dump), *pack_dump.updates(dump).values()]):
        raise Stop(V_NO_CODE, WHY_NO_CODE)
    app, vers, dlc = pack_dump.scan(dump)
    ver = int(version) if version.strip() else max(vers, default=0)
    if ver and ver not in vers: raise pack_dump.Error(f'no updates/{ver} (have: {", ".join(map(str, sorted(vers))) or "none"})')
    if f'{app:016X}' != tid: raise ValueError(f'the dump holds title {app:016X}, not {tid}')
    values['version'] = str(ver)
    exefs = pack_dump.version_part(dump, vers, ver, 'exefs')
    romfs = pack_dump.version_part(dump, vers, ver, 'romfs')
    if not ((exefs / 'main').is_file() and (exefs / 'main.npdm').is_file()): raise Stop(V_NO_CODE, WHY_NO_CODE)
    if not pg.aarch64(exefs / 'main.npdm'): raise Stop(V_32BIT, WHY_32BIT)
    ex = _plain_exefs(exefs, survey_dir / 'ExeFS', pack_dump)
    # path, size and first 32 bytes of each RomFS file: the manifest profile_guess.facts_of reads (build_ipa_from_nsp survey writes the same)
    survey_dir.mkdir(parents=True, exist_ok=True)
    lines = ['# path\tbytes\tfirst 32 bytes (hex)']
    for path, size, head in pg.romfs_files(romfs): lines.append(f'{path}\t{size}\t{head.hex()}')
    if len(lines) == 1: raise Stop(V_ERROR, WHY_READ + 'no RomFS files were found.')
    manifest = survey_dir / 'romfs_manifest.tsv'
    _write(manifest, '\n'.join(lines) + '\n')
    F = pg.facts_of(ex, manifest)
    f = {'F': F, 'name': _name(name) if name != tid else '', 'display': '?', 'version': f'v{ver}', 'survey': time.strftime('%Y-%m-%d')}
    bi.pg = pg   # write_profile reads the profile_guess module as pg (build_ipa_from_nsp's global)
    bi.write_profile(folder, app, f)   # game.tsv + the empty tables, as the PC build writes them
    shutil.rmtree(survey_dir, ignore_errors=True)
    builds = builds_field((folder / 'game.tsv').read_text(encoding='utf-8'))
    write_row(folder, tid, name or tid, 0, builds)
    write_profile_bin(root, folder)   # the rewrite step, before the split, reads the profile (GenericProfile: DM_PROFILE_PATH); finish writes it again with the tables
    write_lab(folder, {'state': S_SURVEYED, 'verdict': V_OK, 'why': '', **values})
    touch(root)


def write_profile_bin(root, folder):
    """profile.bin, the generic host's runtime profile, from the folder's game.tsv and tables (gen_runtime_profile.build_profile_bytes, as the PC build makes it)"""
    _paths()
    os.environ['DM_GAMES_DIR'] = str(root)   # the profile's folder is found through dm/games/game.py as the build finds it
    import game, gen_runtime_profile
    try:
        data = gen_runtime_profile.build_profile_bytes(game.Game(folder))
    except SystemExit as e:   # the generator stops with sys.exit and a sentence; in-process that must not end the packer
        raise RuntimeError(str(e.code)) from None
    tmp = folder / 'profile.bin.tmp'
    tmp.write_bytes(data)
    os.replace(tmp, folder / 'profile.bin')


def survey(dump, version, root, tid, name):
    root, tid = Path(root), tid.upper()
    folder = root / tid
    values = {'name': _value(name or tid)}
    try:
        _survey(Path(dump), version, root, folder, tid, name, values)
        return 0
    except Stop as s:
        _fail(root, folder, s.verdict, s.why, values)
        return 0
    except Exception as e:
        traceback.print_exc()
        _fail(root, folder, V_ERROR, WHY_READ + _short(e), values)
        return 1


def finish(root, tid, split):
    root, tid = Path(root), tid.upper()
    folder, split = root / tid, Path(split)
    lab = read_lab(folder)
    keep = {k: lab[k] for k in ('name', 'version') if k in lab}   # the survey's name and version stay
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for n in TABLES:
            if (split / n).is_file(): shutil.copyfile(split / n, folder / n)
        map_file = folder / 'shader_map.tsv'
        keys = shader_keys(map_file.read_text(encoding='utf-8', errors='replace')) if map_file.is_file() else set()
        if not keys:
            _fail(root, folder, V_NO_SHADERS, WHY_NO_SHADERS, keep)
            return 0
        builds = builds_field((folder / 'game.tsv').read_text(encoding='utf-8'))
        write_row(folder, tid, keep.get('name') or tid, len(keys), builds)
        write_profile_bin(root, folder)
        write_lab(folder, {'state': S_READY, 'verdict': V_OK, 'why': '', **keep})
        touch(root)
        return 0
    except Exception as e:
        traceback.print_exc()
        _fail(root, folder, V_ERROR, WHY_FINISH + _short(e), keep)
        return 1


def cli(argv):   # the exit code
    if len(argv) == 6 and argv[0] == 'survey': return survey(*argv[1:])
    if len(argv) == 4 and argv[0] == 'finish': return finish(*argv[1:])
    print('usage: lab_profile.py survey <dump> <version> <root> <TITLEID> <name> | finish <root> <TITLEID> <split dir>', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(cli(sys.argv[1:]))

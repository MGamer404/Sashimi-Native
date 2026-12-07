"""SASHIMI LAB: scripts/lab_profile.py's parts that need no game files: the row.tsv builds field, the shader key count, the lab.tsv / row.tsv writers,
and the verdicts that stop before any game file is read (no code, no shaders). Also checks that the script starts no subprocess."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / 'scripts/lab_profile.py'
spec = importlib.util.spec_from_file_location('lab_profile', SCRIPT)
lab = importlib.util.module_from_spec(spec); spec.loader.exec_module(lab)

TID = '0100000000ABC000'

GAME_TSV = '\n'.join([
    '# Provisional game profile',
    'title_id\t0100000000ABC000',
    'build\tv655360\t1.2.0\tmain=aabbccdd\tsdk=11223344',
    'build\tv0\t?\tmain=1122',
    'build\tv131072\t\tmain=9988',
    'modules\tmain sdk',
    '',
])


class BuildsField(unittest.TestCase):
    def test_version_digits_display_and_modules(self):
        self.assertEqual(lab.builds_field(GAME_TSV),
                         '655360 @1.2.0 main=aabbccdd sdk=11223344;0 main=1122;131072 main=9988')

    def test_no_build_rows(self):
        self.assertEqual(lab.builds_field('title_id\t0100000000ABC000\n'), '')


class ShaderKeys(unittest.TestCase):
    MAP = '\n'.join([
        '# kind: evidence  provisional profile: filled by the shader split',
        'package\tindex\tstage\tdm_ctl_sha16\tsource',
        'pkgA\t0\tvs\tabc123\tx',
        'pkgA\t1\tps\tdef456\tx',
        'pkgB\t2\tvs\tabc123\tx',
        'short\tline\tonly',
        '',
    ])

    def test_unique_fourth_column(self):
        self.assertEqual(lab.shader_keys(self.MAP), {'abc123', 'def456'})

    def test_header_only_has_no_keys(self):
        self.assertEqual(lab.shader_keys('# comment\npackage\tindex\tstage\tdm_ctl_sha16\tsource\n'), set())


class Writers(unittest.TestCase):
    def test_lab_round_trip_one_line_per_key(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / TID
            folder.mkdir()
            lab.write_lab(folder, {'state': 'surveyed', 'verdict': 'ok', 'why': '', 'name': 'A\tB', 'version': '0'})
            raw = (folder / 'lab.tsv').read_bytes()
            self.assertNotIn(b'\r', raw)
            self.assertEqual(lab.read_lab(folder), {'state': 'surveyed', 'verdict': 'ok', 'why': '', 'name': 'A B', 'version': '0'})

    def test_row_is_one_line_with_five_fields(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / TID
            folder.mkdir()
            lab.write_row(folder, TID, 'Say "hi"\\ now\tok', 7, '655360 @1.2.0 main=aabbccdd')
            text = (folder / 'row.tsv').read_text(encoding='utf-8')
            self.assertEqual(text.count('\n'), 1)
            fields = text.rstrip('\n').split('\t')
            self.assertEqual(fields, [TID, 'Say hi  now ok', '7', 'unknown', '655360 @1.2.0 main=aabbccdd'])

    def test_touch_writes_milliseconds(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'experimental'
            lab.touch(root)
            self.assertTrue((root / '.generation').read_text().isdigit())


class Verdicts(unittest.TestCase):
    def test_empty_dump_is_no_code(self):
        with tempfile.TemporaryDirectory() as d:
            root, dump = Path(d) / 'experimental', Path(d) / 'dump'
            dump.mkdir()
            self.assertEqual(lab.survey(str(dump), '', str(root), TID, 'Name'), 0)
            got = lab.read_lab(root / TID)
            self.assertEqual(got['state'], 'failed')
            self.assertEqual(got['verdict'], 'no-code')
            self.assertEqual(got['why'], 'This file has no game code the app can read.')
            self.assertFalse((root / TID / 'row.tsv').exists())

    def test_finish_without_shaders_keeps_name_and_version(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'experimental'
            folder, split = root / TID, Path(d) / 'split'
            folder.mkdir(parents=True)
            split.mkdir()
            lab.write_lab(folder, {'state': 'surveyed', 'verdict': 'ok', 'why': '', 'name': 'Game', 'version': '655360'})
            (split / 'shader_map.tsv').write_text('package\tindex\tstage\tdm_ctl_sha16\tsource\n', encoding='utf-8')
            self.assertEqual(lab.finish(str(root), TID, str(split)), 0)
            got = lab.read_lab(folder)
            self.assertEqual((got['state'], got['verdict'], got['name'], got['version']), ('failed', 'no-shaders', 'Game', '655360'))
            self.assertFalse((folder / 'row.tsv').exists())


class NoSubprocess(unittest.TestCase):
    def test_script_starts_no_process(self):
        text = SCRIPT.read_text(encoding='utf-8')
        for word in ('import subprocess', 'os.system', 'multiprocessing', 'Popen'):
            self.assertNotIn(word, text)


if __name__ == '__main__':
    unittest.main()

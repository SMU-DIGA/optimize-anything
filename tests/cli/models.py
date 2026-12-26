#!/usr/bin/env python3
"""`oa solve MODEL.mps` without options: the native search, no proof for the model and no Python inside."""
from fractions import Fraction
import json
import os
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.tracks.check import mip  # noqa: E402

BIN = Path(os.environ.get('OA_BIN', ROOT/'target/debug/optimize-anything')).resolve()


def cover(rng, rows=30, columns=60):
    """Every row lies in at least one column."""
    sets = [set(rng.sample(range(rows), 5)) for _ in range(columns)]
    for i in range(rows):
        sets[i % columns].add(i)
    lines = ['NAME COVER', 'ROWS', ' N C', *(f' G R{i}' for i in range(rows)), 'COLUMNS', " M 'MARKER' 'INTORG'"]
    for j, inside in enumerate(sets):
        lines += [f' X{j} C {rng.randint(1, 9)}', *(f' X{j} R{i} 1' for i in sorted(inside))]
    lines += [" N 'MARKER' 'INTEND'", 'RHS', *(f' B R{i} 1' for i in range(rows)), 'BOUNDS', *(f' BV W X{j}' for j in range(columns))]
    return '\n'.join([*lines, 'ENDATA', '']).encode()


# min 2 x - y with x + y <= 7/2, x <= 2 and an integer y: the optimum is x = 0, y = 3.
SMALL = b"NAME S\nROWS\n N C\n L A\nCOLUMNS\n x C 2 A 1\n M 'MARKER' 'INTORG'\n y C -1 A 1\n N 'MARKER' 'INTEND'\nRHS\n R A 3.5\nBOUNDS\n UP B x 2\n UP B y 9\nENDATA\n"
EMPTY = SMALL.replace(b'ENDATA', b' LO B y 5\nENDATA')


class Models(unittest.TestCase):
    def run_cli(self, raw, *options):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'model.mps'
            path.write_bytes(raw)
            # An interpreter that does not exist: this way needs none.
            return subprocess.run([BIN, 'solve', path, *options], capture_output=True, text=True, timeout=60,
                                  env={**os.environ, 'OA_MPS_PYTHON': '/nonexistent/python'})

    def answer(self, raw, *options):
        run = self.run_cli(raw, '--json', *options)
        self.assertEqual(run.returncode, 0, run.stderr[:500])
        found = json.loads(run.stdout)
        result = found['result']
        self.assertTrue(found['verification']['accepted'])
        self.assertEqual(found['verification']['claim'], result['claim'])
        checked = mip.check(raw, dict(solution=result['solution'], evidence={}))
        self.assertEqual(Fraction(result['objective']), checked['objective'])
        self.assertEqual(result['violation'] == '0', checked['exact_feasible'])
        return result

    def test_rows_with_an_indicator(self):
        """x + y <= 3 counts only while z is 1, which would save 1 but costs 1/2."""
        raw = (b"NAME I\nROWS\n N C\nLAZYCONS\n L A\nCOLUMNS\n M 'MARKER' 'INTORG'\n x C -1 A 1\n y C -1 A 1\n z C -0.5\n N 'MARKER' 'INTEND'\n"
               b"RHS\n R A 3\nBOUNDS\n UP B x 2\n UP B y 2\n BV B z\nINDICATORS\n IF A z 1\nENDATA\n")
        result = self.answer(raw, '--time-limit', '1')
        self.assertEqual((result['objective'], result['solution'], result['claim']), ('-4', ['2', '2', '0'], 'exact_feasible'))
        self.assertIsNone(result['global_bound'])

    def test_a_small_model(self):
        result = self.answer(SMALL, '--time-limit', '2')
        self.assertEqual((result['columns'], result['objective'], result['violation']), (['x', 'y'], '-3', '0'))

    def test_the_bound_is_below_the_plan_and_the_method_has_a_theorem(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                result = self.answer(cover(random.Random(seed)), '--time-limit', '5')
                self.assertEqual(result['method'], 'set-cover')
                self.assertGreater(result['guarantee']['factor'], 1)
                bound, value = Fraction(result['global_bound']), Fraction(result['objective'])
                self.assertLessEqual(bound, value)
                self.assertEqual(Fraction(result['absolute_gap']), value - bound)
                self.assertEqual(result['claim'], 'exact_optimal' if bound == value else 'certified_global_gap')

    def test_a_model_of_no_special_kind_gets_a_bound(self):
        """Whole and continuous columns, rows of all kinds and decimals. The bound comes from a tree, which the command replays."""
        rng = random.Random(5)
        n, m = 40, 25
        lines = ['NAME G', 'ROWS', ' N C', *(f' {"LG"[i % 2]} R{i}' for i in range(m)), 'COLUMNS', " M 'MARKER' 'INTORG'"]
        for j in range(n):
            if j == 30:
                lines.append(" N 'MARKER' 'INTEND'")
            rows = [f' X{j} R{i} {rng.randint(1, 40)/4 if i % 2 else rng.randint(1, 30)/10}' for i in range(m) if rng.random() < .5]
            lines += [f' X{j} C {rng.randint(20, 90)/10}', *rows]
        lines += ['RHS', *(f' B R{i} {rng.randint(60, 90) if i % 2 else rng.randint(80, 120)}.5' for i in range(m)), 'BOUNDS', *(f' UP W X{j} {rng.randint(1, 4)}' for j in range(n))]
        result = self.answer('\n'.join([*lines, 'ENDATA', '']).encode(), '--time-limit', '5')
        self.assertEqual(result['method'], 'portfolio')
        self.assertLessEqual(Fraction(result['global_bound']), Fraction(result['objective']))
        self.assertLess(result['relative_gap'], .2)

    def test_the_text_says_what_is_known(self):
        run = self.run_cli(cover(random.Random(7)), '--time-limit', '5')
        self.assertEqual(run.returncode, 0, run.stderr[:500])
        for part in ('找到方案', '满足全部约束', '算法保证', '共 60 个变量'):
            self.assertIn(part, run.stdout)
        self.assertNotIn('全局最优', run.stdout)
        self.assertEqual('--prove' in run.stdout, '因此这是最优方案' not in run.stdout)

    def test_no_plan_is_no_claim(self):
        run = self.run_cli(EMPTY, '--json', '--time-limit', '1')
        self.assertEqual((run.returncode, run.stdout), (1, ''))
        self.assertIn('没有找到可行方案', run.stderr)
        self.assertIn('--prove', run.stderr)

    def test_a_proof_needs_the_other_engine(self):
        for option in ('--prove', '--tree', '--no-tree', '--adaptive', '--joint', '--hybrid', '--rsi-trace'):
            with self.subTest(option=option):
                run = self.run_cli(SMALL, '--json', option)
                self.assertEqual((run.returncode, run.stdout), (1, ''))
                self.assertNotIn('没有找到可行方案', run.stderr)

    def test_bad_input_is_refused(self):
        for raw in (b'', b'NAME\nENDATA\n', SMALL.replace(b'3.5', b'nan'), SMALL.replace(b'ENDATA', b''), b'\xff'):
            self.assertEqual(self.run_cli(raw, '--time-limit', '1').returncode, 1)
        for options in (('--prove', '--prove'), ('--time-limit', '0'), ('--prove', '--time-limit', '5')):
            self.assertEqual(self.run_cli(SMALL, *options).returncode, 1, options)


if __name__ == '__main__':
    unittest.main()

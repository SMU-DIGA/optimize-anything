"""Exact packing bounds, adversarial evidence and independent CLI replay."""
from copy import deepcopy
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check, pattern61
from milp import verify

RAW = b"""NAME BOX
ROWS
 N C
 L A
 E TOTAL
 L B
COLUMNS
 G C 1 A -5
 I A 2 TOTAL 1
 H C 1 B -5
 J B 2 TOTAL 1
RHS
 R TOTAL 3 C -0.125
BOUNDS
 BV U G
 UI U I 3
 BV U H
 UI U J 3
ENDATA
"""
CERT = dict(kind='pattern_prices', weights=['1/2'])


class PackingBounds(unittest.TestCase):
    def test_bound_with_offset_matches_enumeration(self):
        p = check.read(RAW)
        costs = []
        for x in product(*(range(int(v)+1) for v in p['upper'])):
            try:
                costs.append(verify.objective(p, x))
            except ValueError:
                pass
        self.assertEqual(min(costs), F(17, 8))
        self.assertEqual(pattern61.verify(p, CERT), min(costs))
        self.assertEqual(pattern61.verify(p, dict(CERT, weights=['-1/2'])), F(-7, 8))

    def test_tampering_and_limits(self):
        p = check.read(RAW)
        for change in (dict(extra=True), dict(weights=[]), dict(weights=[1]),
                       dict(weights=['2/4']), dict(weights=['0.5']), dict(weights=['1']),
                       dict(weights=['500000001/1000000000']), dict(weights=['1/1000000001'])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                pattern61.verify(p, dict(CERT, **change))
        for field, j, value in [('integer', 3, False), ('upper', 0, 2),
                                ('lower', 1, -1), ('cost', 2, 0), ('cost', 1, -1),
                                ('rows', 2, (None, {2: -6, 3: 2}, 0)),
                                ('rows', 2, (None, {0: -5, 3: 2}, 0)),
                                ('rows', 1, (3, {1: 1}, 3))]:
            q = deepcopy(p)
            q[field][j] = value
            with self.subTest(field=field, j=j), self.assertRaises(ValueError):
                pattern61.verify(q, CERT)
        p['upper'][1] = None
        p['rows'][0][1][0] = -10**20
        with self.assertRaisesRegex(ValueError, 'enumeration limit'):
            pattern61.verify(p, CERT)

    def test_cli_rechecks_weights_without_numeric_packages(self):
        binary = os.getenv('OA_BIN', ROOT/'target/debug/optimize-anything')
        with TemporaryDirectory() as directory:
            model, proof = Path(directory)/'box.mps', Path(directory)/'box.json'
            model.write_bytes(RAW)
            for weight, code in [('1/2', 0), ('2/3', 1)]:
                evidence = dict(point=['1','1','1','2'], prices=None,
                                cuts=dict(CERT, weights=[weight]))
                proof.write_text(json.dumps(dict(format=check.SCHEMA, sha256=sha256(RAW).hexdigest(),
                                                 evidence=evidence)))
                result = subprocess.run([binary, 'verify', proof, '--model', model, '--json'],
                                        capture_output=True, timeout=20)
                self.assertEqual(result.returncode, code, result.stderr)
                if code == 0:
                    self.assertEqual(json.loads(result.stdout)['claim'], 'exact_integer_optimal')


if __name__ == '__main__':
    unittest.main()

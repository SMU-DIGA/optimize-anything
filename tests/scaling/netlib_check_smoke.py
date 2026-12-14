#!/usr/bin/env python3
"""Check the larger LP import boundary and replay Netlib evidence offline."""
import csv
from fractions import Fraction
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/scaling'))
import netlib_check as check


class NetlibCheck(unittest.TestCase):
    def test_import_limits(self):
        body = ''.join(f' x{i} row 1\n' for i in range(65))
        plain = f'NAME m\nROWS\n N c\n L row\nCOLUMNS\n{body}RHS\n rhs row 2\nENDATA\n'
        with self.assertRaisesRegex(ValueError, 'dimensions'):
            check.load_mps(plain.encode(), 'm')
        model = check.load_mps(plain.encode(), 'm', expanded_lp=True)
        self.assertEqual(len(model['variables']), 65)
        self.assertEqual({v['upper'] for v in model['variables']}, {'2'})
        mixed = plain.replace(body, " start 'MARKER' 'INTORG'\n" + body + " end 'MARKER' 'INTEND'\n")
        with self.assertRaisesRegex(ValueError, 'dimensions'):
            check.load_mps(mixed.encode(), 'm', expanded_lp=True)

    def test_all_reference_rows_and_archived_proof(self):
        root = ROOT / 'docs/scaling/expanded'
        with (root / 'netlib.csv').open(newline='') as stream:
            records = list(csv.DictReader(stream))
        self.assertEqual(len(records), len(check.MODELS))
        for r, (name, n, m, minimum, tol, sha) in zip(records, check.MODELS):
            self.assertEqual((r['name'], int(r['n']), int(r['m']), r['summary'], r['tolerance'],
                              r['source_sha256']), (name, n, m, minimum, tol, sha))
            match = abs(Fraction(r['highs_optimum']) - Fraction(minimum)) <= Fraction(tol)
            self.assertEqual(r['highs_matches_summary'], str(match))
            if r['import_status'] != 'ok':
                self.assertEqual((r['baseline'], r['candidate']), ('not_run', 'not_run'))
                self.assertFalse(r['objective'] or r['proof_sha256'])
                continue
            self.assertEqual(r['baseline'], 'input_limit')
            if r['candidate'] == 'exact':
                data = (root / f'{name}-candidate.json').read_bytes()
                self.assertEqual(check.digest(data), r['proof_sha256'])
                bundle = json.loads(data)
                self.assertEqual(check.digest(check.encode(bundle['model'])), r['input_sha256'])
                self.assertEqual(check.prove(bundle), r['objective'])
                self.assertLessEqual(abs(Fraction(r['objective']) - Fraction(minimum)), Fraction(tol))
        self.assertEqual([r['name'] for r in records if r['candidate'] == 'exact'], ['sc105'])
        self.assertEqual([r['name'] for r in records if r['candidate'] == 'arithmetic_limit'], ['sc205'])


if __name__ == '__main__':
    unittest.main()

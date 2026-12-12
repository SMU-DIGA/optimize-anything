#!/usr/bin/env python3
"""Offline checks for the benchmark importer, using only an original miniature MPS."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
from benchmark_mps import load_mps


SAMPLE = b"""NAME miniature
* Link is encountered before the row that bounds y.
ROWS
 N price
 G link
 L empty
 E balance
COLUMNS
 z price .125 link -2.
 z price .375
 y link 1 balance 1
 fixed balance 1
 begin 'MARKER' 'INTORG'
 flag price -1 balance .5
 batches price .25
 end 'MARKER' 'INTEND'
RHS
 r link -1 balance 3.1
BOUNDS
 FX box fixed .25
 UP box flag 1
 LO box batches -1
 UP box batches 7
ENDATA
"""


class MpsTests(unittest.TestCase):
    def test_exact_propagation_order_and_integrality(self):
        model = load_mps(SAMPLE, 'original')
        self.assertEqual((model['name'], model['sense']), ('original', 'min'))
        # y <= 3.1 - .25 = 57/20, then 2z <= 1 + y.
        self.assertEqual([(v['name'], v['kind'], v['lower'], v['upper']) for v in model['variables']], [
            ('z', 'continuous', '0', '77/40'), ('y', 'continuous', '0', '57/20'),
            ('fixed', 'continuous', '1/4', '1/4'), ('flag', 'binary', '0', '1'),
            ('batches', 'integer', '-1', '7')])
        self.assertEqual(model['objective'], ['1/2', '0', '0', '-1', '1/4'])
        self.assertEqual(model['constraints'], [
            {'name': 'link', 'relation': 'ge', 'coefficients': ['-2', '1', '0', '0', '0'], 'rhs': '-1'},
            {'name': 'empty', 'relation': 'le', 'coefficients': ['0'] * 5, 'rhs': '0'},
            {'name': 'balance', 'relation': 'eq', 'coefficients': ['0', '1', '1', '1/2', '0'], 'rhs': '31/10'}])

    def test_no_arbitrary_cutoff_or_implicit_integrality(self):
        with self.assertRaisesRegex(ValueError, 'cannot derive finite'):
            load_mps(SAMPLE.replace(b'G link', b'L link'), 'unbounded')
        bounded = SAMPLE.replace(b'BOUNDS', b'BOUNDS\n UP box z 1')
        self.assertEqual(load_mps(bounded, 'bounded')['variables'][0]['kind'], 'continuous')

    def test_rejects_ambiguous_or_unsupported_input(self):
        for old, new in [
            (b'ROWS', b'OBJSENSE\n MAX\nROWS'), (b'G link', b'N link'),
            (b'L empty', b'L link'), (b'link -2.', b'missing -2.'),
            (b'.375', b'nan'), (b"'INTEND'", b"'INTORG'"),
            (b'BOUNDS', b' r price 4\nBOUNDS'), (b'BOUNDS', b' r link 2\nBOUNDS'),
            (b'BOUNDS', b' other empty 1\nBOUNDS'), (b'BOUNDS', b'RANGES\nBOUNDS'),
            (b'UP box flag 1', b'UP box flag 1\n UP box flag 2'),
            (b'LO box', b'LO other'), (b'FX box', b'FR box'),
            (b'ENDATA', b''), (b'ENDATA', b'ENDATA\n MORE')]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                load_mps(SAMPLE.replace(old, new), 'invalid')


if __name__ == '__main__':
    unittest.main()

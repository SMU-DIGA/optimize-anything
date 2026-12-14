#!/usr/bin/env python3
"""Offline checks for the benchmark importer using miniature MPS fixtures."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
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

POSITIVE_COST = b"""NAME repair
ROWS
 N price
 L first
 L second
COLUMNS
 x price .12 first -1
 y price .35 first -1
 y second -1
RHS
 rhs first -1 second -1
BOUNDS
 LI bnd x 0
 LI bnd y 0
ENDATA
"""


class MpsTests(unittest.TestCase):
    def test_positive_cost_box_is_opt_in_and_changes_only_missing_bounds(self):
        with self.assertRaisesRegex(ValueError, 'cannot derive finite upper'):
            load_mps(POSITIVE_COST, 'repair')
        # x repairs one row more cheaply per unit of violation, but y is
        # required for the other. Undo x, giving budget .35 and floor(.35/.12)=2.
        model = load_mps(POSITIVE_COST, 'repair', positive_cost_box=True)
        bounded = POSITIVE_COST.replace(b'ENDATA', b' UI bnd x 2\n UI bnd y 1\nENDATA')
        expected = load_mps(bounded, 'repair')
        expected['variables'][1]['kind'] = 'integer'  # No explicit UI 1 in the source.
        self.assertEqual(model, expected)
        # Even when a cheaper cutoff is possible, use ordinary row propagation first.
        propagated = POSITIVE_COST.replace(b'COLUMNS', b' L cap\nCOLUMNS').replace(
            b'RHS', b' x cap 1\n y cap 1\nRHS\n rhs cap 123')
        self.assertEqual(load_mps(propagated, 'box', positive_cost_box=True),
                         load_mps(propagated, 'box'))

    def test_positive_cost_box_respects_exact_decimal_boundaries(self):
        # x + 3y >= 3 has tied minima (3,0) and (0,1). In binary floating
        # point floor(.3 / .1) would lose the first one.
        data = POSITIVE_COST.replace(b'.12', b'.1').replace(b'.35', b'.3')
        data = data.replace(b'.3 first -1', b'.3 first -3').replace(
            b'first -1 second -1', b'first -3 second 0')
        model = load_mps(data, 'decimal', positive_cost_box=True)
        self.assertEqual([v['upper'] for v in model['variables']], ['3', '1'])
        # A feasible lower point already attains the minimum cost.
        lower = data.replace(b'rhs first -3', b'rhs first 0')
        model = load_mps(lower, 'lower', positive_cost_box=True)
        self.assertEqual([v['upper'] for v in model['variables']], ['0', '0'])

    def test_positive_cost_box_uses_shifted_budget_and_respects_upper_bounds(self):
        data = POSITIVE_COST.replace(b'LI bnd x 0', b'LI bnd x -2\n UI bnd x -1')
        # y must reach 2, since x cannot rise above -1. The shifted budget
        # is .82 even though the objective is only .58.
        model = load_mps(data, 'shifted', positive_cost_box=True)
        self.assertEqual([(v['lower'], v['upper']) for v in model['variables']],
                         [('-2', '-1'), ('0', '2')])
        # If y cannot meet its own row, increasing x cannot repair it.
        with self.assertRaisesRegex(ValueError, 'cannot derive finite upper'):
            load_mps(data.replace(b'UI bnd x -1', b'UI bnd y 0'), 'blocked',
                     positive_cost_box=True)

    def test_positive_cost_box_rejects_unsupported_and_stalled_repairs(self):
        for old, new in [
            (b'LI bnd y', b'LO bnd y'), (b'x price .12', b'x'),
            (b'y price .35', b'y price 0'), (b'x price .12', b'x price -.12'),
            (b'COLUMNS', b' G empty\nCOLUMNS'), (b'COLUMNS', b' E empty\nCOLUMNS'),
            (b'LI bnd x 0', b'LI bnd x 0\n UP bnd x 2.5'),
            (b'LI bnd x 0', b'LO bnd x .5\n UI bnd x 2'),
        ]:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, 'cannot derive finite upper'):
                load_mps(POSITIVE_COST.replace(old, new), 'invalid', positive_cost_box=True)
        # A simultaneous move to (1, 1) would work. Neither single increment
        # strictly improves total violation, so no cutoff is justified here.
        stalled = POSITIVE_COST.replace(b'L second', b'L a\n L b').replace(
            b' y second -1', b' x a 1 b -2\n y a -2 b 1').replace(b' second -1', b'')
        with self.assertRaisesRegex(ValueError, 'cannot derive finite upper'):
            load_mps(stalled, 'stalled', positive_cost_box=True)

    def test_positive_cost_box_has_a_strict_move_limit(self):
        data = POSITIVE_COST.replace(b'first -1 second -1', b'first 0 second -128')
        model = load_mps(data, 'limit', positive_cost_box=True)
        self.assertEqual(model['variables'][1]['upper'], '128')
        with self.assertRaisesRegex(ValueError, 'cannot derive finite upper'):
            load_mps(data.replace(b'-128', b'-129'), 'limit', positive_cost_box=True)

    def test_li_ui_declare_integrality_even_without_markers(self):
        data = SAMPLE.replace(b'BOUNDS', b'BOUNDS\n LI box z -2\n UI box z 3')
        data = data.replace(b'UP box flag', b'UI box flag')
        model = load_mps(data, 'explicit')
        self.assertEqual(model['variables'][0],
                         {'name': 'z', 'kind': 'integer', 'lower': '-2', 'upper': '3'})
        self.assertEqual(model['variables'][3]['kind'], 'binary')
        # LI alone does not make a binary. Rounding down a strictly implied
        # integer bound is valid even when the variable's lower bound is negative.
        implied = load_mps(data.replace(b' UI box z 3\n', b''), 'implied')
        self.assertEqual(implied['variables'][0]['upper'], '1')
        self.assertEqual(implied['variables'][0]['kind'], 'integer')

    def test_li_bounds_from_nonnegative_row_combination(self):
        data = b"""NAME general
ROWS
 N cost
 L a
 L b
COLUMNS
 begin 'MARKER' 'INTORG'
 x a 3 b -4
 y a -1 b 3
 end 'MARKER' 'INTEND'
RHS
 rhs a 7 b 5
BOUNDS
 LI bnd x 0
 LI bnd y 0
ENDATA
"""
        model = load_mps(data, 'aggregate')
        # 2a + b gives 2x + y <= 19. Neither row bounds x or y by itself.
        self.assertEqual([(v['kind'], v['upper']) for v in model['variables']],
                         [('integer', '9'), ('integer', '19')])
        self.assertEqual(len(model['constraints']), 2)
        for x in range(30):
            for y in range(30):
                if 3*x-y <= 7 and -4*x+3*y <= 5:
                    self.assertLessEqual(x, 9)
                    self.assertLessEqual(y, 19)
        for unbounded in (data.replace(b'x a 3', b'x a -3'),
                          data.replace(b'y a -1 b 3', b'y a -1 b 1')):
            with self.assertRaisesRegex(ValueError, 'cannot derive finite upper'):
                load_mps(unbounded, 'unbounded')
        with self.assertRaisesRegex(ValueError, 'missing explicit integer upper'):
            load_mps(data.replace(b' LI bnd x 0\n', b''), 'ambiguous marker')

    def test_descriptive_name_and_blank_fixed_rhs(self):
        expected = load_mps(SAMPLE, 'original')
        blank = SAMPLE.replace(b' r link -1', b'              link -1')
        for text in (b' (alternative)', b' MIXING PROBLEM (MINIMIZE).'):
            self.assertEqual(load_mps(blank.replace(b'miniature', b'miniature' + text),
                                      'original'), expected)
        with self.assertRaises(ValueError):
            load_mps(blank.replace(b'BOUNDS', b' second empty 2\nBOUNDS'), 'mixed RHS')
        with self.assertRaises(ValueError):
            load_mps(SAMPLE.replace(b' r link -1', b' link -1'), 'ambiguous RHS')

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
            (b'UP box flag 1', b'UP box flag 1\n UI box flag 1'),
            (b'LO box batches -1', b'LO box batches -1\n LI box batches -1'),
            (b'LO box batches -1', b'LI box batches 8'),
            (b'LO box batches -1', b'LI box batches 1.5'),
            (b'UP box flag 1', b'UI box flag .5'),
            (b'UP box flag 1', b'UI box missing 5'),
            (b'miniature', b'miniature (MAXIMIZE)'),
            (b'miniature', b'miniature FREE'),
            (b'LO box', b'LO other'), (b'FX box', b'FR box'),
            (b'ENDATA', b''), (b'ENDATA', b'ENDATA\n MORE')]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                load_mps(SAMPLE.replace(old, new), 'invalid')


if __name__ == '__main__':
    unittest.main()

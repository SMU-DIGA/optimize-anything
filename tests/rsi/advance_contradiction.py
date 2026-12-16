#!/usr/bin/env python3
"""Small primal oracles and adversarial edits for the two infeasibility witnesses."""
from fractions import Fraction as F
from itertools import combinations, product
import json
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import contradiction
from milp.verify import objective


def signed(a, b):
    # One equation on two signed differences with mutually exclusive gates.
    rows = [(None, dict.fromkeys(range(4), -1), -1),
            (0, {i: v for i, v in enumerate((a, -a, b, -b)) if v}, 0)]
    rows += [(None, {i: 1, i+4: -1}, 0) for i in range(4)]
    rows += [(None, {i: 1, i+1: 1}, 1) for i in (4, 6)]
    return dict(integer=[True]*8, lower=[F(0)]*8, upper=[F(1)]*8,
                cost=[F(0)]*8, offset=F(0), rows=rows)


def packing(n, span, step, dims=1):
    rows = []
    binary = [False]*(n*dims)
    for i, j in combinations(range(n), 2):
        start = len(binary)
        for axis in range(dims):
            a, b = i*dims+axis, j*dims+axis
            for x, y in ((a, b), (b, a)):
                rows.append((step, {x: 1, y: -1, len(binary): span+step}, None))
                binary.append(True)
        rows.append((None, dict.fromkeys(range(start, len(binary)), 1), 2*dims-1))
    return dict(integer=binary, lower=[F(0)]*len(binary), upper=[F(1 if k else span) for k in binary],
                cost=[F(0)]*len(binary), offset=F(0), rows=rows)


def feasible(p, values):
    try:
        objective(p, values)
        return True
    except ValueError:
        return False


def proof(p):
    return contradiction.propose(p, monotonic()+1)


class Contradiction(unittest.TestCase):
    def check(self, p, cert):
        with patch.object(contradiction, 'propose', side_effect=AssertionError):
            self.assertIs(contradiction.verify(p, json.loads(json.dumps(cert))), True)

    def test_signed_kernel_matches_every_binary_assignment(self):
        for a, b in product(range(-3, 4), repeat=2):
            p = signed(a, b)
            cert = proof(p)
            possible = any(feasible(p, x) for x in product((0, 1), repeat=8))
            self.assertEqual(cert is None, possible, (a, b))
            if cert:
                self.check(p, cert)

    def test_mandatory_nonzero_and_each_gate_are_essential(self):
        cert = proof(signed(1, 2))
        for index in (0, 2, 4, 6, 7):
            p = signed(1, 2)
            p['rows'].pop(index)
            self.assertTrue(any(feasible(p, x) for x in product((0, 1), repeat=8)))
            with self.assertRaises(ValueError):
                contradiction.verify(p, cert)
        p = signed(1, 2)
        p['integer'][2] = False
        self.assertTrue(feasible(p, [0, 1, F(1, 2), 0, 0, 1, 1, 0]))
        with self.assertRaises(ValueError):
            contradiction.verify(p, cert)

    def test_full_rank_and_nonconclusive_residue(self):
        p = signed(0, 1)
        p['rows'].append((0, {0: 1, 1: -1}, 0))
        self.check(p, proof(p))
        # A modular relaxation may have spurious solutions. Decline a proof.
        self.assertIsNone(proof(signed(65537, 1)))

    def test_interval_packing_matches_exhaustive_grid(self):
        # Flooring real coordinates preserves integer difference constraints.
        # For each coordinate tuple choose switches for the better orientation.
        for span, step in product(range(1, 6), range(1, 4)):
            p = packing(3, span, step)
            possible = False
            for x in product(range(span+1), repeat=3):
                bits = [b for i, j in combinations(range(3), 2)
                        for b in ((0, 1) if x[i] >= x[j] else (1, 0))]
                possible |= feasible(p, list(x)+bits)
            cert = proof(p)
            self.assertEqual(cert is None, possible, (span, step))
            if cert:
                self.check(p, cert)

    def test_every_pair_must_be_separated(self):
        cert = proof(packing(3, F(3, 2), 1))
        for idx in (0, 2):
            p = packing(3, F(3, 2), 1)
            p['rows'].pop(idx)
            bits = [1, int(idx == 2), 1, 0, 1, 0]
            if idx == 0:
                bits[:2] = [0, 1]
            self.assertTrue(feasible(p, [0, 0, 1]+bits))
            with self.assertRaises(ValueError):
                contradiction.verify(p, cert)
        p = packing(3, F(3, 2), 1)
        p['integer'][3:5] = [False, False]
        self.assertTrue(feasible(p, [0, 0, 1, F(1, 2), F(1, 2), 1, 0, 1, 0]))
        with self.assertRaises(ValueError):
            contradiction.verify(p, cert)

    def test_multiple_axes_and_orientation_rounding(self):
        p = packing(5, F(3, 2), 1, dims=2)
        self.check(p, proof(p))
        self.assertIsNone(proof(packing(4, F(3, 2), 1, dims=2)))
        p = packing(3, 2, 1)
        p['integer'].append(True)
        p['cost'].append(F(0))
        p['lower'].append(F(0))
        p['upper'].append(F(1))
        p['rows'] += [(None, {0: 1, 9: -8}, -1)]
        p['rows'] += [(None, {i: 1, 9: 1}, F(5, 2)) for i in range(3)]
        cert = proof(p)
        self.check(p, cert)
        p['integer'][9] = False
        self.assertTrue(feasible(p, [0, 1, 2, 1, 0, 1, 0, 1, 0, F(1, 4)]))
        with self.assertRaises(ValueError):
            contradiction.verify(p, cert)

    def test_malformed_groups_and_expiry(self):
        for p, field in ((signed(1, 2), 'pairs'), (packing(3, 1, 1), 'objects')):
            self.assertIsNone(contradiction.propose(p, monotonic()-1))
            cert = proof(p)
            for groups in (None, [], [[]], [['1', '1']], [['0'], ['0']], [[1]], [[True]],
                           [['01']], [['+1']], [['９']], [['-1']], [['9999']], [['9'*1000]]):
                with self.assertRaises(ValueError):
                    contradiction.verify(p, dict(cert, **{field: groups}))
            for bad in (None, {}, dict(cert, accepted=True), dict(cert, kind='unknown')):
                with self.assertRaises(ValueError):
                    contradiction.verify(p, bad)


if __name__ == '__main__':
    unittest.main()

#!/usr/bin/env python3
"""Independent checks of binary-distance bounds on small exact packing models."""
from fractions import Fraction as F
from itertools import combinations, product
import json
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import distance
from milp.verify import objective


def model(n, rows):
    return dict(integer=[True]*n, lower=[F(0)]*n, upper=[F(1)]*n,
                cost=[F(-5, 7)]*n, offset=F(3, 2), rows=rows)


def balls(bits, seed):
    """Each row is a Hamming ball of radius one, with shuffled column order."""
    points = list(range(1 << bits))
    rng = Random(seed)
    rng.shuffle(points)
    rows = [(None, {i: F(1) for i, w in enumerate(points) if (w ^ center).bit_count() <= 1}, F(1))
            for center in points]
    rng.shuffle(rows)
    return model(len(points), rows)


def evidence(words):
    return dict(kind='binary_distance', words=words)


class Distance(unittest.TestCase):
    def test_recovers_permuted_coordinates_and_matching_solution(self):
        for seed in (0, 21, 53):
            p = balls(6, seed)
            proof = distance.propose(p, monotonic()+2)
            self.assertIsNotNone(proof)
            proof = json.loads(json.dumps(proof))
            with patch.object(distance, '_coordinates', side_effect=AssertionError):
                lower = distance.verify(p, proof)
            x = distance.point(p, proof, monotonic()+2)
            self.assertEqual(sum(x), 8)
            self.assertEqual(objective(p, x), lower)
            self.assertEqual(lower, F(3, 2) - 8*F(5, 7))

    def test_all_short_labels_against_exhaustive_primal_oracle(self):
        rng = Random(93)
        for bits in (3, 4, 5, 6):
            labels = rng.sample(range(1 << bits), 7)
            for d in range(bits//2+1, bits+1):
                # Include arbitrary additional incompatibilities. The proof only
                # needs a subset of the original constraints to imply separation.
                rows = [(None, {i: F(3, 4), j: F(3, 4)}, F(1))
                        for i, j in combinations(range(len(labels)), 2)
                        if (labels[i] ^ labels[j]).bit_count() < d or rng.random() < 0.25]
                p = model(len(labels), rows)
                cert = evidence([format(w, f'0{bits}b') for w in labels])
                bound = distance.verify(p, cert)
                values = []
                for x in product([0, 1], repeat=len(labels)):
                    try:
                        values.append(objective(p, x))
                    except ValueError:
                        pass
                self.assertLessEqual(bound, min(values))

    def test_removing_a_single_required_edge_invalidates_the_certificate(self):
        # Only the first two labels are close. A compensating negative term,
        # an infinite upper endpoint or a non-strict row gives no conflict.
        cert = evidence(['00000', '00001', '11111'])
        p = model(3, [(None, {0: F(1), 1: F(1)}, F(1))])
        self.assertEqual(distance.verify(p, cert), objective(p, [0, 1, 1]))
        for row in ([], [(None, {0: F(1), 1: F(1), 2: F(-1)}, F(1))],
                    [(F(1), {0: F(1), 1: F(1)}, None)],
                    [(None, {0: F(1), 1: F(1)}, F(2))]):
            changed = dict(p, rows=row)
            self.assertLess(objective(changed, [1, 1, 1]), distance.verify(p, cert))
            with self.assertRaises(ValueError):
                distance.verify(changed, cert)

    def test_rational_threshold_is_exact_even_at_large_magnitude(self):
        a = 10**90 + 1
        cert = evidence(['00000', '00001', '11111'])
        p = model(3, [(None, {0: F(a), 1: F(a)}, 2*a - 1)])
        self.assertEqual(distance.verify(p, cert), objective(p, [1, 0, 1]))

    def test_point_must_respect_constraints_ignored_by_the_bound(self):
        p = balls(6, 1)
        cert = distance.propose(p, monotonic()+2)
        p['rows'].append((None, dict.fromkeys(range(64), F(1)), F(2)))
        self.assertIsNone(distance.point(p, cert, monotonic()+2))
        self.assertIsInstance(distance.verify(p, cert), F)

    def test_malformed_labels_are_rejected(self):
        p = balls(4, 8)
        cert = distance.propose(p, monotonic()+2)
        self.assertIsNotNone(cert)
        words = cert['words']
        invalid = [None, {}, dict(cert, kind='other'), dict(cert, cardinality=0),
                   evidence(words[:-1]), evidence(tuple(words)), evidence(['0'*33]*16)]
        for bad in (True, 0, None, '0', '0000x', '-0000', '0 000', words[1]):
            invalid.append(evidence([bad] + words[1:]))
        for item in invalid:
            with self.assertRaises(ValueError):
                distance.verify(p, item)

    def test_unsupported_domains_and_expired_budget(self):
        p = balls(4, 4)
        cert = distance.propose(p, monotonic()+2)
        self.assertIsNone(distance.propose(p, monotonic()-1))
        self.assertIsNone(distance.point(p, cert, monotonic()-1))
        for k, v in [('cost', F(-1)), ('integer', False), ('lower', F(-1)), ('upper', F(2))]:
            bad = dict(p, **{k: [v] + p[k][1:]})
            self.assertIsNone(distance.propose(bad, monotonic()+2))
            with self.assertRaises(ValueError):
                distance.verify(bad, cert)
        self.assertIsNone(distance.propose(model(64, []), monotonic()+2))


if __name__ == '__main__':
    unittest.main()

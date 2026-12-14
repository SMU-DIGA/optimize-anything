"""Exercise the independent, exact bounded-polynomial replay and optional local search."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
import json
from math import comb
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/rsi"))
import track_nonconvex as track
from benchmark_functions import functions
from registry import model_scope


def one_variable():
    return dict(kind="polynomial", model=dict(
        name="unit", sense="min", variables=[dict(name="x", kind="continuous", lower="0", upper="2")],
        objective=[dict(coefficient="1", powers=[1])],
        constraints=[dict(name="row", relation="le", rhs="1", polynomial=[dict(coefficient="1", powers=[1])])]))


class ReplayTests(unittest.TestCase):
    def test_public_models_and_disjoint_splits(self):
        panel = track.cases()
        self.assertEqual(len(panel), 18)
        self.assertEqual(len({model_scope(c["model"])[1] for c in panel}), len(panel))
        self.assertEqual(sum(c["split"] == "train" for c in panel), 8)
        self.assertEqual({len(c["model"]["model"]["variables"]) for c in panel
                          if c["family"] == "double-well"}, set(range(2, 9)))
        public = {k: v for k, v in functions().items() if v[0]["kind"] == "polynomial"}
        self.assertEqual({c["name"] for c in panel if c["family"].startswith("sfu")}, set(public))
        for case in panel:
            problem = case["model"]
            self.assertNotIn("reference", json.dumps(problem))
            if case["name"] in public:
                self.assertEqual((problem, case["reference"], case["source"]), public[case["name"]])

    def test_sign_of_constraint_multiplier(self):
        # x - 1 = -(1-x) is true, but x=1 is not a minimum on 0 <= x <= 1.
        problem = one_variable()
        evidence = dict(point=["1"], proof=dict(kind="sos", squares=[], multipliers=["-1"]))
        with self.assertRaises(ValueError):
            track.verify(problem, evidence)
        problem["model"]["constraints"][0]["relation"] = "eq"
        problem["model"]["sense"] = "max"
        self.assertEqual(track.verify(problem, evidence), dict(objective="1", bound="1"))
        for point in (["0"], ["999999/1000000"], ["1.00000001"], ["1", "1"], [1.0]):
            with self.subTest(point=point), self.assertRaises(ValueError):
                track.verify(problem, dict(evidence, point=point))

    def test_replay_never_uses_local_search_or_proposed_bound(self):
        problem = one_variable()
        problem["model"]["objective"][0]["powers"] = [2]
        proof = dict(kind="sos", multipliers=["0"],
                     squares=[dict(weight="1", terms=[dict(coefficient="1", powers=[1])])])
        evidence = dict(point=["0"], proof=proof)
        with patch.object(track, "_local", side_effect=AssertionError), \
                patch.object(track, "_squares", side_effect=AssertionError):
            self.assertEqual(track.verify(problem, evidence), dict(objective="0", bound="0"))
        for invalid in (dict(proof, bound="1"), dict(proof, squares=[]), dict(proof, kind="unverified")):
            with self.assertRaises(ValueError):
                track.verify(problem, dict(evidence, proof=invalid))
        for key, value in (("weight", "2"), ("weight", "-1"), ("terms", []),
                           ("terms", [dict(coefficient="1", powers=[True])])):
            forged = deepcopy(evidence)
            forged["proof"]["squares"][0][key] = value
            with self.assertRaises(ValueError):
                track.verify(problem, forged)
        # Duplicated powers must be combined, even when one changes the sign.
        problem["model"]["objective"].append(dict(coefficient="-2", powers=[2]))
        with self.assertRaises(ValueError):
            track.verify(problem, evidence)
        problem["model"]["variables"][0]["kind"] = "integer"
        with self.assertRaises(ValueError):
            track.verify(problem, dict(point=["0"], proof=dict(kind="interval")))

    def test_interval_handles_odd_even_and_constant_terms(self):
        problem = one_variable()
        body = problem["model"]
        body["variables"][0].update(lower="-2", upper="1")
        body["objective"] = [dict(coefficient=str(a), powers=[k]) for a, k in [(1, 0), (1, 3), (-1, 2)]]
        evidence = dict(point=["0"], proof=dict(kind="interval"))
        self.assertEqual(track.verify(problem, evidence), dict(objective="1", bound="-11"))
        body["sense"] = "max"
        self.assertEqual(track.verify(problem, evidence), dict(objective="1", bound="2"))

    def test_bernstein_controls_and_subdivision(self):
        poly = {(3, 1): F(-5, 7), (0, 2): F(2), (2, 0): F(3), (0, 0): F(-1)}
        box = [(F(-2), F(4)), (F(-1), F(2))]
        grid = track._controls(poly, box, (3, 2))

        def basis(i, d, t):
            return comb(d, i) * t**i * (1-t)**(d-i)

        for u in (F(0), F(1, 5), F(1, 2), F(1)):
            for v in (F(0), F(1, 3), F(1)):
                x, y = 6*u - 2, 3*v - 1
                expected = 3*x*x + 2*y*y - F(5, 7)*x**3*y - 1
                actual = sum(c*basis(i, 3, u)*basis(j, 2, v)
                             for i, line in enumerate(grid) for j, c in enumerate(line))
                self.assertEqual(actual, expected)
        for axis in (0, 1):
            lo, hi = box[axis]
            for side, child in enumerate(track._split(grid, axis)):
                domain = box.copy()
                domain[axis] = (((lo+hi)/2, hi) if side else (lo, (lo+hi)/2))
                self.assertEqual(list(map(list, child)), track._controls(poly, domain, (3, 2)))

    def test_partition_never_drops_a_child(self):
        problem = next(c["model"] for c in track.cases() if c["name"] == "linear-budget-train")
        point = ["1/2", "1/2"]
        # With no cuts the bound is loose. Replay still includes the entire box.
        proof = dict(kind="bernstein", cuts=[])
        self.assertGreater(F(track.verify(problem, dict(point=point, proof=proof))["bound"]), F(1, 4))
        for cuts in (["0"], ["", ""], ["", "11"], ["bad"], [1], ["0"*track.MAX_DEPTH]):
            with self.subTest(cuts=cuts), self.assertRaises(ValueError):
                track.verify(problem, dict(point=point, proof=dict(proof, cuts=cuts)))
        with self.assertRaises(ValueError):
            track.verify(problem, dict(point=["1", "1"], proof=proof))


@unittest.skipUnless(find_spec("scipy"), "SciPy is required only for local search")
class SearchTests(unittest.TestCase):
    def test_panel_round_trip(self):
        for case in track.cases():
            with self.subTest(case=case["name"]):
                problem = deepcopy(case["model"])
                problem["model"]["name"] = "anonymous"
                evidence = json.loads(json.dumps(track.solve(problem)))
                report = track.verify(case["model"], evidence)
                self.assertEqual(report["objective"], case["reference"])
                gap = F(report["objective"]) - F(report["bound"])
                if case["name"] == "sfu-goldstein-price":
                    self.assertTrue(0 < gap <= F(1, 10**10))
                else:
                    self.assertEqual(gap, 0)

    def test_no_rational_witness(self):
        problem = one_variable()
        row = problem["model"]["constraints"][0]
        row.update(relation="eq", rhs="2")
        row["polynomial"][0]["powers"] = [2]
        self.assertIsNone(track.solve(problem))
        for x in ("1.41421356", "665857/470832"):
            with self.assertRaises(ValueError):
                track.verify(problem, dict(point=[x], proof=dict(kind="interval")))


if __name__ == "__main__":
    unittest.main()

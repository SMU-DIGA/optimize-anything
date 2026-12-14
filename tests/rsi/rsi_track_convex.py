"""Convex QP track tests, including forged KKT conditions and finite sentinels."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/rsi"))
import track_convex as track
from registry import model_scope
from track_sources import qp_cases


def scalar():
    # min x² - 4x over [0,4] with x <= 1
    linear = dict(name="one", sense="min", objective=["-4"],
                  variables=[dict(name="x", kind="continuous", lower="0", upper="4")],
                  constraints=[dict(name="cap", coefficients=["1"], relation="le", rhs="1")])
    return dict(kind="quadratic", model=dict(linear=linear, quadratic=[["2"]]))


def proof(point, row, lower=0, upper=0):
    return dict(point=[str(point)], dual=list(map(str, (row, lower, upper))))


class VerificationTests(unittest.TestCase):
    def test_panel(self):
        panel = track.cases()
        self.assertEqual(Counter(c["split"] for c in panel), {"train": 8, "holdout": 8})
        self.assertEqual([c for c in panel if c["family"] == "Maros-Meszaros"], list(qp_cases()))
        self.assertEqual(len({model_scope(c["model"])[1] for c in panel}), 16)
        self.assertEqual([len(c["model"]["model"]["linear"]["variables"])
                          for c in panel if c["family"] == "diagonal-qp"], [2, 4, 6, 8])

    def test_original_signs_and_equality_duals(self):
        problem = scalar()
        linear = problem["model"]["linear"]
        self.assertEqual(track.verify(problem, proof(1, 2)), {"objective": "-3", "bound": "-3"})
        linear["constraints"][0].update(relation="ge", rhs="3")
        self.assertEqual(track.verify(problem, proof(3, 2)), {"objective": "-3", "bound": "-3"})
        linear["constraints"][0]["relation"] = "eq"
        self.assertEqual(track.verify(problem, proof(3, -2)), {"objective": "-3", "bound": "-3"})
        linear.update(sense="max", objective=["4"])
        problem["model"]["quadratic"] = [["-2"]]
        self.assertEqual(track.verify(problem, proof(3, -2)), {"objective": "3", "bound": "3"})

    def test_forged_conditions(self):
        problem = scalar()
        for evidence in (
            proof(0, 4),                    # Stationary, slack row has nonzero dual.
            proof(1, 0, 0, 2),              # Stationary, slack bound has nonzero dual.
            proof(1, 1),                    # Feasible, nonzero gradient.
            proof(2, 0),                    # Unconstrained optimum violates the cap.
            proof(1, 2, -1, -1),            # Negative box multipliers.
            dict(point=["1"], dual=["2"]),
            dict(proof(1, 2), bound="-3"),
            dict(point=[1.0], dual=["2", "0", "0"]),
        ):
            with self.subTest(evidence=evidence), self.assertRaises(ValueError):
                track.verify(problem, evidence)
        # The multiplier cancels the gradient exactly but has the wrong sign.
        problem["model"]["linear"]["objective"] = ["0"]
        with self.assertRaisesRegex(ValueError, "negative row"):
            track.verify(problem, proof(1, -2))

    def test_stationarity_alone_does_not_imply_convexity(self):
        problem = scalar()
        problem["model"]["linear"]["objective"] = ["0"]
        problem["model"]["quadratic"] = [["-2"]]
        with self.assertRaises(ValueError):
            track.verify(problem, proof(0, 0))
        problem["model"]["quadratic"] = [["2"]]
        problem["model"]["linear"]["variables"][0]["kind"] = "integer"
        with self.assertRaises(ValueError):
            track.verify(problem, proof(0, 0))


@unittest.skipUnless(find_spec("numpy"), "NumPy is required only for the interior-point hint")
class SearchTests(unittest.TestCase):
    def test_panel_round_trip(self):
        import numpy as np

        for case in track.cases():
            with self.subTest(case=case["name"]):
                model = deepcopy(case["model"])
                model["model"]["linear"]["name"] = "anonymous"
                evidence = json.loads(json.dumps(track.solve(model)))
                # No floating-point solve or active-set search is needed to replay.
                with patch.object(track, "_trial", side_effect=AssertionError), \
                        patch.object(np.linalg, "solve", side_effect=AssertionError):
                    result = track.verify(case["model"], evidence)
                self.assertEqual(result["objective"], result["bound"])
                if "reference" in case:
                    self.assertEqual(F(result["objective"]), F(case["reference"]))

    def test_predictor_and_exact_fallback(self):
        import numpy as np

        with patch.object(np.linalg, "solve", wraps=np.linalg.solve) as solve:
            self.assertEqual(track.solve(scalar()), proof(1, 2))
            self.assertGreaterEqual(solve.call_count, 2)
        with patch.object(np.linalg, "solve", side_effect=np.linalg.LinAlgError):
            self.assertEqual(track.solve(scalar()), proof(1, 2))

    def test_sentinel_can_be_active(self):
        limit = 10**20
        problem = scalar()
        linear = problem["model"]["linear"]
        linear["objective"] = [str(-4*limit)]
        linear["constraints"] = []
        linear["variables"][0]["upper"] = str(limit)
        evidence = track.solve(problem)
        self.assertEqual(evidence, dict(point=[str(limit)], dual=["0", str(2*limit)]))
        self.assertEqual(track.verify(problem, evidence)["objective"], str(-3*limit**2))
        # The unconstrained optimum satisfies stationarity but exceeds the actual box.
        with self.assertRaises(ValueError):
            track.verify(problem, dict(point=[str(2*limit)], dual=["0", "0"]))

    def test_dependent_and_inconsistent_rows(self):
        problem = scalar()
        rows = problem["model"]["linear"]["constraints"]
        rows[0]["relation"] = "eq"
        rows.append(dict(name="duplicate", relation="eq", coefficients=["-2"], rhs="-2"))
        result = track.verify(problem, track.solve(problem))
        self.assertEqual(result, dict(objective="-3", bound="-3"))
        rows[1]["rhs"] = "-3"
        self.assertIsNone(track.solve(problem))


if __name__ == "__main__":
    unittest.main()

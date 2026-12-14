"""Offline checks of the GAMS/SIF transcriptions and rational polynomial replay."""
from fractions import Fraction as F
from hashlib import sha256
from importlib.util import find_spec
from itertools import product
import json
from math import prod
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/rsi"))
import track_nonconvex as solver
import track_sources as sources
from registry import model_scope


# Independent expressions from the original files. The GAMS objective equation
# is solved for objvar, retaining its RHS. HS45 subtracts the SIF constant -2.
# Each tuple specifies box, degree per variable, objective and original rows.
FORMULAS = {
    "ex4_1_1.gms": ([(-2, 11)], (6,),
                    lambda x: x**6 - F("2.08")*x**5 + F(".4875")*x**4 + F("7.1")*x**3
                    - F("3.95")*x*x - x + F(".1"), []),
    "ex4_1_4.gms": ([(-5, 5)], (4,), lambda x: (x*(x-2))**2, []),
    "ex4_1_6.gms": ([(-5, 5)], (6,), lambda x: (x*x - 9)**2 * (x*x + 3) + 7, []),
    "ex4_1_7.gms": ([(-5, 5)], (4,),
                    lambda x: (x+1)**2 * ((x-F(5, 2))**2 + F(5, 4)) - F(15, 2), []),
    "ex4_1_8.gms": ([(0, 2), (0, 3)], (4, 2), lambda x, y: y*(y-7) - 12*x,
                    [("eq", 2, lambda x, y: 2*x**4 + y)]),
    "st_e01.gms": ([(0, 6), (0, 4)], (1, 1), lambda x, y: -(x+y),
                   [("le", 4, lambda x, y: x*y)]),
    "HS18.SIF": ([(2, 50), (0, 50)], (2, 2), lambda x, y: (x/10)**2 + y*y,
                 [("ge", 25, lambda x, y: x*y), ("ge", 25, lambda x, y: x*x + y*y)]),
    "HS45.SIF": ([(0, i) for i in range(1, 6)], (1,)*5, lambda *x: 2 - prod(x)/120, []),
    "HS71.SIF": ([(1, 5)]*4, (2,)*4, lambda x, y, z, w: x*w*(x+y+z) + z,
                 [("ge", 25, lambda *x: prod(x)), ("eq", 40, lambda *x: sum(t*t for t in x))]),
}


def evaluate(terms, point):
    return sum(F(t["coefficient"]) * prod(x**k for x, k in zip(point, t["powers"], strict=True))
               for t in terms)


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        panel = list(sources.nonlinear_cases())
        cls.panel = {c["source"].rsplit("/", 1)[1]: c for c in panel}
        if len(panel) != len(cls.panel):
            raise AssertionError("duplicate source")

    def test_source_and_split(self):
        index = json.loads(sources.INDEX.read_text())
        self.assertEqual(self.panel.keys(), FORMULAS.keys())
        self.assertEqual({f for f in index if f.endswith((".gms", ".SIF"))}, FORMULAS.keys())
        self.assertEqual({f for f, c in self.panel.items() if c["split"] == "train"},
                         {"ex4_1_1.gms", "ex4_1_4.gms", "st_e01.gms", "HS45.SIF"})
        for filename, case in self.panel.items():
            with self.subTest(source=filename):
                self.assertEqual(case["source_sha256"], index[filename]["sha256"])
                self.assertEqual(case["source"], sources.url(filename))
                self.assertEqual(case["family"], "CUTEst" if filename.endswith(".SIF") else "MINLPLib")
                self.assertIn(case["split"], ("train", "holdout"))
                self.assertEqual(case["sense"], "min")
                self.assertNotIn("reference", json.dumps(case["model"]))
                self.assertEqual(model_scope(case["model"])[0], "bounded_polynomial")

    def test_cached_originals_if_present(self):
        # A clean checkout needs no network or downloaded solver files.
        if not any((sources.CACHE / filename).is_file() for filename in self.panel):
            self.skipTest("original GAMS and SIF files are not cached")
        for filename, case in self.panel.items():
            path = sources.CACHE / filename
            if path.is_file():
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), case["source_sha256"], filename)

    def test_original_polynomials(self):
        for filename, (bounds, degrees, objective, constraints) in FORMULAS.items():
            with self.subTest(source=filename):
                body = self.panel[filename]["model"]["model"]
                self.assertEqual(body["sense"], "min")
                self.assertEqual(body["variables"], [
                    dict(name=f"x{i}", lower=str(lo), upper=str(hi), kind="continuous")
                    for i, (lo, hi) in enumerate(bounds, 1)])
                pairs = [(body["objective"], objective)]
                for row, (relation, rhs, formula) in zip(body["constraints"], constraints, strict=True):
                    self.assertEqual((row["relation"], F(row["rhs"])), (relation, rhs))
                    pairs.append((row["polynomial"], formula))
                # Equality at d+1 distinct rationals per axis proves equality of
                # two polynomials whose degrees are at most d on that axis.
                grid = [[F(lo) + F(i, d)*(hi-lo) for i in range(d+1)]
                        for (lo, hi), d in zip(bounds, degrees)]
                for terms, expression in pairs:
                    for term in terms:
                        self.assertTrue(all(k <= d for k, d in zip(term["powers"], degrees, strict=True)))
                    for point in product(*grid):
                        self.assertEqual(evaluate(terms, point), expression(*point), point)

    def test_reference_values(self):
        for filename, ref in (("ex4_1_4.gms", "0"), ("ex4_1_6.gms", "7"),
                              ("st_e01.gms", "-20/3"), ("HS18.SIF", "5"), ("HS45.SIF", "1")):
            self.assertEqual(self.panel[filename]["reference"], ref, filename)
        # HS71.SIF gives only a rounded solution comment (17.0140173).
        self.assertNotIn("reference", self.panel["HS71.SIF"])

    def test_univariate_bernstein_cover(self):
        model = self.panel["ex4_1_6.gms"]["model"]
        # The original polynomial is (x²-9)²(x²+3)+7 on [-5,5].
        for cuts, bound in (([], "-17385"), ([""], "-2425"), (["", "0", "1"], "-165/2")):
            evidence = dict(point=["3"], proof=dict(kind="bernstein", cuts=cuts))
            self.assertEqual(solver.verify(model, evidence), dict(objective="7", bound=bound))
        with self.assertRaises(ValueError):
            solver.verify(model, dict(point=["3"], proof=dict(kind="bernstein", cuts=["1"])))

    def test_secants_restore_only_the_equality(self):
        model = self.panel["HS71.SIF"]["model"]
        _, box, _, rows = solver._parse(model)
        # The SIF starting point has squared norm 52. Its second intersection
        # with the norm-40 sphere through (2,2,4,4) is rational.
        seed = (1, 5, 5, 1)
        points = list(solver._secants(box, rows, [seed]))
        point = tuple(F(x, 5) for x in (8, 16, 22, 14))
        self.assertIn(point, points)
        self.assertEqual(sum(x*x for x in point), 40)
        self.assertGreaterEqual(prod(point), 25)
        proof = dict(kind="interval")
        checked = solver.verify(model, dict(point=list(map(str, point)), proof=proof))
        self.assertEqual(F(checked["objective"]), FORMULAS["HS71.SIF"][2](*point))
        # The second point below is exactly on the sphere, but its product is too small.
        for bad in (seed, [F(x, 7) for x in (8, 8, 34, 26)]):
            with self.assertRaisesRegex(ValueError, "constraint violated"):
                solver.verify(model, dict(point=list(map(str, bad)), proof=proof))

    def test_secant_grid_budget_before_materialization(self):
        rows = [({(2, 0): F(1), (0, 2): F(1)}, True)]
        # Exactly 4096 lattice points remain eligible.
        self.assertEqual(list(solver._secants([(0, 63), (0, 63)], rows, [])), [(0, 0)])
        # A product of zero can hide an enormous second axis. itertools.product
        # would still try to materialize the huge range before yielding nothing.
        with patch.object(solver, "product", side_effect=AssertionError("grid expanded")):
            for box in ([(0, 4096), (0, 0)], [(F(1, 3), F(2, 3)), (0, 10**20)]):
                self.assertEqual(list(solver._secants(box, rows, [])), [])

    @unittest.skipUnless(find_spec("scipy"), "SciPy is required only for local search")
    def test_all_nine_search_and_replay(self):
        for filename, case in self.panel.items():
            with self.subTest(source=filename):
                evidence = json.loads(json.dumps(solver.solve(case["model"])))
                self.assertIsNotNone(evidence)
                report = solver.verify(case["model"], evidence)
                value, bound = F(report["objective"]), F(report["bound"])
                point = list(map(F, evidence["point"]))
                self.assertEqual(value, FORMULAS[filename][2](*point))
                self.assertLessEqual(bound, value)
                if "reference" in case:
                    self.assertLessEqual(bound, F(case["reference"]))
                    self.assertGreaterEqual(value, F(case["reference"]))
                if len(point) == 1:
                    self.assertLessEqual(value - bound, F(1, 10**10))
                if filename == "HS71.SIF":
                    self.assertEqual(sum(x*x for x in point), 40)
                    self.assertGreaterEqual(prod(point), 25)
                    self.assertLess(abs(value - F("17.0140173")), F(1, 10000))


if __name__ == "__main__":
    unittest.main()

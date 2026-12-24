from fractions import Fraction as F
from pathlib import Path
import importlib
import random
import subprocess
import tempfile
import unittest

from tools.tracks import disguise, records, unseen
from tools.tracks.check import cvrp, pdptw, vrp
from tools.tracks.cvrp_random import generate as plain
from tools.tracks.routing_random import generate


class Unseen(unittest.TestCase):
    def singles(self, kind, text):
        """The plan with one route per customer or request, checked."""
        checker = pdptw if kind == 'PDPTW' else vrp
        lines = text.split('DIMENSION : ')[1]
        n = int(lines.split()[0])
        routes = [[v, v + 1] for v in range(2, n + 1, 2)] if kind == 'PDPTW' else [[k, [k + 1]] for k in range(1, n)]
        return checker.check(text.encode(), dict(solution=routes, evidence=None))['objective'], routes

    def test_every_new_instance_has_a_plan(self):
        for kind in ('VRPTW', 'PDPTW'):
            for seed in range(60):
                text, _ = generate(kind, 40, random.Random(seed))
                self.assertGreater(self.singles(kind, text)[0], 0)

    def test_disguise_keeps_costs_and_hides_numbers(self):
        for kind in ('VRPTW', 'PDPTW', 'CVRP'):
            for seed in range(15):
                rng = random.Random(seed)
                text = (plain(30, rng) if kind == 'CVRP' else generate(kind, 30, rng))[0]
                new, number = disguise.disguise(text, rng)
                self.assertEqual(sorted(number), sorted(number.values()))
                self.assertNotEqual([number[v] for v in sorted(number)], sorted(number))
                if kind == 'CVRP':
                    routes = [[v] for v in range(2, 32)]
                    cost = cvrp.check(text.encode(), dict(solution=routes, evidence=None))['objective']
                else:
                    cost, routes = self.singles(kind, text)
                moved = [[r[0], [number[v] for v in r[1]]] if kind == 'VRPTW' else [number[v] for v in r] for r in routes]
                checker = dict(VRPTW=vrp, PDPTW=pdptw, CVRP=cvrp)[kind]
                self.assertEqual(checker.check(new.encode(), dict(solution=moved, evidence=None))['objective'], cost)
                # A written plan reads back as the same plan.
                back = disguise.routes(records.text(moved, cost))
                self.assertEqual(back if kind == 'VRPTW' else [r for _, r in back], moved)

    def test_sign_test(self):
        self.assertEqual(unseen.sign(0, 0), 1)
        self.assertAlmostEqual(unseen.sign(10, 0), 2/1024)
        self.assertAlmostEqual(unseen.sign(3, 5), unseen.sign(5, 3))
        self.assertEqual(unseen.sign(4, 4), 1)

    def test_instances_depend_on_the_beacon_only(self):
        data = dict(count=2, plan={k: p | dict(sizes=[20, 30]) for k, p in unseen.PLAN.items()})
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as c:
            one, two, other = ([p.read_text() for *_, p in unseen.instances(data, v, Path(f))] for v, f in (('x', a), ('x', b), ('y', c)))
            self.assertEqual(one, two)
            self.assertFalse(set(one) & set(other))
            with self.assertRaises(SystemExit):
                unseen.instances(data, 'y', Path(a))


if __name__ == '__main__':
    unittest.main()

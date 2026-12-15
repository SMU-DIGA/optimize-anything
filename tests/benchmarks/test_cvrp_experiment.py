"""Check the frozen public routing experiment and independent route bounds."""
from itertools import permutations
from math import hypot
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
from cvrp import audit, bounds, catalog, experiment as exp


def instance(coords, demands, capacity):
    head = ('NAME : tiny\nTYPE : CVRP\nEDGE_WEIGHT_TYPE : EUC_2D\n'
            f'DIMENSION : {len(coords)}\nCAPACITY : {capacity}\nNODE_COORD_SECTION\n')
    coords = ''.join(f'{i+1} {x} {y}\n' for i,(x,y) in enumerate(coords))
    demand = ''.join(f'{i+1} {q}\n' for i,q in enumerate(demands))
    return (head+coords+'DEMAND_SECTION\n'+demand+'DEPOT_SECTION\n1\n-1\nEOF\n').encode()


def exhaustive(coords, q, cap):
    """Every permutation with every split, using a separate distance calculation."""
    d = [[round(hypot(x-a,y-b)) for x,y in coords] for a,b in coords]
    best = float('inf')
    for perm in permutations(range(1,len(q))):
        for split in range(1<<(len(q)-2)):
            load = cost = prev = 0
            for i,v in enumerate(perm):
                load += q[v]
                if load>cap:
                    break
                cost += d[prev][v]
                prev = v
                if (split>>i)&1:
                    cost += d[v][0]
                    load = prev = 0
            else:
                best = min(best,cost+d[prev][0])
    return best


class Bounds(unittest.TestCase):
    def test_rounded_triangle_and_bad_potentials(self):
        # Rounded d(0,2)=3, yet 0 -> 1 -> 2 costs just 1+1.
        raw = instance([(0,0),(1,1),(2,2)],[0,1,1],2)
        self.assertEqual(bounds.propose(raw),[0,1,2])
        for bad in ([0,1,3], [0,2,2], [1,1,2], [0,True,2], [0,-1,2], [0,1]):
            with self.assertRaises(ValueError):
                bounds.check(raw,bad)

    def test_singleton_and_zero_length_edges(self):
        for points,q,cap,expected in [([(0,0),(3,4)],[0,3],3,10),
                                     ([(0,0),(0,0),(0,0)],[0,1,1],1,0)]:
            raw = instance(points,q,cap)
            self.assertEqual(bounds.check(raw,bounds.propose(raw))['lower'],expected)

    def test_lower_bounds_against_enumeration(self):
        rng = Random(402)
        for n in range(1,6):
            for _ in range(15):
                pts = [(rng.randrange(8),rng.randrange(8)) for _ in range(n+1)]
                q = [0]+[rng.randrange(1,7) for _ in range(n)]
                cap = rng.randrange(6,14)
                raw = instance(pts,q,cap)
                result = bounds.check(raw,bounds.propose(raw))
                best = exhaustive(pts,q,cap)
                self.assertLessEqual(result['degree'],best)
                self.assertLessEqual(result['radial'],best)


class RoutingStudy(unittest.TestCase):
    def test_frozen_plan_and_complete_evidence(self):
        for file,sha in [('protocol.json','ec0550ec0d9ff101aa53bafcc167192309eb9fef3568a87946e4b84ef55a9e04'),
                         ('summary.json','70c409411f31555a461dd290528fe022e41151f0aec27bc6ae9743afb140d750')]:
            self.assertEqual(exp.digest((exp.PUBLIC/file).read_bytes()),sha)
        report = audit.audit()
        self.assertTrue(report['retained'])
        self.assertEqual(report['statuses'],{'checked':600})
        self.assertEqual([group['models'] for group in report['bins']],[22,37,18,13,10])
        self.assertEqual(report['iterated_vs_descent'],
                         dict(wins=79,ties=21,losses=0,unpaired=0))
        self.assertEqual(report['methods']['iterated']['proved'],0)

    def test_order_and_tampering(self):
        slots = list(exp.schedule(catalog.catalog()))
        self.assertEqual(len(slots),600)
        for slot in slots[:300]:
            opposite = dict(slot,position=4-slot['position'],repeat=2)
            self.assertIn(opposite,slots[300:])
        first = next(audit.records(exp.PUBLIC/'routes.jsonl.gz'))
        for changes in [dict(repeat=True),dict(name='other'),dict(elapsed_ns=6*10**9),
                        dict(status='worker_error'),dict(sha256=''),dict(position=2)]:
            with self.assertRaises(ValueError):
                audit.validate(dict(first,**changes),slots[0])
        with self.assertRaises(ValueError):
            exp.decode('{"cost":1,"cost":2}')
        with self.assertRaises(ValueError):
            audit.audit(write=True)

    def test_both_repeats_required_and_reference_is_not_proof(self):
        spec = dict(name='test',reference='13',customers='1',capacity='1',optimal='yes')
        trial = dict(status='checked',cost=13,routes=[[1]],elapsed_ns=1000)
        bound = dict(degree=8,radial=10,lower=10)
        row = audit.model_row(spec,'descent',[trial,trial],bound)
        self.assertEqual((row['checked'],row['proved'],row['gap_pct']), (1,0,0))
        expensive = audit.model_row(spec,'descent',[trial,dict(trial,cost=17)],bound)
        self.assertEqual(expensive['cost'],17)
        failed = audit.model_row(spec,'descent',[trial,dict(trial,status='rejected')],bound)
        self.assertEqual((failed['checked'],failed['cost'],failed['gap_pct']), (0,None,None))


if __name__ == '__main__':
    unittest.main()

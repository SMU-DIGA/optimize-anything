"""An unsuccessful trial must never silently shrink the denominator."""
from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi/milp'))
from audit import aggregate, verify_record
from panel import ENGINES, screen, schedule


class Panel(unittest.TestCase):
    def test_order(self):
        models = screen()
        steps = list(schedule(models))
        self.assertEqual(len(steps), 252)
        counts = Counter((s['name'],s['position'],s['engine']) for s in steps)
        self.assertEqual(set(counts.values()), {1})
        self.assertEqual({s['name'] for s in steps},
                         {n for n in models if models[n]['split'] != 'outside'})

    def test_repeat_gate(self):
        models = {'a':dict(name='a',split='held_out',variables=350),
                  'b':dict(name='b',split='regression',variables=10)}
        failure = (None,None,None,10001,'wall_limit')
        point = (7,2,0,10,'checked')
        price = (None,2,0,5,'checked')
        box = (None,0,0,5,'checked')
        runs = {('a','v10'):[failure]*3, ('a','v11'):[price]*3, ('a','v12'):[point]*3}
        runs.update({('b',e):[point]*3 for e in ENGINES})
        summary, _ = aggregate(models,runs)
        self.assertTrue(summary['v11']['passed'] and summary['v12']['passed'])
        runs['a','v11'][0] = box
        runs['a','v12'][2] = failure
        summary, _ = aggregate(models,runs)
        self.assertFalse(summary['v11']['passed'] or summary['v12']['passed'])
        result = summary['by_size']['257-512']['v12']
        self.assertEqual((result['n'],result['feasible'],result['point_ms']), (1,0,None))
        runs['a','v11'][0],runs['a','v12'][2] = price,point
        runs['b','v12'][1] = (8,2,0,10,'checked')
        self.assertFalse(aggregate(models,runs)[0]['v12']['passed'])

    def test_missing_or_swapped_evidence(self):
        with self.assertRaises(ValueError):
            verify_record(None,'v11',dict(status='checked', lower='5'),None)
        with self.assertRaises(ValueError):
            verify_record(None,'v11',dict(status='checked',route='sparse',objective='1'),
                          dict(proof=dict(point=['1'])))


if __name__ == '__main__':
    unittest.main()

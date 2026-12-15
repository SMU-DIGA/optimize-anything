"""Reference proximity remains separate from proof credit."""
from fractions import Fraction as F
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import references as ref


class PublishedObjectives(unittest.TestCase):
    def test_scaled_threshold_missing_values_and_missing_runs(self):
        rows = [dict(name=str(i), scope='attempt', checked='1', proved='0', worst_objective=v)
                for i,v in enumerate(['-999999','0.000001','2','1/3'])]
        rows.append(dict(name='4', scope='outside_dimensions', checked='', proved=''))
        values = {'0':F(-10**6), '1':F(0), '2':F(1), '3':None, '4':F(3)}
        stats = ref.compare(rows, values)
        self.assertEqual((stats['total'],stats['attempted'],stats['checked'],stats['comparable']),
                         (5,4,4,3))
        self.assertEqual((stats['within_scaled_1e_6'],stats['proved']), (2,0))
        self.assertEqual(stats['checked_without_reference'], ['3'])
        self.assertEqual(stats['above_scaled_1e_6'], ['2'])
        with self.assertRaises(ValueError):
            ref.compare(rows[:-1], values)

    def test_visible_disagreements(self):
        report = json.loads(ref.OUTPUT.read_bytes())
        self.assertEqual(report['netlib_table_sha256'], ref.lp.TABLE_SHA)
        self.assertEqual(report['miplib_v38_sha256'], ref.mip.PINS[ref.mip.SOLUTION])
        self.assertEqual(report['v9']['above_scaled_1e_6'], ['ganges'])
        self.assertEqual(report['v9']['checked_without_reference'], ['standgub'])
        for engine, hits, proved in [('v6',27,27), ('v9',48,50), ('v8',2,1), ('v10',4,1)]:
            self.assertEqual((report[engine]['within_scaled_1e_6'],report[engine]['proved']),
                             (hits,proved))


if __name__ == '__main__':
    unittest.main()

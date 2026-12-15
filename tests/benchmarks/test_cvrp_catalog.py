"""Offline tests for CVRPLIB X source integrity and input isolation."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/benchmarks'))
from cvrp import catalog


class CVRPCatalog(unittest.TestCase):
    def test_official_set_and_cost_flags(self):
        with patch.object(catalog, 'urlopen', side_effect=AssertionError('offline')):
            rows = catalog.catalog()
        self.assertEqual(len(rows), 100)
        self.assertEqual(sum(r['optimal'] == 'yes' for r in rows), 61)
        self.assertEqual(sum(int(r['customers']) for r in rows), 41222)
        self.assertEqual([int(r['customers']) for r in rows],
                         sorted({int(r['customers']) for r in rows}))
        self.assertEqual([(r['name'], r['capacity'], r['reference'], r['optimal'])
                          for r in (rows[0], rows[-1])],
                         [('X-n101-k25', '206', '27591', 'yes'),
                          ('X-n1001-k43', '131', '72332', 'no')])
        with TemporaryDirectory() as tmp:
            changed = Path(tmp) / 'instances.csv'
            changed.write_bytes(catalog.INDEX.read_bytes().replace(b'27591', b'27592'))
            with self.assertRaisesRegex(ValueError, 'Changed CVRPLIB'):
                catalog.catalog(changed)

    def test_official_html_cost_and_link_check(self):
        row = catalog.catalog()[0]
        block = ('<tr id="set-17"><td><a href="/cvrplib/en/download/instance/158">'
                 'X-n101-k25</a></td><td>$100$</td><td>$25$</td><td>$206$</td>'
                 '<td><a href="/cvrplib/en/download/bks/158">$27{,}591$</a></td>'
                 '<td><span>yes</span></td></tr>')
        with patch.object(catalog, 'catalog', return_value=[row]):
            catalog.compare_roster(block)
            for bad in ('', block * 2, block.replace('591', '592'), block.replace('yes', 'no'),
                        block.replace('bks/158', 'bks/159')):
                with self.assertRaises(ValueError):
                    catalog.compare_roster(bad)

    def test_inputs_and_references_are_separate_and_never_overwritten(self):
        data = (b'NAME : X-n101-k25\r\nTYPE : CVRP\r\nDIMENSION : 101\r\n'
                b'CAPACITY : 206\r\nEDGE_WEIGHT_TYPE : EUC_2D\r\n')
        sol = b'Cost 27591.000000\n'
        row = dict(catalog.catalog()[0], sha256=sha256(data).hexdigest(),
                   solution_sha256=sha256(sol).hexdigest())
        name = row['name']
        with TemporaryDirectory() as tmp, patch.object(catalog, 'catalog', return_value=[row]), \
                patch.object(catalog, 'urlopen', side_effect=[BytesIO(data), BytesIO(sol)]) as get:
            cache = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                catalog.originals(cache)
            path = catalog.originals(cache, fetch=True)[name]
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(get.call_args.args[0], row['source'])
            self.assertFalse((cache / 'solutions').exists())
            solution = catalog.solutions(cache, fetch=True)[name]
            self.assertEqual(get.call_args.args[0], row['solution_source'])
            solution.write_bytes(b'bad')
            self.assertEqual(catalog.originals(cache), {name: path})
            with self.assertRaisesRegex(ValueError, 'mismatch'):
                catalog.solutions(cache, fetch=True)
            self.assertEqual(solution.read_bytes(), b'bad')
            self.assertEqual(get.call_count, 2)
        with self.assertRaisesRegex(ValueError, 'headers'):
            catalog.verify(data, dict(row, capacity='9'), False)
        with self.assertRaisesRegex(ValueError, 'cost'):
            catalog.verify(sol, dict(row, reference='0'), True)

    def test_bad_download_is_never_published(self):
        row = catalog.catalog()[0]
        with TemporaryDirectory() as tmp, patch.object(catalog, 'catalog', return_value=[row]), \
                patch.object(catalog, 'urlopen', return_value=BytesIO(b'wrong')):
            with self.assertRaisesRegex(ValueError, 'mismatch'):
                catalog.originals(Path(tmp), fetch=True)
            self.assertFalse(list(Path(tmp).rglob('*.vrp')))


if __name__ == '__main__':
    unittest.main()

"""Offline OR-Library roster and conversion checks. No external models required."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import final_or as lib
from tools.rsi.milp.model import parse


class ORLibrary(unittest.TestCase):
    def test_full_population_and_reference_kinds(self):
        rows = lib.catalog()
        self.assertEqual(Counter(r['suite'] for r in rows), {
            'or-mknapcb':270, 'or-mknap1':7, 'or-mknap2':48, 'or-gap':60,
            'or-gap-min':24, 'or-cap':49, 'or-scp':80, 'or-rail':7})
        self.assertEqual(len({r['sha256'] for r in rows}),545)
        self.assertEqual(len(lib.PINS),157)
        data = {r['name']:r for r in rows}
        self.assertEqual(Counter(r['reference_kind'] for r in rows), {
            'optimal':165, 'feasible':290, 'unknown':41, 'rounded_optimum':49})
        self.assertEqual(data['mknap1-2']['reference'],'-8706.1')
        self.assertEqual(data['mknap2-WEING1']['reference'],'-141278')
        self.assertEqual(data['mknapcb9-30']['reference'],'-300460')
        self.assertEqual(data['gap12-5']['reference'],'-1446')
        self.assertEqual(data['capa-14000']['reference'],'17160439.012')
        self.assertEqual(data['cap42']['reference'],'1098000.450')
        self.assertEqual(data['scp410']['reference'],'514')
        self.assertEqual(data['scpnre1']['reference_kind'],'feasible')
        self.assertGreater(int(data['rail4284']['bytes']), 200_000_000)
        for r in rows:
            self.assertEqual((r['family'],r['format'],r['sense']), ('mip','mps','min'))
            self.assertEqual(r['reference_kind']=='unknown',not r['reference'])
            if r['suite']=='or-mknapcb':
                self.assertEqual(r['reference_kind'],'feasible')
                self.assertLess(int(r['reference']),0)
        for i in range(1,10):
            self.assertTrue(all(f'mknapcb{i}-{j}' in data for j in range(1,31)))

    def test_all_previous_instances_still_count(self):
        data = {r['name']:r for r in lib.catalog()}
        for version in (43,53,54,55):
            path = ROOT/f'docs/rsi-v{version}/external-protocol.json'
            for r in json.loads(path.read_bytes())['models']:
                current = data[r['name']]
                self.assertEqual(current['sha256'],r['sha256'])
                self.assertEqual(Fraction(current['reference']),Fraction(r['reference']))

    def test_modified_manifest_source_and_conversion_rejected(self):
        with TemporaryDirectory() as tmp:
            wrong = Path(tmp)/'or.csv'
            wrong.write_bytes(lib.INDEX.read_bytes().replace(b'-300460',b'-300461'))
            with patch.object(lib,'INDEX',wrong), self.assertRaisesRegex(ValueError,'manifest'):
                lib.catalog()
            with patch.object(lib,'CACHE',Path(tmp)), self.assertRaisesRegex(ValueError,'source'):
                (Path(tmp)/'source').mkdir()
                (Path(tmp)/'source/mknap1.txt').write_bytes(b'0')
                next(lib.iter_models(suites=['or-mknap1']))
        with patch.object(lib,'_generate',return_value=[]), self.assertRaises(ValueError):
            list(lib.iter_models(suites=['or-rail']))
        with patch.object(lib,'_source',return_value=b'1 1 1 1 1 1 1'), self.assertRaisesRegex(ValueError,'conversion'):
            next(lib.iter_models(suites=['or-mknap1']))
        with self.assertRaises(ValueError):
            next(lib.iter_models(suites=['or-missing']))

    def test_assignment_sign_and_capacity_variants(self):
        # Same matrix layout, opposite business directions.
        with patch.object(lib,'_source',return_value=b'1 1 2 3 5 2 3 5'):
            (row,raw), = lib._convert('or-gap','gap1',{'gap1':[('12',8)]})
            self.assertEqual(row['reference'],'-8')
            self.assertEqual(parse(raw)['cost'],[-3,-5])
            (row,raw), = lib._convert('or-gap-min','gapa',{})
            self.assertEqual(row['reference'],'')
            self.assertEqual(parse(raw)['cost'],[3,5])
        refs = {'capa':[('7','8.000'),('9','8.000')]}
        with patch.object(lib,'_source',return_value=b'1 1 capacity 5 4 3'):
            a,b = lib._convert('or-cap','capa',refs)
            self.assertNotEqual(a[0]['sha256'],b[0]['sha256'])
            self.assertEqual(parse(a[1])['integer'],[True,False])
            self.assertEqual(parse(b[1])['rows'][-1][1],{0:-9,1:4})

    def test_classic_format_and_anonymity(self):
        separator = '+'*29
        data = 'Example 1 2 2 3 5 7 8 99\n'+separator+'\n'
        for i in range(48):
            data += f'problem EX{i}.DAT\n{separator}\n1 2 9 7 3 1 5 9\n{separator}\n'
        records = list(lib._knapsack('or-mknap2','mknap2',data,{}))
        self.assertEqual(len(records),48)
        row,raw = records[0]
        self.assertEqual(sha256(raw).hexdigest(),row['sha256'])
        self.assertEqual(row['reference'],'-9')
        self.assertNotIn(b'EX0',raw)
        self.assertEqual(parse(raw)['rows'],[(None,{0:1,1:5},3)])
        self.assertEqual(parse(raw)['cost'],[-9,-7])

    def test_rail_format_and_invalid_column(self):
        with patch.object(lib,'RAIL',{2:2}):
            raw = lib._rail('rail2',BytesIO(b'2 2\n2 2 1 2\n1 1 2\n'))
            p = parse(raw)
            self.assertEqual(p['integer'],[True,True])
            self.assertEqual(p['rows'],[(1,{0:1},None),(1,{0:1,1:1},None)])
            for line in [b'2 2 1 1',b'2 1 3',b'3 1 1',b'2 3 1 2']:
                with self.assertRaises(ValueError):
                    lib._rail('rail2',BytesIO(b'2 2\n'+line+b'\n1 1 2\n'))


if __name__=='__main__':
    unittest.main()

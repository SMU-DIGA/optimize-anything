"""Accounting and tamper checks for the development and package diagnostics."""
import gzip
from pathlib import Path
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import rounds53 as rounds, package53
from tools.benchmarks.peers import decode


class CumulativeSearch(TestCase):
    def test_generated_witness_and_call_budget(self):
        records = gzip.decompress((rounds.PUBLIC/rounds.JOURNAL).read_bytes()).splitlines()
        self.assertEqual(len(records), 24*11)
        t = next(r for r in map(decode, records) if r['name']=='clique-5x4' and r['level']==51)
        raw = rounds.graph('clique', 5, 4)
        meta = dict(name='clique-5x4', group='clique', sha256=rounds.digest(raw))
        args = meta, raw, None, 12, None, 51
        row = rounds.row(t, *args)
        self.assertTrue(row['closed'])
        self.assertGreater(row['parity'], 0)
        with self.assertRaises(ValueError):
            rounds.row(dict(t,stats=dict(t['stats'],lp_calls=256)), *args)
        with self.assertRaises(ValueError):
            rounds.row(dict(t,bound='13'), *args)
        t['proof']['cuts']['rows'][0][0].pop()
        with self.assertRaises(ValueError):
            rounds.row(t, *args)

    def test_package_keeps_regressions_and_unpaired_cases(self):
        blob = (package53.PUBLIC/package53.JOURNAL).read_bytes()
        report = decode(package53.report(blob,False)['package.json'])
        mip = report['by_panel']['miplib']
        self.assertEqual(mip['bound'], dict(absent=1,loss=2,new=1,tie=10,win=6))
        self.assertEqual(mip['cost']['loss'], 1)
        self.assertEqual(mip['past_10s'], ['k16x240b'])
        self.assertEqual(mip['shared']['n'],17)
        self.assertEqual(mip['v53']['paired'],18)
        self.assertEqual(mip['shared']['v43']['median_gap_pct'],mip['shared']['v53']['median_gap_pct'])
        self.assertEqual(package53.change(1,None,1), 'lost')
        self.assertEqual(package53.change(None,0,-1), 'new')
        self.assertEqual(package53.change(None,None,-1), 'absent')

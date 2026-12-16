"""Check the frozen v46 pricing workload and v47 sparse dual comparisons."""
from fractions import Fraction as F
import gzip
from pathlib import Path
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import pricing47 as pr


class Pricing(TestCase):
    def test_frozen_report(self):
        blob = (pr.PUBLIC/pr.JOURNAL).read_bytes()
        files = pr.report(blob)
        for k, v in files.items():
            self.assertEqual(v, (pr.PUBLIC/k).read_bytes())
        data = pr.decode(files['pricing.json'])
        tree = data['v46']['all']
        self.assertEqual((tree['trees'], tree['calls'], tree['rays']), (39, 1654, 157))
        counts = data['v47']['history']
        self.assertEqual((counts['boxes'], counts['optimal_lp']), (168, 167))
        self.assertEqual(counts['finite'], dict(direct=161, legacy_best=163, v47_best=167))
        self.assertEqual(counts['vs_legacy'], dict(tie=162, new=4, win=1))
        self.assertEqual(data['v47']['control_optima'], dict(legacy_best=6, v47_best=8))
        with self.assertRaisesRegex(ValueError, 'Changed pricing archive'):
            pr.report(gzip.compress(gzip.decompress(blob)[1:]))

    def test_exact_callback_rejects_stale_endpoint_and_wrong_repair(self):
        meta = dict(panel='control', name='free-512-1000003', sha256=None)
        blob = (pr.PUBLIC/pr.JOURNAL).read_bytes()
        t = next(r for r in map(pr.decode, gzip.decompress(blob).splitlines()) if r['name'] == meta['name'])
        p, opt = pr.control(512, 1000003, False)
        record = t['root']
        self.assertEqual(pr.audit_box(meta, 'root', p, record, opt)['v47_best'], F(8133, 8))
        record['lower']['repaired'] = '0'
        with self.assertRaisesRegex(ValueError, 'Endpoint does not replay'):
            pr.audit_box(meta, 'root', p, record, opt)
        record['lower']['repaired'] = None
        record['prices']['repaired'] = None
        with self.assertRaisesRegex(ValueError, 'Changed exact basis'):
            pr.audit_box(meta, 'root', p, record, opt)

"""Round-5 regression and negative tests for the precommitted acceptance rule."""
import csv
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
import v5
import v5_audit as audit
import v5_panel as panel


class RoundFive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = panel.models()
        cls.groups, cls.evidence = audit.trials(panel.PUBLIC, cls.models)

    def test_protocol_and_public_scores(self):
        self.assertEqual(audit.check_metadata(panel.PUBLIC), 45)
        self.assertEqual(len(self.groups), 240)
        self.assertEqual(len(self.evidence), 423)
        for cases in self.groups.values():
            for engine in panel.ENGINES:
                runs = cases[engine]
                self.assertEqual(sorted((r['build'], r['position']) for r in runs),
                                 [('1', '1'), ('1', '2'), ('2', '1'), ('2', '2')])
        result = audit.summarize(self.groups)
        stored = json.loads((panel.PUBLIC/'summary.json').read_bytes())
        self.assertEqual(dict(result, bundles=423, unchanged_controls=45), stored)
        self.assertEqual(result['decision'], 'retain_in_lab')
        self.assertEqual(result['fresh']['sizes'][-1]['gained'], 6)
        self.assertEqual(result['correlated']['sizes'][-1]['v5']['proved'], 0)

    def test_small_oracles_against_all_subsets(self):
        for (family, n, seed), m in self.models.items():
            if n > 8:
                continue
            row, = m['constraints']
            best = max(sum(int(p)*x for p, x in zip(m['objective'], bits))
                       for bits in product((0, 1), repeat=n)
                       if sum(int(w)*x for w, x in zip(row['coefficients'], bits)) <= int(row['rhs']))
            self.assertEqual(panel.oracle(m), best, (family, n, seed))

    def test_one_missing_proof_loses_threshold(self):
        results = dict(self.groups)
        key = next(k for k, p in results.items() if k[:2] == ('independent', 64)
                   and p['v4'][0]['outcome'] != v5.OPT and p['v5'][0]['outcome'] == v5.OPT)
        failed = list(results[key]['v5'])
        failed[0] = dict(failed[0], outcome='exact_feasible')
        results[key] = dict(results[key], v5=failed)
        summary = audit.summarize(results)
        self.assertEqual(summary['fresh']['sizes'][-1]['gained'], 5)
        self.assertEqual(summary['decision'], 'keep_v4')

    def test_legacy_regression_blocks_selection(self):
        results = dict(self.groups)
        key = ('regression', 8, 701)
        before = results[key]['v5']
        results[key] = dict(results[key], v5=[dict(before[0], outcome='timeout', objective=''), *before[1:]])
        self.assertEqual(audit.summarize(results)['decision'], 'keep_v4')

    def test_wrong_order_or_work_rejected(self):
        with (panel.PUBLIC/'paired.csv').open() as f:
            row = next(csv.DictReader(f))
        slot = next(panel.design(self.models))
        m = self.models[slot[1]]
        h, best = v5.digest(v5.encode(m)), panel.oracle(m)
        for mutation in (dict(build='2'), dict(position='2'), dict(nodes='513'), dict(pivots='20001'),
                         dict(solve_us='500001'), dict(check_us='1000001'), dict(objective=str(best+1)),
                         dict(model_sha256='0'*64), dict(proof_sha256='')):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                audit.check_row(dict(row, **mutation), slot, h, best)

    def test_checker_timeout_keeps_evidence_but_earns_no_credit(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            with audit.gzip.open(panel.PUBLIC/'proofs.jsonl.gz', 'rb') as f:
                first = f.readline()
            h = v5.digest(first.rstrip())
            key, expected = self.evidence[h]
            self.assertEqual(expected[0], v5.OPT)
            with (panel.PUBLIC/'paired.csv').open() as src, (root/'paired.csv').open('w', newline='') as out:
                writer = csv.DictWriter(out, fieldnames=v5.FIELDS)
                writer.writeheader()
                for row in csv.DictReader(src):
                    if row['proof_sha256'] == h:
                        row.update(outcome='check_timeout', objective='', check_us='1000001')
                    writer.writerow(row)
            groups, evidence = audit.trials(root, self.models)
            self.assertEqual(evidence[h], (key, None))
            self.assertEqual(audit.counts([groups[key]])['v4']['proved'], 0)
            with audit.gzip.open(root/'proofs.jsonl.gz', 'wb') as out:
                out.write(first)
            audit.replay(root, self.models, {h: evidence[h]}, None)

    def test_incomplete_and_substituted_archives(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            lines = (panel.PUBLIC/'paired.csv').read_bytes().splitlines(keepends=True)
            (root/'paired.csv').write_bytes(b''.join(lines[:2]))
            with self.assertRaises(ValueError):
                audit.trials(root, self.models)
            with audit.gzip.open(panel.PUBLIC/'proofs.jsonl.gz', 'rb') as f:
                first = f.readline()
            for data in (first, first+first, first.replace(b'"x0"', b'"y0"')):
                with audit.gzip.open(root/'proofs.jsonl.gz', 'wb') as dest:
                    dest.write(data)
                with self.assertRaises(ValueError):
                    audit.replay(root, self.models, self.evidence, None)


if __name__ == '__main__':
    unittest.main()

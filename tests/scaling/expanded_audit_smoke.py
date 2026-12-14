#!/usr/bin/env python3
"""Exact replay, including mutations with recomputed archive digests."""
import csv
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/scaling'))
import expanded_audit as audit
import expanded_bench as bench


def model():
    # min 2x+y = 1+x, x+y=1 and x>=1/3.
    return dict(sense='min', variables=[dict(lower='-1', upper='2'), dict(lower='0', upper='2')],
                objective=['2', '1'], constraints=[
                    dict(coefficients=['1', '1'], relation='eq', rhs='1'),
                    dict(coefficients=['1', '0'], relation='ge', rhs='1/3')])


def optimum():
    return dict(model=model(), schema_version=1,
                certificate=dict(version=1, primal=['1/3', '2/3'], dual=['0', '1', '1', '0', '0', '0', '0']))


class ExpandedAudit(unittest.TestCase):
    def test_exact_primal_and_dual(self):
        proof = optimum()
        self.assertEqual(audit.prove(proof), '4/3')
        for changes in [dict(primal=['1', '0']), dict(primal=['0', '1']), dict(dual=['0']),
                        dict(dual=['-1', '0', '1', '0', '0', '0', '0']), dict(primal=[1, 0])]:
            with self.assertRaises(ValueError):
                audit.prove(dict(proof, certificate=dict(proof['certificate'], **changes)))

    def test_farkas_requires_strict_contradiction(self):
        proof = dict(model=model(), schema_version=2,
                     infeasibility_certificate=dict(version=1, dual=['1', '0', '1', '0', '0', '0', '1']))
        # x+y <= 1, -x <= -4/3, -y <= 0.
        proof['model']['constraints'][1]['rhs'] = '4/3'
        self.assertEqual(audit.prove(proof), 'infeasible')
        proof['model']['constraints'][1]['rhs'] = '1'
        with self.assertRaises(ValueError):
            audit.prove(proof)
        proof['model']['constraints'][1]['rhs'] = '4/3'
        proof['infeasibility_certificate']['dual'][-1] = '0'
        with self.assertRaises(ValueError):
            audit.prove(proof)

    def test_archive(self):
        def cases(seed):
            yield 'tiny', 2, seed, model(), '4/3'

        with tempfile.TemporaryDirectory() as temp, patch.object(audit, 'cases', cases), \
                patch.object(bench, 'cases', cases):
            root = Path(temp)
            checked = dict(accepted=True, claim='exact_optimal', solution=['1/3', '2/3'],
                           objective='4/3', global_bound='4/3', absolute_gap='0')
            reply = dict(result=dict(checked, status='optimal_candidate'), verification=checked,
                         bundle=optimum())
            stats = dict(exit=0, elapsed_ms=1)
            binaries = {k: Path(__file__) for k in ('baseline', 'candidate', 'checker')}
            with patch.object(bench, 'solve', return_value=(stats, bench.encode(reply), '')), \
                    patch.object(bench, 'measure', return_value=(stats, checked)):
                bench.benchmark(binaries, root, 2, 2, case_seed=17)
            result = audit.audit(root)
            self.assertEqual((result['checked'], result['unique_bundles']), (4, 1))
            path = root / 'runs.csv'
            with path.open(newline='') as stream:
                rows = list(csv.DictReader(stream))

            def reject(records):
                with path.open('w', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=bench.FIELDS)
                    writer.writeheader()
                    writer.writerows(records)
                with self.assertRaises(ValueError):
                    audit.audit(root)

            reject(rows[:-1])
            reject(rows[:1] + rows[:1] + rows[2:])
            for change in [dict(elapsed_ms='2001'), dict(replay_ms='10001'), dict(expected='0'),
                           dict(objective='0'), dict(input_sha256='0' * 64), dict(claim='exact_infeasible')]:
                reject(rows[:-1] + [dict(rows[-1], **change)])
            for change in ('model', 'dual'):
                bad = optimum()
                if change == 'model':
                    bad['model']['variables'][0]['upper'] = '3'
                else:
                    bad['certificate']['dual'][1] = '0'
                data = bench.encode(bad)
                sha = bench.digest(data)
                archive = f'bundles/{sha}.json'
                (root / archive).write_bytes(data)
                reject([dict(r, bundle_sha256=sha, bundle_bytes=len(data), bundle_path=archive) for r in rows])
            (root / rows[0]['bundle_path']).write_bytes(b'{}')
            reject(rows)

            stripped = optimum()
            del stripped['model']
            archive = root / 'proofs.json'
            compact = {rows[0]['bundle_sha256']: stripped}
            archive.write_bytes(bench.encode(compact))
            self.assertEqual(result, audit.audit(root))
            stripped['certificate']['primal'][0] = '1'
            archive.write_bytes(bench.encode(compact))
            with self.assertRaises(ValueError):
                audit.audit(root)


if __name__ == '__main__':
    unittest.main()

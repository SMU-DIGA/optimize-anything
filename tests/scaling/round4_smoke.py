"""Exercise the paired MPS journal without launching a solver or downloading data."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/scaling'))
import round4


class Round4(unittest.TestCase):
    def test_archived_replay(self):
        root = ROOT / 'docs/scaling/commercial'
        with (root / 'matched.jsonl').open() as f:
            old = json.loads(next(f))
        meta, rows = round4.validate(root / 'round4.jsonl')
        self.assertEqual(meta['models'], old['models'])
        for key in ('checker', 'v3', 'point_check'):
            self.assertEqual(meta['sha256'][key], old['sha256'][key])
        for row in rows:
            if row['engine'] == 'v3':
                original = self.v3[row['name'], row['repeat']]
                def result(r):
                    return {k: v for k, v in r.items() if k not in ('order', 'elapsed_s')}
                self.assertEqual(result(original), result(row))
        for version, expected in [('v3', 3), ('v4', 5)]:
            group = [r for r in rows if r['engine'] == version]
            self.assertEqual(sum('checked_objective' in r for r in group), expected * 4)
            self.assertEqual(sum(bool(r.get('reference_hit')) for r in group), 2 * 4)
            self.assertEqual(sum(r.get('claim') == 'exact_optimal' for r in group), 4)

    @classmethod
    def setUpClass(cls):
        # Historical v3 evidence only supplies test fixtures. No v4 results are inferred.
        with (ROOT / 'docs/scaling/commercial/matched.jsonl').open() as f:
            cls.models = json.loads(next(f))['models']
            cls.v3 = {(r['name'], r['repeat']): r for r in map(json.loads, f) if r['engine'] == 'v3'}

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.path = self.work / 'journal.jsonl'

    def test_worker_only_enables_box_for_v4(self):
        path = self.work / 'gen-ip054.mps'
        path.write_bytes(b'test')
        for engine in ('product', 'v3', 'v4'):
            args = [str(round4.WORKER), engine, str(path), '0', 'unused']
            with patch.object(sys, 'argv', args), patch.object(sys, 'path', sys.path.copy()), \
                    patch.object(round4.benchmark_mps, 'load_mps', side_effect=ValueError('stop')) as load:
                runpy.run_path(str(round4.WORKER), run_name='__main__')
                options = {'positive_cost_box': True} if engine == 'v4' else {}
                load.assert_called_once_with(b'test', path.stem, expanded_lp=False, **options)

    def test_complete_schedule_and_audit(self):
        slots = list(round4.schedule(self.models))
        self.assertEqual(len(slots), 88)
        self.assertEqual(Counter((name, engine, order) for name, _, order, engine in slots),
                         {(n, e, o): 2 for n in self.models for e in ('v3', 'v4') for o in (1, 2)})
        hashes = {k: sha256(k.encode()).hexdigest() for k in ('v3', 'v4', 'checker', *round4.CODE)}
        meta = dict(**round4.SETTINGS, platform='test', python='3', models=self.models,
                    solvers={'highspy': 'test'}, sha256=hashes, positive_cost_box=round4.OPTIONS)
        rows = [dict(self.v3[name, repeat], order=order, engine=engine)
                for name, repeat, order, engine in slots]
        # A v3 import error must not prevent a successful v4 conversion.
        for row in rows:
            if row['name'] == 'gen-ip054' and row['engine'] == 'v4':
                row.pop('reason')
                row.update(status='arithmetic_limit', converted_sha256='a' * 64)
        lines = list(map(json.dumps, [meta, *rows]))
        self.path.write_text('\n'.join(lines))
        self.assertEqual(round4.validate(self.path), (meta, rows))
        point = next(i for i, r in enumerate(rows, 1) if 'point' in r)
        for index, changes in [(0, {'wall_s': 20}), (0, {'positive_cost_box': {'v3': True, 'v4': True}}),
                               (1, {'engine': 'v4'}), (1, {'elapsed_s': -1}),
                               (point, {'claim': 'unknown'}), (point, {'reference_hit': None})]:
            corrupted = lines.copy()
            corrupted[index] = json.dumps(dict(json.loads(lines[index]), **changes))
            self.path.write_text('\n'.join(corrupted))
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                round4.validate(self.path)
        for broken in [lines[:-1], lines + [lines[-1]]]:
            self.path.write_text('\n'.join(broken))
            with self.assertRaises(ValueError):
                round4.validate(self.path)

    def test_replay_checks_each_import_and_primal(self):
        name = 'gen-ip054'
        model = self.models[name]
        data = {name: b'test'}
        v3 = self.v3[name, 1]
        v4 = dict(engine='v4', name=name, status='iteration_limit',
                  converted_sha256=sha256(round4.encode({})).hexdigest(),
                  point={}, objective='10', checked_objective=10, reference_hit=False, max_violation=0)

        def convert(data, name, *, expanded_lp, positive_cost_box):
            if not positive_cost_box:
                raise ValueError(v3['reason'])
            return {}

        check = dict(checked_objective=10, reference_hit=False, max_violation=0)
        with patch.object(round4.benchmark_mps, 'load_mps', convert), \
                patch.object(round4, 'check_point', return_value=check) as check_point:
            round4.replay([v3, v4], {name: model}, data)
            check_point.assert_called_once()
            for bad in [dict(v3, reason='wrong'), dict(v4, converted_sha256='b' * 64),
                        dict(v4, checked_objective=11)]:
                with self.assertRaises(ValueError):
                    round4.replay([bad], {name: model}, data)

    def test_recovered_incumbent_only_allowed_for_v4_mip(self):
        name = 'markshare_4_0'
        point = dict(self.v3[name, 1], engine='v4', status='arithmetic_limit')
        model = self.models[name]
        round4.audit_record(point, model, {}, allow_arithmetic_incumbent=True)
        with self.assertRaises(ValueError):
            round4.audit_record(point, model, {})
        for bad in [dict(point, engine='v3'), dict(point, name='netlib-example'),
                    dict(point, claim='exact_integer_optimal'), dict(point, proof_sha256='')]:
            with self.assertRaises(ValueError):
                round4.audit_record(bad, model, {}, allow_arithmetic_incumbent=True)

    def test_wrong_build_cannot_start_measurements(self):
        for name in ('v3-oa', 'v4-oa', 'oa-check-all'):
            (self.work / name).write_text(name)
        (self.work / 'manifest.json').write_text(json.dumps({'version': 'v4', 'binaries': {}}))
        with self.assertRaisesRegex(ValueError, 'verified v4'):
            round4.run(SimpleNamespace(build=self.work))


if __name__ == '__main__':
    unittest.main()

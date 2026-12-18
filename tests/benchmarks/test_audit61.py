"""Development prefix transitions and independent MIPLIB replay for v61."""
from collections import Counter
from contextlib import redirect_stderr
from fractions import Fraction as F
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import audit61 as audit
from tools.benchmarks.peers import digest, encode
from tools.rsi.milp import verify


def row(name, upper=100, lower=99, missing='wall_limit', reference='100'):
    upper, lower = (None if n is None else F(n) for n in (upper, lower))
    data = dict(name=name, suite='miplib2017', sha256=name, reference=reference,
                reference_kind='optimal' if reference else 'infeasible')
    status = (missing if upper is lower is None else 'certified_lower_bound' if upper is None
              else 'exact_feasible' if lower is None else 'exact_integer_optimal' if upper == lower
              else 'certified_global_gap')
    pair = audit.report.summarize_pair(data, 'oa', [(status, upper, lower, 1)]*2)
    data.update({'oa_'+k: '' if v is None else str(v) for k, v in pair.items()})
    return data


RAW = b"""NAME BINS
ROWS
 N COST
 E DEMAND
 L CAP
COLUMNS
 Y COST 1 CAP -2
 X DEMAND 1 CAP 1
RHS
 B DEMAND 2
BOUNDS
 BV B Y 1.000000
 LI B X 0
ENDATA
"""


def replay_example(*, prices=True, claim='1', raw=RAW):
    """A complete one-model journal, including two timeouts for the peer."""
    model = dict(name='BINS', suite='miplib2017', bytes=str(len(RAW)), sha256=digest(RAW))
    evidence = dict(point=['1', '2'], prices=['0', '0'] if prices else None,
                    cuts=dict(kind='pattern_prices', weights=['1/2']))
    proof = dict(format='oa-mps-1', evidence=evidence, sha256=model['sha256'])
    data = json.loads((audit.c.PUBLIC/'miplib-v57-30s.json').read_bytes())
    data['meta']['population_sha256'] = digest(encode([model]))
    records = [data['meta']]
    for rep, engine in audit.runner.order(0):
        trial = dict(name='BINS', suite=model['suite'], sha256=model['sha256'], repeat=rep, engine=engine)
        if engine == 'oa':
            trial.update(proof=proof, status='exact_integer_optimal', objective=claim, bound=claim, elapsed_ns=1)
        else:
            trial.update(proof=None, status='wall_limit', objective=None, bound=None, elapsed_ns=audit.report.CAP)
        records.append(trial)
    journal = BytesIO(b''.join(encode(r) + b'\n' for r in records))
    with patch.object(audit.c, 'catalog', return_value=[model]), \
            patch.object(audit.c, 'sources', return_value=[(model, raw)]), \
            patch.object(audit.lzma, 'open', return_value=journal), \
            patch.object(audit.runner, 'file_sha', return_value=data['archive_sha256']):
        return audit.replay(None, data)


class Miplib61(unittest.TestCase):
    def test_frozen_standard_protocol(self):
        with patch.object(audit, 'PIN', '0'*64), self.assertRaisesRegex(ValueError, 'Changed v61'):
            audit.expected()
        expected = audit.expected()
        baseline = json.loads((audit.c.PUBLIC/'miplib-v57-30s.json').read_bytes())['meta']
        self.assertEqual(expected[audit.BASE], baseline)
        candidate = expected[audit.CURRENT]
        self.assertNotEqual(candidate['binary_sha256'], baseline['binary_sha256'])
        self.assertEqual(candidate, dict(baseline, binary_sha256=candidate['binary_sha256']))

    def test_compare_exact_endpoints_and_reference_denominators(self):
        tiny = F(1, 10**40)
        missing = row('missing', None, None, reference='')
        old = [row('a'), row('b', 101), row('c', 110), missing, row('d', None, 0)]
        new = [row('a', 100+tiny, 99-tiny), row('b', 101+tiny), row('c', 110+tiny), missing,
               row('d', 100, 1)]
        study = audit.compare(old, new)
        changes, common = study['changes'], study['common']
        self.assertEqual(changes['within_1pct']['lost'], ['a'])
        self.assertEqual(changes['near_reference']['lost'], ['b'])
        self.assertEqual(changes['reference_10pct']['lost'], ['c'])
        self.assertEqual(common['objective']['worse'], ['a', 'b', 'c'])
        self.assertEqual(common['bound']['improved'], ['d'])
        self.assertEqual(common['bound']['worse'], ['a'])
        self.assertEqual(common['gap']['gained'], ['d'])
        self.assertEqual(common['gap']['worse'], ['a', 'b', 'c'])
        for key, part in {**changes, **common}.items():
            expected = 4 if key in (*audit.REFERENCE, 'reference_gap') else 5
            self.assertEqual(part['denominator'], expected)
            self.assertEqual(part['both'] + part['neither'] + len(part['gained']) + len(part['lost']),
                             expected)
        for changed in (new[:-1], new[::-1], [dict(new[0], reference='99'), *new[1:]]):
            with self.assertRaises(ValueError):
                audit.compare(old, changed)
        with self.assertRaises(ValueError):
            audit.compare(old*2, new*2)

    def test_replay_original_and_historical_checks(self):
        self.assertEqual(replay_example(), dict(certificates=2, points=2, prices=2, packing=2))
        self.assertEqual(replay_example(prices=False), dict(certificates=2, points=2, prices=0, packing=2))
        with self.assertRaisesRegex(ValueError, 'Stale witness input'):
            replay_example(raw=RAW.replace(b'CAP -2', b'CAP -3'))
        with self.assertRaisesRegex(ValueError, 'differs from claim'):
            replay_example(claim='2')
        with patch.object(verify, 'objective', return_value=F(2)), \
                self.assertRaisesRegex(ValueError, 'Historical objective'):
            replay_example()
        with patch.object(verify, 'bound', return_value=F(-1)), \
                self.assertRaisesRegex(ValueError, 'Historical price bound'):
            replay_example()
        with self.assertRaises(ValueError):
            audit.historical_model(RAW.replace(b'1.000000', b'0.000000'))

    def test_independent_packing_dp(self):
        p = audit.historical_model(RAW)
        cert = dict(kind='pattern_prices', weights=['1/2'])
        self.assertEqual(audit.packing_bound(p, cert), 1)
        with self.assertRaisesRegex(ValueError, 'Overpriced load'):
            audit.packing_bound(p, dict(cert, weights=['2/3']))
        # At load two, taking one column twice and combining two distinct
        # columns are both possible. Keep the highest price, including ties.
        p = dict(integer=[True]*3, cost=[1, 0, 0], lower=[0]*3, upper=[1, None, 1],
                 offset=F(1, 3), rows=[(1, {1: 1}, 1), (1, {2: 1}, 1),
                                       (None, {0: -2, 1: 1, 2: 1}, 0)])
        self.assertEqual(audit.packing_bound(p, dict(cert, weights=['1/4', '3/4'])), F(4, 3))
        with self.assertRaisesRegex(ValueError, 'Overpriced load'):
            audit.packing_bound(p, dict(cert, weights=['1/3', '3/4']))
        with self.assertRaisesRegex(ValueError, 'independent bins'):
            audit.packing_bound(dict(p, rows=p['rows']+[p['rows'][-1]]),
                                dict(cert, weights=['1/4', '3/4']))

    def test_full_standard_baseline_and_replay_gate(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            audit.main(['--write'])
        with patch.dict(audit.report.STANDARD, clear=True), self.assertRaisesRegex(ValueError, 'Unpublished'):
            audit.load(audit.CURRENT)
        run = audit.load(audit.BASE)
        _, data, rows = run
        self.assertEqual(len(rows), 240)
        for engine in audit.report.ENGINES:
            self.assertEqual(sum(data['results'][engine]['trial_status'].values()), 480)
        self.assertEqual(audit.witnesses(run[0]), Counter(certificates=352, points=225, prices=344, packing=0))

    def test_prefix_excludes_no_completed_trials_and_never_scores_the_full_track(self):
        raw, table = audit.diagnostic()
        study = json.loads(raw)
        self.assertEqual((study['models'], study['population'], study['trials']), (81, 240, 324))
        self.assertFalse(study['final_evaluation_complete'])
        self.assertNotIn('acceptance', study)
        self.assertEqual(len(table.splitlines()), 82)
        self.assertEqual(study['witnesses']['certificates'], 148)
        self.assertEqual(study['changes']['feasible']['lost'], ['chromaticindex512-7'])
        self.assertNotIn('miplib-v61-30s', audit.report.STANDARD)
        for key in ('v61', 'highs'):
            self.assertEqual(sum(study['totals'][key]['trial_status'].values()), 162)
        with patch.object(audit, 'replay', return_value=Counter()), self.assertRaisesRegex(ValueError, 'Incomplete'):
            audit.diagnostic(replay_proofs=True)
        with patch.object(audit, 'PREFIX', 80), self.assertRaisesRegex(ValueError, 'Trailing'):
            audit.diagnostic()


if __name__ == '__main__':
    unittest.main()

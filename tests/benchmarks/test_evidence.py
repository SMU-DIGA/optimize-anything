"""Exact replay of individual public benchmark attempts. No solver is run."""
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from subprocess import CompletedProcess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import evidence

LP = b"""NAME          TEST
ROWS
 N  COST
 L  CAP
COLUMNS
    X         COST                -1
    X         CAP                  1
RHS
    B         CAP                  1
ENDATA
"""
BOUNDED = LP.replace(b'ENDATA', b'BOUNDS\n UP BND       X                    1\nENDATA')
LP_PROOF = dict(dual={'CAP':'-1'}, point={'X':'1'}, objective='-1')
LP_RUN = dict(family='lp', name='test', engine='v6', route='basis', status='optimal_candidate',
              claim='exact_optimal', objective='-1')
MIP = b"""NAME          TEST
ROWS
 N  COST
 G  CAP
COLUMNS
    M1 'MARKER' 'INTORG'
    X COST 1 CAP 2
    M2 'MARKER' 'INTEND'
    Y COST 1 CAP 1
RHS
    B CAP 1
BOUNDS
 UP BND X 1
 UP BND Y 1
ENDATA
"""
MIP_PROOF = dict(rule='lp', point=['0','1'], dual=['1/2'])
MIP_RUN = dict(family='mip', name='test', engine='v8', route='lp', status='verified_candidate',
               claim='certified_interval', objective='1', lower='1/2', point={'X':'0','Y':'1'})


def check(raw, run, proof):
    return evidence.check(raw, run, {'proof':proof}, None, False)


class BenchmarkEvidence(unittest.TestCase):
    def test_missing_evidence(self):
        record = dict(family='mip', name='test', engine='v10', status='time_limit')
        self.assertEqual(evidence.check(MIP, record, None, None, False), (None, None))
        for run in (MIP_RUN, LP_RUN, dict(record, point={}), dict(record, lower='0'),
                    dict(record, claim='exact_optimal'), dict(record, objective='0')):
            with self.assertRaises(ValueError):
                evidence.check(MIP, run, None, None, False)
        for cert in ({}, {'wrong':MIP_PROOF}, {'proof':MIP_PROOF, 'bundle':{}}, {'proof':None}):
            with self.assertRaises(ValueError):
                evidence.check(MIP, MIP_RUN, cert, None, False)

    def test_basis_and_bounded(self):
        self.assertEqual(check(LP, LP_RUN, LP_PROOF), (-1, -1))
        self.assertEqual(check(LP, dict(LP_RUN, engine='v9'), LP_PROOF), (-1, -1))
        run = dict(LP_RUN, engine='v9', route='bounded')
        self.assertEqual(check(BOUNDED, run, LP_PROOF), (-1, -1))
        for change in [dict(route='mystery'), dict(claim='exact_feasible'), dict(engine='v6'),
                       dict(status='time_limit'), dict(objective='1'), dict(point={'X':'0'})]:
            with self.assertRaises(ValueError):
                check(BOUNDED, dict(run, **change), LP_PROOF)
        with self.assertRaises(ValueError):
            check(LP, LP_RUN, dict(LP_PROOF, dual={'CAP':'0'}))

    def test_split_bound_and_tampering(self):
        self.assertEqual(check(MIP, MIP_RUN, MIP_PROOF), (F(1), F(1,2)))
        proof = dict(MIP_PROOF, rule='tree', tree=[[0,0],[1,[1]],[1,[0]]])
        run = dict(MIP_RUN, engine='v10', route='tree', claim='exact_optimal', lower='1')
        self.assertEqual(check(MIP, run, proof), (1, 1))
        for change in [dict(engine='v8'), dict(lower='0'), dict(route='lp'),
                       dict(claim='certified_interval'), dict(objective='0'),
                       dict(point={'X':'1','Y':'0'})]:
            with self.assertRaises(ValueError):
                check(MIP, dict(run, **change), proof)
        with self.assertRaises(ValueError):
            check(MIP, run, dict(proof, tree=proof['tree'][:-1]))
        with self.assertRaises(ValueError):
            check(MIP.replace(b'B CAP 1', b'B CAP 2'), run, proof)

    def test_legacy_integer_rules_are_not_interchangeable(self):
        packed = (MIP.replace(b' G  CAP', b' L  CAP').replace(b'X COST 1 CAP 2', b'X COST -1 CAP 1')
                  .replace(b'    Y COST 1 CAP 1\n', b'').replace(b' UP BND Y 1\n', b''))
        run = dict(MIP_RUN, route='packing', claim='exact_optimal', objective='-1',
                   lower='-1', point={'X':'1'})
        proof = dict(rule='packing', point=['1'], dual=['-1'])
        self.assertEqual(check(packed, run, proof), (-1, -1))
        residual = (MIP.replace(b' G  CAP', b' E  CAP').replace(b'X COST 1 CAP 2', b'X CAP 2')
                    .replace(b' UP BND Y 1\n', b''))
        run = dict(MIP_RUN, route='residual', claim='exact_optimal', lower='1')
        proof = dict(MIP_PROOF, rule='residual', dual=['0'])
        self.assertEqual(check(residual, run, proof), (1, 1))
        with self.assertRaises(ValueError):
            check(residual, run, dict(proof, rule='lp'))
        with self.assertRaises(ValueError):
            check(residual, dict(run, route='lp'), dict(proof, rule='lp'))

    def test_hash_binding_and_original_mps_check(self):
        body = json.dumps({'proof':LP_PROOF}, sort_keys=True, separators=(',', ':')).encode()
        run = dict(LP_RUN, sha256=sha256(LP).hexdigest(), proof_sha256=sha256(body).hexdigest())
        for change in (dict(sha256=''), dict(proof_sha256='')):
            with self.assertRaises(ValueError):
                check(LP, dict(run, **change), LP_PROOF)
        def original(path, point, objective, reference):
            self.assertEqual(path.read_bytes(), LP)
            self.assertEqual(point, {'X':'1'})
            self.assertEqual(objective, '-1')
            raise ValueError('mock rejected point')
        with patch.object(evidence, 'check_point', side_effect=original):
            self.assertEqual(check(LP, run, LP_PROOF), (-1, -1))
            with self.assertRaisesRegex(ValueError, 'mock rejected point'):
                evidence.check(LP, run, {'proof':LP_PROOF}, None, True)

    def test_rust_verdict_and_converted_model(self):
        model = evidence.load_mps(LP, 'netlib-model', expanded_lp=True, positive_cost_box=True)
        proof = dict(model=model, schema_version=2, feasible_solution=['1'])
        run = dict(LP_RUN, claim='exact_feasible', route='unsupported', status='iteration_limit',
                   point={'X':'1'}, bound='-1')
        def replay(bundle, checker=Path('oa-check-all')):
            return evidence.check(LP, run, {'bundle':bundle}, checker, False)
        with self.assertRaises(ValueError):
            replay(proof, None)
        with self.assertRaises(ValueError):
            replay(dict(proof, model=dict(model, name='model')))
        verdict = dict(accepted=True, solution=['1'], claim='exact_feasible', objective='-1')
        for change in ({}, dict(accepted=False), dict(claim='exact_optimal'),
                       dict(solution=['0']), dict(objective='0')):
            reply = CompletedProcess([], 0, json.dumps(dict(verdict, **change)).encode())
            with patch.object(evidence.subprocess, 'run', return_value=reply):
                if change:
                    with self.assertRaises(ValueError):
                        replay(proof)
                else:
                    self.assertEqual(replay(proof), (F(-1), None))


if __name__ == '__main__':
    unittest.main()

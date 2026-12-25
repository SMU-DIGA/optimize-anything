#!/usr/bin/env python3
"""Round-trip embedded MPS evidence. The replay tests need only the standard library."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.environ.get('OA_BIN', ROOT / 'target/debug/optimize-anything')).resolve()
PYTHON = os.environ.get('OA_MPS_PYTHON', 'python3')
NUMERIC = subprocess.run([PYTHON, '-I', '-c', 'import highspy, numpy'],
                         capture_output=True, timeout=20).returncode == 0

# min X + 1/4 subject to 3 X >= 1
LP = b"""NAME THIRDS
ROWS
 N OBJ
 G CUT
COLUMNS
 X OBJ 1 CUT 3
RHS
 R OBJ -0.25 CUT 1
ENDATA
"""

# min max(X, 1-X) has LP optimum 1/2 and binary optimum 1.
MIP = b"""NAME BINARY
ROWS
 N OBJ
 G LEFT
 G RIGHT
COLUMNS
 X LEFT -1 RIGHT 1
 S OBJ 1 LEFT 1
 S RIGHT 1
RHS
 R RIGHT 1
BOUNDS
 BV B X
ENDATA
"""

RESIDUAL = b"""NAME RESIDUAL
ROWS
 N OBJ
 E EQ
COLUMNS
 X EQ 2
 S OBJ 1 EQ 1
RHS
 R EQ 3
BOUNDS
 BV B X
ENDATA
"""


def parity(rows):
    # The mask for EQ needs rows+1 bits, even though the model has two columns.
    padding = ''.join(f' L P{i}\n' for i in range(rows)).encode()
    return (b'NAME PARITY\nROWS\n N OBJ\n' + padding +
            b' E EQ\nCOLUMNS\n X OBJ 1 EQ 1\n Y EQ 2\nRHS\n R EQ 1\n'
            b'BOUNDS\n BV B X\n BV B Y\nENDATA\n')


def triangles(count):
    """Vertex covers retain a gap when only two independent components are split."""
    rows, columns, rhs, bounds = [], [], [], []
    for j in range(3*count):
        other = (j//3)*3 + (j+1)%3
        rows.append(f' G R{j}')
        columns.extend([f' X{j} OBJ 1 R{j} 1', f' X{j} R{other} 1'])
        rhs.append(f' D R{j} 1')
        bounds.append(f' BV B X{j}')
    return '\n'.join(['NAME TRIANGLES', 'ROWS', ' N OBJ', *rows, 'COLUMNS',
                      *columns, 'RHS', *rhs, 'BOUNDS', *bounds, 'ENDATA', '']).encode()


def witness(raw, **evidence):
    return dict(format='oa-mps-1', sha256=sha256(raw).hexdigest(), evidence=evidence)


class Mps(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.model = Path(tmp.name) / 'original file.mps'
        self.cert = Path(tmp.name) / 'witness.json'

    def invoke(self, *args, reject=False):
        run = subprocess.run([BIN, *args, '--json'], cwd=self.model.parent, text=True,
                             capture_output=True, timeout=40)
        self.assertEqual(run.returncode, int(reject), (args, run.stdout[:300], run.stderr[:500]))
        if reject:
            if run.stdout.strip():
                result = json.loads(run.stdout)
                self.assertFalse(result.get('verification', result).get('accepted'))
            return
        return json.loads(run.stdout)

    def text_output(self, *args):
        run = subprocess.run([BIN, *args], cwd=self.model.parent, text=True,
                             capture_output=True, timeout=40)
        self.assertEqual(run.returncode, 0, run.stderr[:500])
        return run.stdout

    def test_text_differentiates_points_bounds_and_proofs(self):
        for point, prices, message in (
                (['1/3'], ['1/3'], '全局最优'),
                (['1'], ['1/3'], '误差不超过'),
                (['1'], None, '尚未证明最优'),
                (None, ['1/3'], '尚无可用方案')):
            with self.subTest(message=message):
                report = self.verify(LP, witness(LP, point=point, prices=prices))
                text = self.text_output('verify', self.cert, '--model', self.model)
                self.assertIn('MPS · ' + report['claim'], text)
                self.assertIn(message, text)
                self.assertEqual('X = ' in text, point is not None)
                self.assertEqual('全局下界  7/12' in text, prices is not None)
                self.assertEqual('绝对差距' in text, report['absolute_gap'] is not None)
        raw = RESIDUAL.replace(b'S OBJ 1 EQ 1', b'S OBJ 1').replace(b'EQ 3', b'EQ 1')
        self.verify(raw, witness(raw, contradiction=dict(kind='integer_rows')))
        text = self.text_output('verify', self.cert, '--model', self.model)
        self.assertIn('已证明原模型无可行解', text)
        self.assertNotIn(' = ', text)
        self.model.write_bytes(LP)
        failed = subprocess.run([BIN, 'verify', self.cert, '--model', self.model],
                                capture_output=True, text=True, timeout=40)
        self.assertEqual(failed.returncode, 1)
        self.assertIn('逐字节一致', failed.stderr)
        self.assertEqual(failed.stdout, '')

    def test_large_preview_keeps_complete_json_and_skips_zeroes(self):
        raw = LP.replace(b'RHS', b''.join(f' P{i} OBJ 1\n'.encode() for i in range(14)) + b'RHS')
        point = ['1', '0'] + ['1'] * 13
        report = self.verify(raw, witness(raw, point=point, prices=None))
        self.assertEqual(report['solution'], point)
        self.assertEqual(report['columns'][-1], 'P13')
        text = self.text_output('verify', self.cert, '--model', self.model)
        self.assertIn('共 15 个变量，14 个非零', text)
        self.assertEqual(text.count(' = '), 12)
        self.assertNotIn('P0 = ', text)
        self.assertNotIn('P13 = ', text)
        for item in ('--json', 'columns', 'solution'):
            self.assertIn(item, text)

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_text_export_and_replay(self):
        self.model.write_bytes(LP)
        text = self.text_output('solve', self.model, '--output', self.cert)
        self.assertIn('X = 1/3', text)
        self.assertIn('已保存证书', text)
        self.assertIn('oa verify', text)
        self.assertIn('--model', text)
        self.assertEqual(self.invoke('verify', self.cert, '--model', self.model)['solution'], ['1/3'])

    def verify(self, raw, cert, reject=False):
        self.model.write_bytes(raw)
        self.cert.write_bytes(cert if isinstance(cert, bytes) else json.dumps(cert).encode())
        report = self.invoke('verify', self.cert, '--model', self.model, reject=reject)
        if not reject:
            self.assertIs(report['accepted'], True)
            self.assertIs(report['kernel_formally_verified'], False)
        return report

    def test_replay_residual_cover_with_no_numerical_dependencies(self):
        raw = (ROOT / 'docs/rsi-v42/service.mps').read_bytes()
        cuts = dict(kind='residual_cover', rows=[['4'], ['5'], ['6'], ['7']],
                    prices=['11']*4 + ['0']*4 + ['10']*4)
        cert = witness(raw, cuts=cuts, prices=None, point=list('11113456'))
        self.assertEqual(self.verify(raw, cert)['claim'], 'exact_integer_optimal')
        altered = raw.replace(b'LINK1 -10', b'LINK1 -12')
        self.assertNotEqual(raw, altered)
        self.verify(altered, cert, reject=True)
        cuts['rows'][0] = ['0']
        self.verify(raw, cert, reject=True)

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_default_search_closes_four_service_links(self):
        raw = (ROOT / 'docs/rsi-v42/service.mps').read_bytes()
        solved = self.round_trip(raw, '--rsi-trace')
        self.assertEqual(solved['result']['global_bound'], '198')
        self.assertEqual(solved['result']['status'], 'exact_integer_optimal')
        self.assertEqual(solved['stages']['42'][1], 'final')
        self.assertEqual(solved['bundle']['evidence']['cuts']['kind'], 'residual_cover')

    def test_exact_rationals_offset_and_partial_witnesses(self):
        for x, y, claim, upper, lower, gap in (
                (['1/3'], ['1/3'], 'exact_optimal', '7/12', '7/12', '0'),
                (['1'], ['1/3'], 'certified_global_gap', '5/4', '7/12', '2/3'),
                (['1/3'], None, 'exact_feasible', '7/12', None, None),
                (None, ['1/3'], 'certified_lower_bound', None, '7/12', None)):
            with self.subTest(claim=claim):
                out = self.verify(LP, witness(LP, point=x, prices=y))
                self.assertEqual((out['claim'], out['objective'], out['global_bound'],
                                  out['absolute_gap']), (claim, upper, lower, gap))
                self.assertEqual(out['columns'], ['X'])
                self.assertEqual(out['solution'], x)

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_large_mixed_integer_entrypoint(self):
        # Earlier releases rejected this dimension even for a sparse LP basis.
        def make(n):
            return ('\n'.join(['NAME LARGE', 'ROWS', ' N C', ' G R', 'COLUMNS',
                                ' X C 1 R 2', ' Y C 1 R 2',
                                *(f' Z{i} C 1' for i in range(n-2)), 'RHS', ' B R 1',
                                'BOUNDS', ' BV B X', ' BV B Y', 'ENDATA', ''])).encode()
        result = self.round_trip(make(3073), '--rsi-trace')
        self.assertEqual(list(result['stages']), ['38', '39', '40'])
        self.assertEqual(result['result']['objective'], '1')
        large = self.round_trip(make(8193), '--rsi-trace')
        self.assertEqual(list(large['stages']), ['56'])
        self.assertEqual(large['result']['objective'], '1')
        extended = self.round_trip(make(100001))
        self.assertEqual(extended['result']['objective'], '1')
        self.model.write_bytes(make(393217))
        self.invoke('solve', self.model, '--prove', reject=True)

    def test_empty_lattice_is_an_independent_conclusion(self):
        raw = RESIDUAL.replace(b'S OBJ 1 EQ 1', b'S OBJ 1').replace(b'EQ 3', b'EQ 1')
        evidence = dict(contradiction=dict(kind='integer_rows'))
        checked = self.verify(raw, witness(raw, **evidence))
        self.assertEqual(checked['claim'], 'exact_infeasible')
        for field in ('solution', 'objective', 'global_bound', 'absolute_gap'):
            self.assertIsNone(checked[field])
        for change in (dict(point=['1','0']), dict(prices=['0']),
                       dict(contradiction=dict(kind='integer_rows', extra=True))):
            self.verify(raw, witness(raw, **dict(evidence, **change)), reject=True)
        feasible = raw.replace(b'R EQ 1', b'R EQ 2')
        self.verify(feasible, witness(feasible, **evidence), reject=True)
        if NUMERIC:
            self.assertEqual(self.round_trip(raw)['result']['status'], 'exact_infeasible')

    def test_tree_switches_are_exclusive_and_solve_only(self):
        for option in ('--adaptive', '--tree', '--no-tree'):
            self.invoke('verify', self.cert, '--model', self.model, option, reject=True)
            self.invoke('solve', ROOT / 'examples/production.json', option, reject=True)
            for other in ('--adaptive', '--tree', '--no-tree'):
                self.invoke('solve', self.model, option, other, reject=True)

    def test_time_limit_is_bounded_and_solve_only(self):
        for bad in (('--time-limit',), ('--time-limit', '9'), ('--time-limit', '601'),
                    ('--time-limit', '30.5'), ('--time-limit', '30', '--time-limit', '30')):
            self.invoke('solve', self.model, *bad, reject=True)
        self.invoke('verify', self.cert, '--model', self.model, '--time-limit', '30', reject=True)
        self.invoke('solve', ROOT / 'examples/production.json', '--time-limit', '30', reject=True)
        if NUMERIC:
            # A longer limit stretches the search schedule. Claims and replay stay the same.
            quick, slow = (self.round_trip(MIP, *limit)['result'] for limit in ((), ('--time-limit', '30')))
            self.assertEqual([slow[k] for k in ('status', 'objective', 'global_bound')],
                             [quick[k] for k in ('status', 'objective', 'global_bound')])

    def test_replay_tree_from_original_bytes_without_solver(self):
        tree = dict(kind='branch_cut', rows=[], root=dict(split=[
            '0', '0', dict(price=[['1','1']]), dict(price=[['0','1']])]))
        proof = witness(MIP, point=['0', '1'], prices=None, cuts=tree)
        self.assertEqual(self.verify(MIP, proof)['claim'], 'exact_integer_optimal')
        self.verify(MIP, witness(MIP, contradiction=tree), reject=True)
        tree['root']['split'][2] = {}
        self.verify(MIP, proof, reject=True)

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_default_tree_closes_five_cycles(self):
        raw = (ROOT / 'docs/rsi-v43/cycles.mps').read_bytes()
        self.assertEqual(raw, triangles(5))
        result = self.round_trip(raw, '--rsi-trace')
        self.assertEqual(result['result']['status'], 'exact_integer_optimal')
        self.assertEqual(result['result']['global_bound'], '10')
        self.assertEqual(result['stages']['43'][1], 'final')
        self.assertGreaterEqual(result['tree']['depth'], 2)
        bundle = result['bundle']
        self.assertEqual(bundle['evidence']['cuts']['kind'], 'branch_cut')
        self.assertEqual(self.round_trip(raw, '--tree')['bundle'], bundle)
        bundle['evidence']['cuts']['root']['split'].pop()
        self.verify(raw, bundle, reject=True)

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_adaptive_short_cycles_and_original_replay(self):
        raw = triangles(5)
        result = self.round_trip(raw, '--adaptive', '--rsi-trace')
        self.assertEqual(result['result']['global_bound'], '10')
        self.assertEqual(result['stages']['53'][1], 'final')
        stats = result['adaptive']
        self.assertTrue(stats['early_exit'])
        self.assertEqual(stats['attempts'][0]['cycles'], 5)
        self.assertEqual(stats['depth'], 0)
        self.assertLessEqual(stats['lp_calls'], 255)
        self.assertIn('自适应搜索', self.text_output('solve', self.model, '--adaptive'))
        proof = result['bundle']
        proof['evidence']['cuts']['rows'][0][0].pop()
        self.verify(raw, proof, reject=True)
        self.assertFalse(self.round_trip(LP, '--adaptive')['adaptive']['ran'])
        mixed = self.round_trip(MIP, '--joint', '--adaptive', '--hybrid')
        self.assertEqual(mixed['result']['status'], 'exact_integer_optimal')
        self.assertFalse(mixed['joint']['ran'])
        self.assertTrue(mixed['adaptive']['early_exit'])
        self.assertEqual(mixed['result']['proposal'], 'continuous_lp')

    def test_batch_core_inclusive_target_without_solver(self):
        raw = (ROOT / 'docs/rsi-v55/batch.mps').read_bytes()
        point = (['1','1','0','0']*6 + ['1','0','0','0'])
        recipe = dict(kind='batch_core',weights=['1000000']*7,prices=[['0']*7],width='14',target='118')
        proof = witness(raw,point=point,prices=None,cuts=recipe)
        checked = self.verify(raw,proof)
        self.assertEqual(checked['claim'],'exact_integer_optimal')
        self.assertFalse(checked['kernel_formally_verified'])
        self.assertEqual(checked['objective'],'-117')
        proof['evidence']['point'] = None
        recipe['target'] = '117'
        self.verify(raw,proof,reject=True)
        recipe['target'] = '118'
        recipe['prices'][0][0] = '-1'
        self.verify(raw,proof,reject=True)
        recipe['prices'] = []
        recipe['nodes'] = '0'
        self.verify(raw,proof,reject=True)

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_adaptive_batch_roundtrip(self):
        raw = (ROOT / 'docs/rsi-v55/batch.mps').read_bytes()
        out = self.round_trip(raw,'--adaptive','--rsi-trace')
        self.assertEqual(out['stages']['55'][1],'final')
        self.assertEqual(out['result']['global_bound'],'-117')
        self.assertEqual(out['bundle']['evidence']['cuts']['kind'],'batch_core')
        self.assertEqual(out['result']['proposal'],'continuous_lp')
        self.assertGreater(out['adaptive']['binary_core']['nodes'],0)
        self.assertLessEqual(out['adaptive']['lp_calls'],255)

    def test_binary_core_certificate_without_solver(self):
        raw = (ROOT / 'docs/rsi-v54/core.mps').read_bytes()
        point = (['1']*3 + ['0']*5)*2
        recipe = dict(kind='binary_core', weights=['1000000']*2, width='13', target='19')
        proof = witness(raw, point=point, prices=None, cuts=recipe)
        self.assertEqual(self.verify(raw, proof)['claim'], 'exact_integer_optimal')
        recipe['target'] = '18'
        # Remove the incumbent so that rejection has to come from the
        # contradictory profit found inside the replay, not crossed bounds.
        proof['evidence']['point'] = None
        self.verify(raw, proof, reject=True)
        recipe['target'] = '20'
        self.assertEqual(self.verify(raw, proof)['global_bound'], '-19')
        recipe['weights'].pop()
        self.verify(raw, proof, reject=True)

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_adaptive_binary_core_proves_integrality_gap(self):
        raw = (ROOT / 'docs/rsi-v54/core.mps').read_bytes()
        result = self.round_trip(raw, '--adaptive', '--rsi-trace')
        self.assertEqual(result['stages']['54'][1], 'final')
        self.assertEqual(result['result']['global_bound'], '-18')
        self.assertEqual(result['bundle']['evidence']['cuts']['kind'], 'binary_core')
        self.assertEqual(result['adaptive']['binary_core']['root_profit_bound'], 20)
        self.assertEqual(result['adaptive']['lp_calls'], 1)
        self.assertTrue(result['adaptive']['early_exit'])
        self.assertFalse(result['tree']['ran'])
        self.assertNotIn('adaptive', self.round_trip(raw))

    def test_joint_flag_is_a_solve_option_only(self):
        self.model.write_bytes(MIP)
        self.invoke('verify', self.cert, '--model', self.model, '--joint', reject=True)
        self.invoke('solve', self.model, '--joint', '--joint', reject=True)
        self.invoke('solve', ROOT / 'examples/production.json', '--joint', reject=True)

    def test_verified_conflict_explains_the_stock_constraint(self):
        raw = (ROOT / 'docs/rsi-v40/shortage.mps').read_bytes()
        cert = dict(kind='equality_support', row='2', trail=[['0', '0', '1'], ['1', '6', '0']])
        checked = self.verify(raw, witness(raw, contradiction=cert))
        preview = checked['conflict_preview']
        self.assertEqual(preview['conflict'], dict(row=2, equation='RESERVE = 1'))
        text = self.text_output('verify', self.cert, '--model', self.model)
        self.assertIn('X + 2*A + 3*B + 3*C + 5*D + 5*E = 9', text)
        self.assertIn('要求 X 取值为 1', text)
        self.assertIn('要求 RESERVE 取值为 0', text)
        self.assertIn('约束 3（RESERVE = 1）', text)
        self.assertIn('无法满足', text)
        # A variable named like an expression must never produce a misleading formula.
        raw = raw.replace(b'RESERVE', b'X+Y')
        checked = self.verify(raw, witness(raw, contradiction=cert))
        self.assertEqual(checked['conflict_preview']['conflict'], dict(row=2))

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_kit_purchase_and_shortage(self):
        examples = ROOT / 'docs/rsi-v40'
        kits = (examples / 'kits.mps').read_bytes()
        shortage = (examples / 'shortage.mps').read_bytes()
        self.assertEqual(kits.replace(b'R HOLD 0', b'R HOLD 1'), shortage)
        result = self.round_trip(kits)['result']
        self.assertEqual(result['status'], 'exact_integer_optimal')
        self.assertEqual((result['objective'], result['global_bound'], result['absolute_gap']),
                         ('9', '9', '0'))
        self.assertEqual(dict(zip(result['columns'], result['solution'], strict=True)),
                         dict(X='1', A='0', B='1', C='0', D='1', E='0', RESERVE='0'))

        solved = self.round_trip(shortage)
        self.assertEqual(solved['result']['status'], 'exact_infeasible')
        self.assertIsNone(solved['result']['solution'])
        bundle = solved['bundle']
        proof = bundle['evidence']['contradiction']
        self.assertEqual(proof['kind'], 'equality_support')
        self.assertTrue(proof['trail'])
        self.assertIn('约束 3（RESERVE = 1）', self.text_output('solve', self.model, '--prove'))
        # Keep the model digest intact but reverse the first forced binary choice.
        first = proof['trail'][0]
        first[2] = '1' if first[2] == '0' else '0'
        self.verify(shortage, bundle, reject=True)

    def test_split_checks_both_integer_children(self):
        root = dict(point=['0', '1'], prices=['1/2', '1/2'])
        split = dict(column='0', floor='0', left=['0', '1'], right=['1', '0'])
        cuts = dict(split, left=dict(prices=split['left']), right=dict(prices=split['right']))
        self.assertEqual(self.verify(MIP, witness(MIP, **root))['absolute_gap'], '1/2')
        for extra in (dict(bound17=split), dict(cuts=cuts)):
            out = self.verify(MIP, witness(MIP, **root, **extra))
            self.assertEqual(out['claim'], 'exact_integer_optimal')
            self.assertEqual(out['global_bound'], '1')
        weak = dict(cuts, right=dict(prices=['0', '0']))
        self.assertEqual(self.verify(MIP, witness(MIP, **root, cuts=weak))['absolute_gap'], '1/2')
        for bad in (dict(cuts, floor=True), dict(cuts, floor='1'), dict(cuts, column='1'),
                    dict(cuts, right=None), dict(cuts, left=dict(prices=['0', '2'])),
                    dict(cuts, floor=str(2**256)), dict(cuts, column='00')):
            self.verify(MIP, witness(MIP, **root, cuts=bad), reject=True)
        self.verify(MIP, witness(MIP, point=['1/2', '1/2'], prices=None), reject=True)

    def test_residual_and_parity_are_recomputed(self):
        evidence = dict(point=['1', '1'], prices=None, cuts=dict(kind='positive_residual'))
        out = self.verify(RESIDUAL, witness(RESIDUAL, **evidence))
        self.assertEqual(out['claim'], 'exact_integer_optimal')
        for changed in (RESIDUAL.replace(b'EQ 3', b'EQ 2'),
                        RESIDUAL.replace(b'EQ 3', b'EQ 2.5'),
                        RESIDUAL.replace(b'OBJ 1', b'OBJ 0.5'),
                        RESIDUAL.replace(b'OBJ 1 EQ 1', b'OBJ 1 EQ 2')):
            # Omit the point so the cut itself must fail.
            self.verify(changed, witness(changed, **dict(evidence, point=None)), reject=True)
        raw = parity(4)
        for mask in ('16', '1', '32', True, '0', '-1', '016', 16):
            cert = witness(raw, point=['1', '0'], prices=None, bound17=dict(parity=[mask]))
            out = self.verify(raw, cert, reject=mask != '16')
            if out:
                self.assertEqual(out['global_bound'], '1')

    def test_distance_bound_needs_a_valid_label_for_every_column(self):
        raw = b"""NAME PACK
ROWS
 N OBJ
 L R1
 L R2
COLUMNS
 A OBJ -1 R1 1
 B OBJ -1 R1 1
 C OBJ -1 R2 1
 D OBJ -1 R2 1
RHS
 R R1 1 R2 1
BOUNDS
 BV B A
 BV B B
 BV B C
 BV B D
ENDATA
"""
        # Use a clique of four vertices. Pairwise distances of the four
        # labels are insufficient if a cross-clique exclusion is removed.
        clique = raw.replace(
            b'C OBJ -1 R2 1', b'C OBJ -1 R2 1\n C R1 1').replace(
            b'D OBJ -1 R2 1', b'D OBJ -1 R2 1\n D R1 1')
        def cert(model, words):
            return witness(model, point=None, prices=None, cuts=dict(kind='binary_distance', words=words))
        words = ['00','01','10','11']
        self.assertEqual(self.verify(clique, cert(clique, words))['global_bound'], '-2')
        self.verify(raw, cert(raw, words), reject=True)
        self.verify(clique, cert(clique, ['00']*4), reject=True)

    def test_invalid_json_and_noncanonical_values(self):
        valid = witness(LP, point=['1/3'], prices=['1/3'])
        encoded = json.dumps(valid).encode()
        for altered in (encoded[:-1], b'null', encoded + b'{}',
                        encoded.replace(b'"format":', b'"format": "oa-mps-1", "format":'),
                        encoded.replace(b'"prices":', b'"prices": null, "prices":'),
                        dict(valid, format='oa-mps-2'), dict(valid, status='exact_optimal'),
                        dict(valid, sha256='0'*64), dict(valid, evidence=None)):
            self.verify(LP, altered, reject=True)
        for changed in (dict(point=['1/4']), dict(point=[]), dict(point=[1]),
                        dict(point=['2/6']), dict(prices=['1/0']), dict(prices=['-1']),
                        dict(prices=['1']), dict(prices=['0'*4097]), dict(prices=[True]),
                        dict(objective='0'), dict(prices=None, point=None),
                        dict(cuts=dict(kind='positive_residual'))):
            self.verify(LP, witness(LP, **dict(valid['evidence'], **changed)), reject=True)
        self.verify(LP.replace(b'\n', b'\r\n'), valid, reject=True)

    def test_malformed_original_even_when_digest_matches(self):
        for raw in (b'', b'{}', LP.replace(b'ENDATA', b''),
                    LP.replace(b'ROWS', b'OBJSENSE\n MAX\nROWS'),
                    LP.replace(b' G CUT', b' G CUT\n L CUT'),
                    LP.replace(b'CUT 3', b'CUT 3\n X CUT 3'),
                    LP.replace(b'CUT 3', b'CUT NaN'),
                    LP.replace(b'CUT 1', b'CUT 1\n R CUT 1')):
            self.verify(raw, witness(raw, point=['1/3'], prices=['1/3']), reject=True)

    def test_cli_guards_original_and_file_limits(self):
        self.verify(LP, witness(LP, point=['1/3'], prices=['1/3']))
        self.invoke('verify', self.cert, reject=True)
        self.invoke('verify', self.cert, '--model', self.model, '--hybrid', reject=True)
        self.invoke('solve', self.model, '--output', self.model, reject=True)
        self.assertEqual(self.model.read_bytes(), LP)
        with self.cert.open('wb') as f:
            f.truncate(24*1024**2 + 1)
        self.invoke('verify', self.cert, '--model', self.model, reject=True)
        self.cert.unlink()
        with self.model.open('wb') as f:
            f.truncate(64*1024**2 + 1)
        self.invoke('solve', self.model, '--output', self.cert, reject=True)
        self.assertFalse(self.cert.exists())

    def round_trip(self, raw, *options):
        self.model.write_bytes(raw)
        self.cert.unlink(missing_ok=True)
        solved = self.invoke('solve', self.model, '--output', self.cert, *options)
        bundle = json.loads(self.cert.read_bytes())
        self.assertEqual(solved['bundle'], bundle)
        self.assertEqual(bundle['sha256'], sha256(raw).hexdigest())
        checked = self.invoke('verify', self.cert, '--model', self.model)
        self.assertTrue(checked['accepted'])
        self.assertEqual(checked['claim'], solved['result']['status'])
        self.assertEqual(checked['claim'], solved['verification']['claim'])
        for name in ('columns', 'solution', 'global_bound', 'objective', 'absolute_gap'):
            self.assertEqual(checked[name], solved['result'][name])
        return solved

    def test_cover_threshold_and_forged_witnesses(self):
        raw = (ROOT / 'docs/rsi-v56/cover.mps').read_bytes()
        recipe = dict(point=['1', '0', '0', '0', '0', '1'], prices=['1/2']*3)
        self.assertEqual(self.verify(raw, witness(raw, **recipe))['global_bound'], '2')
        proof = dict(recipe, cover56='3')
        self.assertEqual(self.verify(raw, witness(raw, **proof))['claim'], 'exact_integer_optimal')
        for edit in (dict(cover56='4', point=None), dict(cover56='3/1'), dict(cover56=3),
                     dict(cuts=None), dict(bound17=None), dict(prices=None),
                     dict(point=['1']*6), dict(prices=['1/2']*4)):
            self.verify(raw, witness(raw, **dict(proof, **edit)), reject=True)
        for old, new in ((b'FIRST 1', b'FIRST 2'), (b'E THIRD', b'G THIRD'),
                         (b'BV BND A\n', b'UP BND A 1\n')):
            changed = raw.replace(old, new, 1)
            self.verify(changed, witness(changed, **dict(proof, point=None)), reject=True)

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_default_cover_exclusion(self):
        raw = (ROOT / 'docs/rsi-v56/cover.mps').read_bytes()
        solved = self.round_trip(raw, '--rsi-trace')
        self.assertTrue(solved['sparse']['exclusion'])
        self.assertEqual(solved['result']['status'], 'exact_integer_optimal')
        self.assertEqual(solved['result']['proposal'], 'continuous_lp')
        self.assertEqual(solved['stages']['56'][1], 'final')
        self.assertEqual(solved['bundle']['evidence']['cover56'], '3')

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_sparse_expansion(self):
        cols = [f' X{i} OBJ 1' for i in range(8193)]
        raw = ('NAME EXPAND\nROWS\n N OBJ\nCOLUMNS\n' + '\n'.join(cols) +
               '\nBOUNDS\n BV BND X0\nENDATA\n').encode()
        solved = self.round_trip(raw)
        self.assertEqual(solved['sparse']['method'], 'sparse_lp')
        self.assertEqual(solved['result']['status'], 'exact_integer_optimal')
        self.assertEqual(solved['result']['objective'], '0')

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_embedded_solver_trace_and_hybrid(self):
        for raw, options, stages, cost in ((LP, (), [24, 25], '7/12'),
                                           (MIP, (), [26, 27, 28, 29, 30, 32, 33, 34, 35, 36, 37, 39, 40], '1'),
                                           (MIP, ('--hybrid',), [26, 27, 28, 29, 30, 32, 33, 34, 35, 36, 37, 39, 40, 'hybrid'], '1'),
                                           (MIP, ('--joint',), [26, 27, 28, 29, 30, 32, 33, 34, 35, 36, 37, 39, 40, 41], '1'),
                                           (MIP, ('--joint', '--hybrid'), [26, 27, 28, 29, 30, 32, 33, 34, 35, 36, 37, 39, 40, 41, 'hybrid'], '1')):
            with self.subTest(stages=stages):
                solved = self.round_trip(raw, '--rsi-trace', *options)
                self.assertEqual(set(solved['stages']), set(map(str, stages)))
                self.assertEqual('joint' in solved, '--joint' in options)
                if '--joint' in options:
                    self.assertFalse(solved['joint']['ran'])
                self.assertEqual(solved['result']['objective'], cost)
                self.assertEqual(solved['result']['absolute_gap'], '0')
                for _, proof in solved['stages'].values():
                    if proof is not None and proof != 'final':
                        self.verify(raw, witness(raw, **proof))

        # This instance actually enters hybrid search. An optimal floating
        # solver status cannot replace the exact dual bound or close its gap.
        solved = self.round_trip(triangles(5), '--hybrid', '--no-tree')
        result = solved['result']
        self.assertEqual(result['objective'], '10')
        self.assertEqual(result['global_bound'], '8')
        self.assertEqual(result['absolute_gap'], '2')
        self.assertEqual(result['status'], 'certified_global_gap')

    @unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
    def test_export_round_trips_wide_parity_masks(self):
        for n in (65, 1030):
            with self.subTest(rows=n):
                solved = self.round_trip(parity(n))
                self.assertEqual(solved['result']['global_bound'], '1')
                self.assertEqual(solved['result']['status'], 'exact_integer_optimal')


if __name__ == '__main__':
    unittest.main()

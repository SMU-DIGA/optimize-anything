#!/usr/bin/env python3
"""Exercise native RSI searches and bounds through the product solve and verify commands."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

if __package__:
    from .terminal_smoke import ROOT, require
else:
    from terminal_smoke import ROOT, require


def variable(name, kind='binary', lower='0', upper='1'):
    return dict(name=name, kind=kind, lower=lower, upper=upper)


def row(name, coefficients, relation, rhs):
    return dict(name=name, coefficients=list(map(str, coefficients)), relation=relation, rhs=str(rhs))


def run(binary, directory):
    model_path = directory / 'model.json'
    proof_path = directory / 'proof.json'

    def invoke(*args, accepted=True):
        proc = subprocess.run([binary, *args, '--json'], cwd=directory,
                              capture_output=True, text=True, timeout=20)
        require(proc.returncode == (0 if accepted else 1),
                (args, proc.returncode, proc.stderr, proc.stdout[:500]))
        return json.loads(proc.stdout)

    def solve(problem, claim, objective):
        model_path.write_text(json.dumps(problem))
        proof_path.unlink(missing_ok=True)
        solved = invoke('solve', model_path, '--output', proof_path)
        proof = json.loads(proof_path.read_text())
        require(proof == solved['bundle'], 'Exported proof differs from the solve response')
        require(proof.get('problem', proof.get('model')) == problem, 'Original problem changed')
        replay = invoke('verify', proof_path)
        for report in (solved['verification'], replay):
            require(report['accepted'] and report['claim'] == claim, report)
        result = solved['result']
        for field in ('objective', 'solution', 'global_bound', 'absolute_gap'):
            require(result[field] == replay[field], (field, result, replay))
        require(replay['objective'] == objective, replay)
        if claim == 'exact_feasible':
            require(replay['global_bound'] is None and replay['absolute_gap'] is None, replay)
        return result, proof

    def reject(proof):
        proof_path.write_text(json.dumps(proof))
        replay = invoke('verify', proof_path, accepted=False)
        require(not replay['accepted'] and replay['claim'] == 'unverified', replay)

    # Repeated bisection of [0,3] cannot hit x=1. The end-of-budget mesh can.
    square = dict(name='unit', polynomial=[dict(coefficient='1', powers=[2])], relation='eq', rhs='1')
    mesh = dict(name='mesh', sense='min', variables=[variable('x', 'continuous', '0', '3')],
                objective=[dict(coefficient='1', powers=[1])], constraints=[square])
    result, proof = solve(dict(kind='polynomial', model=mesh), 'exact_feasible', '1')
    require(result['termination'] == 'depth_limit' and result['solution'] == ['1'], result)
    proof['evidence']['certificate'][0] = '0'
    reject(proof)

    # A single row exceeds the box maximum of 4. Presolve must produce a
    # replayable Farkas certificate on the original rows without a pivot.
    conflict = dict(name='box', sense='max', objective=['1', '1'],
                    variables=[variable('x'), variable('y', 'continuous', '-1/2', '2')],
                    constraints=[row('demand', [-3, 2], 'ge', 5)])
    result, proof = solve(conflict, 'exact_integer_infeasible', None)
    require(result['lp_iterations'] == 0, result)
    proof['mip_certificate']['nodes'][0]['certificate']['dual'][0] = '0'
    reject(proof)

    # The equality seed attains zero slack even though the LP can return
    # a fractional optimum. One verified bound should close the whole tree.
    fill = dict(name='fill', sense='min', objective=['0', '0', '1'],
                variables=[variable('x'), variable('y'), variable('s', 'continuous', '0', '3')],
                constraints=[row('balance', [2, 3, 1], 'eq', 3)])
    result, proof = solve(fill, 'exact_integer_optimal', '0')
    require(result['nodes_explored'] == 1 and result['solution'] == ['0', '1', '0'], result)
    proof['mip_certificate']['incumbent'][0] = '1'
    reject(proof)

    # Comparing the first two pivot ratios overflows i128. Recovery can
    # certify the greedy value 5, but the feasible point (0,1,1) earns 8.
    a = 10**20
    repair = dict(name='repair', sense='max', objective=['5', '4', '4'],
                  variables=[variable(x, 'integer', '0', '2') for x in 'xyz'],
                  constraints=[row('first', [a, a, 0], 'le', a+1),
                               row('second', [a+1, 0, a+1], 'le', a+2)])
    result, proof = solve(repair, 'exact_feasible', '5')
    require(result['termination_reason'] == 'arithmetic_limit' and result['open_nodes'] > 0, result)
    proof['feasible_solution'][0] = '2'
    reject(proof)

    # Density order prefers A. The integer optimum is B, and the fractional
    # upper bound of 9 still requires a split and checked leaf multipliers.
    items = [dict(name='A', weight='3', value='7'), dict(name='B', weight='4', value='8')]
    pack = dict(kind='combinatorial', model=dict(type='knapsack', name='pack', items=items, capacity='4'))
    result, proof = solve(pack, 'exact_integer_optimal', '8')
    require(result['algorithm'] == 'exact_knapsack_branch_and_bound' and result['lp_iterations'] == 0,
            result)
    nodes = proof['evidence']['certificate']['mip_certificate']['nodes']
    require(nodes[0]['kind'] == 'split' and result['solution'] == ['0', '1'], result)
    leaf = next(node for node in nodes if node['kind'] == 'bound')
    leaf['dual'] = ['0'] * len(leaf['dual'])
    reject(proof)

    pack['model']['capacity'] = '9/2'
    result, _ = solve(pack, 'exact_integer_optimal', '8')
    require(result['algorithm'] == 'exact_branch_and_bound' and result['lp_iterations'] > 0, result)

    # Both variants overflow in an exact ratio comparison. The surviving
    # row has either a small or a large denominator in its dual price.
    for w, algorithm in ((1, 'exact_lp_rational_recovery'), (a, 'exact_lp_sparse_recovery')):
        lp = dict(name='bounded', sense='max', objective=['1'],
                  variables=[variable('x', 'continuous', '0', '4')],
                  constraints=[row('first', [a], 'le', 2*a+1),
                               row('second', [a+1], 'le', 2*a+3), row('last', [w], 'le', w)])
        result, proof = solve(lp, 'exact_optimal', '1')
        require(result['algorithm'] == algorithm, result)
        proof['certificate']['dual'][2] = '0'
        reject(proof)

    # The tree hits its node limit. Only the all-discrete objective permits
    # rounding the LP bound down from 8.5 to 8.
    for kind, claim, gap in [('continuous', 'certified_global_gap', '1/2'),
                             ('binary', 'exact_integer_optimal', '0')]:
        problem = dict(name='limit', sense='max', objective=['1']*17,
                       variables=[variable(f'x{i}') for i in range(16)] + [variable('y', kind)],
                       constraints=[row('capacity', [2]*16+[0], 'le', 15)])
        result, proof = solve(problem, claim, '8')
        require(result['termination_reason'] == 'node_limit' and result['absolute_gap'] == gap, result)
        require(proof['evidence']['type'] == 'integer_bound', proof)
        proof['evidence']['certificate']['prices'][0] = '-1'
        reject(proof)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, default=Path(os.environ.get('OA_BIN', ROOT/'target/debug/oa')))
    with TemporaryDirectory(prefix='oa-product-rsi-') as tmp:
        run(parser.parse_args().binary.resolve(), Path(tmp))
    print('PASS product RSI searches, ten certificate replays and nine tampered proof rejections')

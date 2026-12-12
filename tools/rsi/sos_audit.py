#!/usr/bin/env python3
"""Offline exact polynomial identities. Never edit an RSI report or its proof score."""
import argparse
from collections import defaultdict
from fractions import Fraction as F
import json
from math import prod
from pathlib import Path

from registry import digest, load, model_scope, rational, require


def number(value):
    return F(rational(value))


def point_value(terms, point):
    return sum((number(t['coefficient']) * prod(x**k for x, k in zip(point, t['powers']))
                for t in terms), F(0))


def verify(problem, proof):
    """Verify a feasible witness and a global polynomial identity without a search."""
    require(problem.get('kind') == 'polynomial', 'expected polynomial model')
    _, identity = model_scope(problem)
    require(proof['semantic_sha256'] == identity, 'wrong problem')
    body = problem['model']
    variables = body['variables']
    n = len(variables)
    require(isinstance(proof['point'], list) and len(proof['point']) == n, 'wrong dimension')
    point = [number(x) for x in proof['point']]
    for var, x in zip(variables, point):
        require(number(var['lower']) <= x <= number(var['upper']), 'outside box')
        require(var.get('kind', 'continuous') == 'continuous' or x.denominator == 1, 'not integral')
    for row in body['constraints']:
        value, rhs = point_value(row['polynomial'], point), number(row['rhs'])
        require({'le': value <= rhs, 'eq': value == rhs, 'ge': value >= rhs}[row['relation']],
                'constraint violated')
    objective = number(proof['objective'])
    require(point_value(body['objective'], point) == objective, 'wrong objective at witness')

    # Check every coefficient, including constants, duplicate terms and absent powers.
    residual = defaultdict(F)
    sign = 1 if body['sense'] == 'min' else -1
    for t in body['objective']:
        residual[tuple(t['powers'])] += sign * number(t['coefficient'])
    residual[(0,) * n] -= sign * objective
    require(isinstance(proof['squares'], list) and len(proof['squares']) <= 256, 'invalid squares')
    remaining = 512
    for square in proof['squares']:
        weight = number(square['weight'])
        terms = square['terms']
        require(weight > 0 and isinstance(terms, list) and 0 < len(terms) <= remaining,
                'expected positive weight and bounded factor size')
        remaining -= len(terms)
        factor = []
        for term in terms:
            p = term['powers']
            require(isinstance(p, list) and len(p) == n and all(type(k) is int and 0 <= k <= 4 for k in p)
                    and sum(p) <= 4, 'invalid square powers')
            factor.append((p, number(term['coefficient'])))
        for p, a in factor:
            for q, b in factor:
                residual[tuple(x + y for x, y in zip(p, q))] -= weight * a * b
    require(not any(residual.values()), 'sum of squares identity failed')


def certify(problem, point, value):
    from sos_propose import propose
    _, identity = model_scope(problem)
    body = problem['model']
    diff = defaultdict(F)
    for term in body['objective']:
        diff[tuple(term['powers'])] += number(term['coefficient'])
    diff[(0,) * len(point)] -= number(value)
    result = propose({p: c if body['sense'] == 'min' else -c for p, c in diff.items() if c})
    if result is None:
        return None
    squares = [dict(weight=str(w), terms=[dict(coefficient=str(c), powers=list(p))
                                         for p, c in sorted(poly.items())]) for w, poly in result]
    proof = dict(semantic_sha256=identity, point=point, objective=value, squares=squares)
    verify(problem, proof)
    return proof


def audit(report_path):
    from registry import inspect_report
    inspect_report(report_path)
    report = load(report_path)
    winner = next(r for r in report['rounds'] if r.get('candidate') == report['retained'])
    checks = []
    for split, before, after in [('train', report['baseline']['train'], winner['train']),
                                 ('holdout', report['baseline_holdout'], report['finalist_holdout'])]:
        for old, new in zip(before['cases'], after['cases']):
            require(old['name'] == new['name'], 'unmatched models')
            if new['family'] != 'bounded_polynomial' or 'reference_minimum' not in new:
                continue
            path = report_path.resolve().parent / split / (new['name'] + '.json')
            problem = load(path)
            if problem.get('kind') != 'polynomial':
                continue
            proofs = {}
            for label, row in [('baseline', old), ('candidate', new)]:
                if row['claim'] == 'exact_feasible':
                    proofs[label] = certify(problem, row['checked_solution'], row['checked_objective'])
            if proofs:
                checks.append(dict(split=split, name=new['name'], proofs=proofs))
    return dict(corpus_sha256=report['corpus_sha256'], report_sha256=digest(report_path), checks=checks)


def replay(document):
    """Recheck exported SFU certificates from the local function definitions alone."""
    from benchmark_functions import functions
    from public_benchmarks import FUNCTIONS
    problems = functions()
    seen = set()
    require(isinstance(document['checks'], list) and document['checks'], 'empty audit')
    for entry in document['checks']:
        require(entry['name'] in FUNCTIONS.get(entry['split'], ()) and entry['name'] not in seen,
                'unknown, misplaced or duplicate model')
        seen.add(entry['name'])
        require(entry['proofs'] and set(entry['proofs']) <= {'baseline', 'candidate'}, 'invalid roles')
        problem = problems[entry['name']][0]
        for proof in entry['proofs'].values():
            if proof is not None:
                verify(problem, proof)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument('--report', type=Path, help='accepted combined or public report with checked solutions')
    commands.add_argument('--verify', type=Path, help='replay the exported identities without running solvers')
    args = parser.parse_args()
    if args.report:
        print(json.dumps(audit(args.report), indent=2))
    else:
        document = load(args.verify)
        replay(document)
        for item in document['checks']:
            print(item['name'], {k: 'verified' if v else 'no proof' for k, v in item['proofs'].items()})

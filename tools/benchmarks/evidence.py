"""Replay v6/v9 LP and v8/v10 MIP worker evidence against anonymous original MPS.

This module never imports proposal code or reference values. A separate audit
binds the model name and archive entry to the frozen schedule and file hashes.
"""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

TOOLS = Path(__file__).resolve().parents[1]
# Append so that the benchmark protocol and run modules retain precedence.
sys.path.extend([str(TOOLS/'rsi'), str(TOOLS/'scaling')])
from benchmark_mps import load_mps
from matched_check import check_point
from v6.verify import verify as basis
from v7.mps import parse, require
from v8.verify import verify as integer
from v9.check import verify as bounded
from v10.verify import verify as tree

METHODS = {'lp': ('v6', 'v9'), 'mip': ('v8', 'v10')}
NATIVE = ('basis', 'bounded', 'lp', 'packing', 'residual', 'tree')


def _python(raw, record, proof):
    route, engine = record['route'], record['engine']
    if record['family'] == 'lp':
        require(route == 'basis' or (route == 'bounded' and engine == 'v9'),
                'Wrong LP proof route')
        require(record['status'] == 'optimal_candidate' and record['claim'] == 'exact_optimal'
                and 'lower' not in record, 'Wrong LP claim')
        value = (basis if route == 'basis' else bounded)(raw, proof)
        # The LP workers return the solution in the proof only.
        require(record.get('point', proof['point']) == proof['point'], 'LP point substitution')
        return value, value, proof['point']

    require(route in ('lp', 'packing', 'residual') or (route == 'tree' and engine == 'v10'),
            'Wrong MIP proof route')
    require(record['status'] == 'verified_candidate' and route == proof['rule'],
            'MIP method mismatch')
    problem = parse(raw)
    upper, lower = (tree if route == 'tree' else integer)(problem, proof)
    claim = 'exact_optimal' if lower == upper else 'certified_interval'
    point = dict(zip(problem['names'], proof['point'], strict=True))
    require(record['point'] == point and record['claim'] == claim and record['lower'] == str(lower),
            'MIP point, claim or lower bound changed')
    return upper, lower, point


def _rust(raw, record, bundle, checker):
    lp = record['family'] == 'lp'
    require(record['route'] == 'unsupported' or (lp and record['route'] == 'no_basis'),
            'Wrong Rust fallback route')
    require(checker is not None, 'Rust evidence requires oa-check-all')
    model = load_mps(raw, 'netlib-model' if lp else 'model', expanded_lp=lp, positive_cost_box=True)
    require(model == bundle['model'], 'Rust model substitution')
    require(any(v['kind'] != 'continuous' for v in model['variables']) != lp, 'Wrong Rust family')

    claim = record['claim']
    optimum = 'exact_optimal' if lp else 'exact_integer_optimal'
    require(claim in ('exact_feasible', optimum) and 'lower' not in record, 'Invalid Rust claim')
    if claim == optimum:
        require(record['status'] == 'optimal_candidate', 'Invalid Rust optimum status')
        solution = bundle['certificate']['primal'] if lp else bundle['mip_certificate']['incumbent']
    else:
        require(record['status'] in ('iteration_limit', 'arithmetic_limit', 'node_limit'),
                'Invalid Rust feasible status')
        solution = bundle['feasible_solution']
    point = dict(zip((v['name'] for v in model['variables']), solution, strict=True))
    require(record['point'] == point, 'Rust point substitution')

    payload = json.dumps(bundle, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    reply = subprocess.run([checker, '-'], input=payload, capture_output=True, timeout=10)
    require(reply.returncode == 0, 'Rust checker rejected the bundle')
    verdict = json.loads(reply.stdout)
    value = sum((Fraction(c)*Fraction(x) for c,x in zip(model['objective'], solution, strict=True)),
                Fraction(0))
    require(verdict['accepted'] is True and verdict['solution'] == solution
            and verdict['claim'] == claim and Fraction(verdict['objective']) == value,
            'Rust checker disagrees with the submitted proof')
    # A worker's floating or unverified global bound does not certify a lower endpoint.
    return value, value if claim == optimum else None, point


def check(raw: bytes, record: dict, certificate: dict | None,
          checker: Path | None, points: bool) -> tuple[Fraction | None, Fraction | None]:
    """Return certified (feasible objective, lower bound), or reject inconsistent evidence."""
    require(type(raw) is bytes and type(record) is dict and type(points) is bool, 'Invalid trial')
    require(record.get('engine') in METHODS.get(record.get('family'), ()), 'Unknown solver family')
    for field in ('sha256', 'mps_sha256'):
        if field in record:
            require(record[field] == sha256(raw).hexdigest(), 'Changed original MPS')
    require('proof' not in record and 'bundle' not in record, 'Evidence must be separate')
    if certificate is None:
        require(not {'point', 'objective', 'claim', 'lower', 'proof_sha256'}.intersection(record)
                and record.get('route') not in NATIVE
                and record.get('status') not in ('optimal_candidate', 'verified_candidate'),
                'Missing evidence')
        return None, None

    require(type(certificate) is dict and len(certificate) == 1, 'Expected exactly one proof')
    if 'proof_sha256' in record:
        encoded = json.dumps(certificate, sort_keys=True, separators=(',', ':'), allow_nan=False)
        require(sha256(encoded.encode()).hexdigest() == record['proof_sha256'], 'Changed certificate')
    kind, proof = next(iter(certificate.items()))
    require(kind in ('proof', 'bundle') and type(proof) is dict, 'Unknown evidence format')
    try:
        if kind == 'proof':
            upper, lower, point = _python(raw, record, proof)
        else:
            upper, lower, point = _rust(raw, record, proof, checker)
        require(record['objective'] == str(upper), 'Claimed objective differs from verified cost')
    except (KeyError, TypeError, IndexError, ZeroDivisionError) as exc:
        raise ValueError('Malformed certificate or trial fields') from exc

    if points:
        # matched_check imports HiGHS lazily and uses only its MPS parser.
        with TemporaryDirectory() as temp:
            path = Path(temp)/'model.mps'
            path.write_bytes(raw)
            check_point(path, point, str(upper), str(upper))
    return upper, lower

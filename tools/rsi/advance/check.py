"""Replay a sparse witness against the original bytes, without numerical libraries."""
from fractions import Fraction
from hashlib import sha256
import json
import re

from lp16.reader import original
from milp import check17
from advance import model56 as model
from advance.exact56 import bound, objective
from milp.verify import decode, require

SCHEMA = 'oa-mps-1'
PROOF_LIMIT = 24 * 1024**2
MODEL_LIMIT = 64 * 1024**2
LIMITS = (393_216, 393_216, 2_400_000)


def read(raw, *, limits=LIMITS):
    require(0 < len(raw) <= MODEL_LIMIT, 'Expected an uncompressed MPS of at most 64 MiB')
    try:
        return model.parse(raw, limits=limits)
    except model.SizeLimit:
        raise
    except ValueError:
        if len(raw) > 16 * 1024**2:
            raise
        # Fixed-width Netlib labels and descriptive NAME records only.
        header = raw.split(b'\n', 1)[0]
        require(not re.search(rb'\b(MAX\w*|OBJNAME|OBJSENSE)\b', header.upper()),
                'Unsupported objective directive')
        fixed = original(raw)
        if fixed == raw:
            raise
        p = model.parse(fixed, limits=limits)
        require(not any(p['integer']), 'Ambiguous fixed-width integer model')
        return p


def wire(item):
    """JSON consumers can round large integers. Keep parity bit sets and splits exact."""
    if type(item) is dict:
        return {k: wire(v) for k,v in item.items()}
    if type(item) is list:
        return [wire(v) for v in item]
    if type(item) is int:
        return str(item)
    return item


def numbers(item):
    if type(item) is not dict:
        return item
    def integer(s):
        require(type(s) is str and len(s) <= 2000 and re.fullmatch('-?[0-9]+', s)
                and str(int(s)) == s, 'Invalid integer certificate field')
        return int(s)
    out = item.copy()
    for k in ('column', 'floor'):
        if k in item:
            out[k] = integer(item[k])
    if 'parity' in item:
        require(type(item['parity']) is list and len(item['parity']) <= 3072, 'Invalid parity')
        out['parity'] = [integer(v) for v in item['parity']]
    for k in ('left','right'):
        if k in item:
            out[k] = numbers(item[k])
    return out


def canonical(p, proof, *, tick=None):
    require(type(proof) is dict and {'point', 'prices'} <= proof.keys() <=
            {'point', 'prices', 'bound17', 'cuts', 'cover56'}, 'Unexpected evidence fields')
    require(len(json.dumps(proof, separators=(',', ':'))) < PROOF_LIMIT - 256, 'Proof too large')
    is_mip = any(p['integer'])
    def values(tokens, n):
        if is_mip:
            return decode(tokens, n)
        require(type(tokens) is list and len(tokens) == n, 'Wrong LP dimensions')
        out = []
        for t in tokens:
            require(type(t) is str and 0 < len(t) <= 8192 and
                    re.fullmatch(r'-?[0-9]{1,4096}(/[1-9][0-9]{0,4095})?', t), 'Invalid LP rational')
            v = Fraction(t)
            require(str(v) == t, 'Noncanonical LP rational')
            out.append(v)
        return out
    x, y = proof['point'], proof['prices']
    upper = objective(p, values(x, len(p['cost']))) if x is not None else None
    lower = None
    if 'cover56' in proof:
        from advance import cover56
        require(set(proof) == {'point', 'prices', 'cover56'} and is_mip and y is not None,
                'Invalid exact cover evidence')
        lower = cover56.verify(p, values(y, len(p['rows'])), proof['cover56'], tick=tick)
    elif y is not None:
        lower = bound(p, values(y, len(p['rows'])))
        require(lower is not None, 'Unbounded price residual')
    if proof.get('bound17') is not None:
        require(is_mip, 'Unexpected split on a continuous model')
        v = check17.verify(p, proof['bound17'])
        lower = v if lower is None else max(v, lower)
    if 'cuts' in proof:
        from advance.cuts import replay
        require(is_mip, 'Expected a discrete model')
        v = replay(p, proof['cuts'])
        lower = v if lower is None else max(v, lower)
    require(upper is not None or lower is not None, 'Empty evidence')
    require(lower is None or upper is None or lower <= upper, 'Inconsistent evidence')
    return upper, lower


def _conflict_preview(p, certificate):
    """Bounded display data, derived only after independent replay.

    Use zero-based constraint positions as in the certificate, omitting
    free N rows. Do not print a truncated formula as if it were complete.
    """
    def describe(index):
        rhs, row, _ = p['rows'][int(index)]
        result = dict(row=int(index))
        if len(row) > 10:
            return result
        parts = []
        for j, a in row.items():
            name = p['names'][j]
            if len(name) > 32 or not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', name):
                return result
            sign = (' - ' if parts else '-') if a < 0 else (' + ' if parts else '')
            parts.append(sign + ('' if abs(a) == 1 else str(abs(a)) + '*') + name)
        equation = ''.join(parts) + ' = ' + str(rhs)
        if len(equation) <= 120:
            result['equation'] = equation
        return result

    steps = certificate['trail']
    preview = [dict(describe(i), column=int(j), value=v) for i, j, v in steps[:8]]
    return dict(steps=preview, omitted=len(steps)-len(preview), conflict=describe(certificate['row']))


def report(p, proof, *, tick=None):
    # A contradiction is a separate conclusion. It has neither a solution
    # nor a finite objective and cannot be attached to a point or price.
    if type(proof) is dict and set(proof) == {'contradiction'}:
        from advance import propagate
        require(any(p['integer']) and propagate.verify(p, proof['contradiction']) is True,
                'Unproved contradiction')
        result = dict(accepted=True, claim='exact_infeasible', objective=None, global_bound=None,
                      absolute_gap=None, solution=None, columns=p['names'], kernel_formally_verified=False)
        if proof['contradiction'].get('kind') == 'equality_support':
            result['conflict_preview'] = _conflict_preview(p, proof['contradiction'])
        return result
    upper, lower = canonical(p, proof, tick=tick)
    gap = None
    if upper is None:
        claim = 'certified_lower_bound'
    elif lower is None:
        claim = 'exact_feasible'
    else:
        gap = upper - lower
        claim = 'certified_global_gap' if gap else (
            'exact_integer_optimal' if any(p['integer']) else 'exact_optimal')
    def fmt(v):
        return None if v is None else str(v)
    return dict(accepted=True, claim=claim, objective=fmt(upper), global_bound=fmt(lower),
                absolute_gap=fmt(gap), solution=proof['point'], columns=p['names'],
                kernel_formally_verified=False)


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), 'Duplicate JSON key')
    return d


def replay(raw, bundle):
    require(type(bundle) is dict and set(bundle) == {'format', 'sha256', 'evidence'}
            and bundle['format'] == SCHEMA and bundle['sha256'] == sha256(raw).hexdigest(),
            'Wrong evidence format or MPS digest')
    return report(read(raw), internal(bundle['evidence']))


def internal(proof):
    require(type(proof) is dict, 'Expected a proof object')
    return {k: numbers(v) if k in ('cuts', 'bound17') else v for k,v in proof.items()}

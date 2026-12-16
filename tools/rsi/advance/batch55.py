"""Replay a binary packing recipe through the current CLI's integer kernel."""
import json
from pathlib import Path
import subprocess

from advance import core54
from milp.verify import require

# Only the embedding application (or an explicit offline test harness) sets
# this. No executable selection via the MPS, certificate, PATH or working tree.
EXECUTABLE = None
MAX_VISITS = 8_000_000


def eligible(p):
    return (len(p['cost']) <= 128 and len(p['rows']) <= 12 and core54.eligible(p)
            and all(sum(a.values()) <= 2**31-1 for _,a,_ in p['rows']))


def _run(p, weights, prices, width, target, *, slack=True, timeout=15):
    require(EXECUTABLE is not None and Path(EXECUTABLE).is_absolute(), 'Missing batch checker')
    rows = p['rows']
    request = dict(profit=[-int(t) for t in p['cost']], capacity=[int(b) for _,_,b in rows],
                   columns=[[int(a.get(j, 0)) for _,a,_ in rows] for j in range(len(p['cost']))],
                   weights=weights, prices=prices, width=width, target=target, slack=slack)
    try:
        reply = subprocess.run([EXECUTABLE, '__oa_batch55'], input=json.dumps(request).encode(),
                               capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError('Batch checker unavailable or interrupted') from exc
    require(reply.returncode == 0, 'Batch checker rejected input or exceeded its work limit')
    result = json.loads(reply.stdout)
    require(type(result) is dict and set(result) == {'point','target','visits','nodes','singles','filtered'}
            and all(type(v) is int and v >= 0 for k,v in result.items() if k != 'point'),
            'Invalid batch reply')
    return result


def inspect(p, cert, *, slack=True):
    """Exclude every profit >= target. Disabling slack is for ablation only."""
    require(type(cert) is dict and {'kind','weights','width','target'} <= set(cert)
            <= {'kind','weights','width','target','prices'} and cert['kind'] == 'batch_core'
            and eligible(p), 'Invalid batch instance')
    def vector(row):
        require(type(row) is list and len(row) == len(p['rows']), 'Expected one price per row')
        return [core54._natural(t, core54.MAX_DATA) for t in row]
    weights = vector(cert['weights'])
    extra = cert.get('prices', [])
    require(type(extra) is list and len(extra) <= 24, 'Invalid price count')
    prices = [vector(row) for row in extra]
    width = core54._natural(cert['width'], min(19,len(p['cost'])))
    target = core54._natural(cert['target'], 128*core54.MAX_DATA+1)
    require(width >= 1 and target >= 1, 'Invalid batch width or target')
    result = _run(p, weights, prices, width, target, slack=slack)
    require(result['point'] is None and result['target'] == target, 'Profitable completion exists')
    return result


def verify(p, cert):
    return p['offset']-(inspect(p,cert)['target']-1)

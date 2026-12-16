"""Optional one-pass regression on the other 47 archived public models.

Populate the external43, external53 and external54 caches with --download.
Set OA_BIN to a packaged CLI and OA_MPS_PYTHON to the solver interpreter.
No scores from this diagnostic enter the v55 acceptance decision.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from os import environ
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from tools.benchmarks import regression54 as past
from advance import batch55


def check(item):
    label, model, raw = item
    # The v53 helper passes --adaptive and separately verifies the export.
    run = past.trial.prev.attempt('v53',Path(batch55.EXECUTABLE),raw)
    data = run['result']
    past.require(run['proof'] and data['status']=='exact_integer_optimal',model['name'])
    past.require(Fraction(data['objective'])==Fraction(data['bound'])<=Fraction(model['reference']),
                 'Conflicting endpoints for '+model['name'])
    replay = past.check.replay(raw,run['proof'])
    past.require(replay['accepted'] and replay['claim']==data['status']
                 and replay['global_bound']==data['bound'], 'Replay failed on '+model['name'])
    return label


if __name__ == '__main__':
    batch55.EXECUTABLE = str(Path(environ['OA_BIN']).resolve(strict=True))
    cases = list(past.models(True))
    cases.extend(('v54',m,raw) for m,raw in past.trial.generate(past.trial.CACHE) if m['group']=='m5')
    with ThreadPoolExecutor(2) as pool:
        passed = Counter(pool.map(check,cases))
    past.require(passed == {'v43':16,'v53':25,'v54':6}, 'Missing earlier models')
    print('Verified 47 historical optima in the packaged CLI.')

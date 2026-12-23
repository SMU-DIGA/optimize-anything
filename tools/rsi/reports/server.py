"""Published rsi-final-4 sessions, checked against their own tables before display."""
import csv
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[3] / 'docs/benchmarks/server'
ACCEPTANCE = 'v61-milp-acceptance-2'
LONG = 'v61-milp-long-2'
METRICS = ('feasible', 'bounded', 'within_1pct', 'optimal', 'infeasible', 'near_reference', 'reference_10pct')
FILES = tuple(f'server/results/{ACCEPTANCE}/{name}' for name in ('summary.json', 'results.csv'))
SOURCE = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/benchmarks/server/'


def protocols(tier):
    """Digests of the protocol texts whose rules for this tier are the current ones, as in server_report."""
    data = (FOLDER / 'protocol.json').read_bytes()
    out = [sha256(data).hexdigest()]
    for change in reversed(json.loads(data)['amended']):
        if tier in change.get('tiers', (tier,)):
            break
        out.append(change['previous_sha256'])
    return out


def session(name):
    """A complete session, or None while nothing is published for its registration."""
    folder = FOLDER / 'results' / name
    path = FOLDER / 'registrations' / (name + '.json')
    registration = json.loads(path.read_bytes())
    if not (folder / 'summary.json').is_file():
        return None
    data = json.loads((folder / 'summary.json').read_bytes())
    with (folder / 'results.csv').open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if r['role'] == 'track']
    if (data['registration_sha256'] != sha256(path.read_bytes()).hexdigest()
            or registration['protocol_sha256'] not in protocols(registration['tier'])
            or any(data[k] != registration[k] for k in ('track', 'tier', 'candidate', 'wall_seconds', 'repeats', 'models'))
            or len(rows) != data['models'] or set(data['counts']) != set(registration['arms'])):
        raise ValueError('Session differs from its registration: ' + name)
    for arm, counts in data['counts'].items():
        if any(sum(r[f'{arm}_{metric}'] == 'True' for r in rows) != counts[metric] for metric in METRICS):
            raise ValueError(f'Table and summary disagree for {name} {arm}')
    return data


def acceptance():
    data = session(ACCEPTANCE)
    gains = data['comparison']
    if (data['tier'] != 'acceptance' or not data['acceptance']['accepted'] or data['regressions']
            or data['panel_regressions'] or any(g['noise_floor'] or g['lost'] for g in gains.values())
            or data['time']['claim'] != 'none'):
        raise ValueError('Review the wording of the v61 acceptance result')
    return data


def sources(name=ACCEPTANCE):
    """Where the gains come from: models the baseline could not read, or models both read."""
    with (FOLDER / 'results' / name / 'results.csv').open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if r['role'] == 'track']

    def rejected(row, arm):
        return set(row[arm + '_statuses'].split()) <= {'unsupported_size', 'rejected'}

    new = {r['name'] for r in rows if rejected(r, 'baseline') and not rejected(r, 'candidate')}
    gained = {m: [r['name'] for r in rows if r['candidate_' + m] == 'True' and r['baseline_' + m] != 'True']
              for m in METRICS}
    bounds = {r['name']: [Fraction(r[arm + '_bound']) for arm in ('baseline', 'candidate')]
              for r in rows if r['baseline_bound'] and r['candidate_bound']}
    return dict(read_by_baseline=sum(not rejected(r, 'baseline') for r in rows),
                newly_read=len(new), still_rejected=sum(rejected(r, 'candidate') for r in rows),
                gained={m: len(names) for m, names in gained.items()},
                gained_newly_read={m: sum(n in new for n in names) for m, names in gained.items()},
                weaker_bounds={n: [round(float(x), 2) for x in b] for n, b in bounds.items() if b[1] < b[0]},
                stronger_bounds=sum(b[1] > b[0] for b in bounds.values()))


def long():
    return session(LONG)

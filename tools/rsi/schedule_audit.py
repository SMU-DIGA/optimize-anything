#!/usr/bin/env python3
"""Equal schedule-construction budgets on the frozen J30 subset."""
import argparse
from collections import Counter
import csv
import io
from pathlib import Path
from random import Random

from registry import require
import run
import track_schedule as schedule

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / 'artifacts/rsi/tracks-schedule'
OUTPUT = ROOT / 'docs/rsi-tracks/schedule.csv'


def restarts(model):
    """One common serial construction, then independent random topological orders."""
    parents, durations, demands, caps = schedule._validate(model)
    n, rng = len(parents), Random(model['seed'])
    masks = [sum(1 << p for p in pred) for pred in parents]
    best = schedule._serial(list(range(n)), parents, durations, demands, caps)
    for _ in range(1, schedule.LNS_BUDGET):
        order, scheduled = [], 0
        for _ in range(n):
            job = rng.choice([j for j, mask in enumerate(masks)
                              if not scheduled & (1 << j) and scheduled & mask == mask])
            scheduled |= 1 << job
            order.append(job)
        trial = schedule._serial(order, parents, durations, demands, caps)
        if trial[-1] < best[-1]:
            best = trial
    return dict(starts=best)


def compare(case, record):
    from schedule_propagation import tighten
    model = case['model']
    require(record['case']['model_sha256'] == run.manifest_digest(model), 'model changed')
    lns = schedule.solve(model, 'lns')
    require(lns == record['observations']['lns']['evidence'], 'LNS output changed')
    restart = restarts(model)
    first, second = [schedule.verify(model, evidence) for evidence in (restart, lns)]
    a, b = int(first['objective']), int(second['objective'])
    lower = int(first['bound'])
    upper = min(a, b)
    stronger = tighten(model, lower, upper)
    require(lower <= stronger <= int(case['reference']) <= upper, 'bound contradicts PSPLIB optimum')
    return dict(name=case['name'], split=case['split'], seed=model['seed'], constructions=schedule.LNS_BUDGET,
                restart=a, lns=b, lns_result='win' if b < a else 'loss' if a < b else 'tie',
                reference=case['reference'], initial_bound=lower, propagated_bound=stronger,
                restart_starts=' '.join(map(str, restart['starts'])),
                lns_starts=' '.join(map(str, lns['starts'])))


def generate():
    records = [run.decode_json(line) for line in (OUTPUT.parent / 'evidence.jsonl').read_bytes().splitlines()]
    by_name = {r['case']['name']: r for r in records}
    rows = [compare(case, by_name[case['name']]) for case in schedule.library_cases(PANEL)]
    require(len(rows) == 48 and schedule.LNS_BUDGET == 64, 'unexpected J30 subset or budget')
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    for split in ('train', 'holdout', 'all'):
        group = [r for r in rows if r['split'] == split or split == 'all']
        print(split, dict(Counter(r['lns_result'] for r in group)),
              'tighter bounds', sum(r['propagated_bound'] > r['initial_bound'] for r in group))
        for key in ('restart', 'lns'):
            print(key, 'reference matches', sum(r[key] == int(r['reference']) for r in group),
                  'closed before/after', sum(r['initial_bound'] == r[key] for r in group),
                  sum(r['propagated_bound'] == r[key] for r in group))
    return stream.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    csv_text = generate()
    if args.check:
        require(OUTPUT.read_text() == csv_text, 'changed scheduling comparison')
    else:
        OUTPUT.write_text(csv_text)

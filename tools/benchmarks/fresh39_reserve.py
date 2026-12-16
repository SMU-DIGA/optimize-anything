"""Post-run HiGHS shutdown-reserve sensitivity, separate from the v39 decision.

    python3 -S tools/benchmarks/fresh39_reserve.py --run artifacts/v39/new-sensitivity
    python3 -S tools/benchmarks/fresh39_reserve.py --publish artifacts/v39/new-sensitivity --output NEW_DIR
    python3 -S tools/benchmarks/fresh39_reserve.py --check

Use the identical collector, models, order, queues and 10 s hard deadline.
Change only peers.RESERVE from 0.5 to 1.3 seconds. reserve.jsonl preserves
the raw measurements. The same deadline conversion runs before scoring.
"""
import argparse
from collections import defaultdict
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path
import sys

if __package__:
    from . import fresh39, fresh39_deadline as deadline, gap_audit, peers
    from ..project.gap_scores import conclusion
else:
    import fresh39
    import fresh39_deadline as deadline
    import gap_audit
    import peers
    sys.path.insert(0, str(peers.ROOT))
    from tools.project.gap_scores import conclusion

RESERVE = 1.3
JOURNAL = 'reserve.jsonl'
REPORT = 'reserve.json'
SOURCES = ('tools/benchmarks/fresh39_reserve.py', 'tools/benchmarks/fresh39_deadline.py',
           'tools/benchmarks/gap_audit.py', 'tools/project/gap_scores.py')


@contextmanager
def shutdown_reserve():
    previous = peers.RESERVE
    try:
        peers.RESERVE = RESERVE
        yield
    finally:
        peers.RESERVE = previous


def outcomes(models, trials):
    """Validate all attempts and score the full panel, including the disputed decimal model."""
    order = list(fresh39.schedule(models))
    peers.require(len(trials) == len(order), 'Incomplete sensitivity study')
    panel = {r['name']: r for r in models}
    anchors = {('mip', n): Fraction(r['value']) if r['value'] else None for n, r in panel.items()}
    samples = defaultdict(list)
    for row, item in zip(trials, order):
        result = row['result']
        expected = dict(item, engine='highs', result=result)
        peers.require(peers.encode(row) == peers.encode(expected), 'Sensitivity order changed')
        gap_audit.check_result(panel[item['name']], 'highs', result, anchors)
        samples[item['name']].append(result)
    return {n: conclusion(samples[n], anchors['mip', n]) for n in panel}


def evaluate(raw, run):
    """Verify the new run's own raw digest and options before applying the original hard cap."""
    models = fresh39.models()
    with shutdown_reserve():
        expected = dict(fresh39.protocol(models), journal_sha256=peers.digest(raw))
        for field in ('platform', 'python'):
            peers.require(isinstance(run.get(field), str) and run[field], 'Missing platform metadata')
            expected[field] = run[field]
        peers.require(peers.encode(run) == peers.encode(expected), 'Changed sensitivity run')
        files = deadline.convert(raw, run)
        trials = [peers.decode(line) for line in files[deadline.JOURNAL].splitlines()]
        metrics = outcomes(models, trials)
    known = [m['name'] for m in models if m['reference'] == 'opt']
    summary = dict(models=len(models), known=len(known), attempts=len(trials))
    summary.update({k: sum(r[k] for r in metrics.values())
                    for k in ('closed', 'optimal', 'infeasible', 'bounded')})
    summary.update({k: sum(metrics[n][k] for n in known) for k in ('point', 'quality', 'dual', 'tight')})
    summary.update(wall_limits=sum(t['result']['status'] == 'wall_limit' for t in trials),
                   time_limits=sum(t['result']['status'] == 'time_limit' for t in trials))
    report = dict(run=run, diagnostic_only=True, summary=summary,
                  source={p: peers.digest((peers.ROOT / p).read_bytes()) for p in SOURCES},
                  late_indices=[r['index'] for r in peers.decode(files[deadline.SIDE])['late']],
                  scored_sha256=peers.digest(files[deadline.JOURNAL]),
                  rule='Keep every model. Exclude late endpoints after 10 s. Require all three repeats. '
                       'This separate sensitivity analysis does not change the frozen v39 decision.')
    return models, trials, report


def archive(directory=fresh39.PUBLIC):
    saved = (directory / REPORT).read_bytes()
    data, trials, report = evaluate((directory / JOURNAL).read_bytes(), peers.decode(saved)['run'])
    peers.require(saved == peers.encode(report) + b'\n', 'Changed sensitivity report')
    return data, trials, report['summary']


def publish(directory, output):
    raw = (directory / deadline.JOURNAL).read_bytes()
    run = peers.decode((directory / deadline.RUN).read_bytes())
    _, _, report = evaluate(raw, run)
    output.mkdir(parents=True, exist_ok=True)
    for name, data in ((JOURNAL, raw), (REPORT, peers.encode(report) + b'\n')):
        with (output / name).open('xb') as stream:
            stream.write(data)


def collect(directory):
    with shutdown_reserve():
        try:
            fresh39.run(directory, fresh39.CACHE)
        except ValueError as error:
            # The collector writes the entire raw journal before rejecting late returns.
            if str(error) != 'Late result':
                raise
    evaluate((directory / deadline.JOURNAL).read_bytes(), peers.decode((directory / deadline.RUN).read_bytes()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--check', action='store_true')
    actions.add_argument('--run', type=Path)
    actions.add_argument('--publish', type=Path)
    parser.add_argument('--output', type=Path, default=fresh39.PUBLIC)
    args = parser.parse_args()
    if args.run:
        collect(args.run.resolve())
    else:
        if args.publish:
            publish(args.publish, args.output)
        print(peers.encode(archive(args.output)[2]).decode())

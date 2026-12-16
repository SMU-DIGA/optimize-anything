"""Apply the shared 10 s hard deadline to the complete, frozen HiGHS journal.

subprocess.run can return a finished child just after its timeout. In that
case the frozen collector writes all attempts, then its audit raises 'Late
result'. Keep the original measurement and count it as a wall timeout, just
as gap_cli.attempt does. No retries. Verify the reversible conversion with:

    python3 -S tools/benchmarks/fresh39_deadline.py --check

For an independent run, apply --publish RAW_DIR --output NEW_DIR once.
"""
import argparse
from pathlib import Path

if __package__:
    from . import fresh39, peers
else:
    import fresh39
    import peers

SIDE = 'highs-deadline.json'
JOURNAL = 'highs.jsonl'
RUN = 'highs-run.json'


def canonical(lines):
    return b''.join(peers.encode(trial) + b'\n' for trial in lines)


def convert(raw, meta):
    peers.require(peers.digest(raw) == meta['journal_sha256'], 'Original journal changed')
    trials = [peers.decode(line) for line in raw.splitlines()]
    peers.require(canonical(trials) == raw, 'Noncanonical source journal')
    late = []
    for i, trial in enumerate(trials):
        result = trial['result']
        elapsed = result['elapsed_s']
        if elapsed > peers.WALL and result['status'] != 'wall_limit':
            peers.require(set(result) == set(fresh39.gap_copt.FIELDS), 'Unexpected late result format')
            late.append(dict(index=i, trial=trial))
            stopped = dict(dict.fromkeys(result), status='wall_limit', elapsed_s=elapsed)
            trials[i] = dict(trial, result=stopped)
    journal = canonical(trials)
    audit = dict(source_sha256=peers.digest(Path(__file__).read_bytes()), original_run=meta, late=late,
                 rule='Elapsed time above 10 s is a wall_limit without endpoints. No retries.')
    return {JOURNAL: journal, SIDE: peers.encode(audit) + b'\n',
            RUN: peers.encode(dict(meta, journal_sha256=peers.digest(journal))) + b'\n'}


def archive(directory=fresh39.PUBLIC):
    data, trials = fresh39.archive(directory)
    audit = peers.decode((directory / SIDE).read_bytes())
    original = trials.copy()
    for record in audit['late']:
        i = record['index']
        peers.require(type(i) is int and 0 <= i < len(trials), 'Invalid late result index')
        original[i] = record['trial']
    for name, payload in convert(canonical(original), audit['original_run']).items():
        peers.require((directory / name).read_bytes() == payload, 'Deadline replay mismatch')
    return data, trials


def publish(directory, output):
    raw, meta = (directory / JOURNAL).read_bytes(), peers.decode((directory / RUN).read_bytes())
    files = convert(raw, meta)
    output.mkdir(parents=True, exist_ok=True)
    for name, payload in files.items():
        with (output / name).open('xb') as stream:
            stream.write(payload)
    archive(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--check', action='store_true')
    actions.add_argument('--publish', type=Path)
    parser.add_argument('--output', type=Path, default=fresh39.PUBLIC)
    args = parser.parse_args()
    if args.publish:
        publish(args.publish, args.output)
    else:
        archive(args.output)
    print('HiGHS deadline replay complete')

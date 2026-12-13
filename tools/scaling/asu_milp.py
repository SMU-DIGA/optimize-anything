#!/usr/bin/env python3
"""Extract COPT and OptVerse results from Mittelmann's 20 Nov 2026 MILP tables."""
import argparse
import csv
import hashlib
import io
from pathlib import Path


CASES = ('gen-ip002', 'gen-ip054', 'markshare_4_0', 'neos5')
TARGET = Path(__file__).resolve().parents[2] / 'docs/scaling/commercial/asu-milp.csv'


def extract(summary_bytes, table_bytes):
    summary = summary_bytes.decode('utf-8')
    table = table_bytes.decode('utf-8').splitlines()
    for text in ('<P>20 Nov 2026 ', 'MIPLIB2017 Benchmark Instances (preprocessed data)',
                 'limit of 2 hours', 'Table for 12 threads', '(240 total)'):
        if text not in summary:
            raise ValueError(f'Unexpected ASU benchmark, missing {text!r}')

    # The overview uses OPTV and a different column order from 12threads.res.
    overview = [line.split() for line in summary.splitlines()]
    names, = [row for row in overview if 'COPT' in row and 'OPTV' in row]
    counts, = [row[1:] for row in overview if row[:1] == ['solved']]
    solved = dict(zip(names, counts, strict=True))

    def columns(label):
        row, = [line for line in table if line.split('|')[0].strip() == label]
        return [cell.strip() for cell in row.strip().strip('|').split('|')[1:]]

    headers = columns('Name')
    totals = columns('solved/stopped/failed')
    limits = columns('timelimit [sec]')
    cases = {}
    for line in table:
        if line.startswith('p_'):
            name, *times = line.split()
            if name in cases or len(times) != len(headers):
                raise ValueError(f'Repeated or malformed ASU row {name}')
            cases[name] = times
    if len(cases) != 240:
        raise ValueError(f'Expected 240 ASU rows, found {len(cases)}')

    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(('solver', 'version', 'date', 'threads', 'limit_s', 'total', 'solved',
                     *CASES, 'summary_sha256', 'table_sha256'))
    for solver, key, version in (('COPT', 'COPT', '9.0.0'), ('OptVerse', 'OPTV', '2.0.1')):
        index, = [i for i, name in enumerate(headers) if name.lower() == solver.lower()]
        if f'{solver}-{version}'.lower() not in summary.lower().replace(':', ' ').split():
            raise ValueError(f'Unexpected {solver} version')
        values = [times[index] for times in cases.values()]
        success = sum(t.isdigit() and int(t) <= 7200 for t in values)
        statuses = (success, values.count('timeout'), values.count('abort'))
        if (limits[index] != '7200' or sum(statuses) != 240
                or statuses != tuple(map(int, totals[index].split('/')))
                or success != int(solved[key])):
            raise ValueError(f'Inconsistent results or time limit for {solver}')
        seconds = [int(cases['p_' + name][index]) for name in CASES]
        writer.writerow((solver, version, '2026-11-20', 12, 7200, len(cases), success, *seconds,
                         hashlib.sha256(summary_bytes).hexdigest(),
                         hashlib.sha256(table_bytes).hexdigest()))
    return out.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path, help='milp.html')
    parser.add_argument('table', type=Path, help='12threads.res')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        data = extract(args.summary.read_bytes(), args.table.read_bytes())
    except (ValueError, KeyError, IndexError) as error:
        raise SystemExit(f'Cannot verify the 20 Nov 2026 ASU snapshot. {error}') from error
    if args.check:
        if TARGET.read_text(encoding='utf-8') != data:
            raise SystemExit(f'ASU source hashes or results differ from {TARGET}')
    else:
        print(data, end='')

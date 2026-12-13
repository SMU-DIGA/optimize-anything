#!/usr/bin/env python3
"""Count original model dimensions in https://miplib.zib.de/tag_benchmark.html.

Supply the downloaded page. No solver, presolve or MPS conversion is involved.
Only the derived counts are redistributed with the website.
"""
import argparse
import csv
import hashlib
import html
import io
from pathlib import Path
import re


def dimensions(source):
    rows = re.findall(r'<tr\b[^>]*>(.*?)</tr>', source, flags=re.S)
    header = [s.strip() for s in re.findall(r'<th\b[^>]*>(.*?)</th>', rows[0], flags=re.S)]
    indices = [header.index(k) for k in ('Instance', 'Variables', 'Constraints')]
    models = {}
    for row in rows[1:]:
        cells = re.findall(r'<td\b[^>]*>(.*?)</td>', row, flags=re.S)
        name, n, m = [html.unescape(re.sub('<[^>]+>', '', cells[i])).strip() for i in indices]
        if name in models or min(int(n), int(m)) < 1:
            raise ValueError(f'Invalid or repeated instance {name}')
        models[name] = (int(n), int(m))
    if len(models) != 240:
        raise ValueError(f'Expected the 240 benchmark instances, found {len(models)}')
    return models


def counts(models):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(('max_variables', 'max_constraints', 'fit', 'total'))
    for power in range(6, 19):
        cap = 2 ** power
        fit = sum(n <= cap and m <= cap * 2 for n, m in models.values())
        writer.writerow((cap, cap * 2, fit, len(models)))
    return out.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = dimensions(args.html.read_text(encoding='utf-8'))
    fingerprint = ''.join(f'{k},{n},{m}\n' for k, (n, m) in sorted(data.items()))
    print('Sorted dimensions SHA-256', hashlib.sha256(fingerprint.encode()).hexdigest())
    print('At 64 variables and 128 rows', sorted(k for k, (n, m) in data.items()
                                                 if n <= 64 and m <= 128))
    target = Path(__file__).resolve().parents[2] / 'docs/scaling/commercial/milp-limits.csv'
    if args.check:
        if target.read_text() != counts(data):
            raise SystemExit(f'Unexpected size counts in {target}')
    else:
        target.write_text(counts(data))

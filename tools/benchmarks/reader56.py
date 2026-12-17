"""Full MIPLIB 2017 reader diagnostic. No solve, presolve or scoring.

Run with python -m tools.benchmarks.reader56 --collect using the cached
originals and HiGHS 1.10.0. --verify regenerates and compares the CSV.
--check validates the published table against the pinned roster offline.
Columns, rows and nnz come from the official pre-presolve table even on
rejections. Parsed dimensions and cover flags are blank on a rejection.
exact_cover uses cover56.eligible, including its verification row limit.
cover_le128 additionally applies the search row limit.
"""
import argparse
from collections import Counter
import csv
import gzip
import html
from io import StringIO
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from . import final_catalog, final_runner, mip
from .peers import ROOT, digest, require

sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check, cover56
from lp16.reader import original
from milp import crosscheck, model

TABLE = ROOT/'docs/rsi-v56/reader.csv'
PIN = 'a019f26a4648fd61f8a69da912ed23c43974eb1afebe338a764933b9e132052b'
SHAPES = 'de0097f926f1450b8e0a32c2de5372c7d3bbb4b44617fcdb44a70fa9853b925c'
OLD_SIZE = 16 << 20


def shapes():
    """Bind the Nonz. column too, without depending on live scores or order."""
    page = (mip.CACHE/mip.TABLE).read_text(encoding='utf8')
    rows = re.findall(r'<tr\b[^>]*>(.*?)</tr>', page, re.S)
    header = [s.strip() for s in re.findall(r'<th\b[^>]*>(.*?)</th>', rows[0], re.S)]
    indices = [header.index(k) for k in ('Instance', 'Variables', 'Constraints', 'Nonz.')]
    out = {}
    for row in rows[1:]:
        cells = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.S)
        name, n, m, k = [html.unescape(re.sub('<[^>]+>', '', cells[i])).strip() for i in indices]
        require(name not in out, 'Duplicate MIPLIB dimensions')
        out[name] = int(n), int(m), int(k)
    data = ''.join(f'{name},{n},{m},{k}\n' for name, (n,m,k) in sorted(out.items()))
    require(digest(data.encode()) == SHAPES, 'Changed MIPLIB dimensions')
    return out


def parse55(raw):
    # In unbounded mode the only syntax added since beab597 is a redundant
    # fourth field on named FR and BV records. Reject it as v55 did.
    p = model.parse(raw)
    start = raw.find(b'\nBOUNDS')
    if start >= 0:
        for line in raw[start:].splitlines():
            fields = line.split()
            if (len(fields) >= 4 and fields[0] in (b'FR', b'BV')
                    and not any(f.startswith(b'$') for f in fields[:4])):
                raise ValueError('Invalid bound entry')
    return p


def read55(raw):
    """Reproduce beab597's reader without loading or executing historical code."""
    require(0 < len(raw) <= OLD_SIZE, 'Expected an uncompressed MPS of at most 16 MiB')
    try:
        p = parse55(raw)
    except ValueError:
        header = raw.split(b'\n', 1)[0]
        require(not re.search(rb'\b(MAX\w*|OBJNAME|OBJSENSE)\b', header.upper()),
                'Unsupported objective directive')
        fixed = original(raw)
        if fixed == raw:
            raise
        p = parse55(fixed)
        require(not any(p['integer']), 'Ambiguous fixed-width integer model')
    columns = 8192 if any(p['integer']) else 16384
    require(len(p['cost']) <= columns and len(p['rows']) <= 16384
            and sum(len(a) for _, a, _ in p['rows']) <= 500000,
            'Sparse dimension or nonzero limit exceeded')
    return p


def attempt(row, key, reader, raw):
    try:
        p = reader(raw)
    except ValueError as exc:
        message = str(exc)
        if message.startswith('Expected an uncompressed MPS'):
            category = 'byte_limit'
        elif message == 'Sparse dimension or nonzero limit exceeded':
            category = 'dimension_limit'
        elif isinstance(exc, model.SizeLimit):
            category = 'record_limit'
        else:
            category = 'format'
        row[key], row[key + '_detail'] = category, message
        return None
    row[key] = 'read'
    return p


def highs_detail(raw):
    """Keep strict default status. A separate threshold probe only explains it."""
    import highspy
    with TemporaryDirectory() as folder:
        path, log = Path(folder)/'model.mps', Path(folder)/'read.log'
        path.write_bytes(raw)
        h = highspy.Highs()
        for k, v in [('threads', 1), ('log_to_console', False), ('log_file', str(log))]:
            require(h.setOptionValue(k, v) == highspy.HighsStatus.kOk, 'Invalid HiGHS option')
        status = h.readModel(str(path))
        h.setOptionValue('log_file', '')
        messages = [s.replace(str(path), path.name) for s in log.read_text().splitlines()
                    if s.startswith(('WARNING', 'ERROR'))]
        detail = [status.name, *messages[:3]]
        if status == highspy.HighsStatus.kWarning:
            detail.append(f'default nnz={h.getNumNz()}')
            h.setOptionValue('small_matrix_value', 1e-10)
            second = h.readModel(str(path))
            detail.append(f'small_matrix_value=1e-10 {second.name} nnz={h.getNumNz()}')
        return ' | '.join(detail)


def inspect(item, path, shape):
    n, m, k = shape
    row = dict(name=item['name'], sha256=item['sha256'], bytes=item['bytes'],
               columns=n, rows=m, nnz=k, v55='', v55_detail='', v56='', v56_detail='',
               parsed_columns='', parsed_rows='', parsed_nnz='', exact_cover='', cover_le128='',
               highs_read='', highs_detail='')
    size = int(item['bytes'])
    if size > check.MODEL_LIMIT:
        # final_catalog.sources verified the full decompressed digest. Both
        # readers reject at their first byte-count guard, before parsing.
        row.update(v55='byte_limit', v56='byte_limit',
                   v55_detail='Expected an uncompressed MPS of at most 16 MiB',
                   v56_detail='Expected an uncompressed MPS of at most 64 MiB')
        return row
    with gzip.open(path, 'rb') as f:
        raw = f.read(size + 1)
    require(len(raw) == size and digest(raw) == item['sha256'], 'Changed input ' + item['name'])
    attempt(row, 'v55', read55, raw)
    p = attempt(row, 'v56', check.read, raw)
    if p is None:
        return row
    # Fixed-label fallback in check.read is continuous only. An integer
    # input is always the direct original parse used by crosscheck.
    require(any(p['integer']), 'Unexpected continuous MIPLIB model ' + item['name'])
    cover = cover56.eligible(p)
    row.update(parsed_columns=len(p['cost']), parsed_rows=len(p['rows']),
               parsed_nnz=sum(len(a) for _, a, _ in p['rows']),
               exact_cover=int(cover), cover_le128=int(cover and len(p['rows']) <= 128))
    del p
    try:
        crosscheck.check_model(raw)
        row['highs_read'] = 'agree'
    except ValueError as exc:
        row.update(highs_read='unconfirmed', highs_detail=str(exc))
        if str(exc) == 'HiGHS could not read MPS cleanly':
            row['highs_detail'] = highs_detail(raw)
    return row


def collect():
    for name in final_runner.THREADS:
        os.environ[name] = '1'
    import highspy
    require(highspy.Highs().version() == final_runner.HIGHS, 'Wrong HiGHS version')
    official = shapes()
    rows = []
    for item, path in final_catalog.sources('milp'):
        row = inspect(item, path, official.pop(item['name']))
        rows.append(row)
        if row['highs_read'] == 'unconfirmed':
            print(row['name'], row['highs_detail'], flush=True)
        if len(rows) % 20 == 0:
            print('Inspected', len(rows), flush=True)
    require(not official and len(rows) == 240, 'Incomplete MIPLIB diagnostic')
    for key in ('v55', 'v56', 'highs_read', 'exact_cover', 'cover_le128'):
        print(key, dict(Counter(r[key] for r in rows)))
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def published():
    data = TABLE.read_bytes()
    require(digest(data) == PIN, 'Changed reader diagnostic')
    rows = csv.DictReader(StringIO(data.decode()))
    for row, item in zip(rows, final_catalog.catalog('milp'), strict=True):
        require(all(row[k] == item[k] for k in ('name', 'sha256', 'bytes')),
                'Reader diagnostic roster mismatch')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--collect', action='store_true')
    mode.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    if args.collect:
        data = collect()
        TABLE.parent.mkdir(parents=True, exist_ok=True)
        TABLE.write_bytes(data)
    else:
        data = published()
        if args.verify:
            require(collect() == data, 'Reader diagnostic did not reproduce')

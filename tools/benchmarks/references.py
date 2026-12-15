"""Compare archived outcomes with published numeric references after the run.

No decisions here feed back into the solver, verifier or scoring protocol.
Historical objectives can be rounded. We report discrepancies and keep every
missing result or missing reference visible rather than selecting a closer value.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction as F
import json
from pathlib import Path
import re

from protocol import CACHE, PUBLIC, digest, lp, mip, require

OUTPUT = PUBLIC/'reference-check.json'


def netlib(table):
    names = lp.summary(table)
    text = table.decode('ascii').split('PROBLEM SUMMARY TABLE\n')[-1].split('BOUND-TYPE TABLE')[0]
    refs = {}
    for line in text.splitlines():
        if not re.match(r'^[A-Z0-9.-]+\s+\d+\s+\d+\s+\d+\s', line):
            continue
        tokens = line.split()
        name = tokens[0].lower().replace('vtp.base', 'vtpbase')
        if name == 'standgub':
            require(tokens[-2:]==['(see','NOTES)'], 'Expected STANDGUB notes')
            refs[name] = None
        else:
            refs[name] = F(tokens[-2] if tokens[-1]=='**' else tokens[-1])
    require(names.keys()==refs.keys(), 'Incomplete Netlib objectives')
    return refs


def compare(rows, references):
    """One version and one family per block, including unattempted cases."""
    require(len(rows)==len(references) and {r['name'] for r in rows}==references.keys(),
            'Missing models or repeated results')
    checked = {r['name']:F(r['worst_objective']) for r in rows if r['checked']=='1'}
    delta = {name:abs(value-ref)/max(1,abs(ref)) for name,value in checked.items()
             if (ref:=references[name]) is not None}
    return dict(total=len(rows), attempted=sum(r['scope']=='attempt' for r in rows),
                checked=len(checked), comparable=len(delta),
                checked_without_reference=sorted(checked.keys()-delta.keys()),
                within_scaled_1e_6=sum(v<=F(1,10**6) for v in delta.values()),
                max_scaled_error=str(max(delta.values())) if delta else None,
                above_scaled_1e_6=sorted(k for k,v in delta.items() if v>F(1,10**6)),
                proved=sum(r['proved']=='1' for r in rows))


def report(cache):
    path = PUBLIC/'results.csv'
    require(digest(path.read_bytes())==json.loads((PUBLIC/'summary.json').read_bytes())['files'][path.name],
            'Public results changed')
    with path.open() as src:
        rows = list(csv.DictReader(src))
    linear = netlib((cache/'lp/table.txt').read_bytes())
    integer = mip.references(cache/'mip')
    optima = {k:F(v) if kind=='=opt=' else None for k,(kind,v) in integer.items()}
    out = dict(netlib_table_sha256=lp.TABLE_SHA, miplib_v38_sha256=mip.PINS[mip.SOLUTION],
               miplib_statuses=dict(Counter(kind for kind,_ in integer.values())),
               scale='abs(cost - reference) / max(1, abs(reference))',
               purpose='Post-hoc diagnostic only. Reference agreement cannot prove optimality.')
    for family, refs, engines in [('lp',linear,('v6','v9')),('mip',optima,('v8','v10'))]:
        for engine in engines:
            subset = [r for r in rows if r['family']==family and r['engine']==engine]
            out[engine] = compare(subset,refs)
    return json.dumps(out, indent=2, sort_keys=True)+'\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--verify', action='store_true', help='Compare with the published diagnostic')
    args = parser.parse_args()
    text = report(args.cache)
    if args.verify:
        require(text==OUTPUT.read_text(), 'Stale reference comparison')
        print('Verified reference comparison for 98 Netlib and 240 MIPLIB entries')
    else:
        print(text, end='')

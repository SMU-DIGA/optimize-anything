"""Post-run comparison with MIPLIB v38. No solver or acceptance rule uses this file."""
import argparse
import csv
from fractions import Fraction
from io import StringIO

from panel import CACHE, PUBLIC, require, screen
from protocol import mip


def compare(refs):
    with (PUBLIC/'results.csv').open() as stream:
        rows = [r for r in csv.DictReader(stream) if r['engine']=='v12']
    names = {n for n,r in screen().items() if r['split']!='outside'}
    require(len(rows)==len(names) and {r['name'] for r in rows}==names, 'Incomplete panel')
    out = StringIO()
    table = csv.writer(out, lineterminator='\n')
    table.writerow(['name','split','v38_status','v38_value','cost','scaled_error','within_1e-6'])
    for row in rows:
        status, ref = refs[row['name']]
        require(status in ('=opt=', '=best=', '=inf=') and bool(ref)==(status!='=inf='),
                'Invalid reference')
        cost = row['cost']
        error = hit = None
        if cost and status == '=opt=':
            target = Fraction(ref)
            relative = abs(Fraction(cost)-target) / max(1, abs(target))
            error, hit = f'{float(relative):.10g}', int(relative<=Fraction(1,10**6))
        table.writerow([row['name'],row['split'],status.strip('='),ref,cost,error,hit])
    return out.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true', help='Read the hash-pinned original v38 file')
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    path = PUBLIC/'reference.csv'
    if args.full:
        refs = {name:(s,str(v) if v is not None else '') for name,(s,v) in mip.references(CACHE/'mip').items()}
    else:
        require(not args.write,'Only write from original references')
        with path.open() as stream:
            refs = {r['name']:('='+r['v38_status']+'=',r['v38_value']) for r in csv.DictReader(stream)}
    data = compare(refs).encode()
    if args.write:
        path.write_bytes(data)
    else:
        require(path.read_bytes()==data,'MIPLIB v38 comparison changed')
    print('Post-run reference comparison verified')

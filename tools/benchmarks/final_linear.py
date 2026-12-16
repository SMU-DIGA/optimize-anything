"""Rebuild every Netlib LP and MIPLIB 2017 Benchmark v2 identity and post-run reference."""
from decimal import Decimal
import gzip
from hashlib import sha256
import re

from . import lp, mip

PUBLIC = lp.CSV.parent/'final'
MANIFEST = PUBLIC/'linear.csv'


def table_values(fetch):
    table = lp.cached(lp.CACHE/'table.txt',lp.TABLE,fetch).read_bytes()
    roster = lp.summary(table)
    lines = table.decode('ascii').split('PROBLEM SUMMARY TABLE\n')[-1].split('BOUND-TYPE TABLE')[0]
    refs = {}
    for line in lines.splitlines():
        if re.match(r'^[A-Z0-9.-]+\s+\d+\s+\d+\s+\d+\s',line):
            words = line.split()
            name = words[0].lower().replace('vtp.base','vtpbase')
            if name == 'standgub':
                refs[name] = 'unknown',''
            else:
                val = words[-2] if words[-1] == '**' else words[-1]
                refs[name] = 'rounded_optimum',format(Decimal(val),'f')
    lp.require(refs.keys()==roster.keys(), 'Missing Netlib references')
    return refs


def entry(r, suite, ref, size):
    return dict(family=r['family'], suite=suite, name=r['name'], format='mps', sense='min',
                reference_kind=ref[0], reference=ref[1], sha256=r['sha256'], bytes=str(size),
                source=r['source'])


def inputs(download=False, suites=('netlib','miplib2017')):
    """Yield checked paths. Leave the largest MPS streams compressed in the cache."""
    if 'netlib' in suites:
        refs = table_values(download)
        files = lp.originals(fetch=download)
        for r in lp.catalog():
            path = files[r['name']]
            yield entry(r,'netlib',refs[r['name']],path.stat().st_size), path
    if 'miplib2017' in suites:
        refs = mip.references(fetch=download)
        kinds = {'=opt=':'optimal','=best=':'feasible','=inf=':'infeasible'}
        files = mip.originals(fetch=download)
        for r in mip.catalog():
            name = r['name']
            kind, val = refs[name]
            ref = kinds[kind], '' if val is None else format(val,'f')
            # originals checked the full decompressed digest, limiting each
            # stream to < 2^32 bytes, so gzip ISIZE is unambiguous here.
            with files[name].open('rb') as stream:
                stream.seek(-4,2)
                size = int.from_bytes(stream.read(4),'little')
            yield entry(r,'miplib2017',ref,size),files[name]


def stage(row, source, dest):
    """Stream in constant memory, enforcing the lock again at the point of use."""
    remaining = int(row['bytes'])
    digest = sha256()
    with (gzip.open(source,'rb') if source.suffix=='.gz' else source.open('rb')) as raw, dest.open('xb') as f:
        while chunk := raw.read(1 << 20):
            remaining -= len(chunk)
            lp.require(remaining >= 0, 'Oversized staged input')
            digest.update(chunk)
            f.write(chunk)
    lp.require(remaining==0 and digest.hexdigest()==row['sha256'], 'Changed input during staging')

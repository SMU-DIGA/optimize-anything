"""Corrected references of the final tracks. The frozen rosters stay as published.

`final_catalog.catalog` returns the values that the publishers list, and archived
reports were made with them. A listed value that is proven wrong is replaced
here, with its reason and evidence. Better known solutions are no corrections.
"""
import csv
from decimal import Decimal

from .final_catalog import PUBLIC, require

FIELDS = ['suite', 'name', 'sha256', 'listed', 'corrected', 'reason', 'evidence']


def corrections(path=PUBLIC/'corrections.csv'):
    with path.open(newline='') as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == FIELDS, 'Changed columns')
        rows = list(reader)
    out = {(r['suite'], r['name']): r for r in rows}
    require(len(out) == len(rows), 'Duplicate correction')
    for r in rows:
        require(all(r[k] for k in FIELDS) and Decimal(r['corrected']).is_finite()
                and Decimal(r['corrected']) != Decimal(r['listed']), 'Invalid correction ' + r['name'])
    return out


def corrected(rows):
    """Catalog rows with corrected references. `listed` keeps the published value of a changed row."""
    fixes, out = corrections(), []
    for r in rows:
        fix = fixes.get((r['suite'], r['name']))
        if fix:
            require(fix['sha256'] == r['sha256'] and fix['listed'] == r['reference'], 'Stale correction ' + r['name'])
            r = r | dict(reference=fix['corrected'], listed=fix['listed'])
        out.append(r)
    return out

"""Stratified MPS development cases from the frozen final rosters.

Count variables and constraint rows in the original MPS, before presolve.
OR-Library sizes refer to the converted MPS, including shipment fractions.
The difficulty labels use historical v57 outcomes for Netlib and MIPLIB,
and structural estimates for OR-Library. They are independent of new runs.
"""
import argparse
from pathlib import Path

from . import feedback_mps, final_catalog
from .peers import require


# Inclusive upper bounds on columns in the small and medium bands.
BANDS = {
    'lp': (500, 2500), 'milp': (1000, 25000), 'knapsack': (100, 250),
    'assignment': (150, 500), 'facility': (816, 1275), 'set-cover': (1000, 4000),
}
BOUNDARIES = {'neos-4300652-rahue', 'capa-8000'}

# Name, columns, constraints, expected difficulty and selection rationale.
SELECTION = {
    'lp': (
        ('afiro', 32, 27, 'easy', 'Check the smallest Netlib model by column count.'),
        ('e226', 282, 223, 'easy', 'Retain an exact proof despite a discrepancy with the rounded reference.'),
        ('boeing1', 384, 351, 'easy', 'Check all 351 constraint rows separately from the objective.'),
        ('scsd1', 760, 77, 'easy', 'Preserve a quick proof on a wide sparse LP.'),
        ('standgub', 1184, 361, 'easy', 'Check exact optimality without a listed reference value.'),
        ('degen3', 1818, 1503, 'medium', 'Check a degenerate LP with over 1500 rows.'),
        ('fit2d', 10500, 25, 'medium', 'Preserve a proof with many columns and very few rows.'),
        ('stocfor3', 15695, 16675, 'hard', 'Recover a certificate on the tallest Netlib model where v57 made no claim.'),
        ('qap15', 22275, 6330, 'hard', 'Find a point on the widest Netlib model where v57 had only a bound.'),
    ),
    'milp': (
        ('markshare_4_0', 34, 4, 'easy', 'Preserve a fast exact proof where standalone HiGHS reached its limit.'),
        ('neos859080', 160, 164, 'easy', 'Preserve the exact infeasibility proof from v57.'),
        ('glass-sc', 214, 6119, 'medium', 'Improve a feasible plan on a tall model with a certified gap.'),
        ('neos-2657525-crna', 524, 342, 'hard', 'Find a feasible point on a small model where v57 returned only a bound.'),
        ('binkar10_1', 2298, 1026, 'medium', 'Seek a bound where v57 had only a feasible plan.'),
        ('eil33-2', 4516, 32, 'easy', 'Retain a fast integer proof on a wide model with 32 constraints.'),
        ('neos-3083819-nubu', 8644, 4725, 'hard', 'Recover feasibility where v57 gave a bound and HiGHS found an optimum.'),
        ('ex9', 10404, 40962, 'medium', 'Preserve the integer optimum v57 proved using matching structure.'),
        ('drayage-25-23', 11090, 4630, 'hard', 'Improve a solution more than 10% from the reference in v57.'),
        ('irp', 20315, 39, 'medium', 'Retain a v57 proof on a model with over 20000 variables but few rows.'),
        ('neos-827175', 32504, 14187, 'medium', 'Preserve a v57 optimum on a large model with thousands of rows.'),
        ('neos-4300652-rahue', 33003, 76992, 'hard', 'Track rejection above the 65536-row reader limit.'),
        ('rmatr200-p5', 37816, 37617, 'hard', 'Tighten a certified gap on a nearly square model.'),
        ('radiationm18-12-05', 40623, 40935, 'hard', 'Find a feasible point where v57 returned a lower bound only.'),
        ('neos-960392', 59376, 4744, 'hard', 'Reduce a wide certified gap where HiGHS found an optimum.'),
        ('sing44', 59708, 54745, 'hard', 'Recover feasibility on a tall instance near the row limit.'),
        ('tbfp-network', 72747, 2436, 'hard', 'Improve a bound-only result on a wide network model.'),
        ('nw04', 87482, 36, 'medium', 'Preserve exact optimality on a very wide model accepted by v57.'),
    ),
    # Rotate 25%, 50% and 75% capacity across the full items × resources grid.
    'knapsack': (
        ('mknapcb1-11', 100, 5, 'easy', 'Pack 100 items with five half-capacity resources.'),
        ('mknapcb4-1', 100, 10, 'medium', 'Test ten tight resources at 25% capacity.'),
        ('mknapcb7-21', 100, 30, 'hard', 'Test thirty simultaneous resources at 75% capacity.'),
        ('mknapcb2-21', 250, 5, 'medium', 'Test a wide five-resource model at 75% capacity.'),
        ('mknapcb5-11', 250, 10, 'medium', 'Pack 250 items against ten half-capacity resources.'),
        ('mknapcb8-1', 250, 30, 'hard', 'Test thirty tight resources at 25% capacity.'),
        ('mknapcb3-1', 500, 5, 'medium', 'Test a large item pool with five tight resources at 25% capacity.'),
        ('mknapcb6-21', 500, 10, 'hard', 'Test ten resources over 500 items at 75% capacity.'),
        ('mknapcb9-11', 500, 30, 'hard', 'Exercise the largest item and resource counts at half capacity.'),
    ),
    'assignment': (
        ('gap1-1', 75, 20, 'easy', 'Maximize profit on fifteen jobs using the negated objective.'),
        ('gap4-1', 150, 35, 'medium', 'Double the number of jobs for the same five agents.'),
        ('gap9-1', 300, 40, 'medium', 'Increase to ten agents for thirty jobs.'),
        ('gapd-1', 500, 105, 'medium', 'Minimize cost on 100 jobs with no listed reference.'),
        ('gapa-4', 2000, 210, 'hard', 'Assign 200 jobs to ten agents under individual capacity limits.'),
        ('gapd-6', 4000, 220, 'hard', 'Exercise all twenty agent budgets with 200 jobs.'),
    ),
    'facility': (
        ('cap41', 816, 66, 'medium', 'Open sites among sixteen warehouses with capacity 5000 each.'),
        ('cap64', 816, 66, 'easy', 'Test the same shipment dimensions with capacity 15000 per warehouse.'),
        ('cap91', 1275, 75, 'medium', 'Choose among 25 warehouses with capacity 15000 each.'),
        ('cap104', 1275, 75, 'medium', 'Test higher opening costs and more capacity for the same 25 sites.'),
        ('cap131', 2550, 100, 'hard', 'Choose among fifty sites and allocate 2500 shipment fractions.'),
        ('capa-8000', 100100, 1100, 'hard', 'Test the 100000-column reader limit with 100 sites and 1000 customers.'),
    ),
    'set-cover': (
        ('scpe1', 500, 50, 'easy', 'Test a compact fifty-row covering instance.'),
        ('scp41', 1000, 200, 'medium', 'Cover 200 rows with a published optimum.'),
        ('scpa1', 3000, 300, 'medium', 'Use the median column count of the full set-cover track.'),
        ('scpb1', 3000, 300, 'hard', 'Test a denser matrix at the same dimensions as scpa1.'),
        ('scpnrg1', 10000, 1000, 'hard', 'Cover 1000 rows with a feasible reference value.'),
        ('rail516', 47311, 516, 'hard', 'Exercise sparse railway covering without a listed reference value.'),
    ),
}


def _selected():
    fields = ('suite', 'name', 'sha256', 'sense', 'reference_kind', 'reference', 'format')
    for track, entries in SELECTION.items():
        roster = {r['name']: r for r in final_catalog.catalog(track)}
        small, medium = BANDS[track]
        for name, columns, rows, difficulty, reason in entries:
            row = roster[name]
            band = 'small' if columns <= small else 'medium' if columns <= medium else 'large'
            yield dict(track=track, reason=reason, size_band=band,
                       size=f'{columns} vars × {rows} rows', difficulty=difficulty,
                       boundary=name in BOUNDARIES, **{k: row[k] for k in fields}), row


def cases():
    """Build metadata without accessing the input cache or any candidate output."""
    return [case for case, _ in _selected()]


def prepare(download=True):
    """Fetch only missing sources when requested, and verify all selected MPS bytes."""
    count = 0
    for _, row in _selected():
        feedback_mps._read(row, download=download)
        count += 1
    return count


def stage(rows, directory):
    """Recreate the selected models from the local cache without solver access."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    selected = {case['sha256']: (case, row) for case, row in _selected()}
    for case in rows:
        expected, row = selected.pop(case['sha256'], (None, None))
        require(case == expected, 'Unknown, duplicate or modified MPS case')
        raw = feedback_mps._read(row)
        with (directory / (row['sha256'] + '.mps')).open('xb') as output:
            output.write(raw)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'verify'))
    args = parser.parse_args()
    print('Verified', prepare(download=args.command == 'prepare'), 'MPS development inputs.')

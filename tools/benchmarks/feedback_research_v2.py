"""Stratified PSPLIB and COCO cases. The research methods are separate from CLI runs."""
from importlib.metadata import version

from . import feedback_research as paired, final_bbob, final_catalog
from .feedback_research import SEEDS, attempt, methods, verify
from .peers import decode, encode, require

# Prior load = max_r(sum_j duration_j * demand_jr / capacity_r) / critical path.
# One case per size and load band. No trial results enter the classification.
PROJECTS = {
    'j304_4': 0.278, 'j301_1': 0.636, 'j3029_5': 1.437,
    'j6036_9': 0.225, 'j6015_2': 0.609, 'j6045_2': 1.508,
    'j908_5': 0.410, 'j9033_8': 0.632, 'j9025_3': 1.359,
    'j1205_5': 0.433, 'j12049_4': 0.853, 'j12016_8': 2.297,
}

# Three distinct functions at each dimension, retaining all four earlier cases.
# Difficulty describes a structural prior, independent of search outcomes.
LANDSCAPES = {
    'bbob_f001_i02_d02': ('easy', 'Separable sphere with isotropic curvature.'),
    'bbob_f003_i01_d02': ('medium', 'Separable Rastrigin with many local minima.'),
    'bbob_f021_i01_d02': ('hard', 'Gallagher landscape with 101 peaks.'),
    'bbob_f005_i03_d03': ('easy', 'Linear slope with a boundary optimum.'),
    'bbob_f008_i72_d03': ('medium', 'Rosenbrock valley with adjacent variable interactions.'),
    'bbob_f024_i73_d03': ('hard', 'Lunacek bi-Rastrigin with competing funnels.'),
    'bbob_f002_i04_d05': ('easy', 'Separable ellipsoid with different coordinate scales.'),
    'bbob_f009_i01_d05': ('medium', 'Rotated Rosenbrock valley with interacting variables.'),
    'bbob_f016_i01_d05': ('hard', 'Rough multiscale Weierstrass landscape.'),
    'bbob_f014_i71_d10': ('medium', 'Different powers with varying local sensitivity.'),
    'bbob_f010_i72_d10': ('medium', 'Rotated ellipsoid with strong ill-conditioning.'),
    'bbob_f020_i73_d10': ('hard', 'Schwefel with deceptive local optima.'),
    'bbob_f006_i74_d20': ('medium', 'Attractive sector with asymmetric penalties.'),
    'bbob_f011_i75_d20': ('medium', 'Discus with one particularly sensitive direction.'),
    'bbob_f015_i76_d20': ('hard', 'Rotated Rastrigin with nonseparable local minima.'),
    'bbob_f012_i77_d40': ('medium', 'Bent cigar with a narrow curved ridge.'),
    'bbob_f007_i78_d40': ('hard', 'Step ellipsoid with plateaus and discontinuities.'),
    'bbob_f023_i79_d40': ('hard', 'Katsuura with highly irregular local structure.'),
}


def cases():
    result = []
    for track, choices in [('scheduling', PROJECTS), ('bbob', LANDSCAPES)]:
        rows = {r['name']: r for r in final_catalog.catalog(track)}
        for name in choices:
            row = rows[name]
            if track == 'scheduling':
                jobs = int(row['suite'].split('-j')[1])
                size = f'{jobs} jobs'
                band = 'small' if jobs == 30 else 'large' if jobs == 120 else 'medium'
                load = PROJECTS[name]
                level = 'easy' if load < 0.5 else 'medium' if load <= 1 else 'hard'
                reason = f'Peak resource workload divided by capacity and critical path is {load:.3f}.'
            else:
                d = int(name.rsplit('_d', 1)[1])
                size = f'{d} dimensions'
                band = 'small' if d <= 3 else 'medium' if d <= 10 else 'large'
                level, reason = LANDSCAPES[name]
            fields = ('suite', 'name', 'sha256', 'sense', 'reference_kind', 'reference')
            result.append(dict(track=track, format='research', size_band=band, size=size,
                               difficulty=level, boundary=False, reason=reason,
                               **{k: row[k] for k in fields}))
    return result


def stage(rows, directory):
    paired._stage(rows, directory, cases())


def descriptor(raw):
    """Require the exact frozen descriptor, including canonical integer types."""
    row = decode(raw)
    require(isinstance(row, dict) and all(type(row.get(k)) is int
            for k in ('function', 'instance', 'dimension')), 'Invalid BBOB coordinates')
    f, i, d = row['function'], row['instance'], row['dimension']
    name = f'bbob_f{f:03d}_i{i:02d}_d{d:02d}'
    expected = dict(suite='bbob', id=name, dimension=d, function=f, instance=i,
                    coco_experiment=final_bbob.VERSION)
    require(name in LANDSCAPES and encode(expected) + b'\n' == raw, 'Changed BBOB descriptor')
    return f, d, i


def bbob_trial(method, seed, raw, proof):
    """Reuse the wider validation search. Its native call counter enforces the budget."""
    import track_blackbox as bb
    from validation_bbob import search
    f, d, i = descriptor(raw)
    require(version('coco-experiment') == final_bbob.VERSION, 'Changed COCO version')
    model = bb._case('bbob', f, d, i, seed, 'feedback')['model']
    require(model['budget'] == 100*d and method in methods('bbob').values() and seed in SEEDS,
            'Changed BBOB budget, method or seed')
    if proof is None:
        value, point = search(model, method)
        return dict(method=method, point=decode(point), objective=value, evaluations=100*d)
    require(set(proof) == {'method', 'point', 'objective', 'evaluations'}
            and proof['method'] == method and type(proof['evaluations']) is int
            and proof['evaluations'] == 100*d, 'Changed BBOB evidence')
    with bb._objective(model) as problem:
        value = bb._evaluate(problem, model, proof['point'])
        require(problem.evaluations == 1 and repr(value) == proof['objective'],
                'BBOB point and objective disagree')
    return dict(objective=repr(value), bound=None)

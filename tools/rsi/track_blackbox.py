"""Fixed-budget, single-objective experiments on a finite box.

The standard-library panel is local, with independent search seeds and fixed
shift/rotation instances. bbob_cases() describes a separate, optional subset
of COCO's real noiseless BBOB suite. Both panels enforce [-5, 5]^d, including
for BBOB where we choose to restrict the search to the region of interest.
No result from this module certifies a lower bound or optimality.
"""
from contextlib import contextmanager
from math import cos, e, exp, expm1, fsum, isfinite, log, pi, prod, sin, sqrt
from random import Random


_LOCAL = 'shift-rotate-v1'
_BBOB = 'bbob'
_SEEDS = (19, 43, 97)
_LOCAL_PANEL = (('train', ('rastrigin', 'ackley'), (3, 6, 10)),
                ('holdout', ('griewank', 'levy'), (4, 8, 12)))
_BBOB_PANEL = (('train', (3, 9)), ('holdout', (16, 21)))


def _case(suite, function, dimension, instance, seed, split):
    model = dict(suite=suite, function=function, dimension=dimension, instance=instance,
                 seed=seed, budget=100 * dimension, lower=-5.0, upper=5.0)
    bbob = suite == _BBOB
    family = f'bbob-f{function:03d}' if bbob else function
    item = dict(name=f'{family}-i{instance}-d{dimension}-s{seed}', split=split, family=family,
                sense='min', model=model,
                source=('https://coco-platform.org/testsuites/bbob/overview.html' if bbob
                        else 'Local shifted and rotated functions, version 1'))
    if not bbob:
        item['reference'] = '0'
    return item


def cases():
    """Three search seeds per instance. Neither families nor dimensions cross splits."""
    return [_case(_LOCAL, function, d, 101 * (i + 1) + d, seed, split)
            for split, functions, dimensions in _LOCAL_PANEL
            for i, function in enumerate(functions) for d in dimensions for seed in _SEEDS]


def bbob_cases():
    """COCO instance 1, four functions, two dimensions, two search seeds each."""
    return [_case(_BBOB, f, d, 1, seed, split)
            for split, functions in _BBOB_PANEL for f in functions
            for d in (2, 5) for seed in _SEEDS[:2]]


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _validate(model):
    fields = {'suite', 'function', 'dimension', 'instance', 'seed', 'budget', 'lower', 'upper'}
    _require(isinstance(model, dict) and set(model) == fields, 'Invalid black-box model')
    for key in ('seed', 'dimension', 'budget', 'instance'):
        _require(type(model[key]) is int and model[key] > 0, f'Invalid {key}')
    _require((model['lower'], model['upper']) == (-5, 5), 'Wrong search box')
    f, d = model['function'], model['dimension']
    if model['suite'] == _BBOB:
        _require(type(f) is int and any(f in fs for _, fs in _BBOB_PANEL)
                 and model['instance'] == 1 and d in (2, 5), 'Invalid BBOB instance')
    else:
        _require(model['suite'] == _LOCAL and any(f in fs for _, fs, _ in _LOCAL_PANEL)
                 and 2 <= d <= 40, 'Invalid local instance')


def _local(model):
    # Across search seeds the objective stays fixed. Rotate x-shift with one
    # deterministic Givens rotation in every coordinate plane.
    d, f = model['dimension'], model['function']
    rng = Random(model['instance'])
    shift = [rng.uniform(-3, 3) for _ in range(d)]
    rotations = []
    for i in range(d):
        for j in range(i):
            angle = rng.uniform(-pi, pi)
            rotations.append((i, j, cos(angle), sin(angle)))

    def objective(x):
        z = [v - s for v, s in zip(x, shift)]
        for i, j, c, s in rotations:
            z[i], z[j] = c*z[i] - s*z[j], s*z[i] + c*z[j]
        if f == 'rastrigin':
            return fsum(v*v + 20*sin(pi*v)**2 for v in z)
        if f == 'ackley':
            rms = sqrt(fsum(v*v for v in z) / d)
            return -20*expm1(-0.2*rms) - e*expm1(fsum(cos(2*pi*v) - 1 for v in z) / d)
        if f == 'griewank':
            # Scale the box to expose the oscillations at these dimensions.
            u = [100*v for v in z]
            return fsum(v*v for v in u)/4000 + 1 - prod(cos(v/sqrt(i)) for i, v in enumerate(u, 1))
        # Lévy written in u = w - 1, so the shifted origin gives exactly zero.
        u = [v/4 for v in z]
        return (sin(pi*u[0])**2 + fsum(v*v * (1 + 10*sin(pi*v + 1)**2) for v in u[:-1])
                + u[-1]**2 * (1 + sin(2*pi*u[-1])**2))
    return objective


@contextmanager
def _objective(model):
    if model['suite'] == _LOCAL:
        yield _local(model)
        return
    try:
        import cocoex
    except ImportError as exc:
        raise ValueError('BBOB requires the optional coco-experiment package') from exc
    f, d, instance = model['function'], model['dimension'], model['instance']
    suite = cocoex.Suite('bbob', f'instances: {instance}', f'dimensions: {d} function_indices: {f}')
    problem = suite.get_problem_by_function_dimension_instance(f, d, instance)
    try:
        _require(problem.id == f'bbob_f{f:03d}_i{instance:02d}_d{d:02d}' and
                 list(problem.lower_bounds) == [model['lower']] * d and
                 list(problem.upper_bounds) == [model['upper']] * d and problem.evaluations == 0,
                 'COCO problem or bounds changed')
        yield problem
    finally:
        problem.free()


def _mirror(x):
    """Reflect a normalized coordinate at both box walls."""
    return 1 - abs(x % 2 - 1)


def _uniform(d, rng):
    while True:
        yield [rng.random() for _ in range(d)]


def _de(d, rng):
    """Generational DE/rand/1/bin with F=0.65, CR=0.9 and one forced donor coordinate."""
    size = max(8, 6*d)
    initial = _uniform(d, rng)
    population = [next(initial) for _ in range(size)]
    values = []
    for x in population:
        values.append((yield x))
    while True:
        children, scores = population.copy(), values.copy()
        for i, target in enumerate(population):
            donors = rng.sample(range(size - 1), 3)
            a, b, c = (population[k + (k >= i)] for k in donors)
            forced = rng.randrange(d)
            trial = [_mirror(a[j] + 0.65*(b[j] - c[j])) if j == forced or rng.random() < 0.9
                     else target[j] for j in range(d)]
            score = yield trial
            if score <= values[i]:
                children[i], scores[i] = trial, score
        population, values = children, scores


def _cma(d, rng):
    """Diagonal CMA-ES, positive recombination weights and cumulative step-size adaptation."""
    size = 4 + int(3*log(d))
    mu = size // 2
    weights = [log(mu + 0.5) - log(i) for i in range(1, mu + 1)]
    total = fsum(weights)
    weights = [w/total for w in weights]
    effective = 1/fsum(w*w for w in weights)
    cc = (4 + effective/d) / (d + 4 + 2*effective/d)
    cs = (effective + 2) / (d + effective + 5)
    damping = 1 + cs + 2*max(0, sqrt((effective - 1)/(d + 1)) - 1)
    c1 = 2 / ((d + 1.3)**2 + effective)
    cmu = min(1 - c1, 2*(effective - 2 + 1/effective) / ((d + 2)**2 + effective))
    expected_norm = sqrt(d)*(1 - 1/(4*d) + 1/(21*d*d))
    mean, sigma = [0.5]*d, 0.3
    diagonal, path_s, path_c = [1.0]*d, [0.0]*d, [0.0]*d
    generation = 0
    while True:
        generation += 1
        scales = [sqrt(v) for v in diagonal]
        batch = []
        for _ in range(size):
            x = [_mirror(m + sigma*s*rng.gauss(0, 1)) for m, s in zip(mean, scales)]
            score = yield x
            # Adapt to the steps that were evaluated after reflection.
            batch.append((score, [(v - m)/sigma for v, m in zip(x, mean)]))
        selected = sorted(batch, key=lambda p: p[0])[:mu]
        steps = [fsum(w*y[j] for w, (_, y) in zip(weights, selected)) for j in range(d)]
        for j, step in enumerate(steps):
            mean[j] += sigma*step
            path_s[j] = (1-cs)*path_s[j] + sqrt(cs*(2-cs)*effective)*step/scales[j]
        norm = sqrt(fsum(v*v for v in path_s))
        active = norm/sqrt(1 - (1-cs)**(2*generation)) < (1.4 + 2/(d+1))*expected_norm
        for j, step in enumerate(steps):
            path_c[j] = (1-cc)*path_c[j] + active*sqrt(cc*(2-cc)*effective)*step
            rank_one = path_c[j]**2 + (not active)*cc*(2-cc)*diagonal[j]
            rank_mu = fsum(w*y[j]**2 for w, (_, y) in zip(weights, selected))
            diagonal[j] = max(1e-30, (1-c1-cmu)*diagonal[j] + c1*rank_one + cmu*rank_mu)
        sigma = min(1.0, max(1e-12, sigma*exp(cs/damping * (norm/expected_norm - 1))))


_METHODS = {'random': _uniform, 'de': _de, 'cma': _cma}


def _evaluate(objective, model, point):
    _require(isinstance(point, list) and len(point) == model['dimension'] and
             all(type(v) in (int, float) and model['lower'] <= v <= model['upper'] for v in point),
             'Invalid point or coordinate outside the box')
    value = float(objective(point))
    _require(isfinite(value), 'Nonfinite objective')
    return value


def solve(model, method='random'):
    """Ask for points one at a time. Only this loop has access to the objective."""
    _validate(model)
    _require(isinstance(method, str) and method in _METHODS, 'Unknown method')
    proposals = _METHODS[method](model['dimension'], Random(model['seed']))
    best, incumbent = float('inf'), None
    with _objective(model) as objective:
        value = None
        for count in range(1, model['budget'] + 1):
            normalized = proposals.send(value)
            point = [model['lower'] + (model['upper'] - model['lower'])*v for v in normalized]
            value = _evaluate(objective, model, point)
            if value < best:
                best, incumbent = value, point
        if model['suite'] == _BBOB:
            _require(objective.evaluations == count, 'COCO evaluation count mismatch')
    return dict(method=method, point=incumbent, objective=repr(best), evaluations=count)


def verify(model, evidence):
    """Recompute the recorded point on a fresh instance outside the search budget."""
    _validate(model)
    _require(isinstance(evidence, dict) and set(evidence) == {'method', 'point', 'objective', 'evaluations'}
             and isinstance(evidence['method'], str) and evidence['method'] in _METHODS, 'Invalid evidence')
    count = evidence['evaluations']
    _require(type(count) is int and count == model['budget'], 'Wrong evaluation budget')
    with _objective(model) as objective:
        value = _evaluate(objective, model, evidence['point'])
        if model['suite'] == _BBOB:
            _require(objective.evaluations == 1, 'COCO verification count mismatch')
    _require(repr(value) == evidence['objective'], 'Point and objective disagree')
    return dict(objective=repr(value), bound=None, evaluations=count)

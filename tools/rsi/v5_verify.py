"""Independent exact verifier for the v5 single-row binary knapsack panel.

Only Python's standard library is used. Supply an independently obtained
model and the decoded schema-2 bundle. An incumbent alone proves feasibility.
An optimality proof must partition the whole binary cube into checked leaves.
"""
from fractions import Fraction
import re


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _fields(obj, *keys):
    _require(type(obj) is dict and obj.keys() == set(keys), f'Expected fields {keys}')


def _list(items, size):
    _require(type(items) is list and len(items) == size, f'Expected {size} entries')
    return items


def _number(token):
    # All data in this protocol, including both bound multipliers, are nonnegative.
    _require(type(token) is str and 0 < len(token) <= 80, 'Expected a rational string')
    if token.isascii() and token.isdigit():
        return int(token)
    _require(re.fullmatch(r'[0-9]+(?:/[1-9][0-9]*|\.[0-9]+)', token), 'Invalid multiplier or data')
    return Fraction(token)


def _integer(token, lo, hi):
    number = _number(token)
    _require(number.denominator == 1 and lo <= number <= hi, 'Integer outside domain')
    return int(number)


def _model(model):
    _fields(model, 'name', 'sense', 'variables', 'constraints', 'objective')
    _require(type(model['name']) is str and model['sense'] == 'max', 'Expected maximization')
    items = model['variables']
    _require(type(items) is list and 1 <= len(items) <= 64, 'Invalid variable count')
    names = set()
    for item in items:
        _fields(item, 'name', 'kind', 'lower', 'upper')
        name = item['name']
        _require(type(name) is str and name.strip() and name not in names, 'Invalid variable name')
        names.add(name)
        _require(item['kind'] == 'binary' and _number(item['lower']) == 0
                 and _number(item['upper']) == 1, 'Expected free binary variable')
    row, = _list(model['constraints'], 1)
    _fields(row, 'name', 'relation', 'coefficients', 'rhs')
    _require(type(row['name']) is str and row['relation'] == 'le', 'Expected one capacity row')
    weights = [_integer(v, 1, 2**32-1) for v in _list(row['coefficients'], len(items))]
    profits = [_integer(v, 1, 2**32-1) for v in _list(model['objective'], len(items))]
    return weights, profits, _integer(row['rhs'], 0, 65535)


def _leaf(node, fixed, weights, profits, capacity, incumbent):
    """Combine the capacity row with x_j ≤ u_j and −x_j ≤ −l_j for every j."""
    bound = node['kind'] == 'bound'
    if bound:
        _fields(node, 'kind', 'dual')
        certificate = node
    else:
        _require(node['kind'] == 'infeasible', 'Unknown proof node')
        _fields(node, 'kind', 'certificate')
        certificate = node['certificate']
        _fields(certificate, 'version', 'dual')
        _require(type(certificate['version']) is int and certificate['version'] == 1,
                 'Unsupported Farkas certificate')
    dual = _list(certificate['dual'], 1 + 2*len(weights))
    price = _number(dual[0])
    rhs = price * capacity
    for i, weight in enumerate(weights):
        upper, lower = _number(dual[2*i+1]), _number(dual[2*i+2])
        _require(price*weight + upper - lower == (profits[i] if bound else 0),
                 'Weighted row has wrong coefficient')
        rhs += upper*fixed.get(i, 1) - lower*fixed.get(i, 0)
    if bound:
        _require(rhs <= incumbent, 'Dual bound exceeds incumbent')
    else:
        _require(rhs < 0, 'No strict Farkas contradiction')


def verify(model, bundle):
    """Return (claim, integer objective, proof size) or raise ValueError."""
    weights, profits, capacity = _model(model)
    _require(type(bundle) is dict, 'Missing bundle')
    feasible = 'feasible_solution' in bundle
    _fields(bundle, 'model', 'schema_version', 'feasible_solution' if feasible else 'mip_certificate')
    _require(type(bundle['schema_version']) is int and bundle['schema_version'] == 2,
             'Unsupported bundle version')
    _require(bundle['model'] == model, 'Model substitution')
    if feasible:
        point = bundle['feasible_solution']
    else:
        tree = bundle['mip_certificate']
        _fields(tree, 'version', 'incumbent', 'nodes')
        _require(type(tree['version']) is int and tree['version'] == 1, 'Unsupported tree version')
        point = tree['incumbent']
    bits = [_integer(v, 0, 1) for v in _list(point, len(weights))]
    _require(sum(w*x for w, x in zip(weights, bits)) <= capacity, 'Infeasible incumbent')
    value = sum(p*x for p, x in zip(profits, bits))
    if feasible:
        return 'exact_feasible', value, 0

    nodes = tree['nodes']
    _require(type(nodes) is list and 1 <= len(nodes) <= 512, 'Invalid panel proof size')
    pending, seen = [(0, {})], set()
    while pending:
        index, fixed = pending.pop()
        _require(type(index) is int and 0 <= index < len(nodes) and index not in seen,
                 'Missing, shared or cyclic proof node')
        seen.add(index)
        node = nodes[index]
        _require(type(node) is dict and 'kind' in node, 'Invalid proof node')
        if node['kind'] == 'split':
            _fields(node, 'kind', 'variable', 'floor', 'left', 'right')
            i = node['variable']
            _require(type(i) is int and 0 <= i < len(weights) and i not in fixed
                     and _number(node['floor']) == 0, 'Expected a split of a free bit at zero')
            pending.append((node['right'], {**fixed, i: 1}))
            pending.append((node['left'], {**fixed, i: 0}))
        else:
            _leaf(node, fixed, weights, profits, capacity, value)
    _require(len(seen) == len(nodes), 'Unreachable proof node')
    return 'exact_integer_optimal', value, len(nodes)

"""Deterministic, disjoint LP/MIP development and final evaluation fixtures."""
import copy
import json
from pathlib import Path
import random


def corpus(repo):
    splits = {}
    for split, seed, examples in (
        ("train", 413, ("production", "projects")),
        ("holdout", 1703, ("transport", "facility")),
    ):
        rng = random.Random(seed)
        cases = [(name, json.loads((Path(repo) / "examples" / f"{name}.json").read_text()))
                 for name in examples]
        offset = 0 if split == 'train' else 1
        qp = {'kind': 'quadratic', 'model': {
            'linear': {'name': f'{split}-quadratic', 'sense': 'min',
                       'variables': [{'name': 'x', 'kind': 'continuous', 'lower': '0', 'upper': str(3 + offset)}],
                       'objective': [str(-2 - 2 * offset)], 'constraints': []},
            'quadratic': [['2']]}}
        polynomial = {'kind': 'polynomial', 'model': {
            'name': f'{split}-nonconvex', 'sense': 'min',
            'variables': [{'name': 'x', 'kind': 'continuous', 'lower': str(-1 - offset), 'upper': str(1 + offset)}],
            'objective': [{'coefficient': '-1', 'powers': [2 + 2 * offset]}], 'constraints': []}}
        knapsack = {'kind': 'combinatorial', 'model': {
            'type': 'knapsack', 'name': f'{split}-knapsack', 'capacity': str(2 + offset),
            'items': [{'name': 'A', 'value': str(3 + 2 * offset), 'weight': str(1 + offset)},
                      {'name': 'B', 'value': str(4 + 4 * offset), 'weight': str(2 + offset)}]}}
        cases.extend([(f'{split}-quadratic', qp), (f'{split}-nonconvex', polynomial),
                      (f'{split}-knapsack', knapsack)])
        allocation_start = len(cases)
        for number in range(8):
            count = 3 + number
            objective = rng.sample(range(1, 50), count)
            rows = []
            for row in range(2 + number % 3):
                weights = [rng.randint(1, 7) for _ in range(count)]
                rows.append({"name": f"capacity-{row}", "coefficients": list(map(str, weights)),
                             "relation": "le", "rhs": str(rng.randint(15, 60))})
            model = {"name": f"{split}-allocation-{number}", "sense": "max",
                     "variables": [{"name": f"x{i}", "kind": "continuous", "lower": "0", "upper": str(rng.randint(4, 12))}
                                   for i in range(count)],
                     "objective": list(map(str, objective)), "constraints": rows}
            if number == 6:
                model["sense"] = "min"
                model["objective"] = [f"-{x}" for x in model["objective"]]
            if number == 7:
                model["constraints"][0]["rhs"] = "-1"
            cases.append((model["name"], model))
        fractional = copy.deepcopy(cases[allocation_start][1])
        fractional["name"] = f"{split}-fractional"
        fractional["constraints"][0]["rhs"] = "11/3" if split == "train" else "17/3"
        cases.append((fractional["name"], fractional))
        for number in range(2):
            count = (24 if split == "train" else 40) + number * 4
            profits = list(range(1, count + 1))
            if number:
                rng.shuffle(profits)
            ranked = {"name": f"{split}-ranked-{number}", "sense": "max",
                      "variables": [{"name": f"x{i}", "kind": "continuous", "lower": "0", "upper": "1"}
                                    for i in range(count)],
                      "objective": list(map(str, profits)),
                      "constraints": [{"name": "capacity", "coefficients": ["1"] * count, "relation": "le", "rhs": "1"}]}
            cases.append((ranked["name"], ranked))
        splits[split] = cases
    return splits

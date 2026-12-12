"""Deterministic, untimed checks of a search candidate against fresh small problems."""
import argparse
from collections import Counter
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import random
import subprocess
import tempfile


RELEASE = Path(__file__).resolve().parents[1] / "target/release"


def variable(i, lo, hi, kind="continuous"):
    return dict(name=f"x{i}", lower=str(lo), upper=str(hi), kind=kind)


def row(i, coefficients, relation, rhs):
    return dict(name=f"r{i}", coefficients=list(map(str, coefficients)), relation=relation, rhs=str(rhs))


def binary_cases(cover):
    rng = random.Random(93012 + cover)
    for k in range(12):
        n = 6 + k % 6
        domains = [(0, 1)] * n
        if k % 2:
            domains[:2] = [(0,), (1,)]
        variables = [variable(i, min(d), max(d), "binary") for i, d in enumerate(domains)]
        sets = [rng.sample(range(n), rng.randint(2, 4)) for _ in range(2 * n)]
        rhs = F(1, 2) if cover else F(3, 2)
        limits = [rhs if k % 3 == 0 else 1] * len(sets)
        if k == 11:  # Contradict a fixed bit.
            sets.append([0] if cover else [1])
            limits.append(1 if cover else 0)
        rows = [row(i, (int(j in s) for j in range(n)), "ge" if cover else "le", limits[i])
                for i, s in enumerate(sets)]
        model = dict(name=f"binary-{k}", sense="min" if cover else "max", variables=variables,
                     objective=["1"] * n, constraints=rows)

        def feasible(x):
            counts = (sum(x[j] for j in s) for s in sets)
            return all(v >= b if cover else v <= b for v, b in zip(counts, limits))

        yield model, (min if cover else max)((sum(x) for x in product(*domains) if feasible(x)), default=None)


def linear_cases():
    rng = random.Random(83213)
    for k in range(10):
        n = 2 + k % 4
        point = [F(rng.randint(-5, 5), 3) for _ in range(n)]
        normals = [[F(rng.randint(-6, 6), 2) for _ in point] for _ in range(n + 1)]
        normals[0][0] = F(-3, 2)
        normals.append(normals[0])  # Duplicate active row for degeneracy.
        rhs = [sum(a * x for a, x in zip(r, point)) for r in normals]
        rows = [row(i, [-a for a in r], "ge", -b) if i % 2 else row(i, r, "le", b)
                for i, (r, b) in enumerate(zip(normals, rhs))]
        # The sum of the oriented rows bounds the objective, with equality at point.
        sign = (-1) ** k
        yield dict(name=f"lp-{k}", sense="max" if sign > 0 else "min", constraints=rows,
                   objective=[str(sign * sum(col)) for col in zip(*normals)],
                   variables=[variable(i, -2, 2) for i in range(n)]), sign * sum(rhs)


def polynomial_cases():
    for k, center in enumerate([(0,), (F(-2, 3),), (1, -1), (F(1, 3), F(-3, 2)), (1, 0, -1)]):
        # Signed sum of translated squares plus a nonzero offset.
        sign = (-1) ** k
        terms = [dict(coefficient=str(k + 1 + sign * sum(x * x for x in center)), powers=[0] * len(center))]
        for i, x in enumerate(center):
            for power, c in [(2, sign), (1, -2 * sign * x)]:
                if c:
                    terms.append(dict(coefficient=str(c), powers=[power * (j == i) for j in range(len(center))]))
        body = dict(name=f"squares-{k}", sense="min" if sign > 0 else "max", objective=terms,
                    variables=[variable(i, -3, 3) for i in range(len(center))], constraints=[])
        yield dict(kind="polynomial", model=body), k + 1


def evaluate(binary, rule, path, checker, model, optimum):
    proc = subprocess.run([binary, "--rule", rule, "solve", path, "--json"], capture_output=True, timeout=30)
    context = (str(binary), rule, path.name, proc.stderr.decode(errors="replace")[:500])
    assert proc.returncode == 0, context
    envelope = json.loads(proc.stdout)
    bundle = envelope["bundle"]
    assert bundle.get("problem" if "kind" in model else "model") == model, context
    replay = subprocess.run([checker, "-"], input=json.dumps(bundle).encode(), capture_output=True, timeout=30)
    assert replay.returncode == 0, context
    checked = json.loads(replay.stdout)
    claim = checked["claim"]
    assert checked["accepted"] is True and envelope["verification"]["accepted"] is True, context
    assert envelope["verification"]["claim"] == claim, context
    for key in ("objective", "solution", "global_bound", "absolute_gap"):
        assert envelope["result"][key] == checked[key], (context, key)
    if optimum is None:
        assert claim == "exact_integer_infeasible" and checked["objective"] is None, context
        return claim, (3, 0, 0)
    value = F(checked["objective"])
    error = (value - optimum) * (1 if model.get("model", model)["sense"] == "min" else -1)
    assert error >= 0, (context, value, optimum)
    if claim in ("exact_optimal", "exact_integer_optimal"):
        assert error == 0 and F(checked["absolute_gap"]) == 0, context
        return claim, (3, 0, 0)
    assert "kind" in model, (context, claim)
    if claim == "certified_global_gap":
        gap = F(checked["absolute_gap"])
        assert 0 < gap and error <= gap, context
        return claim, (2, -gap, -error)
    assert claim == "exact_feasible" and checked["global_bound"] is None, context
    return claim, (1, 0, -error)


def main():
    if not __debug__:
        raise SystemExit("Run without -O to enable all checks")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, default=RELEASE / "oa-solver-lab")
    parser.add_argument("--checker", type=Path, default=RELEASE / "oa-check-all")
    args = parser.parse_args()
    summary = {}
    with tempfile.TemporaryDirectory(prefix="oa-search-") as tmp:
        for group, cases in [("cover", binary_cases(True)), ("packing", binary_cases(False)),
                             ("bland", linear_cases()), ("dantzig", linear_cases()), ("squares", polynomial_cases())]:
            rule = "dantzig" if group == "dantzig" else "bland"
            counts = summary[group] = Counter(wins=0, ties=0, losses=0)
            for i, (model, optimum) in enumerate(cases):
                path = Path(tmp) / f"{group}-{i}.json"
                path.write_text(json.dumps(model))
                old, new = [evaluate(b, rule, path, args.checker, model, optimum)
                            for b in (args.baseline, args.candidate)]
                counts["wins" if new[1] > old[1] else "losses" if new[1] < old[1] else "ties"] += 1
                counts["baseline_" + old[0]] += 1
                counts["candidate_" + new[0]] += 1
    print(json.dumps(summary, sort_keys=True))
    if any(counts["losses"] for counts in summary.values()):
        raise SystemExit("Search candidate regressed on a generated model")


if __name__ == "__main__":
    main()

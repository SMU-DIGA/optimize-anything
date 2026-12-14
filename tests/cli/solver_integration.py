#!/usr/bin/env python3
"""Differential integration checks against SciPy/HiGHS, a test-only oracle.

Build the terminal executable first, then run:
    cargo build --locked -j1 -p optimize-cli --bin optimize-anything
    python3 tests/cli/solver_integration.py
Optional: OA_BIN=/absolute/path/to/optimize-anything
Requires NumPy and SciPy in the test environment. No HTTP server is needed.
The application's solver never invokes SciPy or HiGHS.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp


ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get("OA_BIN", ROOT / "target/debug/optimize-anything")).expanduser().resolve()
OUTPUT = Path(os.environ.get("OA_VALIDATION_REPORT", "/tmp/oa-v2-validation.json"))
CLI_TIMEOUT = 180


def cli(*arguments):
    command = [str(BINARY), *map(str, arguments)]
    result = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", timeout=CLI_TIMEOUT,
    )
    assert result.returncode == 0, (command, result.returncode, result.stderr, result.stdout)
    return json.loads(result.stdout)


def solve_and_recheck(model):
    # A separate process replays the exported original-model certificate. All
    # temporary inputs/evidence are removed even if solving or replay fails.
    with tempfile.TemporaryDirectory(prefix="oa-solver-oracle-") as temporary:
        directory = Path(temporary)
        model_path = directory / "model.json"
        evidence_path = directory / "evidence.json"
        model_path.write_text(json.dumps(model, ensure_ascii=False), encoding="utf-8")
        started = time.perf_counter()
        actual = cli("solve", model_path, "--json", "--output", evidence_path)
        elapsed = time.perf_counter() - started
        assert json.loads(evidence_path.read_text(encoding="utf-8")) == actual["bundle"], actual
        rechecked = cli("verify", evidence_path, "--json")
        return actual, rechecked, elapsed


def number(value):
    return float(Fraction(value))


def oracle(model):
    sign = 1 if model["sense"] == "min" else -1
    rows, lo, hi = [], [], []
    for row in model["constraints"]:
        rows.append([number(v) for v in row["coefficients"]])
        rhs = number(row["rhs"])
        lo.append(rhs if row["relation"] in ("eq", "ge") else -np.inf)
        hi.append(rhs if row["relation"] in ("eq", "le") else np.inf)
    return milp(
        c=np.array([sign * number(v) for v in model["objective"]]),
        integrality=[int(v.get("kind", "continuous") != "continuous") for v in model["variables"]],
        bounds=Bounds([number(v["lower"]) for v in model["variables"]],
                      [number(v["upper"]) for v in model["variables"]]),
        constraints=LinearConstraint(np.array(rows), np.array(lo), np.array(hi)) if rows else None,
        options={"time_limit": 30, "mip_rel_gap": 0.0},
    ), sign


def check(model):
    expected, sign = oracle(model)
    assert expected.status in (0, 2), (model["name"], "oracle inconclusive", expected.message)
    actual, rechecked, elapsed = solve_and_recheck(model)
    result, verification = actual["result"], actual.get("verification", {})
    assert verification.get("accepted") is True, (model["name"], actual)
    assert rechecked["accepted"] and rechecked["claim"] == verification["claim"], rechecked
    assert rechecked["kernel_formally_verified"] is False
    fields = ("solution", "objective", "global_bound", "absolute_gap")
    for field in fields:
        assert result[field] == rechecked[field], (model["name"], field, result[field], rechecked[field])
    if expected.status == 2:
        assert verification["claim"] in ("exact_infeasible", "exact_integer_infeasible"), actual
        assert all(result[field] is None for field in fields), actual
    else:
        assert verification["claim"] in ("exact_optimal", "exact_integer_optimal"), actual
        reported = Fraction(result["objective"])
        assert Fraction(result["global_bound"]) == reported and Fraction(result["absolute_gap"]) == 0, actual
        assert abs(float(reported) - sign * expected.fun) <= 1e-7 * max(1, abs(expected.fun)), (
            model["name"], reported, sign * expected.fun, actual,
        )
        solution = [Fraction(x) for x in result["solution"]]
        assert len(solution) == len(model["variables"]) == len(model["objective"]), actual
        assert sum(Fraction(c) * x for c, x in zip(model["objective"], solution)) == reported, actual
        for variable, value in zip(model["variables"], solution):
            assert Fraction(variable["lower"]) <= value <= Fraction(variable["upper"])
            if variable.get("kind", "continuous") != "continuous":
                assert value.denominator == 1, (variable, value)
        for row in model["constraints"]:
            value = sum(Fraction(c) * x for c, x in zip(row["coefficients"], solution))
            rhs = Fraction(row["rhs"])
            assert {"le": value <= rhs, "ge": value >= rhs, "eq": value == rhs}[row["relation"]]
    record = {
        "name": model["name"], "variables": len(model["variables"]),
        "constraints": len(model["constraints"]), "claim": verification["claim"],
        "objective": result.get("objective"), "elapsed_ms": round(elapsed * 1000, 2),
        "algorithm": result.get("algorithm"), "nodes_explored": result.get("nodes_explored"),
        "iterations": result.get("iterations", result.get("lp_iterations")),
    }
    print(json.dumps(record, ensure_ascii=False), flush=True)
    return record


def transport(size=8):
    n = size * size
    variables = [{"name": f"仓{i + 1}至店{j + 1}", "lower": "0", "upper": "1"}
                 for i in range(size) for j in range(size)]
    rows = []
    for axis in (0, 1):
        for k in range(size):
            rows.append({"name": f"{'供应' if axis == 0 else '需求'}{k + 1}",
                         "coefficients": [str(int((j // size if axis == 0 else j % size) == k)) for j in range(n)],
                         "relation": "eq", "rhs": "1"})
    return {"name": "64变量运输分配", "sense": "min", "variables": variables,
            "objective": [str(1 if i == j else 10) for i in range(size) for j in range(size)],
            "constraints": rows}


def random_model(seed, mixed=False):
    rng = random.Random(seed)
    n = rng.randint(2, 6)
    variables, point = [], []
    for i in range(n):
        kind = ("binary" if i % 3 == 0 else "integer" if i % 3 == 1 else "continuous") if mixed else "continuous"
        lower, upper = (0, 1) if kind == "binary" else (-2, 5)
        variables.append({"name": f"x{i}", "lower": str(lower), "upper": str(upper), "kind": kind})
        point.append(Fraction(rng.randint(lower, upper)))
    constraints = []
    for i in range(n + 3):
        coefficients = [rng.randint(-4, 5) for _ in range(n)]
        relation = "eq" if i == 0 and seed % 3 == 0 else rng.choice(["le", "ge"])
        activity = sum(c * x for c, x in zip(coefficients, point))
        slack = rng.randint(0, 4)
        rhs = activity + (slack if relation == "le" else -slack if relation == "ge" else 0)
        constraints.append({"name": f"r{i}", "coefficients": [str(c) for c in coefficients],
                            "relation": relation, "rhs": str(rhs)})
    return {"name": f"{'MILP' if mixed else 'LP'}随机实例{seed}", "sense": rng.choice(["min", "max"]),
            "variables": variables, "objective": [str(rng.randint(-5, 7)) for _ in range(n)],
            "constraints": constraints}


def facility_location():
    capacity, demand = [30, 25, 40, 35], [5, 8, 7, 6, 9, 10]
    fixed = [30, 20, 25, 35]
    costs = [[2, 4, 6, 8, 3, 6], [5, 2, 4, 3, 6, 5], [4, 5, 2, 6, 3, 2], [7, 4, 5, 2, 5, 3]]
    variables = [{"name": f"启用{i}", "lower": "0", "upper": "1", "kind": "binary"} for i in range(4)]
    variables += [{"name": f"仓{i}至店{j}", "lower": "0", "upper": str(demand[j]), "kind": "continuous"}
                  for i in range(4) for j in range(6)]
    rows = []
    for i in range(4):
        coefficients = [0] * 28
        coefficients[i] = -capacity[i]
        for j in range(6):
            coefficients[4 + i * 6 + j] = 1
        rows.append({"name": f"启用与容量{i}", "coefficients": list(map(str, coefficients)), "relation": "le", "rhs": "0"})
    for j in range(6):
        coefficients = [0] * 28
        for i in range(4):
            coefficients[4 + i * 6 + j] = 1
        rows.append({"name": f"需求{j}", "coefficients": list(map(str, coefficients)), "relation": "eq", "rhs": str(demand[j])})
    return {"name": "28变量仓库选址与配送", "sense": "min", "variables": variables,
            "objective": list(map(str, fixed + sum(costs, []))), "constraints": rows}


def infeasible_models():
    for kind in ("continuous", "integer", "binary"):
        yield {"name": f"{kind}不可行性证明", "sense": "min",
               "variables": [{"name": "x", "lower": "0", "upper": "1", "kind": kind}],
               "objective": ["1"], "constraints": [
                   {"name": "必须足够", "coefficients": ["1"], "relation": "ge", "rhs": "3/4"},
                   {"name": "必须不足", "coefficients": ["1"], "relation": "le", "rhs": "1/4"},
               ]}
    yield {"name": "松弛可行但整数不可行", "sense": "max",
           "variables": [{"name": "x", "lower": "0", "upper": "1", "kind": "integer"}],
           "objective": ["1"], "constraints": [
               {"name": "半整数", "coefficients": ["2"], "relation": "eq", "rhs": "1"}]}


def main():
    assert BINARY.is_file(), f"Build the terminal executable first; missing {BINARY}"
    cases = [transport(), facility_location()]
    for mixed in (False, True):
        cases.extend(random_model(seed, mixed) for seed in range(16))
    cases.extend(infeasible_models())
    records = [check(model) for model in cases]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps({"ok": True, "oracle": "SciPy/HiGHS (test only)",
                                  "cases": records}, ensure_ascii=False, indent=2))
    print(f"PASS: {len(records)} independent comparisons; report={OUTPUT}", flush=True)


if __name__ == "__main__":
    main()

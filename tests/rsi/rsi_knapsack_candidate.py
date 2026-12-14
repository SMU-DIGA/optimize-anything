"""Untimed v5 checks against enumeration, v4 dispatch and the frozen verifier."""
import argparse
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory

if __package__:
    from .rsi_pruning_candidate import replay
    from .rsi_search_candidate import row, variable
else:
    from rsi_pruning_candidate import replay
    from rsi_search_candidate import row, variable


SPECIALIST = "exact_knapsack_branch_and_bound"
U32 = 2**32 - 1


def model(name, weights, values, capacity):
    return dict(name=name, sense="max", objective=list(map(str, values)),
                variables=[variable(i, 0, 1, "binary") for i in range(len(weights))],
                constraints=[row(0, weights, "le", capacity)])


def exhaustive(weights, values, capacity):
    # Deliberately do not reuse a DP recurrence, density order or proof bound.
    return max(sum(p * x for p, x in zip(values, bits))
               for bits in product((0, 1), repeat=len(weights))
               if sum(w * x for w, x in zip(weights, bits)) <= capacity)


def inputs():
    yield "forced-split", [3], [7], 2
    yield "empty", [1, 2], [9, 2], 0
    yield "slack", [2, 3, 1], [1, 4, 6], 9
    yield "greedy-trap", [10, 20, 30], [60, 100, 120], 50
    yield "density-ties", [6, 4, 5, 7], [12, 8, 10, 14], 10
    yield "duplicates", [5] * 4, [4] * 4, 10
    yield "u32", [U32, U32 - 1, 2, 1], [U32 - 1, U32, U32, U32], 3
    yield "capacity-limit", [65534, 65535, 1], [U32, U32, 1], 65535
    rng = Random(319951)
    for i in range(36):
        n = 2 + i % 8
        weights = [rng.randint(1, 40) for _ in range(n)]
        values = [rng.randint(1, 40) for _ in weights]
        yield f"tiny-{i}", weights, values, rng.randint(1, sum(weights))


def controls():
    # Vary one eligibility condition at a time. Every fallback must agree with
    # the predecessor, including status, work counters and exported certificate.
    for name, w, p, cap in (
        ("zero-weight", 0, 3, 2), ("negative-weight", -2, 3, 2),
        ("zero-profit", 2, 0, 2), ("negative-profit", 2, -3, 2),
        ("fractional-weight", "3/2", 3, 2), ("fractional-profit", 2, "7/2", 2),
        ("fractional-capacity", 2, 3, "3/2"), ("excess-capacity", 2, 3, 65536),
        ("large-weight", U32 + 1, 3, 2), ("large-profit", 2, U32 + 1, 2),
    ):
        weights, profits = [w, 1], [p, 1]
        yield model(name, weights, profits, cap), exhaustive(
            list(map(Fraction, weights)), list(map(Fraction, profits)), Fraction(cap))
    yield model("infeasible", [1, 2], [2, 3], -1), None
    yield dict(model("minimize", [1, 2], [2, 3], 2), sense="min"), 0
    for relation, value in (("eq", 2), ("ge", 5)):
        original = model(relation, [1, 2], [2, 3], 1)
        original["constraints"][0]["relation"] = relation
        yield original, value
    two = model("two-rows", [1, 2], [2, 3], 2)
    two["constraints"].append(row(1, [0, 1], "le", 0))
    yield two, 2
    for name, kind, lo, hi, capacity, value in (
        ("fixed-zero", "binary", 0, 0, 2, 1), ("fixed-one", "binary", 1, 1, 2, 3),
        ("integer", "integer", 0, 1, 2, 3), ("mixed", "continuous", 0, 1, 1, Fraction(3, 2)),
    ):
        original = model(name, [2, 1], [3, 1], capacity)
        original["variables"][0] = variable(0, lo, hi, kind)
        yield original, value


def solve(binary, checker, path, original, optimum, limited=False):
    run = subprocess.run([binary, "--rule", "dantzig", "solve", path, "--json"],
                         capture_output=True, timeout=15)
    context = (original["name"], binary, run.stderr[:250])
    assert run.returncode == 0, context
    envelope = json.loads(run.stdout)
    result, bundle = envelope["result"], envelope["bundle"]
    assert bundle["model"] == original, context
    checked = replay(checker, bundle)
    expected = "exact_integer_infeasible" if optimum is None else "exact_integer_optimal"
    if limited:
        expected = "exact_feasible"
    assert envelope["verification"]["accepted"] is True, context
    assert envelope["verification"]["claim"] == checked["claim"] == expected, context
    assert checked["objective"] == (None if optimum is None else str(optimum)), context
    for key in ("objective", "solution", "global_bound", "absolute_gap"):
        assert result[key] == checked[key], (context, key)
    assert 0 < result["nodes_explored"] <= 512, context
    if limited:
        assert result["status"] == result["termination_reason"] == "node_limit", context
        assert result["nodes_explored"] == 512 and result["open_nodes"] > 0, context
        assert checked["global_bound"] is checked["absolute_gap"] is None, context
        assert bundle.get("mip_certificate") is result.get("mip_certificate") is None, context
        assert bundle["feasible_solution"] == checked["solution"], context
    else:
        tree = bundle["mip_certificate"]
        assert len(tree["nodes"]) == result["nodes_explored"] and result["open_nodes"] == 0, context
        status = "infeasible_candidate" if optimum is None else "optimal_candidate"
        assert result["status"] == status, context
        assert result["termination_reason"] == "complete", context
    return envelope


def tamper(checker, original):
    # x in {0,1}, 3x <= 2 has fractional relaxation at 2/3. The right
    # branch is impossible and the left branch attains the integer optimum.
    for kind in ("split", "bound", "infeasible", "incumbent", "capacity"):
        bundle = deepcopy(original)
        tree = bundle["mip_certificate"]
        nodes = {n["kind"]: n for n in tree["nodes"]}
        if kind == "split":
            nodes["split"]["right"] = nodes["split"]["left"]
        elif kind == "bound":
            nodes["bound"]["dual"] = ["0"] * 3
        elif kind == "infeasible":
            nodes["infeasible"]["certificate"]["dual"] = ["0"] * 3
        elif kind == "incumbent":
            tree["incumbent"] = ["1"]
        else:
            bundle["model"]["constraints"][0]["rhs"] = "3"
        replay(checker, bundle, accepted=False)
        yield kind


def main():
    if not __debug__:
        raise SystemExit("Run without -O to enable all checks")
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("baseline", "candidate", "checker"):
        parser.add_argument("--" + flag, required=True, type=Path)
    args = parser.parse_args()
    stats = Counter()
    with TemporaryDirectory(prefix="oa-v5-tests-") as tmp:
        path = Path(tmp) / "input.json"

        def check(item, optimum, fallback=False, limited=False):
            path.write_text(json.dumps(item))
            old = solve(args.baseline, args.checker, path, item, optimum, limited)
            assert old["result"]["algorithm"] == "exact_branch_and_bound", item["name"]
            new = solve(args.candidate, args.checker, path, item, optimum, limited)
            if fallback:
                assert new == old, item["name"]
                stats["fallback"] += 1
            else:
                result = new["result"]
                assert result["algorithm"] == SPECIALIST, item["name"]
                assert result["iterations"] == result["lp_iterations"] == 0, item["name"]
                stats["limited" if limited else "specialist"] += 1
            return new["bundle"]

        for name, weights, profits, capacity in inputs():
            value = exhaustive(weights, profits, capacity)
            bundle = check(model(name, weights, profits, capacity), value)
            if name == "forced-split":
                stats["corrupt_rejected"] = len(list(tamper(args.checker, bundle)))
        # A 64-bit solution mask must retain its highest bit.
        check(model("last-bit", [1] * 64, [1] * 63 + [2], 1), 2)
        # Solving the primal does not close a parity gap in a fractional bound.
        weights, profits = [2] * 12, [1] * 12
        check(model("parity", weights, profits, 11), exhaustive(weights, profits, 11), limited=True)
        for item, value in controls():
            check(item, value, fallback=True)
    print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    main()

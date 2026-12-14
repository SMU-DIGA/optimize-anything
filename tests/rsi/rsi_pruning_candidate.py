"""Untimed comparison of bounded MIP proofs, including invalid Farkas witnesses."""
import argparse
from collections import Counter
from fractions import Fraction as F
from itertools import product
import json
from operator import eq, ge, le
from pathlib import Path
import subprocess
import tempfile

if __package__:
    from .rsi_search_candidate import row, variable
else:
    from rsi_search_candidate import row, variable


def cases():
    for kind, lo, hi in [("integer", 1, 3), ("continuous", F(-5, 2), F(-1, 2))]:
        variables = [variable(0, -2, 2, "integer"), variable(1, 0, 1, "binary"), variable(2, lo, hi, kind)]
        # Each signed row is tested just outside and exactly on both box extrema.
        fixtures = []
        for a, b, c in [(2, -3, -4), (F(-1, 2), 2, F(3, 4))]:
            corners = [a * x + b * y + c * z for x, y, z in product((-2, 2), (0, 1), (lo, hi))]
            for rel, edge, step in [("le", min(corners), -1), ("ge", max(corners), 1)]:
                fixtures.extend([[(a, b, c, op, edge + delta)] for op, delta in
                                 [(rel, F(step, 7)), ("eq", F(step, 7)), (rel, 0), ("eq", 0)]])
        fixtures.extend([
            [(0, 0, 0, "ge", 1)],
            [(1, 1, 0, "le", 0), (1, 1, 0, "ge", 1)],  # Joint contradiction only.
            [(2, 0, 0, "eq", -1)],                     # LP feasible, both branches impossible.
            [(0, -2, 0, "eq", -1)],
            [(2, 2, 0, "le", 1), (3, 3, 0, "ge", 1)],
            [(-2, 0, 0, "le", 1)],                     # Feasible with a contradictory child.
            [(1, -1, 2, "eq", F(1, 2))],
            [(1, 1, 1, "le", 2)] * 2,
        ])
        for i, constraints in enumerate(fixtures):
            # A preceding equality expands to two rows in the canonical proof.
            rows = [row(0, [0, 0, 0], "eq", 0)]
            rows += [row(j, [a, b, c], op, d) for j, (a, b, c, op, d) in enumerate(constraints, 1)]
            model = dict(name=f"{kind}-{i}", variables=variables, constraints=rows,
                         objective=["2", "-1", "1/2"], sense="min" if i % 2 else "max")
            values = []
            for x, y in product(range(-2, 3), range(2)):
                # For a fixed integer prefix the feasible continuous set is an interval.
                zs = list(range(1, 4)) if kind == "integer" else [lo, hi] + [
                    F(d - a * x - b * y) / c for a, b, c, _, d in constraints if c]
                for z in zs:
                    if lo <= z <= hi and all({"le": le, "ge": ge, "eq": eq}[op](a * x + b * y + c * z, d)
                                              for a, b, c, op, d in constraints):
                        values.append(2 * x - y + F(z) / 2)
            yield model, (min if model["sense"] == "min" else max)(values, default=None)


def replay(checker, bundle, accepted=True):
    run = subprocess.run([checker, "-"], input=json.dumps(bundle).encode(), capture_output=True, timeout=15)
    assert run.returncode == (0 if accepted else 1), (bundle["model"]["name"], run.stderr)
    report = json.loads(run.stdout)
    assert report["accepted"] is accepted, report
    return report


def check(binary, path, checker, model, optimum, counts):
    proc = subprocess.run([binary, "solve", path, "--json"], capture_output=True, timeout=15)
    assert proc.returncode == 0, (binary, path.name, proc.stderr, proc.stdout[:500])
    solved = json.loads(proc.stdout)
    bundle, result = solved["bundle"], solved["result"]
    assert bundle["model"] == model, path.name
    verified = replay(checker, bundle)
    claim = "exact_integer_infeasible" if optimum is None else "exact_integer_optimal"
    assert solved["verification"]["accepted"] and solved["verification"]["claim"] == verified["claim"] == claim
    assert verified["objective"] == (None if optimum is None else str(optimum)), (path.name, verified, optimum)
    for key in ("solution", "objective", "global_bound", "absolute_gap"):
        assert result[key] == verified[key], (path.name, key)
    nodes = bundle["mip_certificate"]["nodes"]
    assert result["nodes_explored"] == len(nodes) and result["open_nodes"] == 0, path.name
    counts[claim] += 1
    counts["nodes"] += len(nodes)
    counts["pivots"] += result["lp_iterations"]
    for node in nodes:
        if node["kind"] == "infeasible":
            proof = node["certificate"]
            dual = proof["dual"]
            proof["dual"] = ["0"] * len(dual)
            replay(checker, bundle, False)
            proof["dual"] = [str(-F(v)) for v in dual]
            replay(checker, bundle, False)
            proof["dual"] = dual
            counts["root_farkas" if len(nodes) == 1 else "branch_farkas"] += 1
            counts["corrupt_rejected"] += 2


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable all checks")
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("baseline", "candidate", "checker"):
        parser.add_argument("--" + flag, type=Path, required=True)
    args = parser.parse_args()
    stats = {"baseline": Counter(), "candidate": Counter()}
    with tempfile.TemporaryDirectory(prefix="oa-pruning-") as tmp:
        for model, optimum in cases():
            path = Path(tmp) / (model["name"] + ".json")
            path.write_text(json.dumps(model))
            for label, counts in stats.items():
                check(getattr(args, label), path, args.checker, model, optimum, counts)
    print(json.dumps(stats, sort_keys=True))

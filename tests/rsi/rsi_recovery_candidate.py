"""Check that integer recovery after exact arithmetic overflow claims only feasibility."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

if __package__:
    from .rsi_pruning_candidate import replay
    from .rsi_search_candidate import RELEASE, row, variable
else:
    from rsi_pruning_candidate import replay
    from rsi_search_candidate import RELEASE, row, variable


def cases():
    # First leaving ratios have coprime denominators a and b. Each ratio fits
    # i128, but the comparison cross-products exceed 2**127 in both builds.
    a = 10**20
    b = a + 1
    # Over integers the rows are x0 + x1 <= 1 and x0 + x2 <= 1.
    # Greedy takes x0 for 5. Taking x1 and x2 instead yields the optimum 8.
    yield dict(name="packing", sense="max", objective=["5", "4", "4"],
               variables=[variable(i, 0, 2, "integer") for i in range(3)],
               constraints=[row(0, [a, a, 0], "le", a + 1),
                            row(1, [b, 0, b], "le", b + 1)]), ["1", "0", "0"], "5"
    # Both rows require x0 >= 2 + 1/d for d in (a, b). Starting at zero
    # requires three repair steps. Even this optimum has no proof tree.
    yield dict(name="repair", sense="min", objective=["1"],
               variables=[variable(0, 0, 4, "integer")],
               constraints=[row(i, [-d], "le", -2 * d - 1)
                            for i, d in enumerate((a, b))]), ["3"], "3"


def solve(binary, path, exit_code):
    proc = subprocess.run([binary, "solve", path, "--json"], capture_output=True, timeout=15)
    context = (binary, path.name, proc.stderr, proc.stdout[:500])
    assert proc.returncode == exit_code, context
    envelope = json.loads(proc.stdout)
    result = envelope["result"]
    assert result["status"] == result["termination_reason"] == "arithmetic_limit", context
    assert result["nodes_explored"] == result["open_nodes"] == 1, context
    assert result["lp_iterations"] == 0 and result.get("mip_certificate") is None, context
    return envelope


def main():
    if not __debug__:
        raise SystemExit("Run without -O to enable all checks")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, default=RELEASE / "oa-solver-lab")
    parser.add_argument("--checker", type=Path, default=RELEASE / "oa-check-all")
    args = parser.parse_args()
    summary = {}
    with tempfile.TemporaryDirectory(prefix="oa-recovery-") as tmp:
        for model, solution, objective in cases():
            path = Path(tmp) / (model["name"] + ".json")
            path.write_text(json.dumps(model))
            old = solve(args.baseline, path, 1)
            assert old.get("bundle") is None and old.get("verification") is None, path.name
            for key in ("solution", "objective", "global_bound", "absolute_gap"):
                assert old["result"].get(key) is None, (path.name, key)

            new = solve(args.candidate, path, 0)
            bundle = new["bundle"]
            assert bundle["model"] == model and bundle["feasible_solution"] == solution, path.name
            assert bundle.get("mip_certificate") is None, path.name
            checked = replay(args.checker, bundle)
            assert new["verification"]["accepted"] is True, path.name
            assert new["verification"]["claim"] == checked["claim"] == "exact_feasible", path.name
            for key, expected in (("objective", objective), ("solution", solution),
                                  ("global_bound", None), ("absolute_gap", None)):
                assert new["result"][key] == checked[key] == expected, (path.name, key)

            # x0 = 2 is within both boxes but violates an original row in each model.
            corrupt = dict(bundle, feasible_solution=["2", *solution[1:]])
            replay(args.checker, corrupt, accepted=False)
            summary[model["name"]] = dict(claim=checked["claim"], objective=checked["objective"])
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()

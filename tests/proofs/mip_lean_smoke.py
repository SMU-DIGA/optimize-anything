#!/usr/bin/env python3
"""Check real mixed-integer certificates with Lean and reject forged evidence.

Build the CLI first, then run: python3 tests/proofs/mip_lean_smoke.py
OA_BIN can select a previously built optimize-anything executable.
Only this script's temporary files are written; candidate verification reports
are never an acceptance authority. Lean performs the final mathematical checks.
"""
import copy
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get("OA_BIN", str(ROOT / "target/debug/optimize-anything"))).resolve()
EXPORTER = ROOT / "scripts/export-lean-certificate.py"
CHECKER = Path(os.environ.get("OA_CHECK_BIN", str(ROOT / "target/debug/oa-check"))).resolve()


def run(args, *, accepted=True, cwd=ROOT):
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=180)
    if (result.returncode == 0) != accepted:
        raise AssertionError(f"Unexpected status {result.returncode}: {args}\n{result.stdout}\n{result.stderr}")
    return result


def solve(model, directory, name, claim):
    path = directory / f"model-{name}.json"
    path.write_text(json.dumps(model), encoding="utf-8")
    output = run([str(BINARY), "solve", str(path), "--json"])
    envelope = json.loads(output.stdout)
    assert envelope["verification"]["claim"] == claim
    bundle = envelope["bundle"]
    assert bundle.get("mip_certificate") is not None, f"{name} did not produce a MIP tree"
    return bundle


def check(bundle, directory, name, *, accepted=True, structural=False):
    path, witness = directory / f"{name}.json", directory / f"{name}.lean"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    command = [sys.executable, str(EXPORTER), str(path), "--output", str(witness)]
    if not structural:
        command.append("--check")
    result = run(command, accepted=accepted)
    if accepted:
        assert "Lean accepted" in result.stdout, result.stdout
        assert "depends on axioms:" in result.stdout, "missing concrete theorem audit"
        assert "sorryAx" not in result.stdout
        assert not re.search(r"\b(sorry|admit|axiom|unsafe|native_decide)\b", witness.read_text())
    elif structural:
        assert not witness.exists(), "invalid tree/domain must be rejected before generating a witness"
    else:
        # These well-shaped but false mathematical claims must reach a real
        # generated theorem and fail --check, exercising the kernel boundary.
        assert witness.exists(), f"{name} did not reach Lean: {result.stderr}"
        assert "Lean accepted" not in result.stdout
    return result


def models():
    return {
        "optimal": {
            "name": "integer optimality", "sense": "max",
            "variables": [{"name": "x", "kind": "integer", "lower": "0", "upper": "3"}],
            "objective": ["1"],
            "constraints": [{"name": "capacity", "coefficients": ["2"], "relation": "le", "rhs": "5"}],
        },
        "infeasible": {
            "name": "LP feasible but integer infeasible", "sense": "max",
            "variables": [{"name": "x", "kind": "integer", "lower": "0", "upper": "1"}],
            "objective": ["1"],
            "constraints": [{"name": "half", "coefficients": ["2"], "relation": "eq", "rhs": "1"}],
        },
        "mixed": {
            "name": "fractional continuous incumbent", "sense": "max",
            "variables": [{"name": "x", "kind": "integer", "lower": "0", "upper": "3"},
                          {"name": "y", "kind": "continuous", "lower": "0", "upper": "1"}],
            "objective": ["2", "1"],
            "constraints": [{"name": "capacity", "coefficients": ["2", "1"], "relation": "le", "rhs": "5/2"}],
        },
        "nonroot": {
            "name": "cumulative nested binary splits", "sense": "max",
            "variables": [{"name": "x", "kind": "binary", "lower": "0", "upper": "1"},
                          {"name": "y", "kind": "binary", "lower": "0", "upper": "1"}],
            "objective": ["1", "1"],
            "constraints": [{"name": "capacity", "coefficients": ["2", "2"], "relation": "le", "rhs": "3"}],
        },
        "negative": {
            "name": "negative fractional bounds and minimization", "sense": "min",
            "variables": [{"name": "x", "kind": "integer", "lower": "-5/2", "upper": "3/2"}],
            "objective": ["1"], "constraints": [],
        },
        "root_bound": {
            "name": "root-only integer optimum", "sense": "max",
            "variables": [{"name": "x", "kind": "integer", "lower": "0", "upper": "2"}],
            "objective": ["1"], "constraints": [],
        },
    }


def structural_rejections(optimal, mixed, directory):
    for name, modify in (
        ("cycle", lambda proof: proof["nodes"][0].update(left=0)),
        ("missing-child", lambda proof: proof["nodes"][0].update(right=999)),
        ("shared-child", lambda proof: proof["nodes"][0].update(right=proof["nodes"][0]["left"])),
        ("orphan", lambda proof: proof["nodes"].append(copy.deepcopy(proof["nodes"][-1]))),
        ("fractional-cut", lambda proof: proof["nodes"][0].update(floor="3/2")),
        ("bad-variable", lambda proof: proof["nodes"][0].update(variable=99)),
        ("boolean-variable", lambda proof: proof["nodes"][0].update(variable=False)),
    ):
        forged = copy.deepcopy(optimal)
        modify(forged["mip_certificate"])
        check(forged, directory, name, accepted=False, structural=True)
    forged = copy.deepcopy(mixed)
    forged["mip_certificate"]["nodes"][0]["variable"] = 1
    check(forged, directory, "continuous-split", accepted=False, structural=True)
    forged = copy.deepcopy(optimal)
    forged["mip_certificate"].pop("incumbent")
    check(forged, directory, "bound-without-incumbent", accepted=False, structural=True)
    print("PASS: cycles, missing/shared/orphan nodes and invalid domain splits rejected")


def mathematical_rejections(bundles, directory):
    root = bundles["root_bound"]
    for name, value in (("feasible-but-suboptimal", "0"), ("infeasible-incumbent", "3"),
                        ("fractional-integer-incumbent", "1/2")):
        forged = copy.deepcopy(root)
        forged["mip_certificate"]["incumbent"] = [value]
        check(forged, directory, name, accepted=False)
    forged = copy.deepcopy(root)
    forged["model"]["variables"][0]["upper"] = "3"
    check(forged, directory, "changed-root-bound", accepted=False)
    forged = copy.deepcopy(root)
    forged["mip_certificate"]["nodes"][0]["dual"] = ["0", "0"]
    check(forged, directory, "false-dual-bound", accepted=False)

    forged = copy.deepcopy(bundles["infeasible"])
    leaf = next(node for node in forged["mip_certificate"]["nodes"] if node["kind"] == "infeasible")
    leaf["certificate"]["dual"] = ["0"] * len(leaf["certificate"]["dual"])
    check(forged, directory, "false-farkas-leaf", accepted=False)

    forged = copy.deepcopy(bundles["nonroot"])
    proof = forged["mip_certificate"]
    nested = next(node for index, node in enumerate(proof["nodes"]) if index > 0 and node["kind"] == "split")
    nested["variable"] = proof["nodes"][0]["variable"]
    check(forged, directory, "wrong-nested-variable", accepted=False)
    forged = copy.deepcopy(bundles["nonroot"])
    root_node = forged["mip_certificate"]["nodes"][0]
    root_node["left"], root_node["right"] = root_node["right"], root_node["left"]
    check(forged, directory, "swapped-parent-branches", accepted=False)
    print("PASS: false incumbents, dual/Farkas bounds and nested-domain evidence rejected by Lean")


def real_rsi_gate(bundles, directory):
    # Exercise the actual gate instead of mocking check_lean: Rust's independent
    # claim must select and audit the matching concrete Lean declaration.
    sys.path.insert(0, str(ROOT / "tools/rsi"))
    import run as rsi
    experiment = directory / "rsi"
    experiment.mkdir()
    lean_directory = experiment / "lean"
    lean_directory.mkdir()
    checker = experiment / "oa-check"
    shutil.copy2(CHECKER, checker)
    checker.chmod(0o500)
    candidate = rsi.snapshot_command([str(BINARY)], experiment, "candidate")
    proof_sources = [EXPORTER, ROOT / "scripts/check-proofs.sh",
                     ROOT / "proofs/lean-toolchain", ROOT / "proofs/lakefile.toml",
                     *[p for p in (ROOT / "proofs").rglob("*.lean") if ".lake" not in p.parts]]
    protected = {str(path): rsi.digest(path) for path in [checker, *proof_sources]}
    cases = []
    for name in ("mixed", "infeasible"):
        model = bundles[name]["model"]
        path = experiment / f"{name}.json"
        path.write_text(json.dumps(model), encoding="utf-8")
        protected[str(path)] = rsi.digest(path)
        cases.append({"name": name, "model": model, "path": path})
    args = argparse.Namespace(timeout=10, repeats=2, require_lean=True, lean_timeout=180,
                              _lean_context={"exporter": str(EXPORTER),
                                             "directory": str(lean_directory), "cache": {}})
    score = rsi.evaluate(candidate, cases, checker, protected, experiment, args)
    assert score["eligible"], score
    assert score["proven"] == 2 and all(case["lean_checked"] for case in score["cases"]), score
    assert [case["claim"] for case in score["cases"]] == ["exact_integer_optimal", "exact_integer_infeasible"]
    cache = args._lean_context["cache"]
    assert len(cache) == 2, "repeated evaluation should cache each checked witness once"
    assert set(cache.values()) == {"checked_integer_optimum", "checked_integer_infeasible"}
    for key, theorem in cache.items():
        witness = lean_directory / f"{key}.lean"
        assert (lean_directory / f"{key}.json").is_file() and witness.is_file()
        assert theorem in witness.read_text()
        assert protected[str(witness)] == rsi.digest(witness)
    (experiment / "score.json").write_text(json.dumps(score, indent=2), encoding="utf-8")
    (experiment / "cache.json").write_text(json.dumps(cache, indent=2), encoding="utf-8")
    if destination := os.environ.get("OA_MIP_LEAN_ARTIFACTS"):
        saved = Path(destination).expanduser()
        saved.mkdir(parents=True, exist_ok=True)
        shutil.copytree(lean_directory, saved / "lean", dirs_exist_ok=True)
        for name in ("score.json", "cache.json"):
            shutil.copy2(experiment / name, saved / name)
    print("PASS: real RSI gate connects frozen Rust checker to matching mixed/infeasible Lean proofs and cache")


def main():
    run([str(ROOT / "scripts/check-proofs.sh")])
    with tempfile.TemporaryDirectory(prefix="oa-mip-lean-") as temporary:
        directory = Path(temporary)
        bundles = {}
        for name, model in models().items():
            claim = "exact_integer_infeasible" if name == "infeasible" else "exact_integer_optimal"
            bundle = solve(model, directory, name, claim)
            bundles[name] = bundle
            check(bundle, directory, name)
        assert bundles["mixed"]["mip_certificate"]["incumbent"] == ["1", "1/2"]
        assert any(index > 0 and node["kind"] == "split"
                   for index, node in enumerate(bundles["nonroot"]["mip_certificate"]["nodes"]))
        assert bundles["negative"]["mip_certificate"]["incumbent"] == ["-2"]
        print("PASS: real MIP optimal/infeasible, mixed domain, nested splits and negative bounds checked by Lean")
        structural_rejections(bundles["optimal"], bundles["mixed"], directory)
        mathematical_rejections(bundles, directory)
        real_rsi_gate(bundles, directory)


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, subprocess.SubprocessError, KeyError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        sys.exit(1)

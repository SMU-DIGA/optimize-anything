#!/usr/bin/env python3
"""Source-bound, deliberately small Verus experiment; not a Rust-to-Lean translator."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "crates/solver-core/src/rational.rs"
ARTIFACT = ROOT / "proofs/rust-arithmetic/VerifiedRational.rs"
MATH = Path(__file__).with_name("math.rs")
VERSION = "0.2026.12.06.d8ac11a"
COMMIT = "d8ac11accc6e2977d3f2b528d81cca437b47f18f"

# Signatures and types are deliberately closed, rather than accepting arbitrary Rust.
SIGNATURES = {
    "gcd": "fn gcd(mut a: i128, mut b: i128) -> i128",
    "is_zero": "pub fn is_zero(self) -> bool",
    "is_negative": "pub fn is_negative(self) -> bool",
    "is_integer": "pub fn is_integer(self) -> bool",
    "numerator": "pub fn numerator(self) -> i128",
    "denominator": "pub fn denominator(self) -> i128",
}
STRUCT = "pub struct Rational { numerator: i128, denominator: i128, }"
CONTRACTS = {
    "is_zero": "result == (self.numerator == 0)",
    "is_negative": "result == (self.numerator < 0)",
    "is_integer": "result == (self.denominator == 1)",
    "numerator": "result == self.numerator",
    "denominator": "result == self.denominator",
}
LEXER = re.compile(
    r'(?P<space>\s+)|(?P<line>//[^\n]*)|(?P<block>/\*.*?\*/)|'
    r'(?P<string>"(?:\\.|[^"\\])*")|(?P<word>[A-Za-z_][A-Za-z_0-9]*)|'
    r'(?P<number>[0-9][A-Za-z_0-9]*)|(?P<punct>[^\s])', re.S
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tokens(text: str) -> list[str]:
    return [m.group() for m in LEXER.finditer(text)
            if m.lastgroup not in {"space", "line", "block"}]


def definition(source: str, name: str, kind: str = "fn") -> tuple[str, str]:
    matches = list(re.finditer(rf"\b(?:pub\s+)?{kind}\s+{name}\b", source))
    if len(matches) != 1:
        raise ValueError(f"expected one {kind} {name}; found {len(matches)}")
    start = matches[0].start()
    opening = source.find("{", matches[0].end())
    if opening < 0:
        raise ValueError(f"missing body: {name}")
    depth = 0
    for token in LEXER.finditer(source, opening):
        if token.lastgroup in {"space", "line", "block", "string"}:
            continue
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if depth == 0:
                return source[start:opening].strip(), source[opening:token.end()]
    raise ValueError(f"unclosed body: {name}")


def ghost(text: str) -> str:
    return "\n/* OA_GHOST_BEGIN */\n" + text + "\n/* OA_GHOST_END */\n"


def erase_ghost(text: str) -> str:
    return re.sub(r"/\* OA_GHOST_BEGIN \*/.*?/\* OA_GHOST_END \*/", "", text, flags=re.S)


def generate(source: str, math: str) -> str:
    for text in (source, math):
        if "OA_GHOST_" in text:
            raise ValueError("reserved annotation marker in input")
    # No local trusted escape hatches. Upstream vstd dependencies are documented.
    if re.search(r"\b(assume|admit|axiom|external_body|external|assume_specification)\b", math):
        raise ValueError("trusted escape hatch in local mathematical proof")
    signature, body = definition(source, "Rational", "struct")
    if tokens(signature + body) != tokens(STRUCT):
        raise ValueError("Rational representation changed; review required")
    methods = []
    gcd = ""
    for name, expected in SIGNATURES.items():
        signature, body = definition(source, name)
        if tokens(signature) != tokens(expected):
            raise ValueError(f"signature changed: {name}")
        result_type = expected.rsplit(" -> ", 1)[1]
        annotated = signature.rsplit(" -> ", 1)[0] + f" -> (result: {result_type})"
        if name == "gcd":
            annotated += """
    requires a >= 0, b >= 0,
    ensures
        result == euclid(a as int, b as int), result >= 0,
        (a == 0 && b == 0) ==> result == 0,
        (a > 0 || b > 0) ==> (
            result > 0 && a % result == 0 && b % result == 0 &&
            forall|d: int| d > 0 && #[trigger] (a % d) == 0 && #[trigger] (b % d) == 0 ==> d <= result
        ),
"""
            body = "{" + ghost("""    let ghost original = euclid(a as int, b as int);
    proof { if a > 0 || b > 0 { euclid_greatest(a as int, b as int); } }""") + body[1:]
            anchor = "while b != 0"
            if body.count(anchor) != 1:
                raise ValueError("gcd loop changed; review annotation placement")
            body = body.replace(anchor, anchor + ghost("""        invariant a >= 0, b >= 0, euclid(a as int, b as int) == original,
        decreases b,"""))
            gcd = annotated + body
        else:
            annotated += "\n    ensures " + CONTRACTS[name] + ",\n"
            methods.append(annotated + body)
    result = (
        "// Generated from crates/solver-core/src/rational.rs; run verify.py --refresh.\n"
        "// Only the function set in the receipt is verified, under listed preconditions.\n"
        "use vstd::prelude::*;\nverus! {\n" + math + "\n" + STRUCT +
        "\nimpl Rational {\n" + "\n".join(methods) + "\n}\n" + gcd + "\n}\nfn main() {}\n"
    )
    check_identity(source, result)
    return result


def check_identity(source: str, artifact: str) -> None:
    """Independent body check after removing only explicitly delimited ghost additions."""
    erased = erase_ghost(artifact)
    for name in SIGNATURES:
        if tokens(definition(source, name)[1]) != tokens(definition(erased, name)[1]):
            raise ValueError(f"executable body differs from production: {name}")
    if tokens("".join(definition(source, "Rational", "struct"))) != tokens(
        "".join(definition(erased, "Rational", "struct"))
    ):
        raise ValueError("executable struct differs from production")


def verify(verus: Path, output: Path) -> dict:
    source = SOURCE.read_text()
    generated = generate(source, MATH.read_text())
    if not ARTIFACT.exists() or ARTIFACT.read_text() != generated:
        raise ValueError("committed artifact is stale; review source/spec changes then use --refresh")
    output.mkdir(parents=True, exist_ok=True)
    receipt = output / "receipt.json"
    receipt.unlink(missing_ok=True)
    proof = output / "VerifiedRational.rs"
    proof.write_text(generated)
    command = [str(verus), str(proof), "--output-json", "--log", "smt", "--log-dir", str(output / "smt")]
    proc = subprocess.run(command, text=True, capture_output=True, timeout=120)
    (output / "verus.stdout.json").write_text(proc.stdout)
    (output / "verus.stderr.txt").write_text(proc.stderr)
    try:
        response = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("Verus did not return a JSON verification result") from exc
    result = response.get("verification-results", {})
    version = response.get("verus", {})
    if (proc.returncode != 0 or result.get("success") is not True
            or result.get("errors") != 0 or result.get("is-verifying-entire-crate") is not True):
        raise ValueError(f"verification rejected: {result}; see {output}")
    if version.get("version") != VERSION or version.get("commit") != COMMIT:
        raise ValueError("unreviewed Verus version; update pin explicitly")
    details = response.get("func-details", {})
    for name in [*SIGNATURES, "euclid", "euclid_divisors", "euclid_greatest", "euclid_positive", "common_divisor_step"]:
        if not any(key.endswith("::" + name) for key in details):
            raise ValueError(f"verification result lacks required function: {name}")
    # Record inputs after the run too: fail closed if the live source/proof changed.
    if SOURCE.read_text() != source or ARTIFACT.read_text() != generated or generate(source, MATH.read_text()) != generated:
        raise ValueError("source or specification changed during verification")
    report = {
        "schema": 1,
        "status": "verified_subset",
        "whole_rust_implementation_verified": False,
        "lean_kernel_checked": False,
        "source": str(SOURCE.relative_to(ROOT)),
        "source_sha256": digest(source.encode()),
        "artifact_sha256": digest(generated.encode()),
        "math_sha256": digest(MATH.read_bytes()),
        "runner_sha256": digest(Path(__file__).read_bytes()),
        "source_body_token_identity": True,
        "functions": list(SIGNATURES),
        "preconditions": {"gcd": "a >= 0 and b >= 0 (all i128 values in this domain)", "Rational field accessors": "none"},
        "excluded": ["Rational::new", "checked_neg/add/sub/mul/div/cmp", "floor/ceil", "parsing", "checker", "solver", "call-site preconditions", "Rust compiler code generation"],
        "verification_results": result,
        "verus": version,
        "tool_sha256": {p.name: digest(p.read_bytes()) for p in [verus, verus.with_name("rust_verify"), verus.with_name("z3"), verus.with_name("vstd.vir")] if p.is_file()},
        "trusted_base": ["Verus and its Rust frontend/model of executable Rust", "pinned precompiled vstd proof summaries and primitive models", "bundled Z3", "Rust compiler/runtime", "small extraction/body-identity script", "OS/hardware"],
        "upstream_proof_dependencies": sorted(key for key in details if key.startswith("vstd::")),
        "command": command,
    }
    receipt.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verus", default=os.environ.get("VERUS", shutil.which("verus")))
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/rust-verification")
    parser.add_argument("--refresh", action="store_true", help="regenerate the reviewed artifact; makes no verification claim")
    parser.add_argument("--check-source", action="store_true", help="check generation and identity only; makes no verification claim")
    args = parser.parse_args()
    try:
        generated = generate(SOURCE.read_text(), MATH.read_text())
        if args.refresh:
            ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
            ARTIFACT.write_text(generated)
            print("Regenerated source-bound Verus artifact; verification has not run.")
        elif args.check_source:
            if ARTIFACT.read_text() != generated:
                raise ValueError("committed artifact is stale")
            print("Source-body identity checked; verification has not run.")
        else:
            if not args.verus:
                raise ValueError("set VERUS or --verus to the pinned official Verus executable")
            report = verify(Path(args.verus).resolve(), args.output.resolve())
            print(f"Verified {len(report['functions'])} production function bodies; whole Rust implementation remains unproved.")
            print(args.output / "receipt.json")
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"Rust verification rejected: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

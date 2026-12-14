# Formal verification and its limits

**English** · [简体中文](formal-verification.md) · [Overview](../README.md) · [Solver guarantees](optimization-guarantees.en.md) · [RSI experiments](rsi.en.md)

**The [research plan](../solver-plan.html#mission) calls for resuming formal verification.** We want RSI to propose algorithms together with proofs of when their results are valid. The CLI and routine RSI runs still use the independent Rust checker without requiring Lean. An end-to-end proof covering JSON decoding, model translation and the Rust checker remains open.

## Replay a knapsack proof from RSI

On [round 5](rsi-v5/README.md) regression case 702, v4 found a feasible profit of 3,934. The [v5 certificate](rsi-v5/example.lean) proves that 3,941 is attainable and no feasible selection earns more. With elan installed, run this command from the repository root.

```sh
(cd proofs && lean ../docs/rsi-v5/example.lean)
```

The file contains the [general theorem](project/KnapsackV5.lean), a 64-item model and a 49-node proof tree. Lean checks `V5Replay.confirmed` for the model in that file. The exporter, JSON translation, Rust implementation and other cases remain outside this proof.

## Check one global optimum

The [worked example](../solver-plan.html#proof-example) uses MINLPLib `st_e01`. The [benchmark run](rsi-tracks/results.csv) used a Bernstein bound. A separate [Lean proof](project/StE01.lean) starts from a manual transcription of the [GAMS model](https://minlplib.org/gms/st_e01.gms). With elan installed, run this command from the repository root.

```sh
lean +leanprover/lean4:v4.34.1 docs/project/StE01.lean
```

Lean checks the general rule `BilinearBox.cornerOptimal` and its application `BilinearBox.stE01Optimal`, then lists the axioms each uses. The second theorem proves that `(6, 2/3)` is feasible and that every feasible objective is at least `−20/3`, the value attained by this point. The proof covers the stated model over any linearly ordered field. Comparing the transcription with the source remains a separate step. This check runs independently of the solver and its certificate exporter.

## What has been proved

The project separates the search for a solution from the mathematical argument for a certificate. A theorem about all valid certificates is useful even when search changes. It does not imply that the solver will find a certificate within its limits.

The [pinned toolchain](../proofs/lean-toolchain) is Lean 4.34.1. The LP and MIP development uses `Std` and arbitrary-precision `Rat`. The earlier local checks covered the core theorems below. Continuous variables here range over **rational numbers**. Extending these Lean statements to real-valued coordinates is a separate task.

[Certificate.lean](../proofs/OptimizeProofs/Certificate.lean) represents the normalized maximization problem `max cᵀx` with `Ax ≤ b`. Bounds are rows. [Mip.lean](../proofs/OptimizeProofs/Mip.lean) adds discrete domains and a proof tree.

| Theorem | Meaning |
| --- | --- |
| `weak_duality` | A nonnegative vector `y` satisfying `Aᵀy = c` bounds every feasible objective by `bᵀy`. |
| `optimality_sound` | A primal feasible point attaining the dual bound is globally optimal. |
| `farkas_sound` | `y ≥ 0`, `Aᵀy = 0` and `bᵀy < 0` contradict feasibility. |
| `integer_split_covers` | Every integer is at most `k` or at least `k + 1` for an integer split point `k`. |
| `restricted_optimality` | An optimum of a relaxation that belongs to a restricted domain is optimal there. |
| `integer_value_iff` | The decidable test for an integral rational value agrees with existence of an integer representing it. |
| `tree_sound` | Induction over a complete proof tree establishes a bound or a contradiction for every feasible mixed-integer point. |
| `mip_optimality_sound` | A root-feasible incumbent and a tree whose leaves cannot improve upon it prove mixed-integer optimality. |
| `mip_infeasibility_sound` | Without an incumbent, a complete tree of infeasible leaves proves that the mixed-integer domain is empty. |

The [proof audit](../scripts/check-proofs.sh) scans for unapproved proof shortcuts, runs the build and inspects the axiom dependencies listed by [Audit.lean](../proofs/Audit.lean). It permits only `propext`, `Classical.choice` and `Quot.sound`. The current audit also requests normalization theorems from [Normalization.lean](../proofs/OptimizeProofs/Normalization.lean). Historical runs do not establish that the current development passes every check.

## How an integer tree works

The root model contains the original bounds, row order, objective and variable kinds. A split on integer variable `xᵢ` replaces one bound in each child. The left bound becomes `min(old_upper,k)`. The right lower bound becomes `max(old_lower,k+1)`. All other rows and ancestor restrictions remain in place. The proof uses `feasible_replace_row` and the split inequalities to justify inclusion in the corresponding child.

Each objective-bound leaf needs a dual certificate no better than the incumbent. Each infeasible leaf needs a Farkas contradiction. The incumbent must satisfy the original constraints and variable domains, including exact binary membership. If the relaxation certifies an optimum and that point satisfies every discrete restriction, restricted optimality can also establish the claim.

The exporter checks tree structure starting from node zero. It rejects cycles, shared or missing children, unreachable nodes, noninteger cuts and splits on continuous variables. The proof representation allows up to 4,095 nodes and depth 1,024. These are evidence limits. The normal MILP search budget is lower.

## Reproducing a concrete check

This is an **experimental maintainer workflow**. A current checkout may fail while the unfinished bridge is under development. Use the pinned Lean toolchain and run from the repository root. For an ordinary solution check, use [`oa verify`](optimization-guarantees.en.md#read-a-result).

```sh
cargo build --locked -p optimize-cli -p solver-checker -p solver-lab --bins
./scripts/check-proofs.sh
work=$(mktemp -d)
target/debug/optimize-anything solve examples/production.json \
  --json --output "$work/production.json"
python3 scripts/export-lean-certificate.py "$work/production.json" \
  --output "$work/Production.lean" --check
```

[The exporter](../scripts/export-lean-certificate.py) converts `ge` rows by negation, splits equalities into two inequalities and appends the upper and lower bounds of each variable. It negates minimization objectives. It records the SHA-256 digest of the input bundle's exact bytes. The newer code also embeds the input JSON and attempts to connect [its Lean decoder](../proofs/OptimizeProofs/JsonModel.lean) and the normalized proof to the original model.

With `--check`, the exporter copies proof sources into a fresh temporary project, rebuilds the theory, checks file digests and audits the generated declaration. It avoids trusting precompiled files from the working directory. The expected theorem is one of `checked_optimum`, `checked_infeasible`, `checked_integer_optimum` and `checked_integer_infeasible`. A generated file alone is insufficient. Require a successful command exit and a checked theorem for the intended model. A timeout or a failed build establishes no claim about the model.

The [manual workflow](../.github/workflows/formal-proofs.yml) includes a Lean build, `leanchecker` and regression suites. To run the certificate-specific tests after building the fixtures, use

```sh
python3 tests/proofs/lean_smoke.py
python3 tests/proofs/mip_lean_smoke.py
```

The regressions exercise feasible and infeasible models, negative and rational coefficients, nested branches, malformed trees, changed witnesses, forged multipliers and altered compiled caches. A previously successful run covers only its inputs and revision.

## What remains trusted

- The checked statement refers to its mathematical model. Inspect the objective, domains, rows, bounds and input digest. A matching digest identifies bytes but cannot establish that model translation is correct.
- The current [JSON parser](../proofs/OptimizeProofs/Json.lean), model bridge and implementation work need fresh validation. File handling, the exporter, translation from flat node arrays and the Rust parser and arithmetic remain relevant to the trust boundary.
- Rust uses checked `i128` arithmetic. The LP and MIP theorems in Lean use arbitrary-precision rationals. Resource exhaustion in either system can prevent a result.
- The Rust checker continues to report `kernel_formally_verified: false`. The experimental `--require-lean` option covers specific LP and MIP proofs. It does not certify feasibility-only, quadratic, polynomial or combinatorial evidence in the extended protocol.
- Only a human review of the model can establish whether it captures the intended decision. See the [CLI guide](guide.md) and the [development plan](../PLAN.en.md).

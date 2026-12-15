# Formal verification and its limits

**English** · [简体中文](formal-verification.md) · [Overview](../README.md) · [Solver guarantees](optimization-guarantees.en.md) · [RSI experiments](rsi.en.md)

**The [research plan](project/index.html#mission) calls for resuming formal verification.** We want RSI to propose algorithms together with proofs of when their results are valid. The CLI and routine RSI runs still use the independent Rust checker without requiring Lean. An end-to-end proof covering JSON decoding, model translation and the Rust checker remains open.

## How to check a partially explored tree

In [round 10](rsi-v10/README.md) the solver can stop early and still improve its lower bound. A split on integer `x[j]` covers both `x[j] ≤ k` and `x[j] ≥ k+1`. Every terminal box needs a valid lower bound, including boxes that the solver never explored further. The weakest leaf determines the tree bound. For example, on `neos5` this raises the bound from 13 to 13.75. The best checked solution costs 15. An optimality claim would require closing the remaining 1.25.

The [Lean theorem](project/MixedV10.lean) checks the integer disjunction and the rational row and variable bounds. The [example](rsi-v10/example.lean) checks one complete exported certificate from the follow-up. The [independent replay](../tools/rsi/v10/verify.py) also checks the serialized tree, combines its bound with the root bound and reuses round 7's lattice rule when all paid variables are integral. Lean starts at the decoded rational model. Parsing, search code and export are outside this proof.

```sh
python3 -S tools/rsi/v10/export_lean.py --check
(cd proofs && lean ../docs/project/MixedV10.lean && lean ../docs/rsi-v10/example.lean)
```

## What changed in rounds 8 and 9

[Round 8](rsi-v8/README.md) revisited the open example below. For `packing-20-3104`, the original profit 1,461 is now proved optimal. The [packing theorem](project/PackingV8.lean) shows when a nonnegative weighted sum of capacity rows and a strict cost cutoff excludes all completions of a prefix. The [Python checker](../tools/rsi/v8/verify.py) applies the rule and enumerates the remaining assignments. Lean does not verify this enumeration or its indexing.

In [round 9](rsi-v9/README.md) the LP checker works in the original coordinates. For each row price and reduced cost it chooses the interval endpoint giving the smallest contribution. The [concrete Lean proof](rsi-v9/example.lean) checks one exported LP. Parsing and agreement with the original MPS require separate checks.

```sh
python3 -S tools/rsi/v9/export_lean.py --check
(cd proofs && lean ../docs/project/PackingV8.lean && lean ../docs/rsi-v9/example.lean)
```

## Check an integer solution with an open gap

In [round 7](rsi-v7/README.md), `packing-20-3104` returned profit 1,461 and a proven upper bound of 1,475. The minimization model encodes negative profit. The [Lean replay](rsi-v7/example.lean) proves the returned point is feasible and no feasible integer solution can cost less than −1,475. At most 14 profit units remain.

The [theorem](project/IntegerV7.lean) accounts for negative reduced costs at explicit upper bounds. It permits rounding to a positive step only when all integer costs are multiples of it and all continuous costs vanish. The parser, exporter, heuristic and separate residual enumeration are outside the theorem.

```sh
python3 tools/rsi/v7/export_lean.py --check
(cd proofs && lean ../docs/rsi-v7/example.lean)
```

## Replay a linear programming proof from round 6

On the synthetic [round 6](rsi-v6/protocol.json) problem `dense-16-2403`, v5 hit its arithmetic limit in all four trials. v6 returned the same exact proof each time. The [standalone Lean file](rsi-v6/example.lean) proves that the minimum is **−42627/16** (−2664.1875). With elan installed, run these commands from the repository root.

```sh
python3 tools/rsi/v6/export_lean.py --check
(cd proofs && lean ../docs/rsi-v6/example.lean)
```

To minimize `cᵀx`, assign each row a price `yᵢ`. A lower-bound row needs a nonnegative price, an upper-bound row needs a nonpositive price, and an equality allows either sign. If `Aᵀy ≤ c`, then `NetlibV6.weak_duality` gives `bᵀy ≤ cᵀx` for every feasible point. When a feasible point attains that lower bound, `NetlibV6.optimality_sound` proves it globally optimal.

The [exporter](../tools/rsi/v6/export_lean.py) regenerates the MPS input, checks its digest and matches all four paired trials with the archived certificate. It runs the [independent Python checker](../tools/rsi/v6/verify.py) and compares the generated Lean source with the published file. Lean then checks `V6Replay.confirmed` for the 16 rows and 16 nonnegative rational variables encoded there. This theorem covers the mathematical model in that file. The MPS parser, exporter, Python and Rust implementations and other instances remain outside its scope.

The [general theorem](project/NetlibV6.lean) also includes a small worked example. The minimum of `3a + b + z` with `a + b = 3`, `a − b ≥ 0`, `b ≤ 3/2` and nonnegative variables is 6 at `(3/2, 3/2, 0)`. The file rejects a wrong price sign and a negative reduced cost.

## Replay a knapsack proof from RSI

On [round 5](rsi-v5/README.md) regression case 702, v4 found a feasible profit of 3,934. The [v5 certificate](rsi-v5/example.lean) proves that 3,941 is attainable and no feasible selection earns more. With elan installed, run this command from the repository root.

```sh
(cd proofs && lean ../docs/rsi-v5/example.lean)
```

The file contains the [general theorem](project/KnapsackV5.lean), a 64-item model and a 49-node proof tree. Lean checks `V5Replay.confirmed` for the model in that file. The exporter, JSON translation, Rust implementation and other cases remain outside this proof.

## Check one global optimum

The [worked example](project/index.html#proof-example) uses MINLPLib `st_e01`. The [benchmark run](rsi-tracks/results.csv) used a Bernstein bound. A separate [Lean proof](project/StE01.lean) starts from a manual transcription of the [GAMS model](https://minlplib.org/gms/st_e01.gms). With elan installed, run this command from the repository root.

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
- Only a human review of the model can establish whether it captures the intended decision. See the [CLI guide](guide.md) and the [development plan](plan.md).

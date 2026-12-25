# RSI v55 · Proving optimality in ten-resource knapsacks

[简体中文](README.zh-CN.md) · [12 new models](external.md) · [Timing check](reserve.md) · [250-item stress test](stress.md) · [Interactive gaps](https://smu-diga.github.io/optimize-anything/progress.html#batch-study)

**On twelve new knapsacks with 100 binary choices and ten resources, v55 proved every optimum twice. v54 proved none. Both versions earned the same profit on each model.** On mknapcb4-10, for example, both earned 22,702. v54 certified a ceiling of 22,887. v55 excluded every plan worth at least 22,703. HiGHS reported one numerical optimum. Against HiGHS, v55 earned more on seven models and tied on five. It certified tighter ceilings on eleven and tied on one.

| 12 new models, two 10-second runs each | v54 | v55 | HiGHS 1.10.0 |
|---|---:|---:|---:|
| Plan and bound | 12/12 | 12/12 | 12/12 |
| Own gap ≤ 1% | 12/12 | 12/12 | 8/12 |
| Optimal | 0/12 | 12/12 | 1/12 |
| Mean gap | 0.404% | 0% | 0.730% |
| Largest gap | 0.815% | 0% | 1.676% |
| Median time | 7.84 s | 0.78 s | 8.74 s |

Both CLI versions used `--adaptive`, HiGHS for continuous relaxations, their own integer search and exact replay. Standalone HiGHS reports numerical results. The clock covered cold start through exit. A separate verifier also checked every certificate outside the clock. Scores combine the lower profit and higher ceiling of both runs. The timing sessions were separate and machine load can vary. [Commit 416cf1d](https://github.com/SMU-DIGA/optimize-anything/commit/416cf1d63e5b2de7e9a1f7fe5c781b9759c366c1) fixed the algorithm, binary digest and [protocol](external-protocol.json) before testing the candidate. All four models in each capacity group improved, passing this round's criteria.

## Where the result stops

- **Time allowance.** The original HiGHS worker reserved 1.3 seconds for shutdown. With ten full seconds inside HiGHS, it reported 3/12 numerical optima and a mean gap of 0.676%. Nineteen of those 24 launches exceeded the original wall limit. [Both measurements](reserve.md) are reported separately.
- **Size.** We also ran six 250-item, ten-resource models. Beyond the new search's 128-item limit, the CLI falls back to the previous method. All three engines left all six open. Both CLIs delivered a plan and bound on 5/6, HiGHS on 6/6. Both CLIs timed out twice on mknapcb5-28. Mean gaps on the [five shared models](stress.md) were 0.214%, 0.214% and 0.296% respectively.
- **Transfer.** The twelve new models share the development set's OR-Library family, size and resource count. This tests transfer within that family. General mixed-integer performance, other families and the gap to COPT need separate comparisons. The default remains v43.
- **Next test.** Reserve enough time to return a verified plan on larger problems. Then test simultaneous price inequalities on partial assignments to reduce the number of combinations admitted by a single price. Evaluate delivery, profit and certification separately on new sizes and sources.

## Try the CLI

Set up highspy and NumPy as described in the [guide](../guide.md). Verification needs the same CLI, Python's standard library, the original model and the certificate.

```sh
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
"$OA_BIN" solve docs/rsi-v55/batch.mps --adaptive --rsi-trace --json --output proof55.json
"$OA_BIN" verify proof55.json --model docs/rsi-v55/batch.mps --json
```

The [seven-resource example](batch.mps) has seven groups of four items. Each item consumes three units in its own group and one in each of the other six, earning at most nine. Total capacity is 7 × 17 = 119, enough for at most 13 items. Choose two high-profit items in each of the first six groups and one in the last to earn 117. The MPS minimizes negative profit, so the CLI returns objective and lower bound −117. The certificate's `target=118` excludes every higher integer profit.

## Algorithm

For a feasible binary vector x, let Ax ≤ b and profit be cᵀx. Choose nonnegative integer prices y, set S = 10⁶ and r = Sc − Aᵀy. The baseline z takes only items with rⱼ > 0. Write U = yᵀb + Σ max(0,rⱼ). Expanding both sides gives

```text
U − S cᵀx = yᵀ(b − Ax) + Σ |rⱼ| [xⱼ ≠ zⱼ] .
```

A plan earning at least T must keep the two terms on the right within U − ST. The core consists of up to 19 items with the smallest |rⱼ|. Enumerate affordable deviations on the remaining items in increasing index order after sorting by loss. For a fixed outer assignment, let q be the residual capacity, G the remaining loss budget and h the profit still needed from the core.

1. **Filter whole assignments.** The [price generator](../../tools/rsi/advance/prices55.py) reoptimizes partial continuous relaxations on sampled assignments and favors prices that exclude more samples. Any nonnegative integer vector w satisfying `wᵀq + Σcore max(0, Scⱼ − wᵀAⱼ) < Sh` excludes every completion of this assignment. Floating point only proposes prices. The verifier recomputes the inequalities with integers.
2. **Charge for unused capacity.** The [Rust index](../../crates/optimize-cli/src/batch55.rs) recursively partitions up to 524,288 core assignments by profit or load. Each group stores minimum and maximum loads, maximum profit and minimum disagreement loss L. Reject groups with minimum loads above q or maximum profit below h. Given the vector M of maximum loads, every feasible member leaves at least max(0,q−M) unused. Reject the group if `L + yᵀmax(0,q−M) > G`. The extrema can come from different assignments. Equality must survive.
3. **Check remaining choices.** Test every member of a surviving leaf of up to eight assignments. [Search](../../tools/rsi/advance/scan55.py) can raise the target when it finds a better plan. [Replay](../../tools/rsi/advance/batch55.py) rebuilds the index from the original model, prices, width and final target. Only a completed exclusion proves a ceiling of T−1. Interruptions, invalid inputs and work limits fail closed.
4. **Scope.** Automatic selection requires `--adaptive`, 20–128 binary items and 7–12 nonnegative integral upper rows, each covering at least half the items. Item profits, capacities, coefficients and integer prices are at most 10⁹. Each row sum must fit a signed 32-bit integer. The kernel checks a conservative bound for price arithmetic in 128 bits. Each certificate allows up to 24 extra prices, eight million outer assignments and 220 million group visits.

## Which rules saved work?

On the [six development problems](ablation.csv) that v54 left open, v55 proved all six optimal twice at the original profits. Median time fell from a historical 7.70 s to 0.77 s. The following experiment held the final target and core fixed, replaying each distinct recipe once per configuration.

| Totals across six models | Groups visited | Core assignments checked individually |
|---|---:|---:|
| Full algorithm | 41,125,822 | 2,749,016 |
| Extra prices disabled | 137,262,253 | 3,068,704 |
| Unused capacity test disabled | 160,916,794 | 14,741,744 |

The extra prices filtered 3,079,119 of 3,594,937 outer assignments, reducing group visits by 70.04% compared with disabling those prices. With the prices active, the unused capacity test reduced visits by 74.44% versus disabling that test. Disabling both exceeded the replay limit on a development case, so the comparison reports the two complete single-rule ablations. [Counts](ablation-counts.csv) · [Summary](ablation.json) · [Journal](ablation-trials.jsonl.gz)

## Proofs and independent checks

The [Lean theorems](../../proofs/OptimizeProofs/BatchBound.lean) cover arbitrary eligible models, complete core partitions, price filters, group pruning and fixed-target verification. Differential checks covered 380 targets and 2,622 outer assignments. The [proof scope](../formal-verification.en.md) leaves full equivalence of the production parser, fixed-width Rust arithmetic and dynamic search to Lean open.

An [independent checker](../../tests/proofs/core55_archive.py) decoded the source data and compared each coefficient to the MPS. It reordered items by losses across all prices and branched directly on 100 variables. Across 24 launches it confirmed all optima in 360,001,684 prefix visits. Lowering the exclusion target to the submitted profit led to a fresh counterexample in every run. A separate packaged CLI run proved all [47 other historical models](../../tests/cli/batch55_regression.py) optimal once.

```sh
python3 -S scripts/check-equivalence.py
python3 -S tests/proofs/batch_bound_smoke.py
python3 -S -m tools.benchmarks.external54 --download
python3 -S -m tools.benchmarks.external55 --download
python3 -S -m tools.benchmarks.external55 --replay
python3 -S -m tools.benchmarks.ablation55 --replay
python3 -S tests/proofs/core55_archive.py --run
```

[Protocol and reproduction](external.md) · [All 72 launches](external-trials.jsonl.gz) · [Per-model scores](external.csv)

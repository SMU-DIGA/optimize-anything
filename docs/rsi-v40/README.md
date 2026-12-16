# RSI v40 · From purchase plans to infeasibility proofs

[中文](README.zh-CN.md) · [New applications](transfer.csv) · [Earlier models](regression.csv) · [Ablation](ablation.csv) · [Theorems](../../proofs/OptimizeProofs/RowSupport.lean)

**Can we use the fact that a single equality cannot be satisfied to prune safely and deliver more plans?** We proved the pruning rule sound. The full search delivered four more plans on previously seen models. We measured no improvement on 20 new synthetic applications. Solution cost and optimality proofs still trail HiGHS.

## Try two models that differ in one line

Run from the repository root with Python 3.10+ and Cargo. MPS solving uses numerical dependencies. Replay uses the Python standard library. If the dependencies are already installed, point `OA_MPS_PYTHON` at that environment.

```sh
cargo build --release --locked -p optimize-cli --bin oa
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
./target/release/oa solve docs/rsi-v40/kits.mps --output kits.json
./target/release/oa verify kits.json --model docs/rsi-v40/kits.mps --json
./target/release/oa solve docs/rsi-v40/shortage.mps --output shortage.json
./target/release/oa verify shortage.json --model docs/rsi-v40/shortage.mps --json
```

The [purchase model](kits.mps) requires exactly nine units. Choose at most one pack of each type, with sizes 1, 2, 3, 3, 5 and 5. X, B and D supply nine units at cost **9**. The lower bound is also 9, so the claim is `exact_integer_optimal`. Keep the original MPS file and the certificate. Large models show a preview. Add `--json` when solving for the full `result.columns` and `result.solution`. A lone `certified_lower_bound` leaves the user without a plan.

The [shortage model](shortage.mps) changes HOLD from 0 to 1. The result is `exact_infeasible`. The CLI shows verified implications and the conflicting constraint. It skips free N rows and starts at one. The certificate under `evidence.contradiction` and JSON `conflict_preview` use zero-based indices. Previews show up to eight steps and omit formulas that are too long or ambiguous.

1. On DEMAND, X=0 would require making 9 from 2, 3, 3, 5 and 5. That is impossible, forcing X=1.
2. SOURCE requires X + RESERVE = 1, forcing RESERVE=0.
3. HOLD requires RESERVE=1, a contradiction. The [CLI test](../../tests/cli/advance_mps.py) changes the first step to X=0 and checks that verification rejects the altered proof.

## Technical contribution and scope

[Dynamic programming for knapsack propagation](https://mat.tepper.cmu.edu/trick/annals03.pdf) and [LP diving](https://www.scipopt.org/doc/html/DIVINGHEUR.php) have precedents. The contribution here is a checkable combination, a family separating the strength of the filters and a replayable refutation format. We make no priority claim for the underlying techniques.

* The [search filter](../../tools/rsi/advance/support40.py) scales bounded integer equalities exactly, shifts by minimum activity and reverses negative terms. For multiplicities m, take the smaller of residual demand d and Σwm − d. Discard steps larger than this target. Check divisibility by the remaining gcd and the capacity for a single weight, then compute attainable sums by bitset. Removing one unit and trying zero and one once per distinct binary weight covers all interchangeable slots. Only affected rows re-enter the queue. If the reduced target exceeds 2,048 or the algorithm needs more than 256 shifts, unresolved values remain available.
* The [first-plan search](../../tools/rsi/advance/search40.py) runs on eligible models without an incumbent. It ranks variables by LP values and equation structure, tries batches while keeping single-variable alternatives and can restart with a feasibility objective. The default CLI uses HiGHS for continuous relaxations only. Every plan faces exact checks against the original model. Time allocation on large models also changed. The full version comparison cannot isolate individual effects.
* Only propagation from an empty root can propose global infeasibility. The [independent checker](../../tools/rsi/advance/rowproof40.py) reconstructs each rational row, uses binary grouping of multiplicities, excludes the opposite value at each step and checks the final conflict. It rejects proofs beyond its budget. It requires no search bitsets, floating-point LPs or branch history.
* [Lean](../../proofs/OptimizeProofs/RowSupport.lean) proves `trial_iff`, `prune_preserves`, `packed_bits_iff` and `refute_sound` over the input classes in their hypotheses. Each row projection must include all remaining original solutions. [Differential tests](../../tests/proofs/row_support_smoke.py) compare 13,716 outputs on 4,572 rows. Parsing, index mapping, budgets and full Rust, Python and Lean program equivalence remain open.

### Where does the bitset outperform gcd filtering?

For binary variables consider `2x + 3(a+b) + 5(c+d) + 19 Σzᵢ = 9 + 19k` with 2k tail bits. The first five terms total between 0 and 18 and must equal 9 modulo 19, yet they cannot make 9. The theorem `separation_family` holds for any integer k and even an arbitrary integer tail sum. For k=0…108, [production tests](../../tests/rsi/advance_support40.py) confirm that interval and strengthened gcd checks retain both choices for every variable, while the full filter detects a conflict. At k=108 the unconditional query exceeds budget but both conditional queries on a weight-19 bit fit. At k=109 this pass conservatively leaves the row unresolved.

[Exhaustive checks](strength.json) cover all 5,005 multisets of up to six binary weights from 1 to 9, enumerating 242,815 assignments. Of 150,150 residual demands, 52,063 were impossible. Interval, conventional gcd, strengthened gcd and full bitsets detected 10,010, 14,441, 36,098 and 52,063 respectively. The full filter made zero false deletions on this finite single-row test.

The [fixed-budget ablation](ablation.json) uses the same branching rule, seed and cap of 128 LP calls per standalone dive. On nine earlier misses where a HiGHS rerun consistently found plans, all four variants solved the same four. Disabling propagation took 809 calls. Interval, strengthened gcd and full filtering each took 777. On the synthetic models all delivered 16/20 in 1,140 calls each. **The bitset saved no additional LP calls and delivered no additional plans.** This experiment measures one component. It cannot rank CLI speed.

## Distance to HiGHS

The [frozen panel](transfer-protocol.json) has five instances each of staffing, production, shipping and blending, with 109 to 915 variables. Each has a constructed feasible solution withheld from the engines. It supplies no reference optimum. Each engine ran two cold processes per case at ten seconds each, one solver thread and two queues. Timing includes startup, input, solving, export and shutdown. Independent replay is separate. HiGHS 1.10.0 reserves 1.3 seconds for shutdown. Both runs must qualify. Timings across sessions are descriptive.

| New applications | v39 | v40 | HiGHS |
|---|---:|---:|---:|
| Consistent plans | 19/20 | 19/20 | 20/20 |
| Own gap ≤ 1% | 5/20 | 5/20 | 15/20 |
| Optimal | 5/20 | 5/20 | 15/20 |
| Median of per-model median times | 1.65 s | 1.64 s | 1.76 s |

The gap combines the larger cost and smaller bound, normalized by max(1, absolute cost). The CLI checks exact rational certificates. Standalone HiGHS reports numerical results. All 40 CLI certificate pairs matched across versions. On the 19 shared successes, v40 recorded one win, six ties and 12 losses by worst cost against HiGHS. The median relative cost difference was +1.24%. On blending-4 the costs were 2,889 and 1,574, a premium of 83.5%. Only HiGHS delivered a plan on blending-3. Both engines established or reported optimality on all five staffing problems. See the [scores](transfer.csv) and [journal](transfer-trials.jsonl.gz).

On [97 previously seen models](regression.json) v40 ran three times at ten seconds against historical v39 scores. Among 38 published optima from the earlier 42, consistent plans rose from 18 to 22, with five still within 1% of the reference. The [separate HiGHS rerun](../rsi-v39/reserve.json) reached 23 and eight. All four gains have neos names. Of the 18 shared plans, seven cost less and eleven tied. On the 50 known optima from 55 development cases the counts stayed at 41 consistent and 16 within 1%. Of 291 attempts, [288 certificates](regression.jsonl.gz) were replayed and one oversized input rejected three times. The [neos-1223462 conflict](../rsi-v39/README.md) stays in the denominator with no credit for infeasibility. These panels cannot establish generalization.

## Reproduce and extend

```sh
python3 -S -m tools.benchmarks.transfer40 --replay
python3 -S -m tools.benchmarks.row_strength40 --check
python3 -S -m tools.benchmarks.ablation40 --check
python3 -S -m tools.benchmarks.audit40 --check
bash scripts/check-proofs.sh
python3 -S tests/proofs/row_support_smoke.py
```

With the original model caches, run `python3 -S -m tools.benchmarks.audit40 --replay` and `python3 -S -m tools.benchmarks.ablation40 --replay` for the earlier models and [ablation witnesses](ablation-trials.jsonl.gz). Rebuild the new applications from scratch with `python3 -S -m tools.benchmarks.transfer40 --export /tmp/oa-v40-inputs`. See the [collector](../../tools/benchmarks/transfer40.py) and [run summary](transfer.json).

The [frozen source](https://github.com/SMU-DIGA/optimize-anything/commit/9c2c88a1b9e20c371c7a4ebce776442042184ce4) produced the measured binary with digest prefix `00388d84`. A subsequent guard prevents fractional LP bounds overriding a propagated integer value. None of the 116 readable models had such a variable. The macOS arm64 package executable with conflict previews (`05a9e84b`) reproduced all 40 synthetic certificates. Original timings remain intact. This round has no release tag.

Next, test a neighborhood that jointly adjusts discrete switches and continuous quantities. Check whether it reduces the largest cost overruns without sacrificing existing plans or bounds at equal budgets. Freeze the candidate before using new application families and public models. Report timeouts and missing plans separately. These 20 models are now development data.

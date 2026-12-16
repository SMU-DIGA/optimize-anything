# RSI v41 · Changing switches and quantities together

[中文](README.zh-CN.md) · [New cases](transfer.csv) · [Follow-up](stress.csv) · [Earlier cases](regression.csv) · [Ablation](ablation.csv) · [Lean proofs](../../proofs/OptimizeProofs/BlockRecourse.lean)

**The candidate failed the prespecified test. v40 remains the default.** Both versions produced the same costs and bounds on 20 new synthetic problems. OA matched 19 HiGHS costs, but its own bounds guaranteed a gap of at most 1% on just one. Try the optional `--joint` search on MPS models that link switches to production or flows.

## Try a blending problem

Run from the repository root with Cargo and Python 3.10 or later. If you already have the numerical dependencies, set `OA_MPS_PYTHON` to that environment’s interpreter.

```sh
cargo build --release --locked -p optimize-cli --bin oa
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
demo=$(mktemp -d)
python3 -S -m tools.benchmarks.transfer40 --export "$demo/inputs"
./target/release/oa solve "$demo/inputs/blending-4.mps" --joint --output "$demo/plan.json"
./target/release/oa verify "$demo/plan.json" --model "$demo/inputs/blending-4.mps" --json
```

On this development problem the cost fell from 2,889 to 1,757, a saving of 39.18%. That still costs 11.63% more than the earlier HiGHS result of 1,574. The certificate gives a global lower bound of 223469/144. Keep the MPS bytes and certificate together. Replay shows all variables and values. Add `--json` when solving to inspect `joint.ran`, `joint.before` and `joint.improved_objective`. Both costs refer to the same invocation. Missing starting costs and improvements appear as null. A fresh search can vary with the remaining time.

## When must all three variables change?

Let binary switches satisfy `x + z = 1`, with continuous flow `y = q x`, `0 ≤ y ≤ q`. Minimize `c z + y` where `c > q > 0`. Starting at the expensive plan `(0,1,0)`, holding any coordinate fixed forces the other two back to their original values. Only moving all three to `(1,0,q)` reduces cost from c to q. Even a single switch flip followed by reoptimizing the flow fails on this family.

1. [Block search](../../tools/rsi/advance/block41.py) freezes outside variables. It selects bounded response variables with at most one response in each original row. Given the integer choices, intersect every row restriction for each response, round inward for integral responses and choose the endpoint favored by the cost coefficient.
2. Dynamic programming tracks exact partial sums for unfinished rows. Charge responses as soon as their cost is known. Paths with identical sums at the same stage admit the same continuations, so only the cheapest prefix is needed. Shifting each row and dividing by a positive common stride reduces table sizes while preserving distinct states.
3. For coupled responses, a [second phase](../../tools/rsi/advance/refit41.py) uses a relaxation to select integer decisions to reopen and leaves continuous variables free. Relaxation-guided neighborhood search has [precedent](https://www.scipopt.org/scip/doc/html/heur__rins_8c_source.php). This round studies the state reduction, exact independent responses and the relative effect of both phases. They use up to 2.1 and 1.25 seconds of remaining time respectively. HiGHS solves continuous relaxations only in the CLI. All trials omitted `--hybrid`. A new plan must pass exact checks on the original model and must improve the incumbent or be the first feasible plan.

[Lean](../../proofs/OptimizeProofs/BlockRecourse.lean) proves interval handling, endpoint optimality, state merging, stride encoding and the separating family. With exhaustive finite layers, state sufficient for future choices and independent bounded responses, `block_optimal` and `block_none_iff` characterize optimality and failure **within the block**. With truncation, `truncated_sound` only guarantees feasibility of a returned plan in that block. Local failure cannot establish global infeasibility. [Differential tests](../../tests/proofs/block_recourse_smoke.py) compare 2,160 signed fractional cases and 316 states in 36 tables. [Production tests](../../tests/rsi/advance_block41.py) include 150 random blocks checked against enumeration. Parsing, extracting states, numerical LPs, scheduling and full equivalence of the Rust, Python and Lean programs remain unproved.

## What transferred?

The [candidate freeze](https://github.com/SMU-DIGA/optimize-anything/commit/ecaa6e74d20cf10a0280887887c8b54f54a4cdda) includes the [acceptance rule and input hashes](transfer-protocol.json). The new panel has five models each of power dispatch, network capacity, irrigation and advertising, with 90 to 306 variables. Constructed feasible plans were withheld and supply no known optimum. Each engine ran two cold processes per case at ten seconds each, one solver thread and two queues. Times include startup, export and shutdown. The CLI replays exact certificates separately. Standalone HiGHS 1.10.0 reserves 1.3 seconds for shutdown and reports numerical results. Timings describe different sessions and loads.

| Both runs must qualify | v40 | v41 | HiGHS |
|---|---:|---:|---:|
| Feasible plan | 20/20 | 20/20 | 20/20 |
| Cost matched HiGHS | 19/20 | 19/20 | Reference |
| Own gap ≤ 1% | 1/20 | 1/20 | 20/20 |
| Optimal | 0/20 | 0/20 | 20/20 |
| Median of per-model median times | 1.54 s | 2.23 s | 0.17 s |

Combine the higher cost U and weaker lower bound L as `(U−L)/max(1,|U|)`. OA’s median gap was 9.75%. On backbone-3 both costs were about 4,604, yet OA’s gap reached 59.55%. Cost comparisons use exact equality between CLI versions and a tolerance of `1e−6 × max(1,|peer cost|)` against HiGHS. Only backbone-4 cost more, at 4,785 versus 4,453, a premium of 7.46%.

The rule required retaining every success for plans, bounds, gaps within 1% and optima, reducing cost in at least two groups, more gains than losses, a nonpositive median paired percentage change and no increase over 1%. All [40 pairs of CLI certificates](transfer-trials.jsonl.gz) matched. Zero gains meant [failure](transfer.json). The following results stay separate.

* **Development.** On [20 earlier applications](regression.json) consistent plans rose from 19 to 20, with a first plan at 1,198 on blending-3. Five shared plans improved and 14 tied. Both versions proved five optima. The [ablation](ablation.json) starts at identical v40 endpoints on ten mixed models. Holding responses fixed and reoptimizing them each tried 1,176 blocks. The former reduced one cost, the latter four and supplied the missing plan. LP refits alone improved three. Together they improved five and supplied the missing plan. Caps were 240 blocks or 1,600 LP calls per case. Combined mode received both budgets. The [journal](ablation-trials.jsonl.gz) isolates components only.
* **Follow-up.** After observing the primary outcomes, we [fixed](stress-protocol.json) six lot-sizing and six multi-site disassembly problems. [Both runs](stress-trials.jsonl.gz) delivered plans on all 12 for all engines. Six costs improved over v40 and six tied, with a median paired change of only −0.0077%. Median premium over HiGHS fell from 5.77% to 5.33%. v41 won one, tied two and lost nine. v40 already had the sole win. HiGHS reported seven optima, OA zero for both versions. See the [summary](stress.json).
* **Repeatability.** On salvage-5 the original cost of 7,333 fell to 6,557 and 6,821. By worse cost the premium over HiGHS at 5,536 fell from 32.46% to 23.21%. The packaged CLI with `--joint` delivered verified plans on all 42 mixed problems and reproduced a recorded cost and bound on 41. The exception was salvage-5. Three alternating pairs of fresh runs with the frozen candidate and package all reached only 7,289, a premium of 31.67%. All [six certificates](sensitivity.json.gz) replayed. The cause remains unresolved.
* **97 previously seen MIPLIB problems.** Three runs per model versus historical v40. Among 63 shared consistent plans, 12 improved, 42 tied and nine worsened. The largest increase was 18.68% on sp98ir. Bounds weakened on toll-like and csched010. The two subsets with reference optima held at 22/38 and 41/50 consistent plans, with 5/38 and 16/50 within 1% of reference. The [journal](regression.jsonl.gz) includes the 20 earlier applications. It covers 331 attempts with 328 certificate replays and one rejected input three times. The [neos-1223462 reference conflict](../rsi-v39/README.md) stays in the denominator without credit.

## Does the cheapest starting plan always lead to a cheaper result?

On salvage-5 it did not. The [single-model diagnostic](../../tools/benchmarks/starts41.py) keeps the v27 incumbent and each strict improvement from the two v28 searches. From each of these 21 starts, run the v39 LP neighborhood search and then the v41 LP refit. The respective caps are 3,000 inner LP calls and 1,600 solves including the initial relaxation. This omits the integer block search. Two fresh collections produced the same [63 vectors](starts.json.gz), all checked exactly on the original model.

| Starting cost | After v39 search | After v41 refit |
|---:|---:|---:|
| 10,185 | 5,594 | 5,594 |
| 10,151 (lowest) | 7,333 | 7,289 |

Across [all 21 paths](starts.csv), the final median was 7,188 and the range was 5,594 to 8,321. Thirteen more expensive starts beat the cheapest start. Of 210 pairs, 109 reversed their cost ranking. All paths share one model and cannot count as independent samples. The 5,594 plan was already available before the v41 refit. Trying all starts after the fact also exceeds one CLI run’s budget. This counterexample establishes sensitivity to earlier choices. The original 6,557 and 6,821 results remain unexplained. A follow-up can test a single start against several distinct starts under the same total budget.

## Audit and next experiment

```sh
python3 -S -m tools.benchmarks.transfer41 --replay
python3 -S -m tools.benchmarks.stress41 --replay
python3 -S -m tools.benchmarks.starts41 --check
"$OA_MPS_PYTHON" -m tools.benchmarks.starts41 --repeat
python3 -S -m tools.benchmarks.audit41 --check
python3 -S -m tools.benchmarks.ablation41 --check
python3 -S -m unittest discover -s tests/benchmarks -p test_ablation41.py
bash scripts/check-proofs.sh
python3 -S tests/proofs/block_recourse_smoke.py
```

For earlier cases, `audit41 --check` checks the archive and scores. Exact replay with `--replay` also requires cached models in `artifacts/v39/blind` and `artifacts/gap/holdout`. The next target is independently checkable lower bounds for flows linked to switches. Compare bound strength at equal call counts, then test repeatability on new cases under repeated timing.

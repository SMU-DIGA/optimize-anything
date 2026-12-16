# RSI v42 · Proving the quality of plans with linked switches and flows

[中文](README.zh-CN.md) · [20 new models](transfer.csv) · [MIPLIB runs](cli.csv) · [Ablation](ablation.csv) · [Multiple starts](starts.md) · [Lean proofs](../../proofs/OptimizeProofs/ResidualCover.lean)

**The candidate passed its prespecified test. The new bounds are enabled by default.** On 20 new synthetic models, 14 lower bounds improved and six tied. All plan costs stayed the same. The median certified gap fell from 9.02% to 3.33%. Seven plans still cost more than HiGHS plans. OA proved one optimum and HiGHS reported 20. Separate cold starts on earlier MIPLIB problems also exposed two cost regressions.

## Check a certificate by hand

Run from the repository root with Cargo and Python 3.10 or later. With existing numerical dependencies, set `OA_MPS_PYTHON` to the corresponding interpreter. Replay uses the Python standard library.

```sh
cargo build --release --locked -p optimize-cli --bin oa
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
./target/release/oa solve docs/rsi-v42/service.mps --output service.json
./target/release/oa verify service.json --model docs/rsi-v42/service.mps --json
```

[Four service sites](service.mps) need 3, 4, 5 and 6 units at unit cost 1. Opening costs are 30, 40, 50 and 60. Each site has flow x and binary switch y with `x ≤ 10 y`. The LP relaxation lets the first site pay just 30% of its fee. In the integer model all four sites must open. At demand d the inequality tightens to `x ≤ d y`. v41 returned a lower bound of 104. v42 reaches 198, equal to the actual cost of 180 + 18. Expect `exact_integer_optimal`.

Keep both the original MPS and certificate. Add `--rsi-trace --json` when solving to inspect stage 42 and earlier stages. The string `final` refers to the final certificate. The stage uses up to 1.25 seconds of remaining time after integer search. It targets nonnegative mixed models with a recognized gate, up to 1,024 columns, 2,048 rows and 24,000 nonzero entries. It may be skipped if time is short, the problem is closed or the structure is ineligible. Trials used neither the optional `--joint` nor `--hybrid`.

## Algorithm and scope

[Aggregation and mixed integer rounding](https://webdoc.sub.gwdg.de/ebook/serien/e/CORE/dp9839.pdf) and [substitution with variable bounds](https://www.scipopt.org/doc-10.0.0/html/sepa__aggregation_8c.php) have precedents. The contribution here is a replayable combination of flow projection, residual rounding and dual pricing on both sides of a split, with measurements for each step.

1. The [separator](../../tools/rsi/advance/separate42.py) can follow a high-activity flow and combine up to eight connected balance equations, cancelling intermediate quantities. If `x ≤ M y` and `x ≤ U` for nonnegative integer y, then `x ≤ min(M,U) y`. A positive flow term may be replaced by gate capacity or kept as nonnegative slack. Negative terms can use unused capacity `M y − x`. Integer variables may be complemented about integral upper bounds.
2. Write the result as `Σ aᵢ yᵢ + s ≥ d` with `s ≥ 0`, nonnegative integers y and signed rational a and d. For positive step δ, use floor quotients in `d = kδ + r` and `aᵢ = qᵢδ + tᵢ`, with `0 < r < δ` and `0 ≤ tᵢ < δ`. The valid inequality is **Σ (qᵢ r + min(tᵢ,r)) yᵢ + s ≥ (k+1) r**. Skip exact multiples of δ on the right. Taking δ larger than positive demand and every nonnegative coefficient caps capacities at demand.
3. Up to six separation passes rank candidates by floating-point violation. An optional integer split prices a common set of cuts separately on each side. The certificate carries operations, original row indices, divisors, prices and an optional split. The [checker](../../tools/rsi/advance/cover42.py) reconstructs rational inequalities, verifies dual prices and variable bounds and takes the smaller child bound when split. Cuts can share gates because the reduced cost calculation accounts for all prices together. Only improvements consistent with the incumbent can replace the current bound.
4. The [Lean theorems](../../proofs/OptimizeProofs/ResidualCover.lean) cover projection, rounding, expansion and composition of valid cuts for all inputs satisfying their hypotheses. `augmented_bound` and `split_bound` connect valid additional rows to the existing Lean translation of the Python bound calculation. For every positive rational d, `separation_family` exhibits capacity 2d and an LP paying for half a switch where the cut requires a whole switch. [Differential tests](../../tests/proofs/residual_cover_smoke.py) cover 1,547 rounding cases, 480 projected rows and 24,570 integer assignments. Byte parsing, source extraction, floating-point selection, scheduling and whole-program equivalence of Rust, Python and Lean remain unproved.

## Frozen test

The [freeze](https://github.com/SMU-DIGA/optimize-anything/commit/8be52741de07808d4a6710053df7deb02394b441) includes the candidate and [protocol](transfer-protocol.json). The 20 new models have 40–180 variables. Constructed plans were withheld and do not establish optima. Both packaged v41 and candidate v42 used their default search, with HiGHS for continuous relaxations. Standalone HiGHS 1.10.0 also searches integer decisions. Each engine ran two cold processes per case at ten seconds each, one solver thread and two queues, including startup, solving, export and shutdown. HiGHS reserves 1.3 seconds for shutdown and reports numerical results. The CLI replays certificates separately. The [120 trials](transfer-trials.jsonl.gz) include 80 CLI certificates. Times are descriptive because sessions and loads differ.

| Both runs must qualify | v41 | v42 | HiGHS |
|---|---:|---:|---:|
| Feasible plan | 20/20 | 20/20 | 20/20 |
| Cost within 1% of HiGHS | 16/20 | 16/20 | Reference |
| Own gap ≤ 1% | 1/20 | 5/20 | 20/20 |
| Optimal | 0/20 | 1/20 | 20/20 |
| Median of per-model median times | 1.26 s | 1.40 s | 0.14 s |

Combine the higher cost U with the weaker bound L as `|U−L| / max(1,|U|)`. The rule required retaining each success for plans, bounds, gaps within 1% and optima, tightening bounds in at least two groups, more improvements than losses, a strictly lower median gap on shared cases and no cost increase over 1%. The [results](transfer.json) passed each condition. With tolerance `1e−6 × max(1,|peer cost|)`, OA tied 13 HiGHS costs and lost seven. On filtration-0 the bound reached cost 1,005. On relief-4 the cost was 3,539 versus about 3,240, a 9.23% premium, while OA’s own gap was 36.28%.

| Five models each | Stronger bounds | v41 median gap | v42 median gap |
|---|---:|---:|---:|
| EV charging | 5 | 10.33% | 0.37% |
| Water treatment | 5 | 5.56% | 4.25% |
| Cloud storage with outages | 0 | 2.74% | 2.74% |
| Relief transport | 4 | 28.69% | 27.31% |

## Earlier models and negative results

* **Components.** Hold 32 earlier synthetic model costs fixed and keep the stronger of the old and proposed bounds. Median gaps for baseline, single rows, aggregation and a further split were 23.48%, 10.64%, 5.65% and 4.60%. The three proposals used 155, 169 and 1,365 LP calls respectively, with at most six passes and relaxed timing guards. They cannot rank speed. On backbone-3 cost remained 4,604 and the gap fell from 59.55% to 5.19%. See [96 proposals](ablation-trials.jsonl.gz) and the [summary](ablation.json).
* **Public component test.** Only 20 of [97 earlier MIPLIB models](public.csv) qualified, all from development. With a separate 1.25-second allocation, four bounds improved, qiu got a first bound, one was weaker, one was late and 13 produced no proposal. Holding old costs fixed, median gap on 62 previously bounded plans with reference optima fell from 37.50% to 35.51%. The [reference conflict](../rsi-v39/README.md) is listed without credit. See the [journal](public-trials.jsonl.gz) and [summary](public.json).
* **Full CLI.** One cold start per version on each of those 20 eligible cases. Sixteen reached stage 42, four bounds improved and all 18 plan costs were retained within that stage. Across separate launches aflow30a rose from 1,321 to 1,336 and neos-1442119 from −181 to −180. Both differences were present before stage 42. On 17 paired results median gap fell from 17.56% to 15.99% but the count within 1% fell from two to one. Here qiu delivered only a plan. Single observations cannot establish the cause. See the [40 runs](cli-trials.jsonl.gz) and [summary](cli.json).
* **Multiple starts.** With [4,600 LP solves per strategy per case](starts.md), assigning half the budget to a second start gave one win, six ties and five losses. This strategy stays experimental. Priorities for the next round are shared capacity across cargo types, joint constraints across outage scenarios and stability under fixed search work.

## Recheck

```sh
python3 -S -m tools.benchmarks.transfer42 --replay
python3 -S -m tools.benchmarks.ablation42 --check
python3 -S -m tools.benchmarks.starts42 --check
python3 -S -m tools.benchmarks.public42 --check
python3 -S -m tools.benchmarks.cli42 --check
python3 -S -m unittest discover -s tests/benchmarks -p 'test_*42.py'
bash scripts/check-proofs.sh
python3 -S tests/proofs/residual_cover_smoke.py
```

For `public42` and `cli42`, replace `--check` with `--replay` to verify against original inputs cached in `artifacts/v39/blind` and `artifacts/gap/holdout`. To generate the new models run `python3 -S -m tools.benchmarks.transfer42 --export /tmp/oa42-inputs` with a new destination directory.

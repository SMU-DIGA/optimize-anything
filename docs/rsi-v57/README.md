# RSI v57 · Matching inside a larger MIP

[简体中文](README.zh-CN.md) · [Explore all 240 models](https://smu-diga.github.io/optimize-anything/progress.html#miplib-study) · [Changes by model](summary.json) · [Proof scope](lean.md)

**On all 240 MIPLIB 2017 Benchmark v2 models the default CLI found feasible points twice on 104 models and proved 14 optima. The packaged v56 rerun reached 95 and 13. Standalone HiGHS reached 124 and 19 alongside v57.**

| Out of 240 | v56 first | v56 packaged | v57 | Paired HiGHS 1.10.0 |
|---|---:|---:|---:|---:|
| Feasible | 96 | 95 | 104 | 124 |
| Finite lower bound | 172 | 172 | 172 | 175 |
| Gap ≤ 1% | 16 | 16 | 17 | 29 |
| Optimal | 13 | 13 | 14 | 19 |
| Infeasible | 2 | 2 | 2 | 1 |
| Unresolved | 225 | 225 | 224 | 220 |
| Capped total over 480 attempts (s) | 4,558.77 | 4,559.88 | 4,539.49 | 4,561.70 |

Under the [frozen protocol](../benchmarks/final/protocol.json) each engine gets two single-threaded cold starts per model in alternating order. Each 10 s deadline covers startup through exit. Only results obtained twice qualify. We use the worse feasible cost and weaker lower bound. Unresolved means neither optimality nor infeasibility was established twice. Every timeout, failure and unsupported input remains in the denominator.

All 352 v57 certificates passed exact replay against original inputs outside the clock. HiGHS reports numerical results. It missed the process deadline in 109 of 480 attempts. HiGHS found feasible solutions on 124 and 121 models in the two earlier campaigns. Timing variation matters. The packaged v56 rerun is the fixed baseline for all changes below. COPT was untested on this track.

## What changed

**Feasible solutions.** v57 retained all 95 previously feasible models and added 9 more, namely `decomp2`, `drayage-100-23`, `drayage-25-23`, `ex9`, `fiball`, `h80x6320d`, `icir97_tension`, `supportcase18`, `supportcase33`. Among 95 common feasible models, cost fell on 11, stayed equal on 80 and rose on 4. Higher costs occurred on `50v-10`, `beasleyC3`, `neos-4738912-atrato`, `rococoB10-011000`.

**Optimality.** v57 kept all 13 previous optima and added `ex9`. Support propagation produced a valid matching and the original model yielded a feasible cost and an exact lower bound of 81. Among models where both versions reported gaps, 11 narrowed, 78 stayed equal and 4 widened.

**Bounds.** Of 172 lower bounds, 9 improved, 161 were unchanged and 2 weakened. The decreases were on `neos-933966` (less than 10⁻¹⁰) and `rmatr200-p5` (about 3244.73 to 3226.66).

**Against HiGHS.** Both engines found solutions on 90 models, OA alone on 14, HiGHS alone on 34. Both finished 5 models, OA alone finished 11 and HiGHS alone finished 15. Neither finished 209. OA still returned only a bound on 70 models.

In both earlier v56 comparisons, 37 models had a HiGHS solution and no OA solution. We used this group to guide development. v57 found solutions on 7 of them (`decomp2`, `drayage-100-23`, `drayage-25-23`, `ex9`, `fiball`, `h80x6320d`, `supportcase18`), leaving 30 unsolved for feasibility. These public models cannot establish performance on unseen problems.

## Sensitivity and transfer

Both diagnostics below isolate the new stage, allowing 1.6 s per input. They omit the initial LP seed and the previous search portfolio. Completion may solve a restricted continuous LP. The results are outside the benchmark totals.

**Order.** We included every new feasible result relative to the packaged baseline. We stripped names, tested the original order and then shuffled rows, columns and terms with seeds 1, 2 and 3. The isolated stage found 8/9 in original order and 18/27 after shuffling. [Stored vectors](permutations.json.gz) use the tested order. [Replay](../../tools/benchmarks/permutation57.py) checks this order and maps each point back to the original MPS. Selecting gains after the run cannot measure a general success rate or isolate causality.

| Model | Original order | Shuffled | Method in original order |
|---|---:|---:|---|
| `decomp2` | 1/1 | 0/3 | cover + repair |
| `drayage-100-23` | 1/1 | 3/3 | matching + corner |
| `drayage-25-23` | 1/1 | 3/3 | matching + corner |
| `ex9` | 1/1 | 3/3 | support |
| `fiball` | 1/1 | 0/3 | cover + repair |
| `h80x6320d` | 1/1 | 3/3 | flow_tree |
| `icir97_tension` | 0/1 | 0/3 | — |
| `supportcase18` | 1/1 | 3/3 | capacity |
| `supportcase33` | 1/1 | 3/3 | cover + corner |

Six models retained solutions under all three shuffles. The cost on `ex9` stayed at 81. Both models relying on repair, `decomp2` and `fiball`, failed on all shuffles, suggesting sensitivity to ordering. The first v56 run already found a solution on `icir97_tension`, and the isolated stage never recovered it. We do not credit that gain to the new algorithm. Compared with the first v56 run the net increase is eight models.

**Fresh synthetic models.** A separate [generator](../../tools/benchmarks/cases57.py) produced 24 feasible inputs after the package freeze. The projection alone found solutions for 6/6 matching models, 0/6 resource models and 0/6 recourse models. It did not activate on any of the 6 network models. Overall it succeeded on 6/24. The generator's planted witnesses never enter the algorithm. [Results and witnesses](transfer.json).

**Next experiment.** When fixing one matching leaves an infeasible residual problem, try exchanging choices along alternating cycles and recheck the completion. Test on fresh capacity and recourse families, keep the previous results visible and rerun the complete MIPLIB track before drawing a performance conclusion.

## How a matching becomes a candidate

In [ring.mps](ring.mps), four positions must use four different items. Every choice costs 1. A matching satisfies the first eight rows, but 16 more rows restrict adjacent positions. A legal ring uses four edges and costs 4. Charging each endpoint half the minimum incident cost gives a lower bound of 4 across eight endpoints. A feasible ring therefore proves optimality.

1. [Python](../../tools/rsi/advance/project57.py) extracts binary rows requiring exactly one choice, drops alternatives ruled out by singleton constraints and retains at-most-one conflicts. If each column joins two vertices, the graph is bipartite and no extra conflicts remain, [Rust](../../crates/optimize-cli/src/project57.rs) solves a minimum-cost perfect matching by shortest augmenting paths. Parallel edges retain distinct identities. Otherwise a bounded search branches on an uncovered row with few available choices to find a conflict-free cover.
2. When the matching spans all variables and the other constraints have a supported implication form, [propagation](../../tools/rsi/advance/support57.py) handles rules such as `xⱼ ≤ Σ xₖ`. It drops j when no compatible k survives. If every remaining alternative at a position uses the same item, that item disappears from other positions. Half the minimum incident cost at each vertex supplies row prices to the original lower-bound checker.
3. To fill in other variables, the solver can try capacity packing, single-source tree flow, direct repair, or a continuous relaxation with the chosen columns fixed followed by integer completion. Acceptance requires exact rational checks of every original domain, integrality condition, row and objective. A failed completion gives no evidence of infeasibility.

### Pricing a choice

Fix the variables outside the projection and set projected columns to zero. Let Δⱼ be the change in the number of violated rows when choosing j alone. The integer score for the local search is

```text
score(j) = (2mB + 1) Δⱼ + sⱼ        B = 1,000,000
```

Here m counts the rows requiring one choice. The secondary score sⱼ is a rescaled and rounded objective coefficient with magnitude at most B. A cover uses at most m columns, so two covers differ by at most 2mB in secondary score. If at most one chosen column contributes to any row, the changes add exactly and avoiding one violation outweighs any secondary difference. With multiple contributions per row the score is heuristic. Changing the fixed variables also requires a fresh check. A separate ordering can use values from the continuous relaxation. Local scores cannot certify global bounds.

[Lean proofs and scope](lean.md) cover projection, branching, matching, the pricing condition, support propagation, endpoint prices and tree flow conservation. This round adds 36 general theorems. Differential tests compare Lean, Python, Rust and enumeration on 101 small models containing 225 local covers. End-to-end equivalence for production Rust and Python remains open, with `kernel_formally_verified=false`.

The [OptinAGI article](https://optinagi.blog/posts/agentic-mip-solvers-one-upgrade-later/) inspired this experiment. The default CLI selects methods by matrix structure without consulting model names or reference answers. All reported scores come from our complete runs.

## Data and reproduction

v56 · [CSV](../benchmarks/final/miplib-v56.csv) · [JSON](../benchmarks/final/miplib-v56.json) · [960 trials and certificates](../benchmarks/final/miplib-v56.jsonl.xz)

v56-package · [CSV](../benchmarks/final/miplib-v56-package.csv) · [JSON](../benchmarks/final/miplib-v56-package.json) · [960 trials and certificates](../benchmarks/final/miplib-v56-package.jsonl.xz)

v57 · [CSV](../benchmarks/final/miplib-v57.csv) · [JSON](../benchmarks/final/miplib-v57.json) · [960 trials and certificates](../benchmarks/final/miplib-v57.jsonl.xz)

The solver source is [bb1c15f](https://github.com/SMU-DIGA/optimize-anything/commit/bb1c15f). The evaluated arm64 macOS package has SHA-256 `34b013c47e7f9a881d0899f265ff8e92c86ee521242cc9154bf8b1c5af4faf98`. Use the [guide](../guide.md) to prepare Python 3.10.10 with highspy 1.10.0 and NumPy 2.2.6. The default CLI may call HiGHS for continuous LPs. It does not use the hybrid MIP option.

```sh
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
export OA_MPS_PYTHON="$PWD/artifacts/rsi/advance/env/bin/python3"
"$OA_BIN" solve docs/rsi-v57/ring.mps --rsi-trace --json --output proof57.json
"$OA_BIN" verify proof57.json --model docs/rsi-v57/ring.mps --json
python3 -S tests/cli/project57.py
python3 -S tests/cli/support57.py
python3 -S tests/proofs/project57_smoke.py
python3 -S scripts/check-equivalence.py
```

Use the repository revision containing this report. The first three commands below check the pinned archives, transitions and synthetic points offline. The remaining commands need all inputs. The last command starts a new timed campaign. Hardware and system load affect counts. The isolated diagnostics import the matching Python sources from this checkout and call the packaged Rust kernel. Their collection scripts check the embedded source bytes against the package.

```sh
python3 -S -m tools.benchmarks.final_eval check
python3 -S -m tools.benchmarks.audit57
python3 -S -m tools.benchmarks.transfer57

python3 -S -m tools.benchmarks.final_eval prepare --track milp
python3 -S -m tools.benchmarks.permutation57
for v in v56 v56-package v57
do
  python3 -S -m tools.benchmarks.final_eval replay --track milp \
    --checker "$OA_BIN" --journal "docs/benchmarks/final/miplib-$v.jsonl.xz"
done
python3 -S -m tools.benchmarks.final_eval run --track milp \
  --binary "$OA_BIN" --python "$OA_MPS_PYTHON" --output artifacts/miplib-v57-reproduction
```

# Five RSI tracks

**English** · [简体中文](README.zh-CN.md) · [Project chart](../../solver-plan.html#tracks) · [Methods](methods.md) · [Results CSV](results.csv) · [Selection JSON](summary.json) · [Evidence JSONL](evidence.jsonl) · [1,500-problem validation](../rsi-validation/README.md)

This lab experiment measures solution quality and proof strength. Its largest gain was on 29 bounded polynomial cases, including convex controls. The candidate proved 22 optima, up from 3. On the nine newly transcribed MINLPLib and CUTEst models, it proved **3 of 9**, up from 1. All nine now have checked feasible points and global bounds. Some bounds remain very loose.

**Scope as of 2026-12-14.** The [Python lab](../../tools/rsi/tracks.py) is separate from the Rust CLI and its release checks. The 211 entries include repeated seeds, teaching examples, synthetic models and development cases. There are 104 training and 107 holdout entries. Both black-box candidates share a baseline, giving 263 comparisons. Two complete runs produced identical CSVs on this machine. We publish the second run. These development splits have been inspected. A new, untouched panel is needed before estimating generalization.

## What changed

| Track | Entries | Evidence or numerical outcome | Training / holdout gains | Lab decision |
| --- | ---: | --- | --- | --- |
| LP and MILP | 35 | Optimality proofs 28 → 29. Both methods also proved 2 infeasibilities and missed FLUGPL. | 2 / 2 | Retain the candidate |
| Convex quadratic | 18 | Optimality proofs 17 → 18. Both proved all 11 public QPs. | 0 / 1 | Keep v4. Only the eight-variable synthetic holdout improved. |
| Bounded polynomials | 29 | Checked points 28 → 29. Proofs 3 → 22. The other 7 have nonzero certified gaps. | 11 / 15 | Retain the candidate |
| Combinatorial | 77 | 25 knapsack, assignment and tour cases, plus 52 schedules. See separate baselines below. | 21 / 14, plus 6 / 8 newly supported inputs | Retain the candidate |
| Black box | 52 | Diagonal CMA-ES beat uniform sampling in 48 trials. Differential evolution won 45. | CMA 25 / 23, DE 22 / 23 | Retain diagonal CMA-ES |

### Where the gains came from

- **Nonconvex search.** On HS71, a rational point satisfies the sphere equality exactly, with objective about 17.01401729. The lower bound is only 4. On HS18 the objective is within 0.000000014 of the bound. On `st_e01` the proof closes at −20/3. These continuous models exercise a small polynomial subset of [MINLPLib](https://minlplib.org/) and [CUTEst](https://github.com/ralna/SIF). General mixed-integer nonlinear optimization remains open.
- **Discrete problems.** On the 11 inputs within v4 limits, optimality proofs rose from 10 to 11. All 14 larger inputs returned checked solutions, 8 with proofs. OR-Library `assign100` closed at 305. TSPLIB `gr17` and `fri26` matched published values 2,085 and 937, with lower bounds 1,652 and 833. Those two results remain open in our checker.
- **Project scheduling.** One serial schedule by job number competes with 64 schedule constructions including that baseline. On the first replicate from each of 48 PSPLIB J30 groups, 30 schedules improved and 18 tied. Matches with the published optimum rose from 16 to 30, while independently closed bounds rose from 16 to 23. The four synthetic cases are separate. This comparison uses more search work. See the matched test below.
- **Black box.** Every method gets 100 × dimension calls. The winner beat the random baseline on all 36 local trials and 12 of 16 actual COCO/BBOB trials. DE won 33 and 12, respectively. The four BBOB functions use a single instance, two dimensions and two seeds. A trial win compares final values and carries no optimality claim. See [algorithms, data sources and verification](methods.md).

### Follow-up with equal construction counts

The [matched test](schedule.csv) gives each method 64 constructions on each of the same 48 J30 instances. Both include the serial schedule first. One method then samples 63 independent topological orders. The other runs large neighborhood search (LNS). They share the seed and the schedule builder. This controls the number of schedules generated. CPU time may still differ.

LNS won **18**, tied **26** and lost **4**. Training was 11/10/3 and holdout 7/16/1 in win/tie/loss order. The four regressions were `j3014_1`, `j3021_1`, `j3025_1` and `j3045_1`. The primary decision above applies to the original serial baseline. LNS fails the zero-regression test against random restarts.

The [propagation check](../../tools/rsi/schedule_propagation.py) tightened 21 lower bounds. With the same schedules and this stronger verification, optimality proofs increased from 19 to 24 for random restarts and from 23 to 30 for LNS. The [replay](../../tools/rsi/schedule_audit.py) runs both searches and checks both witnesses before comparing to reference data. These 48 pairs are an additional diagnostic on existing inputs.

### Linear and convex methods

The [linear candidate](../../tools/rsi/track_linear.py) starts dual simplex at the cost-favored box corner, removes redundant rows and performs up to 2,048 pivots. For rows supported only on integer variables it clears denominators and rounds the right-hand side down to a multiple of the coefficient gcd. This closed the 17-variable odd-capacity model. For a fractional solution it runs a fresh frozen v4 search inside the candidate deadline. The checker verifies an exact v4 proof if present. Otherwise it checks the returned point in the original model and recomputes the relaxation bound. P0033, STEIN27 and MARKSHARE1 gained bounds at unchanged incumbents. [MPS inputs and reference tolerances](../../tools/rsi/public_benchmarks.py) cover three Netlib and four MIPLIB 3 models.

In minimization form with rows `Ax ≤ b` and `y ≥ 0`, the minimum of `c·x + y·(Ax−b)` over the tightened box bounds the feasible objective from below. If the minimum of `y·(Ax−b)` alone is strictly positive, the rows and box are inconsistent. These rational checks also handle maximization by negating the costs.

The [convex candidate](../../tools/rsi/track_convex.py) uses a floating-point primal-dual interior-point predictor to order active sets. It solves rational KKT systems and checks positive semidefiniteness, primal feasibility, multiplier signs, stationarity and complementarity. The [Maros–Mészáros subset](https://github.com/qpsolvers/maros_meszaros_qpbenchmark) uses 11 pinned MAT conversions. Both methods use `xᵀPx/2 + qᵀx`. Add the CSV `objective_offset` to recover the original objective. Both retain finite ±10²⁰ entries where present. The numerical predictor alone can omit them. No claim is made about unbounded models.

## How a candidate advances

1. The [control](../../tools/rsi/track_control.py) checks the v4 build against its source manifest and replays all 45 historical cases with the frozen Rust checker and Dantzig rule. The same 45 are included once each in the 211 entries. Comparing new methods with v4 on those inputs gave 8 gains, 36 ties and one shared miss. A changed baseline aborts the run.
2. Each solver starts in a fresh process with a 10 s deadline. Two repetitions reverse method order, and checked results and candidate evidence must agree. Verification runs outside solve time. An invalid certificate or contradictory bound aborts evaluation. The lab uses Python verifiers for new evidence types. They share some arithmetic with search and have no formal verification. The CLI cannot import those proofs.
3. The [quality gate](../../tools/rsi/track_policy.py) compares each model in its original direction. A gain can add a point, improve an incumbent or strengthen a bound. A weaker bound, lost proof or worse point blocks advancement in that track. A new size counts separately. The track needs a training gain or extension and zero regressions on both splits. Gains elsewhere cannot offset a loss.
4. For black-box trials, require a strict majority of wins and at least as many wins as losses in every function family on each split. Choose the eligible method with most training wins before checking holdout. The other method remains visible for diagnosis. A failed holdout keeps the baseline.
5. These decisions retain experimental methods only. No speed ranking or commercial parity follows. For the separate same-machine COPT and HiGHS evaluation, see [matched MPS results](../scaling/commercial/README.md).

## Reproduce from the repository root

The offline audit uses only the Python standard library. It verifies the frozen inputs and output digests, selection decisions, the 45 archived control outcomes and the CSV. It cannot independently establish that a search ran.

```sh
python3 tools/rsi/tracks.py audit
python3 -m unittest discover -s tests/rsi -p 'rsi_track*.py'
```

The recorded machine used macOS ARM64, Python 3.10.10 and the package versions below. For a fresh reproduction use a stable Rust toolchain, Git and a compatible Python. The build and fetch commands need network access on a fresh checkout. Pick unused build and output directories.

```sh
python3 -m venv artifacts/rsi/tracks-env
. artifacts/rsi/tracks-env/bin/activate
python3 -m pip install numpy==2.2.6 scipy==1.15.3 coco-experiment==2.8.2
python3 tools/rsi/tracks.py fetch
cargo fetch --locked
build=artifacts/rsi/tracks-v4
python3 tools/rsi/build_search.py --version v4 --with-defaults --output "$build"
python3 tools/rsi/tracks.py audit --replay --build "$build"
python3 tools/rsi/schedule_audit.py --check
python3 tools/rsi/tracks.py run --build "$build" --output artifacts/rsi/tracks-new
diff -u docs/rsi-tracks/results.csv artifacts/rsi/tracks-new/results.csv
```

`fetch` checks pinned data hashes. Full replay reconstructs each model, reruns v4, checks stored candidate witnesses and reruns the schedule and black-box methods to verify their outputs under the recorded budgets. `run` repeats all searches. Floating-point search paths and last digits can vary by platform. Report discrepancies before reusing results. The CSV contains rational strings. Treat them as text in spreadsheets.

For an individual model, replace `nonconvex` with `linear`, `convex`, `combinatorial`, `schedule` or `blackbox` as needed. Supply `--build "$build"` to both commands if a fractional MIP needs v4. The black-box methods are `--method random`, `--method de` and `--method cma`. Scheduling accepts `serial` or `lns`. A `null` result means the search returned no witness.

```sh
python3 tools/rsi/tracks.py solve nonconvex examples/nonconvex.json > artifacts/rsi/poly-evidence.json
python3 tools/rsi/tracks.py verify nonconvex examples/nonconvex.json artifacts/rsi/poly-evidence.json
```

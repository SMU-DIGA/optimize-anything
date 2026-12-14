# RSI methods and verification

**English** · [简体中文](methods.zh-CN.md)

These experiments run outside the product solver. A **feasible solution** passes the model checks. A **reference match** reaches a comparison value kept outside the search. **Global optimality** requires a feasible objective equal to an independently checked bound, using exact arithmetic. For minimization the bound is a lower bound, and for maximization it is an upper bound. The black-box experiments report only numerical observations.

Training and holdout labels identify the fixed split in each panel. The inputs and generators are public. Repeated development against a published split limits what it can tell us about unseen problems.

## Combinatorial optimization

The [experimental implementation](../../tools/rsi/track_combinatorial.py) accepts rational costs and scales them to integers when needed. A common denominator may occupy at most 384 bits. The limits below apply to individual inputs. They do not guarantee a particular runtime.

| Problem | Search and limits | What the checker verifies |
| --- | --- | --- |
| 0–1 knapsack | Maximize value with a descending capacity dynamic program. Scale nonnegative weights to a common integer unit and round the capacity down to a multiple of that unit. At most 512 items, 50,000 capacity units and 1,000,000 item-by-capacity states. | Recompute the selected subset's weight and value. Process items in reverse order in the original units, pruning dominated weight–value pairs. The best remaining value supplies an exact upper bound. |
| Assignment | The Hungarian algorithm minimizes cost with one distinct column per row. Each side has at most 128 entries. More rows than columns yields no assignment. | Check the matching and the dual potentials. For every allowed edge, `uᵢ + vⱼ ≤ cᵢⱼ` and `vⱼ ≤ 0`. The sum of all potentials must equal the matching cost. |
| Traveling salesperson, 2–14 cities | Held–Karp subset dynamic programming with the return edge included. | Check the permutation and the full tour cost. Recompute the minimum by exhaustive enumeration through 8 cities, then by memoized suffix search through 14. |
| Traveling salesperson, 15–96 cities | Six nearest-neighbor starts, each with up to 24 best-improvement 2-opt passes. Reversals account for every directed internal edge. | Check a single tour and dual potentials for the assignment relaxation excluding self-arcs. The relaxation permits disconnected cycles, so its bound can be strictly lower than the tour cost. |

The fixed panel uses generated instances with seeds 66201 for training and 89131 for holdout. Training also includes the numeric inputs of three Google OR-Tools v9.12 examples for [knapsack](https://developers.google.com/optimization/pack/knapsack), [assignment](https://developers.google.com/optimization/assignment/assignment_example) and [routing](https://developers.google.com/optimization/routing/tsp). The assignment matrix is transposed so each task occupies a required row. These examples supply data only.

The public panel adds [TSPLIB95](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/TSP-BEST.html) `gr17` for training and `fri26` for holdout, plus [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/assigninfo.html) `assign100` for holdout. The loader checks each file's SHA-256. The two tour files encode explicit symmetric distances in lower-triangular form.

### Resource-constrained project scheduling

The [scheduling experiment](../../tools/rsi/track_schedule.py) minimizes project completion time for nonpreemptive jobs. Each job has one duration and fixed renewable-resource demands. Jobs have topologically ordered IDs. Time is integral, with a zero-duration source and sink.

- **Baseline.** Schedule jobs in ID order. Each job takes the earliest contiguous block that respects its predecessors and available resources.
- **Large neighborhood search.** Build 64 schedules in total. Start with the baseline, then prioritize the longest remaining precedence path. For each further trial release between one and half the ordinary jobs, rounding the upper limit down. Randomly reinsert eligible jobs while preserving the other jobs' relative order. Keep equal or shorter schedules. The two methods have different search budgets.
- **Verification.** Recheck all precedence edges. Sweep resource changes at start and finish times, using intervals `[start, finish)`. For each resource, sum each job's demand times its duration, divide by capacity and round up. The lower bound is the maximum of these resource bounds and the longest precedence path.

The [PSPLIB single-mode](https://www.om-db.wi.tum.de/psplib/getdata.php?mode=sm) subset takes replicate 1 from every J30 parameter group. Odd groups train and even groups form the holdout. Each has 30 ordinary jobs and four resources. The search seed is 7000 plus the group number. The archive and [published OPT table](https://www.om-db.wi.tum.de/psplib/download_solution.php?mode=sm&set=j30&type=opt) have separate pinned hashes. Four local examples use 8, 12, 16 and 20 ordinary jobs, with the smaller two for training.

The [matched audit](schedule.csv) also compares 64 constructions per method and checks a stronger bound. For each candidate deadline from the basic lower bound, propagate earliest and latest starts along the precedence graph in both directions. Two jobs whose combined demands exceed capacity must run in some order. Remove any order that cannot fit. A job must occupy every slot from its latest start to its earliest finish, when that interval is nonempty. Check this compulsory load and prune starts that would add excess demand, excluding the job's own load. Finally, test whether the minimum resource work required inside a time window exceeds capacity times its length. The [implementation](../../tools/rsi/schedule_propagation.py) uses at most 32 passes per deadline and checks at most 128 successive deadlines. A deadline advances the lower bound only if a contradiction is found. A surviving deadline alone leaves feasibility unresolved.

## Black-box optimization

The [search loop](../../tools/rsi/track_blackbox.py) minimizes a scalar function in `[-5, 5]ᵈ`. It evaluates exactly `100d` proposals per method and search seed, including initialization and partial generations. Algorithms see only the dimension, the random generator and the returned function values. They work in the unit box, reflecting coordinates at the walls.

| Method | Parameters |
| --- | --- |
| Uniform random sampling | Independent uniform coordinates on every proposal. |
| Differential evolution | Generational DE/rand/1/bin, population `max(8, 6d)`, scale 0.65, crossover probability 0.9, one forced donor coordinate. |
| Diagonal CMA-ES | Start at the center with step size 0.3 and identity covariance. Use `4 + floor(3 ln d)` samples, positive logarithmic weights on the best half, cumulative step-size adaptation and diagonal rank-one and rank-μ updates. This restricts adaptation to coordinate scales. |

**Local panel.** Shift the origin to a fixed point sampled in `[-3, 3]ᵈ` and apply one seeded rotation in every coordinate plane. Training uses Rastrigin and Ackley in 3, 6 and 10 dimensions. Holdout uses Griewank and Lévy in 4, 8 and 12 dimensions. Griewank scales the transformed coordinates by 100. Each fixed instance uses search seeds 19, 43 and 97. The local reference is zero.

**COCO panel.** The [BBOB function definitions](https://coco-platform.org/testsuites/bbob/overview.html) identify F003 and F009 for training, F016 and F021 for holdout. The [COCO interface](https://pypi.org/project/coco-experiment/) evaluates instance 1 in dimensions 2 and 5 with search seeds 19 and 43. We impose the finite box and a fixed evaluation budget. This subset measures final objective quality under those conditions. COCO's full benchmarking protocol and rankings have a different scope. Compare methods within each instance because function offsets and scales differ.

**Verification.** Check the dimension, finite coordinates, bounds and exact budget count. Recreate the function and recompute the submitted objective once outside the search budget. For BBOB the native evaluation counter must agree with the search loop and with the separate one-call check. A saved point alone cannot authenticate the full sequence of proposals. Neither panel supplies an optimality bound.

## Bounded nonconvex polynomials

The [polynomial method](../../tools/rsi/track_nonconvex.py) handles 1–8 continuous variables with finite bounds, total degree at most 8 and up to 64 constraints. Each polynomial may contain 128 terms, with at most 1,024 across the input.

**Candidate search.** SciPy starts at the box center and nine seeded random points (seed 419). It uses L-BFGS-B for box constraints alone and SLSQP for additional constraints, with analytic gradients, at most 150 iterations per start and `ftol = 10⁻¹³`. Both the initial and final points are converted to rationals with denominator limits 1, 32, 1,024 and 1,000,000.

**Recovering an equality.** When the box contains at most 4,096 integer grid points, the search looks for an integer zero of the first quadratic equality. From the first such zero, it draws lines through the rational candidates and computes the second intersection exactly whenever the quadratic coefficient along the line is nonzero. Every candidate still has to satisfy the box and all constraints. The checker recomputes feasibility and objective exactly. Failure to recover a feasible rational point leaves feasibility unresolved.

**Bounding the objective.** Negate maximization objectives for the following minimization steps, then restore the original sign.

1. Try a weighted sum-of-squares identity for `f − f(point) − Σ λᵢgᵢ`. Search first without multipliers and then with a single active constraint. Multipliers for `gᵢ ≥ 0` must be nonnegative. Equality multipliers may have either sign. Replay expands the squares and checks every rational coefficient.
2. For one or two variables and up to four constraints, a fallback bisects intervals at their midpoints, alternating axes in two dimensions. Rational Bernstein coefficients bound the objective and exclude provably infeasible boxes. The search stops at 128 splits, depth 40 or a gap of at most `10⁻¹⁰`. Replay reconstructs both children of every split and checks the whole cover. The stopping tolerance alone cannot certify equality.
3. Other dimensions or larger constraint sets fall back to termwise interval bounds over the entire box. Ignoring constraints here can leave a wide gap.

### Instances and transcription limits

- The [SFU library](https://www.sfu.ca/~ssurjano/optimization.html) supplies Rosenbrock and Beale for training, with Booth as a control alongside Three-Hump Camel and Goldstein–Price in holdout.
- Local cases include separable double wells in dimensions 2–4 for training and 5–8 for holdout. Each split also has a rotated double well and two constrained product maximizations.
- The [MINLPLib](https://minlplib.org/) subset uses `ex4_1_1`, `ex4_1_4` and `st_e01` for training, with `ex4_1_6`, `ex4_1_7` and `ex4_1_8` held out. The [CUTEst SIF collection](https://github.com/ralna/SIF/tree/54588673de0b7105a0e78d432a767236cbfd27a4) supplies HS45 for training and HS18 and HS71 for holdout.
- The [source index](../../tools/rsi/track_sources.json) records original hashes. The [manual transcriptions](../../tools/rsi/track_sources.py) eliminate the GAMS objective variable and encode the selected polynomials explicitly. The proofs apply to those encoded models. A matching source hash establishes file identity and leaves transcription fidelity for separate review.

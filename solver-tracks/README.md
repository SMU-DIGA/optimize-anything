# solver-tracks

Published heuristics and bounding methods for the tracks of the final evaluation, next to the external solvers they are compared with. The CLI uses `tsp`, `cvrp`, `vrp` and `pdptw` from here for `oa solve FILE.tsp`, `oa solve FILE.vrp` and route models in JSON. The other tracks are not connected yet.

`oa-tracks TRACK INPUT --time S --seed N --method M` prints one JSON object. The external solvers print the same object from `python -m tools.tracks.baselines.SCENARIO METHOD INPUT --time S --seed N`. **Both are proposals.** `tools/tracks/check/SCENARIO.py` recomputes feasibility, the objective and, where the evidence allows it, a bound from the original input. The checkers share no code with the solvers. The CLI checks routes and tours with `crates/route-checker`, a second implementation of the same rules in Rust. `tests/tracks/test_route_checker.py` compares both on proposals and on damaged copies.

## Contract of a scenario

| File | Role |
|---|---|
| `solver-tracks/src/SCENARIO.rs` or `SCENARIO/mod.rs` | `METHODS`, default first, and `run(data, context)`. Only `serde_json` and `std`. |
| `tools/tracks/check/SCENARIO.py` | `check(raw: bytes, result: dict) -> dict` with `objective` and `bound` as exact numbers or `None`, plus `bound_kind`. Raises `ValueError` for a wrong solution or wrong evidence. Standard library only. |
| `tools/tracks/baselines/SCENARIO.py` | One function per external solver, single thread, same time limit. |
| `tests/tracks/test_SCENARIO.py` | The checker accepts a hand-made optimum and rejects tampered ones. Small native runs agree with brute force. |

- Every method stops at `context.clock`, measured from process start, and returns the best solution so far. Reading and output count.
- A bound without evidence that the checker can recompute is reported in `stats` and never as `bound`.
- Each method names the paper it implements in its module comment, and every deliberate simplification.
- Equal seeds give equal search paths up to the deadline.
- Solvers never see reference values or instance names, and have no rules for single instances.
- A failed or unsupported input returns an error that says why.

## Methods

The first method of a scenario is the default. The module comments name the papers and the simplifications.

| Scenario | Native methods | External solvers | Bound that the checker recomputes |
|---|---|---|---|
| `tsp` | `eax`, `lin-kernighan`, `or-opt` | LKH through elkai (academic and non-commercial use only), OR-Tools | `eax`: branch and cut with subtour and comb inequalities, otherwise Held-Karp 1-tree, up to 2500 cities |
| `cvrp` | `auto`, `hgs`, `sisr`, `mix` | PyVRP, OR-Tools, HGS-CVRP | route prices with cuts, listed routes and branching, up to 1000 customers, or spanning tree with capacity cuts, up to 1500 |
| `vrp` | `auto`, `hgs`, `sisr` | PyVRP | route prices, up to 1000 customers and not for every input, see below |
| `pdptw` | `auto`, `sisr` | OR-Tools | route prices, the same |
| `rcpsp` | `hga`, `lns`, `fbi` | CP-SAT | destructive bound with every deduction repeated |
| `qplib` | `auto`, `relink`, `assignment`, `groups`, `weighted`, `ordering`, `clusters`, `jump`, `mixed`, `vertex`, `mdt` | SCIP, HiGHS, CP-SAT | branch and bound tree with McCormick prices on every leaf, else the interval bound, which is weak |
| `convex` | `ipm`, `admm`, `pdhg` | HiGHS, OSQP, Clarabel, PIQP | weak duality in exact arithmetic |
| `mip` | `auto`, `portfolio`, `branch-and-cut`, `local-mip`, `feasibility-jump`, `fix-propagate-repair`, `dive`, `slope-scaling`, `relaxation`, `structured`, `set-cover`, `mkp`, `gap`, `facility` | HiGHS, SCIP, CP-SAT | priced search tree with lemmas, else Lagrangian over the column box, rounded to a possible objective value |
| `blackbox` | `hybrid`, `lq-cma-es`, `trust`, `bfgs`, `cma-es`, `lshade` | pycma, SciPy, NLopt | none |

A QPLIB entry `i j v` adds `v/2*x_i*x_j` once, on and off the diagonal. The matrix is not mirrored. Only this reading reproduces the published objective values.

### The `vrp` family

VRPTW, MDVRPTW, SDVRPTW, PCVRPTW, HFVRP and VRPB in the VRPLIB dialect of PyVRP. The TYPE fixes the units: VRPTW and PCVRPTW `floor(10 d)`, MDVRPTW, SDVRPTW and HFVRP `round(1000 d)`, VRPB `round(d)`. The checker finds all 686 published solutions feasible and reproduces their costs, for 60 HFVRP files only up to the two decimals printed there, which come from unrounded distances. A solution is a list of `[vehicle, [nodes]]`.

`pdptw` minimises the total distance and not the number of vehicles first. The fleet of the file is a hard limit. Distances are 1000 times the Euclidean ones, rounded, and the times of the file count 1000 each. This reading reproduces all 354 published costs of the Li and Lim files. The references are the best solutions of the PyVRP authors for this objective, not best known values from the literature.

### The `vrp` and `pdptw` bound

Column generation with one price per customer, per kind of vehicle and per cut: rounded capacity cuts (not for `pdptw`) and subset-row cuts on three customers. Pricing begins with walks that ignore the load and may return to a customer, and goes on with ng-routes. Where steps are shorter than a cell of the time grid, they are stretched and all time windows end later by the total that a route can gain, which keeps the bound valid. A limit on the duration of routes is left out when there are time windows. A pricing run that stops early still proves a bound, because the price of a vehicle absorbs what a route is short of. The checker repeats the proof in integers, which took 3 s in the median and 25 s at most in the test below. There is no branching.

The bound takes the last quarter of the time. Inputs whose tables are too large for the checker get none, and the search keeps all the time: large files with wide windows, many kinds of vehicles or many depots. Backhaul with time windows has none either.

Held-out test on 2026-12-24, 68 files not used before (4 per folder), 60 s, one thread on a shared host: 54 files with a checked bound, the median distance to the cost of the plan is 9.5 %, on 11 it is at most 1 %, and 5 plans are proved optimal. Tight windows give good bounds. Long routes with wide windows give weak ones, up to 82 %. Against the version without a bound the plans were better on 18 files, worse on 26 and the same on 24. The mean distance from the published costs went from 0.44 % to 0.52 %.

### Bilinear models in `qplib`

`mdt` is multiparametric disaggregation (Teles, Castro and Matos 2012). It gives points only, and `auto` does not use it. The bound of `auto` and `mdt` comes from a spatial branch and bound. Its evidence is the tree of splits with row prices and McCormick shares for each leaf. The checker derives every box itself and recomputes every leaf in exact arithmetic. Convex models and very large ones keep the interval bound. `python3 -I tools/tracks/water.py` fetches water network, wastewater and pooling models of MINLPLib; some of them are also in QPLIB.

### The `tsp` bound

Once `eax` has settled, a linear program over subtour and comb inequalities with branching on sets raises the 1-tree bound. The evidence lists the sets, the cuts and a tree whose leaves each have integer prices. The checker validates every cut and prices all edges of the complete graph in exact arithmetic. A bound equal to the tour length proves optimality and ends the run. `lin-kernighan` and `or-opt` report the 1-tree bound only.

### The `cvrp` bound

A branch-cut-and-price method in four parts:

1. Column generation over ng-routes with rounded capacity cuts and subset-row cuts on three customers with limited memory.
2. Once the gap to the best plan is small enough, a list of all routes that a better plan could use.
3. A search among the listed routes with strong capacity cuts, rank-one cuts on three to five customers, and splits on pairs of customers.
4. Otherwise splits by how often routes cross the border of a customer set.

The evidence is integer prices, neighbours per customer, and the tree of splits. The checker shows by dynamic programming that no route costs less than the prices it collects, and it makes the list of routes itself. [Lean proves](../proofs/OptimizeProofs/RoutePricing.lean) that this dynamic program and the splits give a bound for every plan, and [the same](../proofs/OptimizeProofs/RouteList.lean) for the list of routes and the search in it. The check took at most 48 seconds on the 46 inputs with 100 to 200 customers below, mostly less than 10. **Solver and checker must use the same class of routes.** Evidence from before subset-row cuts can be refused, because that checker left out all routes that turn straight back.

A run spends about 30 % of its time on the bound, and about half up to 250 customers, where a proof is in reach. Development figures from a shared host, 60 seconds on one thread:

| Inputs | Bound | Proved optimal | Median open gap |
|---|---|---|---|
| 22 files of the X set up to 200 customers, used for development | new | 3 | 0.38 % |
| 24 new random inputs, seed 20261226, drawn after the version was frozen | without parts 2 to 4 and subset-row cuts | 0 | 0.70 % |
| the same | new | 3 | 0.47 % |

The new bound was higher on all 24 new inputs. The plan was worse on 5 of them and never better, because the search has less time. `python3 -m tools.tracks.cvrp_random FOLDER --seed 20261226 --count 24 --sizes 100 200` writes these inputs again.

### The `mip` portfolio

Presolve, then the root relaxation with cuts, then time slots for a branch and cut tree, dives, neighbourhoods solved by a small tree, exchanges and local search. **Presolve, simplex, cuts and tree follow HiGHS 1.10.0 in part**, see [THIRD_PARTY.md](THIRD_PARTY.md). A comparison with HiGHS is therefore not one of independent methods.

- The bound of the tree is found in floating point and has no evidence. It is reported as `stats.tree.unchecked_bound`, never as `bound`.
- The last 8 % of the time belong to a bound with evidence, unless the run asks for none (`--bound no` without `--until quiet`). A quiet run ends its search earlier and then takes up to a fifth of the time so far. First the prices of the root relaxation with its cuts are kept as a proof. Then higher targets are proved, one after the other, until the time is over. If numbers have too many digits for that, the row prices of the plain relaxation remain. Before, half of the runs ended without any checked bound. On 42 library models that took no part in the choice of the 8 %, two seeds and 20 s each, runs without a bound fell from 39 to 0 of 84. The mean gap to the best known plan of these runs fell from 62 % to 24 %, where no bound counts as 100 %. Plans were better in 24 runs and worse in 22, and 8 runs had a certified optimum before and after. This is a development result.
- If the search ends early, all that is left goes to a proof of the optimum, by a second branch and cut that writes evidence, see the next section. If it fails, the last fifth goes to lower targets. `stats.proof` says how far it came. **It still proves far fewer library models than general solvers report as solved.**
- The answer is the better of the best exactly feasible point and the best point within the tolerance of the checker, the exact one on a near tie. `stats.exact_objective` has the value of the exact one.
- A run without a plan after a full turn of all parts also searches the original model, because presolve may remove every plan that is easy to find. It also goes on with continuous parts that ran out of time, first without costs. Before that point the search is unchanged.

The last item passed a test whose rule was fixed before its models were downloaded. Of 211 MIPLIB models that were in no earlier test, share no group with those and have at most 200,000 rows and columns, 25 have indicator rows, which the reader did not support then, and 34 had no plan within the first 10 s of a screening run. On these 34, with three new seeds and 20 s, runs without a plan fell from 95 to 87 of 102 (95 % interval of the change -17 to -1), no model lost plans, and the mean gap, 100 % without a plan, went from 97.7 % to 96.8 % (-2.9 to 0.2 points). The gain comes from four models. Two earlier versions, which used the new steps from the start, gained nothing or lost as much elsewhere.

**Indicator rows.** A row that counts only while a 0-1 column has a given value is rewritten as a plain row, with the most that the row can reach as its coefficient. This needs bounds on the columns of the row, otherwise the model is refused. Both checkers read the row as it stands in the file. There is no bound with evidence for such models, because prices for the rewritten rows cannot be checked against the file. Of the 25 models above, 16 get a plan within 20 s with either of two seeds, 11 and 10 of them with the published value. None beats it, and all satisfy the rows exactly. `LAZYCONS` is read as ordinary rows.

### Starts with a proved distance

Six methods first find a plan whose distance to the best one is proved in Lean for every input. Later search only replaces it by a cheaper plan, so the distance stays. `stats.guarantee` gives the start and its factor.

| Method | Proved distance |
| --- | --- |
| Set cover | `H(d)` times, for at most `d` rows in a column |
| `tsp`, plane distances, at most 10,000 cities | 2 times, plus 1 per city for rounded distances |
| `cvrp`, plane distances | 4 times, plus 7 per customer for rounded distances |
| Knapsack with `m` rows | `1 / 2m` of the best profit |
| Warehouses with split demand | One largest fixed cost per customer |
| Assignment | No dearer than any plan that leaves every agent room for its largest job |

[The theorems, their conditions and limits](../docs/formal-verification.en.md#guarantees-of-the-methods) are listed with the other proofs.

### Solving without a proof

A normal run does not need a proof for its input. The guarantee above belongs to the method and costs no time. `--bound no` leaves out the proof for the input in `cvrp` and `mip`, and `--until quiet` ends the run once it lasted one second and five times as long as the search took to its last better plan. Covers, knapsacks, assignments and warehouses support the second option. The answer keeps its feasible plan, the guarantee of the method and the bound of its row prices, which is free. Warehouses do better: their search uses Lagrangian prices, and these are written down as evidence with a single node. On the 49 library models the plan is then within 0.04 % of the bound (median, at most 0.44 %) instead of 18 %, in the same time. On 24 random models made for this comparison it is 0.09 % (at most 1.8 %) instead of 27 %.

The other three problems raise their bound after the search, in at most a fifth of its time or 0.05 s. Whole costs allow a proof in steps: first that no plan costs less than the next whole number above the bound, then a higher one, until the time is over (`climb` in `mip/structured/certify.rs`). A run with a proof does the same if the proof of the optimum fails for covers and assignments. Quiet runs on 120 library models used in development and on 60 new random models, with the bound as a checker accepts it:

| Problem | Models | Mean gap before | Mean gap now | Bound meets the plan, before | now | Mean seconds |
|---|---|---|---|---|---|---|
| Set cover, library | 40 | 7.86 % | 5.02 % | 6 | 22 | 1.8 → 1.9 |
| Set cover, new | 20 | 3.28 % | 1.70 % | 2 | 11 | 0.9 → 1.0 |
| Assignment, library | 40 | 0.87 % | 0.05 % | 1 | 33 | 2.0 → 2.1 |
| Assignment, new | 20 | 0.72 % | 0.09 % | 2 | 11 | 2.8 → 3.5 |
| Knapsack, library | 40 | 1.08 % | 0.22 % | 0 | 18 | 1.4 → 1.7 |
| Knapsack, new | 20 | 0.68 % | 0.31 % | 0 | 3 | 3.0 → 3.5 |

These are development runs. In the registered test [`bound-unseen-1`](registrations/README.md#bound-unseen-1) on 192 new instances with sizes from a public random number, the bound met the plan on 56 instead of 14, on none of the 48 knapsacks, and the gap was smaller on 159 and larger on 2.

Large covers in which all columns cost the same stay hard: three of the seven in this table keep gaps of 26 to 34 %, since their relaxation is weak and the proof grows quickly with each step. The bounds of the other four, all small, meet the plan.

The rule comes from 64 runs of 16 s. On 56 other models, 28 random with a seed drawn afterwards and 28 from the libraries, with a limit of 30 s, this took 1.5 s on average instead of 4.3 s with proof. 52 plans cost the same and 4 cost more, by 6.4 % on one cover and at most 0.05 % on the others. General integer programs do not stop early: half of 25 MIPLIB models still improved after 12 of 20 s.

### Proofs of optimality in `mip`

One kind of evidence serves all integer programs, `evidence.tree`. It claims a lower bound on the cost and gives the steps that show it:

- **Prices** on the rows bound the cost over the box of the columns. They also narrow integer columns by reduced cost.
- **Splits** divide a column or a whole-number row in two.
- **Lemmas** are smaller proofs of the same kind. They add valid rows, such as cover cuts, rounding cuts or bounds of columns.

All numbers are integers, so nothing depends on rounding. `tools/tracks/check/tree.py` is the reference checker, and `tree-checker` in Rust replays large proofs faster. [Lean proves](../proofs/OptimizeProofs/PricedTree.lean) that an accepted claim holds for every feasible point. Not covered by that proof are the reading of the MPS file and the two other checkers, which a [test](../tests/proofs/priced_tree_smoke.py) compares with the proved program.

| Method | How it finds the proof |
|---|---|
| `mkp` | depth-first tree with prices from a dual simplex. Short trials estimate the size of the proof first, and the search for plans keeps the time if it does not fit. |
| `gap` | branch and cut with lifted cover cuts per agent, each proved by a small knapsack tree |
| `set-cover` | branch and cut from the reduced problem |
| `facility` | branch and cut with cuts on the capacity of sites. Shares are fractions of the demand, so prices are counted in parts of a common denominator, and the bound equals the cost of the plan. If the denominator is too large for 128 bits, the proof stops at 1e-7 of the value. |
| `portfolio`, `branch-and-cut` | second search on the original model with lemmas for bounds, tightened rows and cuts, see below |

For general models the presolve and the cut generators only propose inequalities. What the relaxation violates is then proved from the original rows, and dropped if that fails:

- **Claims of the presolve**, such as tightened coefficients, fixed columns and merged cliques. Propagation from the negation finds the few rows that a claim rests on, other claims among them, which are proved first (`mip/certify/library.rs`). A small program without costs then gives the prices, after a few splits if need be (`mip/certify/lemmas.rs`).
- **Rounding cuts** have one split with prices on either side. **Cover cuts, clique cuts and implied bounds** name the rows they rest on and are proved like claims. Zero-half cuts are rounding cuts of a sum of rows with halves.
- **Not possible as lemmas** are reductions that keep only some optimal points, such as dominated columns, since a lemma holds for every feasible point.

Development figures from a shared host, 30 seconds on one thread, whole OR-Library sets. The methods were developed on these inputs. Ours counts with checked evidence only, the others with their own claim, **so the two columns are different things**. The program is that of `proof-unseen-1`:

| Set | Inputs | Optimal with a certificate | Most that one other solver reports itself |
|---|---|---|---|
| warehouses | 49 | 49 | 37 |
| assignment | 84 | 78 | 78 |
| set cover | 87 | 51 | 51 |
| knapsacks | 325 | 188 | 97 |

The time for proofs is not free: on the 60 largest knapsacks no proof succeeds, and the plans can be slightly worse than without the attempt.

`proof_unseen` repeats the comparison on new instances from `structured_random`, with a public random seed after a registration, see [`proof-unseen-1`](registrations/README.md#proof-unseen-1). On 48 new instances per problem ours proved 38 knapsacks (best other solver 14), 34 assignments (34), 46 set covers (46) and 48 warehouses (33). Exact SCIP, which also writes certificates and was added after the test, gets an accepted one on 2, 8, 40 and 21.

## Run

```sh
cargo build --release --manifest-path solver-tracks/Cargo.toml --target-dir target
cargo build --release --manifest-path tree-checker/Cargo.toml   # fast check of large proofs, used if OA_TREE_CHECKER names it
python3 -m tools.tracks.data tsp                  # inputs, checked against the frozen catalog
python3 -m tools.tracks.run tsp --methods native:eax,base:lkh --names pr1002 --time 10
nice python3 -m tools.tracks.compare --output artifacts/tracks/compare/t10.jsonl
artifacts/tracks/env/bin/python -m tools.tracks.bbob --methods native:hybrid,base:lq-cma
for t in tsp cvrp vrp pdptw pricing rcpsp qplib convex mip structured blackbox unseen; do python3 -m unittest tests.tracks.test_$t; done
```

`routing_duel` compares two methods on files with published costs, from the [instance library of PyVRP](https://github.com/PyVRP/Instances) at commit `7474b068a8effa7f39448b241314b615c9271525`, placed under `artifacts/tracks/inputs/vrplib`. Its split into development and held-out files is a hash of the path.

```sh
nice python3 -m tools.tracks.routing_duel vrp --methods native:auto,base:pyvrp --families VRPTW,HFVRP --split dev --count 8 --time 10
```

### Tests against memory and tuning

The routing methods were developed on public libraries, so results there can flatter them. Three tools address this.

- `disguise` copies a published instance with new customer numbers, a mirrored, turned and moved plane, and no name. Every plan keeps its cost. A solver that remembers an instance does worse on the copy.
- `cvrp_random` and `routing_random` make new instances from a seed. No published answer exists for them.
- `unseen` freezes program, generators, checkers and the rule for the verdict in a registration, which is published first. The instances then come from a later round of the public randomness beacon drand. Nobody can know or choose them when the program is fixed.

`ablation` separates language from algorithm. Our `hgs` implements the published algorithm of HGS-CVRP, so a difference to its C++ program shows language and coding. A difference between `hgs`, `sisr` and `mix` in the same program shows the algorithm. `--bound no` gives all of the time to the search.

At 60 s on 40 random CVRP instances with 100 to 1000 customers (seed 3, on which `mix` is tuned, so this is development and no test), without any bound:

| Comparison | Better | Same | Worse | Mean difference in cost |
|---|---|---|---|---|
| our `hgs` against HGS-CVRP in C++, same algorithm | 30 | 4 | 6 | −0.18 % |
| `sisr` against our `hgs`, more than 400 customers | 15 | 0 | 9 | −0.38 % |
| `sisr` against our `hgs`, up to 400 customers | 4 | 1 | 11 | +0.20 % |
| `mix` against HGS-CVRP in C++ | 28 | 3 | 9 | −0.35 % |

Our `hgs` makes 1.5 times as many generations. This is not due to compiler options: with link-time optimisation and `-march=native` the C++ program was as fast as before on 8 of the instances. We think that it is due to the code: integers in flat arrays and no route durations, against linked records of floating-point numbers that also carry durations. That could be written in C++ as well, so it is no evidence for the language itself.

At 300 s on the same instances no difference between two methods is significant (sign test):

| Comparison | Better | Same | Worse | Mean difference in cost | p |
|---|---|---|---|---|---|
| our `hgs` against HGS-CVRP in C++ | 20 | 5 | 15 | −0.03 % | 0.50 |
| `sisr` against HGS-CVRP in C++ | 19 | 2 | 19 | −0.03 % | 1.00 |
| `mix` against HGS-CVRP in C++ | 22 | 5 | 13 | −0.09 % | 0.18 |
| `mix` against HGS-CVRP in C++, more than 400 customers | 16 | 0 | 8 | −0.18 % | 0.15 |

So the lead at 60 s is a lead in speed. With five times the time the C++ program catches up, although our `hgs` still makes 1.3 times as many generations.

`records` looks for plans below the published costs and keeps them as `.sol` files. Such a plan can be checked by anyone, but a search on public inputs is not a comparison of solvers.

`compare` draws a random sample per track from a fixed seed. **Its tables are development figures from a shared host, not results of the final protocol.** The methods were tuned on the same public libraries, except that the MILP sample leaves out the models used during development.

The checkers forgive small row violations. On ill-conditioned inputs these can buy a better objective than the true optimum. `run` and `compare` therefore do not count a point that beats a proven bound of the same input.

## Does an agent gain from the results of earlier rounds?

A controlled experiment on multidimensional knapsacks, registered in [`registrations/control-v1.json`](registrations/control-v1.json) before the first session. Two arms of 12 sessions with the same model, prompt, tools and at most ten minutes each. In `with`, each session builds on the best version of its chain and reads all earlier rounds. In `without`, each session starts from the original. Each arm has three repeats of four sessions, and the development score picks one final version per repeat. The 90 test inputs come from a public random value that was drawn after the final versions were fixed. The registration was a local commit, so its date is not proved to outsiders.

| Version | Mean gap on the test | Inputs better / worse than the original |
|---|---|---|
| original | 0.0367 % | |
| `with` 1, 2, 3 | 0.0396 %, **0.0116 %**, **0.0226 %** | 38/32, **69/1**, **62/11** |
| `without` 1, 2, 3 | 0.0281 %, 0.0388 %, 0.0381 % | 34/36, 34/42, 34/35 |
| HiGHS, SCIP | 0.0708 %, 0.0527 % | 6/78, 14/61 |

**By the registered rule the main question stays open**, since one version of `with` is the worst of all six. Two versions of `with` beat the original on new inputs, none of `without` does. The first round of `with` was also luckier than that of `without`, although both have the same information there.

`with` 2 is now the `mkp` method. On the 325 library inputs at 30 s it is better than the version before on 122, equal on 202 and worse on 1, and against the best of HiGHS, SCIP and CP-SAT 138, 180 and 7. The row prices, and so the bound, are unchanged. All reports, patches and runs are in [`registrations/control-v1`](registrations/control-v1), `python3 -m tools.tracks.control` repeats the experiment.

# solver-tracks

Published heuristics and bounding methods for the tracks of the final evaluation, next to the external solvers they are compared with. Nothing here is wired into the released CLI.

`oa-tracks TRACK INPUT --time S --seed N --method M` prints one JSON object. The external solvers print the same object from `python -m tools.tracks.baselines.SCENARIO METHOD INPUT --time S --seed N`. **Both are proposals.** `tools/tracks/check/SCENARIO.py` recomputes feasibility, the objective and, where the evidence allows it, a bound from the original input. The checkers share no code with the solvers.

## Contract of a scenario

| File | Role |
|---|---|
| `crates/solver-tracks/src/SCENARIO.rs` or `SCENARIO/mod.rs` | `METHODS`, default first, and `run(data, context)`. Only `serde_json` and `std`. |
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
| `tsp` | `eax`, `lin-kernighan`, `or-opt` | LKH through elkai (academic and non-commercial use only), OR-Tools | Held-Karp 1-tree, up to 2500 cities |
| `cvrp` | `auto`, `hgs`, `sisr` | PyVRP, OR-Tools | spanning tree with capacity cuts, up to 1500 customers |
| `rcpsp` | `hga`, `lns`, `fbi` | CP-SAT | destructive bound with every deduction repeated |
| `qplib` | `auto`, `relink`, `assignment`, `groups`, `weighted`, `ordering`, `clusters`, `jump`, `mixed`, `vertex` | SCIP, HiGHS, CP-SAT | interval bound, weak |
| `convex` | `ipm`, `admm`, `pdhg` | HiGHS, OSQP, Clarabel, PIQP | weak duality in exact arithmetic |
| `mip` | `auto`, `portfolio`, `branch-and-cut`, `local-mip`, `feasibility-jump`, `fix-propagate-repair`, `dive`, `slope-scaling`, `relaxation`, `structured`, `set-cover`, `mkp`, `gap`, `facility` | HiGHS, SCIP, CP-SAT | Lagrangian over the column box, rounded to a possible objective value |
| `blackbox` | `hybrid`, `lq-cma-es`, `trust`, `bfgs`, `cma-es`, `lshade` | pycma, SciPy, NLopt | none |

A QPLIB entry `i j v` adds `v/2*x_i*x_j` once, on and off the diagonal. The matrix is not mirrored. Only this reading reproduces the published objective values.

### The `mip` portfolio

Presolve, then the root relaxation with cuts, then time slots for a branch and cut tree, dives, neighbourhoods solved by a small tree, exchanges and local search. **Presolve, simplex, cuts and tree follow HiGHS 1.10.0 in part**, see [THIRD_PARTY.md](THIRD_PARTY.md). A comparison with HiGHS is therefore not one of independent methods.

- The bound of the tree is found in floating point and has no evidence. It is reported as `stats.tree.unchecked_bound`, never as `bound`.
- The answer is the better of the best exactly feasible point and the best point within the tolerance of the checker, the exact one on a near tie. `stats.exact_objective` has the value of the exact one.

## Run

```sh
cargo build --release -p solver-tracks --all-features
python3 -m tools.tracks.data tsp                  # inputs, checked against the frozen catalog
python3 -m tools.tracks.run tsp --methods native:eax,base:lkh --names pr1002 --time 10
nice python3 -m tools.tracks.compare --output artifacts/tracks/compare/t10.jsonl
artifacts/tracks/env/bin/python -m tools.tracks.bbob --methods native:hybrid,base:lq-cma
for t in tsp cvrp rcpsp qplib convex mip structured blackbox; do python3 -m unittest tests.tracks.test_$t; done
```

`compare` draws a random sample per track from a fixed seed. **Its tables are development figures from a shared host, not results of the final protocol.** The methods were tuned on the same public libraries, except that the MILP sample leaves out the models used during development.

The checkers forgive small row violations. On ill-conditioned inputs these can buy a better objective than the true optimum. `run` and `compare` therefore do not count a point that beats a proven bound of the same input.

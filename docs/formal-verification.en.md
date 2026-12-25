# Formal verification and its limits

**English** · [简体中文](formal-verification.md) · [Overview](../README.md) · [Solver guarantees](optimization-guarantees.en.md) · [RSI experiments](rsi.en.md)

## Algorithm correctness

**An algorithm theorem covers every input satisfying its hypotheses.** For example, the branch-and-bound solver checks a proposed initial assignment and discards it if invalid. For any finite domains, integer coefficients and initial hint, Lean proves that a feasible model returns a global minimizer and that the solver returns `none` exactly when the feasible set is empty.

The table names executable Lean functions and their guarantees. An optimizer must account for the solution it returns. A pruning rule must preserve all relevant possibilities. A checker must justify every claim it accepts and may decline to conclude. Per-instance certificates and timed runs have separate counts.

| Algorithm and source | Guarantee over the input class | Scope |
| --- | --- | --- |
| [Finite-domain branch and bound](../proofs/OptimizeProofs/BoundedSearch.lean) · [Integer solver](../proofs/OptimizeProofs/FiniteIP.lean) | `search_spec` proves the invariant for pruning and combining branches. `solve_complete`, `solve_optimal` and `solve_none_iff` establish existence of a returned solution whenever feasible, global optimality and both directions of infeasibility detection. | Separable integer costs and decidable constraints. The integer solver takes arbitrary finite domains and linear inequalities. There is no time limit and the worst case explores the full Cartesian product. |
| [v35 inventory segmentation](../proofs/OptimizeProofs/Inventory.lean) | `table_correct` proves the optimal prefix for each last source. `solve_value_iff` characterizes the minimum. `root_lower_bound` combines chains and exclusive branches. | Interval model. Contiguous use of leftmost cheapest sources requires Monge prices and unique positions. Network reduction and cyclic inventory remain open. |
| [v36 propagation](../proofs/OptimizeProofs/Propagation.lean) | `same_feasible_set` proves that any number of passes preserves the feasible set with the original rows retained. `contradiction_sound` proves that a reported contradiction implies infeasibility. | Rational coefficients and assignments, integrality flags, two-sided rows and optional bounds. Some contradictions may go undetected. |
| [v36 modular elimination](../proofs/OptimizeProofs/IntegerKernel.lean) | `refute_sound` proves infeasibility when replay of row combinations and exhaustion of the free difference force all differences to zero, then exclusivity contradicts a required row. | Pairs of nonnegative integers capped at 255, exclusive switches, homogeneous equations and a row excluding zero. The modulus is 65537. |
| [v36 spatial packing](../proofs/OptimizeProofs/PackingCells.lean) | `decideInfeasible_sound` tightens coordinate bounds with two-term rows and derives distinct cells from switch and separation constraints. Too few cells imply infeasibility. | Rational coordinate boxes, rows grouped by object and axis, and binary switches. Detecting this structure in a file remains open. |
| [v37 network cuts](../proofs/OptimizeProofs/CutPacking.lean) | For arbitrary groups, `verify_sound` bounds every feasible cost from below when verification succeeds. `verify_optimal` proves global optimality upon attaining the bound. | Starting with a rational matrix with two-sided rows, the checker validates equalities, flows linked to integer switches, nonnegativity and disjoint charges. Finding sufficiently strong cuts remains open. |
| [v38 anytime aggregation](../proofs/OptimizeProofs/Anytime.lean) | For any order, prefix and timeout, checked endpoints can only improve or stay fixed. Missing an endpoint precludes optimality. `linear_optimality_sound` proves global optimality when endpoints meet. | The general aggregation theorem assumes sound checks. The file also proves soundness of a specific rational mixed linear checker by weak duality. There is no deadline guarantee for heuristics. |
| [v40 integer equality support](../proofs/OptimizeProofs/RowSupport.lean) | Normalization, mirroring and gcd reduction preserve reachability. Packed and unit bitsets agree. Removing unsupported binary values preserves solutions. A refutation excludes every solution under the row projection hypotheses. | Bounded integer rows, including an infinite family with a missing residue. Index mapping, work limits and parsing remain outside this proof. [Implementation comparisons](../tests/proofs/row_support_smoke.py) are separate. |
| [v41 joint search](../proofs/OptimizeProofs/BlockRecourse.lean) | Interval intersection, integer endpoints, merging equal states and stride encoding preserve block optima. A family requires moving two switches and a flow together. | Exhaustive finite choices, sufficient state and independent bounded responses. Truncation only preserves soundness of returned plans. [Differential tests](../tests/proofs/block_recourse_smoke.py) leave full program equivalence open. |
| [v42 flow bounds](../proofs/OptimizeProofs/ResidualCover.lean) | Flow caps, signed residual rounding, projection, dual pricing and splits. Valid cuts connect to the Lean translation of the Python bound calculation. | Added rows must hold on all original feasible points. Parsing, model extraction and numerical selection remain outside the proof. [Differential tests](../tests/proofs/residual_cover_smoke.py) |
| [v43 branch-and-cut trees](../proofs/OptimizeProofs/TreeBound.lean) | For any finite tree, `verify_sound` shows that every feasible cost meets the accepted bound. `infeasible` covers a refuted root and `optimal` covers matching endpoints. `completion_le` proves that expanding a checked tree while retaining its prices cannot weaken the bound. | Assumes correct decoding and global validity of every cut. Search, byte parsing and resource limits remain outside the theorem. [Differential tests](../tests/proofs/tree_bound_smoke.py) are separate. |
| [v44–v53 adaptive branch-and-cut](../proofs/OptimizeProofs/Portfolio.lean) | For any finite adaptive schedule, `run_checked` ensures each retained endpoint has a checked witness. `prefix_improves` and `gap_mono` show that continuing the same schedule never widens a verified absolute gap. `compact_eq` preserves the exact result after pruning proof subtrees and `verify_pad` after adding zero-priced rows. | Requires a well-formed model, correctly decoded evidence and cuts valid for every original feasible point. The policy can stop at any attempt. No guarantee on speed, on a different policy run from scratch or on the full Python or Rust program. [Differential tests](../tests/proofs/portfolio_smoke.py) |
| [v54 binary packing](../proofs/OptimizeProofs/ReducedCore.lean) | `certify_iff` characterizes successful target exclusion for every integer packing model in the Lean representation. `bound` restores the rational offset and `optimal` proves optimality when a feasible plan matches. | Exact integer arithmetic, binary choices and upper-bound rows. The [differential test](../tests/proofs/reduced_core_smoke.py) checks the Python verifier independently. Decoding, memory guards, timeouts and full implementation equivalence remain open. |
| [v55 core batch pruning](../proofs/OptimizeProofs/BatchBound.lean) | For any complete partition tree, `query_iff` proves agreement with the v54 mask. `verify_iff` characterizes target exclusion with extra prices and batched replay. `interrupted` proves rejection when either work limit is too small. | Fixed profit target, exact integers, nonnegative prices and tails ordered by primary loss. Lean constructs its own complete tree. The Rust layout, machine arithmetic and dynamic search are covered only by [differential tests](../tests/proofs/batch_bound_smoke.py). |
| [v56 exact cover](../proofs/OptimizeProofs/Cover56.lean) | For arbitrary rational costs and prices on binary exact covers with nonempty columns, `certify_iff` proves that the bounded-depth search accepts exactly when no cheaper cover exists. It allows any uncovered row as the next branch. | See the [proof scope](rsi-v56/lean.md) and [four-way test](../tests/proofs/cover56_smoke.py). Integer scaling, implementation limits, bit operations, the Rust search and the general LP price heuristics remain outside the theorem. |
| [v57 matching and completion](../proofs/OptimizeProofs/Project57.lean) | Covers extraction, matching, marginal penalties under mutual exclusion, support propagation, half-price lower bounds and tree flow balance. A complete point still has to satisfy all original rows. | See [proof scope](rsi-v57/lean.md) and [four-way tests](../tests/proofs/project57_smoke.py). A timed search may stop before finding a point. End-to-end implementation equivalence remains open. |
| [CVRP route bounds](../proofs/OptimizeProofs/RouteBound.lean) | `price_bound` proves that customer prices, rounded capacity cuts and limited-memory subset-row cuts bound the cost of every plan. `tree_bound` extends this to any finite tree of splits on set crossings and `tree_optimal` covers a plan that attains the bound. `within_gap`, `rank_one` and `pair_split` justify the rules for listed routes. | Assumes that no route within the capacity is too cheap, which the next row proves. The listing and the way its steps combine the rules follow two rows below. Decoding is outside the proof. [Comparison with the Python checker](../tests/proofs/route_bound_smoke.py) |
| [CVRP route pricing](../proofs/OptimizeProofs/RoutePricing.lean) | `least_sound` proves that no route of customers within the capacity costs less than it collects if the dynamic program finds no such route. This covers ng-memories, limited-memory triples, dominance, pruning by the least cost of the way home and the join at half the capacity. `checked_bound` and `checked_optimal` draw the conclusion for every plan from an executable check, with no hypothesis on routes. | Distances are any symmetric integers. The Lean program keeps partial routes in plain lists. The buckets, sorted lists and work limits of the Python checker, its decoding and the distances from coordinates are outside the proof. [Comparison of both programs](../tests/proofs/route_pricing_smoke.py) |
| [CVRP route lists and whole evidence](../proofs/OptimizeProofs/RouteList.lean) | `listed_found` proves that the listing misses no route that has the shortest order of its customers and a reduced cost within the gap. `pool_sound` covers the search among listed routes with stronger cuts and pair splits. `proof_bound` and `proof_optimal` draw the conclusion for every plan from whole evidence: a tree of splits whose leaves have prices, or prices and a list. | Distances are symmetric and not negative. The proof attempt found an error in the checker: with a price for a branch, it could drop a route for another of the same length and higher reduced cost, and accept a wrong bound for one branch. It is corrected, and no wrong bound for a whole input is known. Decoding, distances from coordinates and the data structures of the Python checker are outside the proof. [Comparison of both programs](../tests/proofs/route_list_smoke.py) |
| [Priced trees for integer programs](../proofs/OptimizeProofs/PricedTree.lean) | `checkAll_sound` proves for every mixed-integer program with integer data: if the checker accepts a certificate, no feasible point costs less than the claimed bound. The certificate is a tree of splits with row prices, reduced-cost narrowing and lemmas that add valid rows. `check_optimal` concludes that a point within one cost step of the bound is optimal. | The Lean program itself runs as a checker. Reading the MPS file into integers is outside the proof, and so are the Python and Rust checkers. [Comparison of all three programs](../tests/proofs/priced_tree_smoke.py) |

**Which binary choices must be checked?** For profit vector `c`, capacities `b`, load matrix `A`, positive integer scale `D` and nonnegative integer prices `y`, let `r = D c − Aᵀy` and select the positive entries of `r` as the starting bits. The scaled ceiling is `U = yᵀb + Σ max(0,rⱼ)`. For any binary plan `x`, `gap_identity` expresses `U − D cᵀx` as `yᵀ(b − Ax)` plus the sum of absolute reduced profits on changed bits. Each term is nonnegative for feasible plans. A plan earning at least `t` can therefore spend at most `U − D t` on changes outside the core. Changes exactly at the limit and zero-cost changes must be included.

The checker orders items by absolute reduced profit and sets aside the first few as a core. `tails_iff` and `tails_distinct` cover every affordable assignment of the remaining items exactly once. For each such assignment a bit represents one complete set of core choices. Intersecting the profit mask with all remaining-capacity masks leaves zero exactly when no completion reaches the target. The Lean checker requires the full tail count to fit the visit allowance. It cannot certify a bound from an unfinished scan. Exclusion gives profit at most `t − 1` and cost at least `offset − (t − 1)`.

After building Lean, run `python3 -S tests/proofs/reduced_core_smoke.py` to compare the executable Lean formulas with [Python replay](../tools/rsi/advance/core54.py) and exhaustive enumeration. The test compares each mask after matching tail assignments, including ties and a visit limit one short of completion. Lean recomputes the masks from predicates. Python precomputes ordered lookup tables and traverses subsets of flipped positions.

**When can a whole batch be excluded?** Fix a tail and write `b'ᵢ` for the remaining capacity of row `i`, `hᵢ` for the largest load on that row among the core choices in a batch and `L` for the least disagreement loss in that batch. Each feasible completion incurs at least `L + Σ yᵢ max(0, b'ᵢ − hᵢ)`, even when different choices achieve the extrema. This rule excludes a batch only if the sum strictly exceeds the remaining budget. Excessive minimum load or insufficient maximum profit also excludes a batch. If an auxiliary price gives an upper bound below the target, the checker can skip all core choices for that one tail. It still has to account for other tails.

`run_iff` requires both children of each surviving internal node and checks individual choices at the leaves. For a fixed tree and list of tails, `boxes_mono` proves that extra prices never increase the number of batches visited. Evaluating prices has its own cost. Run `OA_BIN=target/release/optimize-anything python3 -S tests/proofs/batch_bound_smoke.py` to compare Lean, the [Rust kernel](../crates/optimize-cli/src/batch55.rs) invoked by [Python replay](../tools/rsi/advance/batch55.py), and independent enumeration. Tests include equality at the target and a work limit one short of completion. Omitting `OA_BIN` compares Lean and enumeration alone.

**Can the archived optima be reproduced independently?** The [archive audit](../tests/proofs/core55_archive.py) reads the original OR-Library data, comparing all 100 columns and 10 rows with a separate MPS decoder. A [standalone Rust program](../tests/proofs/core55_archive.rs) orders columns by decreasing sum of absolute reduced profits over the 25 prices. It branches directly on each column, eliminating a prefix when any price rules it out. It receives no proposed solution, core partition or batch tree. Both runs on each of 12 models confirmed optimality. Lowering each exclusion target to the attained profit produced 24 independently recovered counterexamples. With the [v55 source cache](rsi-v55/external.md) present, run `python3 -S tests/proofs/core55_archive.py --run`. This independent check covers only the archived instances.

**What survives an early stop?** Each open leaf needs a local or inherited price witness. Both children cover the parent’s integer points. A ray excludes a box only if it proves a strictly positive bound after setting both costs and offset to zero. Replay takes the weaker of the surviving bounds and rejects missing evidence. `sparse_eq` proves that dropping rows with zero prices preserves the result of the [Lean translation of the Python price calculation](../proofs/OptimizeProofs/FromPython.lean). Run `python3 -S tests/proofs/tree_bound_smoke.py` to compare the [Python checker](../tools/rsi/advance/tree43.py) with Lean on decoded trees.

**Why keep independent trees?** In a minimization tree both sides must be covered, so the weaker live bound wins. Across independently verified trees on the same model the stronger bound holds everywhere. Keep the lowest verified plan cost, even if it came from another attempt. One entire tree must refute every leaf to establish infeasibility. The merger rejects two partial trees with complementary missing leaves. The extractor stops a branch at the first price that proves the tree’s final bound and drops weaker internal prices.

**Can a valid cut hurt a bounded search?** Yes. `Switches.weaker_after_split` minimizes `u + v` with binary switches `x, y`, `u ≥ max(8x, 8(1−x))` and `v ≥ max(3y, 2(1−y))`. The valid cut `u ≥ 8−2x` raises the root LP value from 5.2 to 7.6. The unique optimal switches move from (0.5, 0.4) to (0.8, 0.4). A most-fractional rule now splits on y. With just one split the lower bound falls from 9.2 to 8.4. Retaining the first tree protects its 9.2 bound when another attempt follows.

Run `python3 -S tests/proofs/portfolio_smoke.py` after the Lean build to compare decoded schedules, [Python witness selection](../tools/rsi/advance/adaptive53.py) with prechecked point offers, and [proof extraction](../tools/rsi/advance/search43.py). The optional `--archive` run also needs the cached v43 OR-Library and v42 MIPLIB models. It replays archived tree evidence without rerunning search. These tests leave serialization, numerical search and deadlines outside the proof.

**Why branch and bound works.** Adding the cheapest cost in each remaining domain to the prefix cost bounds every completion from below. The same computation on a constraint row rules out a branch when its minimum exceeds the right-hand side. If a feasible incumbent costs at most the objective bound, no completion can improve it. Otherwise each child fixes one variable, so recursion terminates. Induction on the number of domains proves that the result comes from the incumbent or a feasible completion and costs no more than any such candidate. The root validates the hint against both the domains and the constraints. This gives global optimality and the exact infeasibility test.

## Guarantees of the methods

**A certificate speaks about one input. These theorems speak about a method on every input.** They matter most for a method that only returns a plan and no bound. The ratios are classical results, most of them from the 1970s to 1990s. What is new here is that Lean checks them and that the programs in `solver-tracks` start from the plans they cover.

**Why a later search keeps the guarantee.** The method starts from a plan with a proved distance to the best one. Afterwards it only accepts a plan that is allowed and costs no more. `improve_keeps` in [SafeStart](../proofs/OptimizeProofs/SafeStart.lean) proves that the distance then holds for the final plan, whatever the search does. So self-improvement may change the search freely.

| Problem | Start | What Lean proves for every plan `O` | Condition |
| --- | --- | --- | --- |
| [Set cover](../proofs/OptimizeProofs/GreedyCover.lean) | Cheapest column per new row | `search_ratio`: cost at most `H(d) = 1 + 1/2 + … + 1/d` times `O`, where `d` is the most rows in a column. `relaxation_gap`: the linear relaxation is within the same factor of the optimum. | Costs are not negative. |
| [Shortest tour](../proofs/OptimizeProofs/TourInsertion.lean) | Nearest addition | `search_ratio`: length at most `2 O + τ (n − 1)` | Symmetric distances that miss the triangle inequality by at most `τ`. Lengths rounded to the nearest integer have `τ = 1`. |
| [Vehicle routes](../proofs/OptimizeProofs/RouteSplit.lean) | That tour, cut by load | `search_ratio`: cost at most `4 O + 7 τ n`. `plan_ratio`: a tour within `α` gives `α + 2`. | As above, and every demand fits a vehicle. |
| [Knapsack with `m` rows](../proofs/OptimizeProofs/KnapsackGreedy.lean) | Greedy by profit per share of the capacities, or the best single item | `search_ratio`: profit at least `O / 2m`. Other row prices are allowed, with the share they give. | Weights and profits are not negative, and every item fits alone. |
| [Warehouses with split demand](../proofs/OptimizeProofs/WarehouseRounding.lean) | Sites used by the relaxation, after `settle` | `search_gap`: cost at most `O` plus the largest fixed cost per customer. `search_ratio`: at most `(1 + K) O` if customers need a share `1/K` of a site on average. | Fixed costs are not negative. The ratio also needs shipping costs that are not negative. |
| [Assignment](../proofs/OptimizeProofs/AssignmentRounding.lean) | Rounded relaxation | `guarantee`: cost at most `O`, and every agent gets at most its largest job too much. `fitting`: a plan that fits and costs no more than any plan that leaves each agent room for its largest job. | The relaxation has a solution. Finding any plan that fits is already NP-hard, so a fixed ratio for plans that fit is out of reach unless P = NP. |

**How long branch and bound takes.** [BranchSteps](../proofs/OptimizeProofs/BranchSteps.lean) covers any choice of the next node, any split, any valid bound and any search for plans. `integer_converges` proves that a box with `N` integer points needs at most `2N − 1` steps. `depth_converges` gives `2^(D+1) − 1` steps if every node at depth `D` closes. `exact_steps` proves that once an optimal plan is in hand, the number of steps left is exactly the number of nodes in the tree, in every order. `tighter` proves that tighter bounds with the same splits never need more steps. These are worst cases, and a step with a tighter bound may take longer.

**The same for the Rust search.** The loop in [branch.rs](../solver-tracks/src/mip/branch.rs) is translated to Lean by `proofs/extract-rust` ([FromTracks](../proofs/OptimizeProofs/FromTracks.lean)), and CI translates it again and compares. The loop checks itself that every split divides the range of a column. [TreeDriver](../proofs/OptimizeProofs/TreeDriver.lean) then proves three things for every implementation of the rules. `root_nodes`: a root with `N` integer points takes at most `2N − 1` nodes. `closed_none`: if all nodes close, no point that is wanted, such as one cheaper than the best plan, was in the root. `steered_faithful` and `steered_honest`: advice from any source on where to split, also from a neural network, keeps both.

What the theorems assume about the rules is not proved for the Rust code. `Faithful` asks that work on a node never adds values, that the range is the real one, and that a split gives the two halves. Unit tests check this at every node on random models. `Honest` asks that a closed node really holds no better plan. For that, the certificate of a run is checked, one instance at a time. The bound counts nodes, not seconds, applies when all columns that are split are integer and bounded, and does not limit the work inside a node.

**A neural network inside.** In the proofs for set cover, a [small network](../solver-tracks/src/mip/structured/advice.rs) with 16 hidden units picks the column to split. It replaces trial solves, which took most of the time. By the theorems above no weights can make a proof wrong or exceed `2N − 1` nodes, and a unit test proves the same optima with random weights and with weights that are not numbers. That the network is faster is measured, not proved. The weights were fixed before the test, and the seed of the random models was drawn afterwards. On 56 covers that need a tree, 26 of them random and 30 from OR-Library, the proof takes 0.24 times as long as before (0.22 to 0.27) and the whole run 0.80 times as long. Against the simple rule without trial solves the proof takes 0.59 times as long. A linear model does as well as the network, so the gain comes from learning the rule and not from the hidden layer. [The training](../tools/tracks/learn_branching.py) uses random covers only.

The loop is used by the proofs for general integer programs, for covers, knapsacks and assignments, and for warehouses, and by the small searches inside the structured solvers. The main search for general integer programs (`mip/tree.rs`), the enumeration and the proof for knapsacks with several rows, the search over route pools and the search for quadratic binary programs still have loops of their own, which are not connected.

**Limits.** The factors are worst cases, and plans are usually much closer. The theorems assume exact arithmetic and cover the methods as written in Lean. Neither the Rust programs nor their floating-point numbers are proved. Tests compare each program with the best plan of small random inputs. The programs report the start and its factor in `stats.guarantee`. The tour program skips the start above 10,000 cities and with fixed edges. The assignment program reports it only if a rounded plan fits.

## Production equivalence

**Decoded canonical LP certificates no longer need an intermediate overflow assumption.** [`lp_iff`, `mixed_iff` and `farkas_iff`](../proofs/OptimizeProofs/RustEquivalence.lean) establish both directions of agreement between the extracted acceptance decisions and the exact mathematical conditions. These results assume enough time and memory for arbitrary-precision operations. Equivalence from input bytes to the full program output remains open.

**The original counterexample.** Set `M = 2^127 − 1` and maximize `M x` subject to `0 ≤ x ≤ b`. Use `x=b` and upper and lower multipliers `M, 0`. At `b=2` the [narrow checker](../proofs/OptimizeProofs/RustChecker.lean) cannot compute `2M`. The theorem `width_separates` proves mathematical validity, rejection by the narrow model and acceptance by the new one. The [production checker](../crates/solver-checker/src/exact.rs) uses checked `i128` operations first and promotes overflowing products, sums and comparisons to arbitrary-precision rationals. The CLI returns the exact objective and bound `340282366920938463463374607431768211454` with zero gap. The [regression](../tests/proofs/source_equivalence.py) also checks rejection of a suboptimal point whose objective itself overflows.

### Proved relations

The following results cover every input satisfying their hypotheses for the [extracted Rust functions](../proofs/OptimizeProofs/FromRust.lean) and [extracted Python functions](../proofs/OptimizeProofs/FromPython.lean). Each language has its own Lean specification, model representation and objective direction.

| Entry point | Observations and assumptions |
| --- | --- |
| [Rust rationals](../proofs/OptimizeProofs/RustRational.lean) | Construction, negation, arithmetic, comparison, dot product, floor and ceiling on represented values. All errors map to `none`. Reduction, short circuits, partial sums and cross-products retain the checked order. |
| [Rust certificates](../proofs/OptimizeProofs/RustWide.lean) | LP acceptance requires the right version and dimensions, primal and dual feasibility and equal objectives. The mixed entry point also requires one type per column and enforces integrality and binary constraints. The Farkas check requires an exact contradiction. Every previously accepted certificate remains accepted on the modeled domain. |
| [Rust branches](../proofs/OptimizeProofs/RustSplit.lean) and [bound leaves](../proofs/OptimizeProofs/RustWide.lean) | Comparisons promote. The split and its stored integer successor must still fit. Successful children are disjoint and cover all admissible assignments. For canonical dense nodes, `boundLeaf_iff` and `boundLeaf_reject_iff` characterize acceptance and rejection. The theorem `boundLeaf_tree` builds a certified leaf. |
| [Python sparse checks](../proofs/OptimizeProofs/PythonSparse.lean) | Given aligned integer or `Fraction` arrays with valid indices, compare objective, first failure category, multiplier bound and lattice rounding. Dimension errors are distinguished from a missing finite bound. |
| [Python inventory](../proofs/OptimizeProofs/PythonInventory.lean) | Assume extracted integer-scaled paths, distinct source IDs, one period per source, complete prices and sufficient relaxation budget. `inventory_eq` preserves feasibility and optimal value against the original algorithm. `inventory_plan_eq` also preserves ordered source choices against a list algorithm with the same mask rule. |
| [Python callbacks](../proofs/OptimizeProofs/PythonEquivalence.lean) | For supplied candidates, deadline observations and encoded lengths, `trace_eq` preserves stored witnesses and bounds at every prefix. Prices have the correct dimension. Caught encoding errors count as over-length. Initial zero prices are handled separately. Only `offer` checks the deadline. A stop event ends the trace. |

**Equal values can hide different choices.** In `tied_sources_differ`, two periods have source order `[1, 0]` and zero costs. The original Lean algorithm picks source 1 twice. Production prefers the smaller bit mask and picks source 0. Both plans cost zero. The new list specification preserves the production tie rule while the original theorem still establishes the value.

### Connecting source to theorems

The [check command](../scripts/check-equivalence.py) recognizes selected functions and loops in [Rust syntax trees](../proofs/extract-rust/src/main.rs) and [Python syntax trees](../scripts/equivalence/python_lean.py). It translates expressions and recognized control flow into Lean and compares the output with the checked-in files. [Digests](../proofs/sources.json) cover the containing files and CLI embedding code so changes to imports and surrounding code also require review. Use `--write` to refresh the snapshots after reviewing the changes. CI only reads them.

**Verified translation steps.** [Rust promotion](../proofs/OptimizeProofs/RustPromotion.lean) interprets accumulation expressions on tagged numbers. The theorem `translate_correct` proves that erasing the tags agrees with exact evaluation for every expression tree. The theorem `translate_fold` extends the result to arbitrary fold lengths. The [Python translation](../proofs/OptimizeProofs/PythonTranslation.lean) covers 23 extracted expression sites. The theorem `emit_eq` establishes agreement with the source semantics for every supported expression, including exceptional exits and short-circuit branches. The theorem `rounding_eq` rules out division by zero during lattice rounding.

**Trust boundary.** Parsing source into these restricted trees, name and type binding, loop recognition, `BigRational` and `Fraction`, compilers and interpreters still require trust. Open obligations include complete JSON/MPS translation, tree traversal, inventory network recognition and cycles, search, actual resource exhaustion, diagnostics and other CLI paths. Number parsing and search keep their original width limits. Digests, mutation tests and cross-language probes detect discrepancies. The flag `kernel_formally_verified` remains `false`.

Use the pinned Lean toolchain, Cargo and Python from the repository root to replay the source checks, general theorems, overflow witness and differential tests.

```sh
python3 -S scripts/check-equivalence.py
cargo build --locked --release -p optimize-cli --bin optimize-anything
OA_BIN=target/release/optimize-anything python3 -S tests/proofs/source_equivalence.py
python3 -S tests/proofs/rust_equivalence.py
python3 -S tests/proofs/sparse_equivalence.py
python3 -S tests/proofs/inventory_equivalence.py
python3 -S tests/proofs/anytime_equivalence.py
```

### Check the theorems and run the algorithm

With the pinned Lean toolchain, run these commands from the repository root. The first audits universal theorems without reading a benchmark. The second compares executions with independent enumeration. The last uses an infeasible hint and returns `[0,1]` with value `-5`.

```sh
bash scripts/check-proofs.sh
python3 -S tests/proofs/finite_ip_smoke.py
(cd proofs && lake env lean --run RunFiniteIP.lean) <<'EOF'
{"domains":[[0,1],[0,1]],"objective":[-3,-5],"rows":[{"coeff":[1,1],"rhs":1}],"hint":[1,1]}
EOF
```

The [driver](../proofs/RunFiniteIP.lean) reads one minimization problem per line. Each row represents `coeff · x ≤ rhs`. Coefficient lists must match the number of variables. The hint is optional. An input error or interruption establishes no infeasibility claim. With the local `sp150x300d.mps.gz` benchmark cache, run `python3 -S tests/proofs/cut_packing_replay.py` to replay 69 cut groups and reject a duplicate charge.

### Reporting proofs in future RSI rounds

The [proposer](../tools/rsi/agent_propose.py) asks for the input assumptions, invariant, termination argument, derivation of each pruning or bound rule and open obligations. A heuristic must state what survives an early stop. List a component as proved in Lean only when it has a corresponding function, general theorem and passing [axiom audit](../proofs/Audit.lean). Candidates cannot edit the checker or the proof library. Individual certificate counts measure benchmark coverage.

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

This example uses MINLPLib `st_e01`. The [benchmark run](rsi-tracks/results.csv) used a Bernstein bound. A separate [Lean proof](project/StE01.lean) starts from a manual transcription of the [GAMS model](https://minlplib.org/gms/st_e01.gms). With elan installed, run this command from the repository root.

```sh
lean +leanprover/lean4:v4.34.1 docs/project/StE01.lean
```

Lean checks the general rule `BilinearBox.cornerOptimal` and its application `BilinearBox.stE01Optimal`, then lists the axioms each uses. The second theorem proves that `(6, 2/3)` is feasible and that every feasible objective is at least `−20/3`, the value attained by this point. The proof covers the stated model over any linearly ordered field. Comparing the transcription with the source remains a separate step. This check runs independently of the solver and its certificate exporter.

## What has been proved

The project separates the search for a solution from the mathematical argument for a certificate. A theorem about all valid certificates is useful even when search changes. It does not imply that the solver will find a certificate within its limits.

The [pinned toolchain](../proofs/lean-toolchain) is Lean 4.34.1. The LP and MIP development uses `Std` and arbitrary-precision `Rat`. The audit covers the core theorems below. Continuous variables here range over **rational numbers**. Extending these Lean statements to real-valued coordinates is a separate task.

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

The [proof audit](../scripts/check-proofs.sh) scans for unapproved proof shortcuts, runs the build and inspects the axiom dependencies listed by [Audit.lean](../proofs/Audit.lean). It permits only `propext`, `Classical.choice` and `Quot.sound`. The current audit also requests normalization theorems from [Normalization.lean](../proofs/OptimizeProofs/Normalization.lean). The audit also applies the algorithm theorems to explicit input and result types to check their scope.

## How an integer tree works

The root model contains the original bounds, row order, objective and variable kinds. A split on integer variable `xᵢ` replaces one bound in each child. The left bound becomes `min(old_upper,k)`. The right lower bound becomes `max(old_lower,k+1)`. All other rows and ancestor restrictions remain in place. The proof uses `feasible_replace_row` and the split inequalities to justify inclusion in the corresponding child.

Each objective-bound leaf needs a dual certificate no better than the incumbent. Each infeasible leaf needs a Farkas contradiction. The incumbent must satisfy the original constraints and variable domains, including exact binary membership. If the relaxation certifies an optimum and that point satisfies every discrete restriction, restricted optimality can also establish the claim.

The exporter checks tree structure starting from node zero. It rejects cycles, shared or missing children, unreachable nodes, noninteger cuts and splits on continuous variables. The proof representation allows up to 4,095 nodes and depth 1,024. These are evidence limits. The normal MILP search budget is lower.

## Reproducing a concrete check

This is an **experimental maintainer workflow**. A concrete check can exceed its time or memory budget. Use the pinned Lean toolchain and run from the repository root. For an ordinary solution check, use [`oa verify`](optimization-guarantees.en.md#read-a-result).

```sh
cargo build --locked -p optimize-cli -p solver-checker -p solver-lab --bins
./scripts/check-proofs.sh
work=$(mktemp -d)
target/debug/optimize-anything solve examples/production.json \
  --json --output "$work/production.json"
python3 scripts/export-lean-certificate.py "$work/production.json" \
  --output "$work/Production.lean" --check
```

[The exporter](../scripts/export-lean-certificate.py) converts `ge` rows by negation, splits equalities into two inequalities and appends the upper and lower bounds of each variable. It negates minimization objectives. It records the SHA-256 digest of the input bundle's exact bytes. It embeds the input JSON and a list of characters to speed up reduction. Lean checks the list against the exact text, applies the general theorem `JsonModel.byte_size` for the byte count, then checks [decoding](../proofs/OptimizeProofs/JsonModel.lean) and normalization for this input. Proving that the parser implements all JSON semantics remains open.

With `--check`, the exporter copies proof sources into a fresh temporary project, rebuilds the theory, checks file digests and audits the generated declaration. It avoids trusting precompiled files from the working directory. The expected theorem is one of `checked_optimum`, `checked_infeasible`, `checked_integer_optimum` and `checked_integer_infeasible`. A generated file alone is insufficient. Require a successful command exit and a checked theorem for the intended model. A timeout or a failed build establishes no claim about the model.

Changes to the proofs, audit or proof tests trigger the [workflow](../.github/workflows/formal-proofs.yml) to build Lean, run `leanchecker`, audit general theorems and test JSON parsing and the finite-domain solver. A manual run also checks historical instances and certificate export. To run the certificate-specific tests after building the fixtures, use

```sh
python3 -S tests/proofs/json_parser_smoke.py
python3 tests/proofs/lean_smoke.py
python3 tests/proofs/mip_lean_smoke.py
```

The regressions exercise feasible and infeasible models, negative and rational coefficients, nested branches, malformed trees, changed witnesses, forged multipliers and altered compiled caches. A previously successful run covers only its inputs and revision.

## What remains trusted

- The checked statement refers to its mathematical model. Inspect the objective, domains, rows, bounds and input digest. A matching digest identifies bytes but cannot establish that model translation is correct.
- The [JSON parser](../proofs/OptimizeProofs/Json.lean) has kernel-checked regression cases. A complete parser specification and implementation equivalence proof remain open. File handling, the exporter, translation from flat node arrays and the Rust parser and arithmetic remain relevant to the trust boundary.
- Rust uses checked `i128` inputs and promotes arithmetic during linear certificate replay. Lean models the mathematical LP and MIP with arbitrary-precision rationals. Resource exhaustion in either system can prevent a result.
- The Rust checker continues to report `kernel_formally_verified: false`. The experimental `--require-lean` option covers specific LP and MIP proofs. It does not certify feasibility-only, quadratic, polynomial or combinatorial evidence in the extended protocol.
- Only a human review of the model can establish whether it captures the intended decision. See the [CLI guide](guide.md) and the [development plan](plan.md).

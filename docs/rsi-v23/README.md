# RSI rounds 22 and 23 · Vehicle routing

**English** · [简体中文](README.zh-CN.md) · [Round report](../rsi.en.html#round-22) · [Results](results.csv) · [Protocol](protocol.json) · [Acceptance](summary.json)

**Round 22 passed.** We measured the reduction in distance relative to the published route. Median deviations on X were **4.13% → 1.14%** and on XML100 **3.06% → 0.40%**.

**Round 23 passed.** We kept the routes and tightened the lower bound. The median upper limit on further savings fell from **18.77% to 7.03%** on X and from **26.14% to 5.97%** on XML100.

![Routing performance by panel and stage](curves.svg)

| Panel | Stage | Shorter / stronger | Within 1% of reference | Matched reference | Certified within 1% | Proved optimal | Cumulative ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| X / 100 | Baseline | — | 4 | 0 | 0 | 0 | 22.7 |
| X / 100 | v22 | 100 | 38 | 1 | 0 | 0 | 352.2 |
| X / 100 | v23 | 100 | 38 | 1 | 1 | 0 | 732.0 |
| XML100 / 54 | Baseline | — | 4 | 0 | 0 | 0 | 4.7 |
| XML100 / 54 | v22 | 54 | 43 | 12 | 0 | 0 | 175.6 |
| XML100 / 54 | v23 | 54 | 43 | 12 | 1 | 0 | 402.0 |

On `X-n101-k25`, the [original study](../benchmarks/cvrp/README.md) left a distance interval of [22165, 28677]. The new route costs 27906. The new certificate raises the lower endpoint to 26188, leaving at most 1718 distance units to save. The published reference is 27591.

## What a round has to achieve

The original X benchmark matched no reference distances and proved no optima. The first target was to halve the median deviation from the reference. The second was to halve the median certified gap remaining after v22. Each target must hold on **each panel separately**. Each round also needs at least 85 of 100 X and 38 of 54 XML100 instances to improve on **all three seeds**. A v22 win means a shorter route plan, a v23 win means a higher lower bound. A failed process, an invalid witness or a weaker solution or bound disqualifies the run. The 100 baseline endpoints must also reproduce the earlier archive.

We use the longest checked distance `U` and the lowest verified bound `L` of the three runs. Deviation from the published reference `R` is `(U−R)/R`. The certified gap is `(U−L)/U`. Only `U=L` proves optimality. Across all 154 models, 13 matched a reference and 0 had an independent proof of optimality. CVRPLIB marks 61 X references and all 54 sampled XML100 references as optimal. The remaining 39 X values are best known routes and may overstate the optimum.

**Where the evidence falls short.** Only `X-n219-k73` and `XML100_3211_01` have certified gaps of at most 1%. Of the 13 reference matches, 12 lack that guarantee. On `XML100_1271_01` the route is just 0.9991% above the reference, yet the lower bound still leaves room for 15.25% savings. Tightening bounds on problems like this is a priority.

## What changed

**[v22 route search](../../tools/rsi/cvrp22/routes.rs).** Start with the [previous iterated search](../../tools/benchmarks/cvrp/worker.rs). Pick up to seven nearby routes. Remove one route or several consecutive runs of customers. Reinsert customers at low incremental cost, temporarily allowing overload at varying penalty rates. Apply 2-opt, single and paired relocations, tail exchanges in two orientations and SWAP* with independent reinsertion. The search can accept longer feasible plans under a cooling schedule and restarts from the best plan halfway through. It retains the shortest feasible plan. The work limit depends on the number of customers and initial mean route size.

**[v23 lower bound](../../tools/rsi/cvrp22/flow.py).** The previous degree and demand-weighted bounds can leave large gaps even after the route improves. The new relaxation uses the following properties of every feasible plan.

1. Each customer has degree two. For capacity `Q` and demand `qᵢ`, orient an edge `i→j` along the trip. If demand already served is `A`, assign signed flow `2A/Q−1` and negate on reversal. Net outflow at customer `i` is `2qᵢ/Q`. Either direction on the fixed edge lies in `[2qᵢ/Q−1, 1−2qⱼ/Q]`. Customers with joint demand above `Q` cannot be adjacent.
2. A nonempty customer set `S` needs at least `ceil(q(S)/Q)` trips. Each visiting trip contributes at most one fewer internal edge than customers served in `S`. Hence at most `|S|−ceil(q(S)/Q)` edges lie inside the set.
3. Start with depot links, nearby pairs and v22 route edges. Use HiGHS 1.10.0 for continuous LPs. Add missing edges with negative reduced costs and violated rounded capacity cuts found by growing sets along fractional edges. Retain at most `5n` cuts and solve at most `min(32, max(5, floor(5500/n)))` LPs for `n` customers.
4. The [independent checker](../../tools/rsi/cvrp22/check.py) uses integer multipliers scaled by one million. Subtract weighted degree and flow equalities, add nonnegative multiples of the internal-edge inequalities and include their constant terms. This expression never exceeds the feasible cost. Minimize each edge term independently over zero use or a traversal at either flow endpoint. Charge negative terms twice on depot edges to allow singleton trips. Check every compatible edge, including missing LP columns. Round up once and keep the stronger of this bound and the inherited one. No floating-point optimality claim is trusted.

## Separate specialist comparison

| Panel | Shared | Our distance shorter / equal / longer | PyVRP median deviation | Median wall ms for v22 / v23 / PyVRP |
| --- | ---: | ---: | ---: | ---: |
| X | 100 | 98 / 0 / 2 | 3.77% | 352.2 / 732.0 / 646.0 |
| XML100 | 54 | 46 / 0 / 8 | 1.41% | 175.6 / 402.0 / 615.5 |

[PyVRP 0.11.3](peers.csv) used a 0.5 second search stopping criterion that can overrun between polls. The [comparison](peer.json) used the same three seeds and inputs in a separate session. Both sides had to return three checked plans per case. PyVRP has a five-second process limit. Our three stages share ten seconds and v23 includes the new bound. These budgets cannot establish equal-time superiority. [Peer runs and routes](peer-trials.jsonl.gz).

## Population and reproducibility

The [100 X instances](../benchmarks/cvrp/instances.csv) with 100–1,000 customers were available for development. We held out [54 XML100 instances](heldout.csv) with 100 customers each. From [10,000 public instances](https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/xml100) we crossed three depot placements, three customer distributions and six route length classes, rotating through seven demand classes and selecting the first replicate. [The panel code](../../tools/rsi/cvrp22/panel.py) checks for duplicate models ignoring customer labels. The two generators are related. These data cannot establish generalization to unrelated applications. Use all 154 as regressions next time.

Both searches were frozen before the first held-out run. The [serial runner](../../tools/rsi/cvrp22/paired.py) strips names and comments, providing neither targets nor archived routes. Each attempt starts cold with a single thread. Seeds are 22, 122 and 222. Times include process startup, reading and output. Report the median across three seeds per model, then the median across models. The longest run took 2.660 seconds. External replay uses [original integer distances](../../tools/benchmarks/cvrp/verify.py) and runs separately. The product CLI is unchanged. There is no new Lean proof.

[Environment and hashes](run.json) · [Trials](trials.jsonl.gz) · [Witnesses](proofs.jsonl.gz) · [Scorecard](../scorecard/scorecard.json)

Use Python 3.10 or newer from the repository root. The first block verifies archive consistency offline. Full replay rechecks references, visits, distances, loads and bounds from original inputs. Fetching XML100 requires bsdtar from libarchive.

```sh
python3 -S -m tools.rsi.cvrp22.replay
python3 -S -m tools.rsi.cvrp22.peer --check
python3 -S -m tools.rsi.cvrp22.plot --check
python3 -S -m unittest discover -s tests/benchmarks -p 'test_cvrp23*.py'
```

```sh
python3 -S -m tools.benchmarks.cvrp.catalog --fetch
python3 -S -m tools.rsi.cvrp22.panel --fetch --compare-x
python3 -S -m tools.rsi.cvrp22.replay --full
python3 -S -m tools.rsi.cvrp22.peer --check --full
```

For new timings use a recent stable Rust compiler and fresh output directories. Install `numpy==2.2.6` and `highspy==1.10.0`. The comparison also needs `pyvrp==0.11.3` and `vrplib==1.5.1`.

```sh
python3 -S -m tools.rsi.cvrp22.paired --test-rust
python3 -m tools.rsi.cvrp22.paired --output artifacts/benchmarks/cvrp23/new
python3 -S -m tools.rsi.cvrp22.replay --directory artifacts/benchmarks/cvrp23/new --full --write
python3 -m tools.rsi.cvrp22.peer --run artifacts/benchmarks/cvrp23/peer
```

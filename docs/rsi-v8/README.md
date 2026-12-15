# RSI round 8 · Closing integer packing gaps

**English** · [简体中文](README.zh-CN.md) · [Interactive report](../rsi.en.html#round-8) · [Per-model results](results.csv) · [Summary](summary.json)

**v8 proved 19 of 20 new packing optima, up from 8.** Only one of the 11 additional proofs came with a better solution. On the other ten, the new evidence rules out any improvement to the solution v7 had already found.

The [protocol](protocol.json) required at least four additional proofs on the new set and no loss of feasible points, bounds, objective quality or existing proofs on any of 56 models. All gates passed. We retain this as an experiment. It does not change the released CLI.

| Set | v7 proved | v8 proved | Better solutions | Median solve time v7 → v8 |
| --- | ---: | ---: | ---: | ---: |
| New packing, primary test | 8/20 | 19/20 | 1 | 202 → 295 ms |
| Previous packing, used for development | 6/20 | 20/20 | 1 | 322 → 336 ms |
| Cover and residual controls | 10/10 | 10/10 | 0 | 89 → 94 ms |
| MIPLIB 2017, development only | 1/6 | 1/6 | 0 | 302 → 308 ms |

![Proof coverage and cost on the two packing sets](curves.svg)

The gain came with extra work. On the new cases the median rose **46%**. The proof-oriented PAR-2 score fell from 12.065 to 1.410 seconds because each unproved run incurs a 20-second penalty. The median uses all solve attempts and includes process startup and the candidate's internal check. Independent replay time is separate in `check_ms`. Neither statistic predicts performance on general MILPs.

## Three examples

The MPS objective minimizes negative profit. Below we reverse the signs and endpoints to show achievable profit and the remaining upper bound.

- **Better plan.** On `packing-24-8102` the certified profit interval narrowed from [1,459, 1,487] to [1,463, 1,463].
- **Same plan, stronger evidence.** The [v7 Lean example](../rsi-v7/example.lean) bounded `packing-20-3104` in [1,461, 1,475]. The new replay excludes every profit of 1,462 or more. The original 1,461 was optimal.
- **Outside the timed score.** On `packing-28-8103` all four runs returned [2,103, 2,139]. Replaying the search with the same 160,000-node cap reproduced the unfinished traversal. The timed worker only tries an exclusion proof after the search finishes.

After scoring, we asked the [independent checker](../../tools/rsi/v8/postcheck.py) to test the archived point and prices directly. Its separate enumeration ruled out every profit above 2,103. The [supplementary proof](postcheck.json) is outside the timed protocol and leaves the score at 19/20. A future trial should test whether invoking this check earlier helps within the same budget.

## Why the bound is valid

The [worker](../../tools/rsi/v8/worker.py) first runs the frozen v7 pipeline. It tries the new rule only for an open LP interval on a supported pure integer packing. The original model must have nonnegative integer columns with finite limits, nonnegative integer capacity rows and nonpositive integer costs. The [checker](../../tools/rsi/v8/verify.py) caps the rule at 40 columns, 24 rows, upper bounds of 8, profits of 1,000, coefficients of 10,000 and capacities below 2³¹. The measured cases are smaller.

1. The [search](../../tools/rsi/v8/search.py) prices the capacities with rounded LP multipliers. It branches on expensive departures from the best reduced-profit choice first. On the last nine columns it also uses single-resource dynamic programs as upper bounds. Each drops the other capacity constraints, so any feasible completion still qualifies.
2. The separate checker first replays the exact v7 feasible point and LP price checks. It adds the row `c·x ≤ incumbent − 1`. Every strictly cheaper solution satisfies that row because all costs and variables are integral.
3. After fixing any prefix, let `A x ≤ b` denote the remaining rows, including the cutoff. For any nonnegative integer weights `y`, set `w = Aᵀy`. Every completion must satisfy `Σ min(0, wⱼ uⱼ) ≤ w·x ≤ y·b`. A contradiction removes the whole prefix. The checker rounds prices independently at a different scale. Price precision affects the work, without affecting validity.
4. At most 4,096 assignments remain in the final block. One bit identifies the same assignment in every row. Intersecting the masks, including the objective row, tests whether a single assignment meets every constraint. An empty intersection rules out that block. The checker never reads the search tables.
5. The search stops after 160,000 nodes or its time allowance. Replay rejects an exclusion that needs more than 200,000 nodes. An incomplete traversal cannot earn an optimality claim. The worker may still keep a better independently checked point with the old LP bound.

[Lean](../project/PackingV8.lean) proves the weighted contradiction and the implication from exclusion to optimality. It does not certify the parser, bit indexing, Python execution or every benchmark instance. The archive supplies the exact point and prices. Replay recomputes the exclusion, so its cost can grow exponentially.

## Reproduce and audit

The fresh cases use seeds 8101–8104 at 12, 16, 20, 24 and 28 variables. They share the [v7 generator](../../tools/rsi/v7/generated.py) with the development set. Each variable runs from 0 to 3 and there is one dense capacity row per two variables. These test new draws from the same distribution. The six MIPLIB models received no new optimality proofs. Commercial solvers were not rerun in round 8. See the separate [v7 comparison](../rsi-v7/README.md).

The [run manifest](run.json) records source and binary hashes. Both methods got the same anonymous MPS bytes, fresh serial workers, one configured thread, a 10-second wall budget with 0.25 seconds reserved for returning results, and four alternating attempts. For minimization, the score uses the worst checked objective and weakest certified lower bound. A claim requires all four attempts. This was a locally frozen protocol with no external timestamp.

Python 3.10+ can check the [journal](trials.jsonl.gz), recompute scores and replay the new packing certificates from [the archive](proofs.jsonl.gz) offline. Without original public inputs and the Rust checker the audit reports partial replay.

```sh
python3 -S -m unittest discover -s tests/rsi -p 'rsi_v8_*.py'
python3 -S tools/rsi/v8/audit.py
python3 -S tools/rsi/v8/postcheck.py
(cd proofs && lean ../docs/project/PackingV8.lean)
```

For full replay use stable Rust, Git, cached Cargo dependencies and `highspy==1.10.0` for an independent MPS check. The recorded full replay verified 81 distinct certificates and 58 distinct model, point and objective combinations. Use `--public` with the cached v7 inputs or `--fetch` to download the six public files and verify their hashes.

```sh
work=artifacts/rsi/reproduce-v8
python3 tools/rsi/build_search.py --version v5 --with-defaults --output "$work/build"
python3 tools/rsi/v8/audit.py --fetch --points --checker "$work/build/oa-check-all"
```

To repeat the measurements in a new directory, use `numpy==2.2.6` and install `coptpy==9.0.1` for the inherited v7 environment manifest. The worker calls no commercial solver. Timings may vary by machine.

```sh
python3 tools/rsi/v8/run.py --build "$work/build" --output "$work/run"
python3 tools/rsi/v8/audit.py --directory "$work/run" --public --points --checker "$work/build/oa-check-all" --write
```

# RSI v5 · Proving binary knapsack optima

**English** · [简体中文](README.zh-CN.md) · [Round 5 report](../rsi.en.html#round-5) · [Curves](curves.svg) · [Results](summary.json)

**v5 proved 23 of 36 new 64-item problems, up from 17.** All six additional proofs came from instances with independently drawn profits. This meets the [preset threshold](protocol.json) exactly. The [experimental patch](../../tools/rsi/candidates/search-v5.patch) is archived. [Source builds of the CLI](../rsi.en.md#cli-integration) now include this search. This synthetic experiment gives no ranking against commercial solvers or evidence about general mixed-integer programs.

| Panel | Problems | v4 → v5 reference matches | v4 → v5 proved optima |
| --- | ---: | ---: | ---: |
| All new models | 180 | 158 → 180 | 133 → 145 |
| New, 64 items | 36 | 25 → 36 | 17 → 23 |
| ↳ Independent profits | 12 | 8 → 12 | 5 → 11 |
| ↳ Profit = weight + 10 | 12 | 5 → 12 | 0 → 0 |
| ↳ Profit = weight | 12 | 12 → 12 | 12 → 12 |
| Earlier regression models | 60 | 52 → 60 | 50 → 60 |
| ↳ Earlier, 64 items | 12 | 4 → 12 | 2 → 12 |

The 64-item rows are subsets. For all 12 correlated 64-item cases v5 reached the reference value but exhausted 512 nodes before closing the proof. No previously stable proof was lost and no worst checked objective fell. The [45 earlier controls](control.json) retained identical outcomes.

## What earns a proof

The new path accepts maximization with 1–64 binary variables bounded by 0 and 1, one capacity inequality, positive integer weights and profits up to 2³²−1, capacity 0–65,535 and a pivot budget of at least 20,000. Other inputs follow v4.

1. Descending-capacity dynamic programming proposes a selection. The solver checks feasibility. The extra work costs up to 64 passes over 65,536 entries.
2. Each node fills free items by decreasing profit density. The first item that cannot fit sets the exact rational capacity price λ, or λ is zero if everything fits. For each item, the positive and negative parts of `profit − λ × weight` price the upper and lower bounds. These nonnegative multipliers reproduce the objective. Their weighted right-hand sides bound every feasible profit from above.
3. An exact bound no larger than the incumbent closes a leaf. An overweight selection gives a Farkas contradiction using the capacity row and the lower bounds. Otherwise the fractional item splits into 0 and 1. The checker requires a complete tree covering both children. An unfinished tree earns feasibility credit only.

## Measurement

The [generator](../../tools/rsi/v5_panel.py) crosses three families with 8, 16, 32, 48 and 64 items. Each cell has four seeds per capacity fraction (30%, 50%, 70%). The 60 [previously inspected models](../rsi-validation/README.md) are scored separately. An independent bitset calculation tracks reachable profits by weight. The solver receives no reference answer.

Two clean builds each run both versions twice per model, reversing order after the first pair. This gives [1,920 measured attempts](paired.csv). Reference matches and checked proofs must hold in all four runs per version. Limits are 512 nodes, 20,000 simplex pivots, 500 ms for each solver process and 1,000 ms separately for the external checker. The specialized path uses zero simplex pivots. DP and analytic relaxations count toward elapsed time. Equal limits allow different CPU work.

On the 180 new problems, mean solver wall time went from 35.83 to 13.66 ms and external replay from 5.22 to 4.47 ms. Mean PAR-2 went from 275.58 to 201.96 ms, charging 1,000 ms for every attempt without an accepted optimum. These observations come from [one macOS arm64 host](run.json). Rebuilding cannot reproduce exact timings.

## Replay from the repository root

Python 3.10+ can check the protocol, table and all 423 unique [evidence bundles](proofs.jsonl.gz) offline using the [independent verifier](../../tools/rsi/v5_verify.py).

```sh
python3 tools/rsi/v5_panel.py | diff -u docs/rsi-v5/protocol.json -
python3 tools/rsi/v5_audit.py
```

[Lean 4.34.1](../../proofs/lean-toolchain) can separately verify [one exported proof](example.lean) with its bundled libraries. It proves that the selection for regression seed 702 is feasible at capacity 1,616 and that no binary selection exceeds 3,941 profit. This checks the encoded mathematics. The exporter, Rust implementation and other instances remain outside that theorem.

```sh
(cd proofs && lean ../docs/rsi-v5/example.lean)
```

For full reproduction, use Git, stable Rust and a fresh working directory. The build uses cached dependencies (`cargo fetch --locked` if missing). Repeating the earlier controls requires the pinned MPS inputs (`python3 tools/rsi/public_benchmarks.py --fetch` if missing). The final command generates the new summary.

```sh
work=artifacts/rsi/reproduce-v5
for i in 1 2; do
  b="$work/build-$i"
  python3 tools/rsi/build_search.py --version v5 --output "$b"
  python3 tests/rsi/rsi_knapsack_candidate.py --baseline "$b/baseline" \
    --candidate "$b/candidate" --checker "$b/oa-check-all"
done
python3 tools/rsi/v5_audit.py --checker "$work/build-1/oa-check-all"
python3 tools/rsi/v5_lean.py --build "$work/build-1" --check
python3 tools/rsi/v5.py --builds "$work/build-1" "$work/build-2" --output "$work/run"
python3 tools/rsi/v5_audit.py --directory "$work/run" --write --checker "$work/build-1/oa-check-all"
```

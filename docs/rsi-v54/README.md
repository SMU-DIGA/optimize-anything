# RSI v54 · How much more profit can a multidimensional knapsack earn?

[简体中文](README.zh-CN.md) · [12 new cases](external.md) · [Individual scores](external.csv) · [Timing check](reserve.md) · [Six development cases](ablation.md) · [Lean theorems](../../proofs/OptimizeProofs/ReducedCore.lean)

**On 12 new multidimensional knapsacks, v54 proved six optima and HiGHS reported four numerical optima.** v54 earned more on three models and tied on nine. Its profit ceilings were tighter on eight and tied on four. It closed every five-resource case. Neither solver closed a ten-resource case.

| Two runs, 10 seconds each | v53 | v54 | HiGHS 1.10.0 |
|---|---:|---:|---:|
| Reached the published feasible profit | 3/12 | 12/12 | 9/12 |
| Own gap ≤ 1% | 10/12 | 12/12 | 11/12 |
| Optimal | 0/12 | 6/12 | 4/12 |
| Mean gap | 0.751% | 0.184% | 0.363% |
| Median gap | 0.644% | 0.063% | 0.321% |
| Median time | 5.58 s | 4.16 s | 8.73 s |

Both CLI versions used `--adaptive` with HiGHS for continuous relaxations, their own integer search and rational certificate replay. Standalone HiGHS uses numerical tolerances. Scores use the lower profit and higher ceiling of the two runs. Reference profits come from feasible plans. Matching them alone gives no proof of optimality.

[Commit 9cf274a](https://github.com/SMU-DIGA/optimize-anything/commit/9cf274abe815cb2438a6099d4c5ccc684ab44364) fixed the candidate and [protocol](external-protocol.json) before candidate runs began. Each group had six tighter bounds than v53. Both the coverage and mean-gap requirements passed. This sample covers one family with 100 binary variables per model. The search remains optional and v43 remains the default. None of the 20 earlier MIPLIB models satisfies the new algorithm's eligibility conditions.

## Run and verify

Install highspy and NumPy as described in the [guide](../guide.md). Run from the repository root. Verification needs only the Python standard library and the original input.

```sh
cargo build --locked --release -p optimize-cli --bin optimize-anything
oa=target/release/optimize-anything
"$oa" solve docs/rsi-v54/core.mps --adaptive --rsi-trace --json --output proof54.json
"$oa" verify proof54.json --model docs/rsi-v54/core.mps --json
```

In the [example](core.mps), two resources have capacity 10 each. Every item uses three units in total and earns at most three. Six items fit at most, for a profit ceiling of 18. Choose three high-profit items of each type to attain it. The MPS minimizes negative profit so the CLI shows objective and lower bound −18. The continuous relaxation permits a profit of 20. The certificate's `target=19` excludes every assignment earning at least 19.

## Verification algorithm

Let the binary vector x satisfy Ax ≤ b and earn cᵀx. Choose nonnegative integer prices y and scale S = 1,000,000. Write r = Sc − Aᵀy. The baseline z takes exactly the items with positive r. Put U = yᵀb + Σ max(rⱼ,0). Then

```text
U − S cᵀx = yᵀ(b − Ax) + Σ |rⱼ| · [xⱼ ≠ zⱼ] .
```

Both terms on the right are nonnegative. A plan earning at least T can change baseline decisions with a combined absolute reduced cost of at most U − ST.

1. **Find a plan.** [Two-block search](../../tools/rsi/advance/coreprimal54.py) keeps low-loss changes on each side and uses bitsets to find compatible pairs. Truncation affects only proposals. The solver checks each returned plan against the original constraints.
2. **Choose the target.** The [scanner](../../tools/rsi/advance/scan54.py) rounds losses down to estimate how many subsets might fit. It chooses an exclusion target within budget and raises it when a better plan appears. Replay does not depend on this estimate.
3. **Exclude higher profits.** The [checker](../../tools/rsi/advance/core54.py) takes up to 13 items with smallest |r| as the core. It enumerates every affordable subset of changes among the remaining items. Up to 8,192 core assignments are ranked by profit. Each capacity and the profit threshold yield a bitset. Their intersection must be empty for every tail subset. This proves profit at most T−1, hence a lower bound of the objective offset minus T−1.
4. **Bound work.** The model must have 1–256 binary variables, 1–24 upper resource rows and nonnegative integer profits, coefficients and capacities up to 10⁹. With more than ten rows the core has at most 12 items. Replay rejects certificates exceeding 180,000 tail visits. Interrupted scans can return plans only. If the gap stays open, the previous search can continue and the CLI retains the best checked endpoints.

## How strong is the evidence?

- A separate [timing check](reserve.md) gave HiGHS ten full seconds of internal solve time, excluding startup. Sixteen of 24 launches exceeded the original wall limit. Its mean gap fell to 0.343%, with four numerical optima.
- In the [ablation](ablation.md) the exact scan alone proved all six development optima from an empty plan. Finding a plan first reduced tail visits by 29.31% but added about 40 ms in total on this sample.
- The [regression run](regression.csv) launched the packaged CLI once per model on both earlier public panels. It proved all 41 optima and used the new certificate on 12. These models were available during development and are counted separately.
- An [independent audit](../../tests/proofs/core54_archive.py) used a separate MPS reader, bit ordering and tail traversal. It verified all 24 candidate certificates over 1,352,148 tail assignments. Reducing each exclusion target to the submitted plan's profit produced 24 correctly rejected false claims.
- [Lean](../../proofs/OptimizeProofs/ReducedCore.lean) proves the loss identity, affordable enumeration, bitset intersection, exclusion and optimality for arbitrary inputs satisfying the assumptions. Differential checks covered 362 targets and 1,397 masks. Equivalence of the production parser, mask construction code, timeouts and full CLI to Lean remains outside the [proof scope](../formal-verification.en.md).

On ten-resource cases the mean gap fell from 0.961% to 0.368%, while median time rose from 6.68 to 7.70 seconds. On mknapcb4-4 the plan earned the reference 22,772 but the certified ceiling remained 22,941. The next priority is reducing the number of tail subsets needed for a tighter bound and measuring this on another unseen set of difficult models.

## Reproduce

```sh
for study in external54 reserve54 ablation54 regression54; do
  python3 -S -m "tools.benchmarks.$study" --check
done
bash scripts/check-proofs.sh
python3 -S tests/proofs/reduced_core_smoke.py
python3 -S -m tools.benchmarks.external54 --download
python3 -S -m tools.benchmarks.external54 --replay
python3 -S tests/proofs/core54_archive.py --run
```

See the [panel report](external.md) for sources and collection instructions. Full replay of historical cases also requires the caches populated by external43 and external53 with `--download` before running the relevant `--replay` commands.

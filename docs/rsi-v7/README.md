# RSI round 7 · How good is an integer solution?

**English** · [简体中文](README.zh-CN.md) · [Interactive comparison](../rsi.en.html#round-7) · [Per-model results](results.csv) · [Audit summary](summary.json)

**15 December 2026. Keep v7 in the lab.** The integer candidate improved three existing MIPLIB solutions and returned two new ones. All six now have a checkable lower bound. Only markshare_4_0 has a complete optimality proof from the candidate. The product CLI is unchanged.

## The public comparison

All six MIPLIB 2017 benchmark instances with at most 128 columns and 256 rows qualified under the [dimension screen](../scaling/commercial/milp-limits.csv). This expands the four-model [v6 comparison](../rsi-v6/README.md). We inspected all six during development, including the two larger files. There is no performance result for the other 234 instances. Size eligibility alone says nothing about solvability.

| Model | v6 | v7 | v7 lower | COPT | HiGHS |
| --- | ---: | ---: | ---: | ---: | ---: |
| gen-ip002 | −4595.535 | −4761.7079045 | −4840.5419613 | −4655.736 | −4762.787 |
| gen-ip054 | 7366.683 | 6920.903936159 | 6765.209042728 | 6841.618 | 6862.286 |
| markshare_4_0 | 1 | 1 | 1 | 1 | 5 |
| neos5 | 16 | 15 | 13 | 15 | 15 |
| markshare2 | — | 65 | 0 | 70 | 37 |
| pk1 | — | 19 | 0 | 15 | 16 |

On four of the six models at least one peer returned a better worst-case objective than v7. COPT reported numerical optimality in all four attempts on one case. HiGHS did so on none. The methods handle the same time budget differently. v7 ends after a bounded search, while most peer runs reached the time limit.

Each model is minimized. Columns for solvers show the worst returned objective across four checked attempts. The v7 lower bound is the weakest of the four independently verified bounds. Rounded decimals are for display. The [journal](trials.jsonl.gz) contains exact rational strings for v7. Numerical peer bounds and statuses are recorded separately. A timeout with a valid incumbent can earn feasibility credit.

- Both general integer models hit arithmetic limits in v6. On gen-ip002 and gen-ip054, v7 used LP prices to guide integer moves. The incumbent is better on both. The lower bounds still leave room for improvement.
- On neos5, 53 variables are binary and ten are continuous. Fractional assignments on continuous columns helped reduce 16 to 15. Even though 15 matches the reference, the verified interval is **[13, 15]**.
- On markshare_4_0, the old solution already cost 1. The new checker rules out cost 0. This incorporates a [previously separate argument](../scaling/commercial/markshare-audit.json) into a reusable certificate rule.
- Larger inputs markshare2 and pk1 were outside the baseline importer. Both now have solutions but their lower bounds are zero. These are weak guarantees.

## Primary test on generated problems

![Integer solver scaling and certificate coverage](curves.svg)

| Family | v6 → v7 exact optima | v6 → v7 finite intervals | Strictly better points |
| --- | ---: | ---: | ---: |
| Bounded integer packing | 6 → 6 | 6 → 20 | 12 |
| Binary multicover | 20 → 20 | 20 → 20 | 0 |
| Binary choices with continuous residuals | 6 → 20 | 6 → 20 | 8 |
| Total | **32 → 46** | **32 → 60** | **20** |

An optimum is a zero-width interval. The [pre-run protocol](protocol.json) required at least eight more optima and 20 more verified finite intervals on the 60 generated cases. It also required two existing public solutions to improve and one public optimum. No earlier stable point or proof could be lost and no worst-case objective could increase. All requirements passed. The code and checks were frozen locally before the run, without external preregistration.

The [generator](../../tools/rsi/v7/generated.py) uses 12, 16, 20, 24 and 28 discrete variables with seeds 3101–3104. Packing uses integer counts from 0 to 3 and multiple random resource limits. Covering minimizes the number of selected columns under random demands. Residual models have four exact equalities and a constructed feasible assignment with total slack 1 or 2. The worker sees only anonymous MPS data. These small planted residuals favor the specialized search. All 14 new optimality proofs came from that family. **General integer packing remains the main open problem.** The next test should tighten relaxation bounds on its 14 open cases and score new cases separately.

**Time cost.** Across the 240 generated attempts per version, median wall time increased from 108.13 to 152.11 ms. PAR-2 fell from 9.36 to 4.77 s when each missing optimality proof was charged 20 s. The improvement reflects additional proofs. The packing-only PAR-2 rose slightly from 14.03 to 14.06 s.

## How the certificate works

1. v6 used its v5 Rust fallback on these MIPs. v7 starts with the same attempt. [The experimental solver](../../tools/rsi/v7/worker.py) then reconstructs a rational [LP relaxation](../../tools/rsi/v7/root.py) with explicit upper bounds. Prices guide tabu search on general integer models. [Cover repair](../../tools/rsi/v7/cover.py) uses fixed-cardinality exchanges. [Residual search](../../tools/rsi/v7/residual.py) matches partial subset sums or repairs a candidate by flipping bits. All proposal time counts. No external optimizer proposes OA solutions.
2. The [checker](../../tools/rsi/v7/verify.py) verifies the candidate on the [original MPS model](../../tools/rsi/v7/mps.py), including integrality. For minimization with nonnegative variables, row prices must be nonpositive for ≤ rows and nonnegative for ≥ rows. Equality prices are unrestricted. Let `r = c − Aᵀy`. A valid lower bound is `bᵀy + Σ(rⱼ uⱼ for rⱼ < 0)`. Each negative reduced cost needs an explicit finite upper bound `uⱼ`. If all continuous costs vanish and integer costs are multiples of a positive step, rounding the bound up to that step is valid.
3. For the residual rule, `Az + s = b` has integral data, binary `z` and one nonnegative unit-cost slack per row. Every slack must therefore be integral. For each cheaper slack vector the checker independently excludes matching subsets using two sets of mixed-radix encoded sums. The solver searches with tuples. Work limits prevent exhaustive checks on large instances. This proof does not transfer to arbitrary mixed-integer programs.
4. [Lean](../project/IntegerV7.lean) proves the relaxation bound and lattice rounding under the stated hypotheses. The [standalone example](example.lean) verifies the actual integer profit interval **[1,461, 1,475]** on packing-20-3104. The model minimizes negative profit. A gain of at most 14 remains possible. MPS parsing, export, solver code and residual enumeration remain outside this Lean proof.

## Reproduce

The [run manifest](run.json) records the environment and source hashes. There were 96 public attempts (six models × four methods × four repeats) and 480 generated attempts (60 models × two methods × four repeats). The runner rotates order and uses fresh serial processes, one configured thread, and a 10 s wall limit including import and startup with 0.25 s reserved for returning the result. COPT 9.0.1 and HiGHS 1.10.0 used zero MIP gaps. External replay is separate. All methods face the same absolute 10⁻⁶ MPS feasibility and objective-consistency check. Only exact proofs earn OA bounds.

From the repository root, Python 3.10+ suffices to check the journal, regenerate scores and replay the new synthetic certificates. This offline mode explicitly reports partial replay. Use the Lean version pinned in `proofs` to check the example.

```sh
python3 -S tools/rsi/v7/audit.py
python3 -S tools/rsi/v7/export_lean.py --check
python3 -m unittest discover -s tests/rsi -p 'rsi_v7_*.py'
(cd proofs && lean ../docs/project/IntegerV7.lean && lean ../docs/rsi-v7/example.lean)
```

For full replay use Git, stable Rust, cached Cargo dependencies, and Python with `highspy==1.10.0`. The [auditor](../../tools/rsi/v7/audit.py) checks all 66 original matrices with a second reader, verifies 108 distinct model-point-objective tuples, rebuilds the old conversions and validates [124 distinct proofs](proofs.jsonl.gz). Use `--fetch` to obtain the six original MPS files and verify their hashes, or `--public` with the original files cached under `artifacts/rsi/v7-inputs`.

```sh
work=artifacts/rsi/reproduce-v7
python3 tools/rsi/build_search.py --version v5 --with-defaults --output "$work/build"
python3 tools/rsi/v7/audit.py --fetch --points --checker "$work/build/oa-check-all"
```

To repeat the measurements in a new directory, also install `numpy==2.2.6` and `coptpy==9.0.1` with access to the appropriate COPT runtime. Results under wall limits may vary. The measured host was one Apple M2 Pro with Python 3.10.10.

```sh
python3 tools/rsi/v7/run.py --build "$work/build" --output "$work/run"
python3 tools/rsi/v7/audit.py --directory "$work/run" --write --public --points --checker "$work/build/oa-check-all"
```

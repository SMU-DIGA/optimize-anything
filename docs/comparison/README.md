# Reproduce the solver comparison

The commercial comparison below uses earlier limits. See [v57 on all 240 MIPLIB models](../rsi-v57/README.md) for the current CLI and HiGHS results. COPT was not rerun.

[Comparison](index.html) · [简体中文](README.zh-CN.md) · [Summary](summary.json) · [One row per model](models.csv)

**[RSI final evaluation](../benchmarks/final/README.md)** · 12 tracks, 20 suites and 15,885 problems. Final reports must cover the entire relevant track, including timeouts and unsupported inputs. The samples below are for development only.

On 16 December 2026 we tested the release CLI, COPT and HiGHS on the same 193 minimization models. **COPT could run 131 under the available license.** Use the COPT view for those models and the HiGHS view to see all 193. The page covers [other problem families](../../tools/project/gap_families.py) and [product features](../../tools/project/gap_features.py) separately. The six radar scores use only the LP and MILP runs.

## What ran

| Engine | Configuration | Trial records | Run metadata |
| --- | --- | --- | --- |
| Optimize Anything (OA) | Release 0.1.0 from `8cb26f0`, default MPS mode, HiGHS 1.10.0 for numerical proposals, NumPy 2.2.6 | [CLI](cli.jsonl) | [Release build](cli-run.json) |
| COPT | `coptpy` 9.0.1 in size-limited mode | [COPT](copt.jsonl) | [COPT run](copt-run.json) |
| HiGHS | `highspy` 1.10.0 as a standalone solver | [HiGHS](highs.jsonl) | [HiGHS run](highs-run.json) |

- All 98 [Netlib LPs](../benchmarks/lp.csv) ran twice. Of the 240 [MIPLIB 2017 models](../benchmarks/mip.csv), all 95 with at most 8,192 columns and 16,384 rows ran three times. These include the original 64 and [31 additional models](../rsi-v38/expanded.csv). Each engine made 481 attempts, or 1,443 in total. Prior benchmark exposure limits what this says about unseen models.
- Each attempt used a fresh process, the same uncompressed MPS bytes checked by SHA-256, one solver thread and a 10 s wall limit. The machine ran macOS on arm64 with Python 3.10.10. Each engine used **three queues**. Their runs overlapped and the queues had different schedules. The timing figures include startup and reflect this load. They cannot establish a general speed ratio.
- The [CLI collector](../../tools/benchmarks/gap_cli.py) times solving through certificate export. A separate CLI verification runs outside that time. The [peer worker](../../tools/benchmarks/peers_worker.py) reserves 0.5 s for returning results within the wall limit, sets feasibility and integrality tolerances to `1e-6` and requests zero absolute and relative MIP gaps. Import, callbacks and result handling count towards the limit.

## Read the scores

COPT refused 5 LPs and 57 MILPs due to license limits. Those attempts remain in the records as `license_limit`. The COPT and **Best observed** views exclude those models for both sides. The HiGHS view keeps the full sample. Input rejections, timeouts and missing results stay in each applicable denominator. A solver that reaches its internal time limit can still return a solution or bound before the process deadline.

[Scoring](../../tools/project/gap_scores.py) counts each model once per axis. Every repeat must satisfy the condition. For minimization, `U` is the largest reported feasible objective across repeats, `L` the smallest lower bound. An endpoint is missing if any repeat lacks it. For reference optimum `R`, define `d(x, y) = abs(x - y) / max(1, abs(y))`.

| Axis | Pass condition | COPT or Best observed denominator | HiGHS denominator |
| --- | --- | ---: | ---: |
| LP optimal | Optimal on both attempts | 93 | 98 |
| LP optimal within 1 s | Optimal and at most 1 s on both attempts | 93 | 98 |
| MILP feasible | `U` present | 36 | 92 |
| MILP solution within 1% | `d(U, R) ≤ 0.01` | 36 | 92 |
| MILP bound within 1% | `d(L, R) ≤ 0.01` | 36 | 92 |
| MILP resolved | Every attempt optimal or every attempt infeasible | 38 | 95 |

The first three MILP axes use cases with a finite reference optimum. The last includes 2 known infeasible cases in the COPT view and 3 in the full sample. The [reference checks](../../tools/benchmarks/gap_audit.py) use 92 available exact LP optima and the MIPLIB v38 statuses and objectives after timing. Six LPs have no archived reference optimum. They still count towards both LP axes.

- **Best observed** counts a pass if either peer passed that model and axis across all repeats. Different solvers can pass different axes. This comparison cannot establish a global state of the art. A positive difference in percentage points favors OA. The lists of misses identify models only the comparator passed.
- **Own gap** uses `d(L, U) ≤ 0.01`. Cost ties and LP objective agreement use `d(U_OA, U_peer) ≤ 1e-6`. LP timing compares models both engines finished optimally, taking the median across repeats first and then across models.
- **Stage** assigns each model to the first applicable category. The order is resolved, input rejection, unresolved LP, known infeasible MILP, missing solution, solution outside 1%, then a loose or missing bound (`bound`) or a remaining proof with own gap ≤1% (`proof`). The stage identifies the first unmet outcome.

In the CLI journal, `reason` distinguishes file size (`file_limit`), matrix size (`dimension_limit`) and unsupported bound syntax (`unsupported_bound`). In `models.csv`, `oa_unstable` means the CLI status changed across repeats. The CSV rounds numbers for display. Use the journals for exact CLI fractions and original peer reports.

## Verify the archive

Run commands from the repository root with Python 3.10 or newer. The audit scripts use the standard library and committed files only. The last command checks the generated summary, CSV and pages. Omit `--check` from that command to rebuild them.

```sh
python3 -S tools/benchmarks/gap_witnesses.py --check
python3 -S tools/benchmarks/gap_audit.py
python3 -S -m unittest discover -s tests/comparison -p 'test_*.py'
python3 tools/project_page.py --check
```

The [witness audit](../../tools/benchmarks/gap_witnesses.py) checks the schedule, model hashes, repeats, claim structure, archive digests and proof references. The [compressed proof archive](cli-proofs.jsonl.gz) contains 209 distinct bundles for 452 attempts. The `proof` key is SHA-256 of the compact, sorted-key JSON line excluding its newline.

For independent replay, fetch the source models once. The fetchers verify all 98 LPs and 240 MILPs and populate `artifacts/benchmarks/lp/*.mps` and `artifacts/benchmarks/mip/*.mps.gz`. With the cache populated, only the last command is needed.

```sh
python3 -S tools/benchmarks/lp.py --fetch
python3 -S tools/benchmarks/mip.py --fetch
python3 -S tools/benchmarks/gap_witnesses.py --replay
```

Replay uses the [exact Python checker](../../tools/rsi/advance/check.py) on the original bytes, verifies every distinct witness and its reported endpoints, and rechecks parser rejection reasons. COPT and HiGHS provide numerical reports checked for consistency. Only the CLI supplies replayable certificates here. This verifies claims about individual inputs. Full equivalence between the production Rust and Python code and Lean remains unproved.

## Collect new timings

Use a checkout containing these measurement tools and the solver revision `8cb26f0` in its Git history. Prepare the cache above and use a fresh directory. The commands below build only the solver from that revision. They use stable Rust, Cargo, Python 3.10.10 and POSIX shell tools. Install the peers into the two directories expected by [the collectors](../../tools/benchmarks/peers.py) on a clean checkout.

```sh
run="$(mktemp -d "$PWD/artifacts/gap-repeat.XXXXXX")"
mkdir -p "$run/src"
git archive 8cb26f0ddbdabe4dca4158e734569f0fdbefba34 | tar -xf - -C "$run/src"
cargo build --locked --release --manifest-path "$run/src/Cargo.toml" \
  --target-dir "$run/target" -p optimize-cli --bin optimize-anything
python3 -m venv "$run/env"
py="$run/env/bin/python3"
"$py" -m pip install numpy==2.2.6 highspy==1.10.0
"$py" -m pip install --no-deps --target artifacts/architecture/highspy highspy==1.10.0
"$py" -m pip install --no-deps --target artifacts/matched/libs coptpy==9.0.1

OA_MPS_PYTHON="$py" "$py" tools/benchmarks/gap_cli.py \
  --binary "$run/target/release/optimize-anything" --output "$run/cli"
"$py" tools/benchmarks/gap_peers.py --engine copt --run "$run/copt"
"$py" tools/benchmarks/gap_peers.py --engine highs --run "$run/highs"
```

These commands run the engines in sequence. Each still uses three queues. Machine load and the local COPT license can change outcomes. The CLI saves one compressed log per trial in `$run/cli`. The [peer collector](../../tools/benchmarks/gap_peers.py) writes one journal per queue and a run manifest in each peer directory.

### Reassemble the original archive

These commands require the **original private collection logs** in `artifacts/gap`. They export to a separate directory. Public verification needs only the files described above.

```sh
copy="$(mktemp -d "$PWD/artifacts/gap-export.XXXXXX")"
python3 -S tools/benchmarks/gap_witnesses.py --publish artifacts/gap/cli --output "$copy"
python3 -S tools/benchmarks/gap_peers.py --engine copt --publish artifacts/gap/copt --output "$copy"
python3 -S tools/benchmarks/gap_peers.py --engine highs --publish artifacts/gap/highs --output "$copy"
python3 -S tools/benchmarks/gap_witnesses.py --check --output "$copy"
```

**Keep new runs separate.** The CLI exporter pins this run's executable SHA-256 and environment. A rebuild can change the hash even from identical source. The exporter rejects logs from a different binary. A new campaign needs its own provenance, build hash and output directory. The original collection logs can include local paths and should remain private.

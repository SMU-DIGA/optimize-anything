# Reproducing the v43 public test

[中文](external.zh-CN.md) · [Protocol](external-protocol.json) · [Trials](external-trials.jsonl.gz) · [Rows](external.csv) · [Summary](external.json)

## Public inputs

J. E. Beasley maintains [OR-Library at Brunel University](https://people.brunel.ac.uk/~mastjjb/jeb/info.html). The [library's terms](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html) identify the MIT licence. The downloader retrieves seven original files directly from the university into a local cache and checks each SHA-256 digest. This repository distributes our conversion code, hashes, measurements and proof bundles.

We chose the first complete group in each of three catalogues before timing. A search of the pre-v43 repository found no prior use of these 16 inputs. Earlier work used the distinct ordinary assignment instance `assign100`. Some inputs in each group are closely related and this panel is small. It tests transfer to those groups and cannot establish performance on large general MILPs.

| Group | Data and modelling choice | Variables |
|---|---|---:|
| [Capacitated warehouses](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/capinfo.html) | Set IV, `cap41` to `cap44`. A binary variable opens each warehouse. Continuous fractions of each customer's demand sum to one. Demand-weighted allocations cannot exceed the open capacity. Allocation costs apply to a whole customer's order. | 16 binary + 800 continuous |
| [Generalised assignment](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/gapinfo.html) | All five `gap1` instances. Assign each of 15 jobs to one of five agents and respect each agent's resource budget. | 75 binary |
| [Multidimensional knapsack](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html) | All seven `mknap1` instances. Choose projects subject to simultaneous resource limits. | 6–50 binary |

The converter retains decimal values and negates the last two maximization objectives. Inputs have anonymous identifiers. The public targets come from [capopt](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capopt.txt), the maximization table in the assignment catalogue and the knapsack headers. They never enter the solver. A target match alone cannot certify optimality. A contradiction with the target or another run blocks acceptance.

## Reading the numbers

Each solver receives the same MPS bytes twice, in fresh processes with one solver thread and two concurrent queues. The ten seconds include startup, reading, solving, export and shutdown. A separate CLI verification process runs after timing. Each block ran at a different time, so elapsed times are indicative. The baseline uses default v42 and the challenger uses v43 `--tree`. Standalone HiGHS 1.10.0 reserves 1.3 seconds for shutdown and reports numerical results.

For each model, retain the larger cost U and smaller bound L. A late or missing result loses its corresponding endpoint. The relative gap is `abs(U-L) / max(1,abs(U))`. Summary medians for the gate use models with both endpoints in both CLI versions. Individual engine summaries use each engine's own coverage. Wins and losses refer to the challenger relative to the named peer. A bound win means a higher lower bound. The numerical peer and reference comparison uses `1e-6 * max(1,abs(reference))` tolerance for HiGHS. CLI comparisons use rational endpoints.

The columns `v43_proof_nodes`, `v43_proof_depth` and `v43_proof_cuts` contain both trials separated by a vertical bar. They count only the exported tree, with depth zero at its root. A zero node count means another certificate was retained. Explored nodes may be absent.

## Recheck

Run at the repository root with Python 3.10 or newer. The first command works offline without any solver or source cache. The second downloads missing files. The third rebuilds the models and replays all CLI certificates using the standard library. Optional export requires a new directory.

```sh
python3 -S -m tools.benchmarks.external43 --check
python3 -S -m tools.benchmarks.external43 --download
python3 -S -m tools.benchmarks.external43 --replay
python3 -S -m tools.benchmarks.external43 --export /tmp/oa43-models
```

For fresh measurements use a new cache, the [v42 numerical environment](../rsi-v42/README.md) and the [pinned peer setup](../comparison/README.md). The collector checks the recorded executable digests, so another build requires a separate experiment. Use the Python interpreter with HiGHS installed for the optional parser cross-check.

```sh
cache=artifacts/v43/external-repeat
python3 -S -m tools.benchmarks.external43 --cache "$cache" --download
"$OA_MPS_PYTHON" -m tools.benchmarks.external43 --cache "$cache" --crosscheck
python3 -m tools.benchmarks.external43 --cache "$cache" --collect v42 --binary "$V42"
python3 -m tools.benchmarks.external43 --cache "$cache" --collect highs
python3 -m tools.benchmarks.external43 --cache "$cache" --collect v43 --binary "$V43"
```

## How much did branching and cut separation contribute?

This [retrospective diagnostic](depth.json) uses the same 16 models after scoring. For each model, the four searches independently start with the first v42 plan. Both v42 runs had identical costs. Each calculation keeps the stronger of its proposed lower bound and the weaker v42 bound. The three variants with cuts reuse the first v42 residual cover rows when available. [All 64 candidate certificates](depth-trials.jsonl.gz) replay against the original MPS bytes. The [per-model table](depth.csv) includes weaker proposals.

| Search variant | Node cap | Exact optimum | Gap ≤ 1% | Total LP calls |
|---|---:|---:|---:|---:|
| Retained v42 results | — | 1 | 8 | — |
| Root cuts and at most one split | 3 | 4 | 13 | 77 |
| Multi-level tree without cuts | 255 | 12 | 14 | 1,870 |
| Multi-level tree with root cuts | 251 | 14 | 16 | 1,077 |
| Also separate global cuts at early descendants | 243 | 15 | 16 | 575 |

Each component search uses a 30-second guard. None reached it. The experiment counts calls to `Highs.run` and limits multi-level variants to at most 255 such calls per model. Actual work and per-call cost differ. Varying the node limits also changes the search. This comparison cannot isolate a speedup or enter the original acceptance gate.

Additional separation improved one bound over the root-only variant, weakened one and tied on 14. For `gap1-5` the root-only bound was −327 after 254 LP calls. With descendant separation the lower bound reached the cost of −326 after 26 calls. For `mknap1-6` both cut variants reached their node limits after 254 calls with bounds −10,621 and −10,630 respectively. The bare tree certified the cost of −10,618 in 213 calls. The archived CLI uses a different node cap and returned −10,629.

```sh
python3 -S -m tools.benchmarks.depth43 --check
python3 -S -m tools.benchmarks.depth43 --replay
"$OA_MPS_PYTHON" -m tools.benchmarks.depth43 --collect artifacts/v43/new-diagnostic
```

The first command checks accounting offline. The others need the downloaded sources. The last launches new solves into a new directory.

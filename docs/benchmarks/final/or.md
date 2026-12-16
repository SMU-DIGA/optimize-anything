# OR-Library for RSI final evaluation

[简体中文](or.zh-CN.md) · [545-model manifest](or.csv) · [Source digests and conversion](../../../tools/benchmarks/final_or.py)

We use the complete populations of **four OR-Library categories** used in RSI v43–55. Each row identifies one optimization problem. Larger instances and previous development cases stay in the totals. These are local evaluations on J. E. Beasley's [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/info.html) at Brunel University.

| Official category | Suite | Cases | Objective and references |
|---|---|---:|---|
| [Multidimensional knapsack](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html) | `or-mknapcb` | 270 | All nine Chu–Beasley files, 30 each. Negate profit to minimize. Only the first [mkcbres](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt) table supplies feasible profits. The second contains relaxation values. |
| Multidimensional knapsack | `or-mknap1`, `or-mknap2` | 7 + 48 | Use the optima in each source. The [mknap2](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknap2.txt) example in the preamble duplicates WEING1. Count its actual problem record once. Capacities precede the matrix in this file. |
| [Generalised assignment](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/gapinfo.html) | `or-gap`, `or-gap-min` | 60 + 24 | Assign each job once within agent budgets. Negate the objective and listed optima for files 1–12. A–D minimize positive cost and have no reference in the source table. |
| [Capacitated warehouses](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/capinfo.html) | `or-cap` | 49 | Binary openings, continuous shares of customer demand. The 40 files include 37 ordinary instances and three templates with four distinct capacities each. [capopt](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capopt.txt) gives all capacities and rounded optima to three decimals. |
| [Set covering](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/scpinfo.html) | `or-scp`, `or-rail` | 80 + 7 | Minimize selected column costs while covering each row at least once. The seven railway files list columns instead of rows. All are included, even those exceeding one million variables. |

The covering references use [Nan Li, Tables 1.3 and 1.4](https://knight.cis.temple.edu/~latecki/Dissertations/DissertationNanLi.pdf#page=30). We record 50 classical optima. We conservatively classify the 20 NRE–NRH costs as feasible because the OR-Library description identifies heuristic values for that group. No reference is assigned to the ten CYC/CLR and seven railway instances. Across all 545 cases, 165 have optimal references, 49 have rounded optima, 290 have feasible references and 41 have no reference. A feasible reference may be improved. Matching a published value alone earns no verification credit.

The converter checks 154 source files and three reference files against SHA-256 pins. The names in the CSV are for scoring only. Solvers receive anonymous minimization MPS files with their own byte counts and digests. The Chu–Beasley names are one-based within each file. The reference keys are zero-based by resource count and variable count. All source data stays in the local cache. The manifest and code can be checked without a solver.

```sh
python3 -S -m tools.benchmarks.final_or --check
python3 -S -m tools.benchmarks.final_or --download
python3 -S -m tools.benchmarks.final_or --verify
python3 -S tests/benchmarks/test_final_or.py
```

The download caches inputs in `artifacts/benchmarks/final/or/source`. Verification rebuilds one model at a time. Use `python3 -m tools.benchmarks.final_or --crosscheck` with highspy installed to compare both readers on all 325 knapsack instances. Preparation and parsing do not yield solver scores.

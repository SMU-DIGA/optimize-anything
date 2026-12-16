# Routing and project scheduling for RSI final evaluation

[简体中文](routes.zh-CN.md) · [Routing manifest](routes.csv) · [Scheduling manifest](schedule.csv)

The 2026-12-17 snapshot covers **10,211 routing problems** and **2,040 single-mode scheduling problems**. Report each suite separately so the 10,000 XML100 cases do not obscure the results on larger problems. Each denominator includes earlier development cases and any unsupported inputs.

| Suite | Cases | Published optimal | Feasible upper bound only |
|---|---:|---:|---:|
| `tsplib95-tsp` | 111 | 111 | 0 |
| `cvrplib-x` | 100 | 61 | 39 |
| `cvrplib-xml100` | 10,000 | 10,000 | 0 |
| `psplib-j30` | 480 | 480 | 0 |
| `psplib-j60` | 480 | 382 | 98 |
| `psplib-j90` | 480 | 375 | 105 |
| `psplib-j120` | 600 | 90 | 510 |

All objectives are minimized. A feasible reference can be improved. Matching a published optimum does not establish that the solver produced a proof.

## Sources and checks

- **Symmetric TSP** · [TSPLIB95](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/) ([Reinelt, 1991](https://doi.org/10.1287/ijoc.3.4.376)). The full [symmetric archive](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/ALL_tsp.tar.gz) spans 14 to 85,900 cities. The [optimal costs](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/TSP-BEST.html) include two versions of `dsj1000`. The archived file uses `CEIL_2D` with cost 18,660,188. Keep `linhp318` (41,345) distinct from `lin318` (42,029) despite their shared internal name. The former has a fixed edge between 1 and 214.
- **Capacitated vehicle routing** · CVRPLIB [Set X](https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/instances) ([Uchoa et al.](https://doi.org/10.1016/j.ejor.2016.08.012)) spans 100 to 1,000 customers. [XML100](https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/xml100) ([Queiroga et al.](https://openreview.net/forum?id=yHiMXKN6nTl)) has 100 customers per case and 378 parameter groups. The first 172 groups have 27 cases each and the remaining 206 have 26. Verification replays all 10,100 published solutions, checking each customer exactly once, capacity and nearest-integer Euclidean edge costs. It also checks for duplicates across both suites after ignoring client order and names.
- **Resource-constrained project scheduling** · [PSPLIB single-mode sets](https://www.om-db.wi.tum.de/psplib/getdata.php?mode=sm) ([Kolisch and Sprecher, 1997](https://ideas.repec.org/a/eee/ejores/v96y1997i1p205-216.html)). Each parameter group has ten instances. Validation covers precedence, four renewable resources and the scheduling horizon. J30 uses the published `.opt` table. For the other sets we check the merged summary against the `.hrs` upper bounds and available `.lb` lower bounds. Optimal status requires equal bounds and the publisher's proof flag. For `j12018_3` both bounds are 100 and the flag is set, though the optional `optimal_makespan` field is empty.

## Reproduce

The [routing importer](../../../tools/benchmarks/final_routes.py) and [scheduling importer](../../../tools/benchmarks/final_schedule.py) use the Python standard library. XML100 extraction also requires `bsdtar` (macOS system tar or Linux `libarchive-tools`). Follow the publishers' usage and redistribution rules, including the [CVRPLIB terms](https://galgos.inf.puc-rio.br/cvrplib/en/register/terms). Original instances and solutions stay in the local `artifacts/` cache.

`--check` checks the manifest offline without any data. `--download` fetches missing sources and verifies them. `--verify` repeats verification offline, including the SHA-256 and byte count of every decompressed input. These commands do not run a solver.

```sh
python3 -S -m tools.benchmarks.final_routes --check
python3 -S -m tools.benchmarks.final_schedule --check
python3 -S -m tools.benchmarks.final_routes --download
python3 -S -m tools.benchmarks.final_schedule --download
python3 -S -m tools.benchmarks.final_routes --verify
python3 -S -m tools.benchmarks.final_schedule --verify
```

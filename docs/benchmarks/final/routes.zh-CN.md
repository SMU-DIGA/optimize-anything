# RSI 终评的路线与项目调度题库

[English](routes.md) · [路线清单](routes.csv) · [调度清单](schedule.csv)

2026-12-17 冻结的题库含 **10,211 道路线题**和 **2,040 道单模式调度题**。终评按题组分别报告，避免 XML100 的一万道题掩盖更大规模题目的表现。每组分母都包含开发期间用过的题和当前不支持的输入。

| 题组 | 全量题数 | 已公布最优值 | 仅有可行上界 |
|---|---:|---:|---:|
| `tsplib95-tsp` | 111 | 111 | 0 |
| `cvrplib-x` | 100 | 61 | 39 |
| `cvrplib-xml100` | 10,000 | 10,000 | 0 |
| `psplib-j30` | 480 | 480 | 0 |
| `psplib-j60` | 480 | 382 | 98 |
| `psplib-j90` | 480 | 375 | 105 |
| `psplib-j120` | 600 | 90 | 510 |

这些题都以最小化为目标。可行上界仍可能被改进。即使目标值达到已公布最优值，也不能据此认定求解器给出了最优性证明。

## 来源与核验

- **对称旅行商问题** · [TSPLIB95](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/)（[Reinelt，1991](https://doi.org/10.1287/ijoc.3.4.376)）。[完整对称题包](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/ALL_tsp.tar.gz)覆盖 14 至 85,900 个城市。[最优值表](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/TSP-BEST.html)中 `dsj1000` 有两个版本，按题包原文件采用 `CEIL_2D` 的 18,660,188。`linhp318` 和 `lin318` 的内部名称相同，但前者含连接 1 和 214 的固定边，须分别保留，参考值依次为 41,345 和 42,029。
- **有容量约束的车辆路径问题** · CVRPLIB [X 组](https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/instances)（[Uchoa 等](https://doi.org/10.1016/j.ejor.2016.08.012)）覆盖 100 至 1,000 名客户。[XML100](https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/xml100)（[Queiroga 等](https://openreview.net/forum?id=yHiMXKN6nTl)）每题 100 名客户，前 172 个参数组合各有 27 题，其余 206 个组合各有 26 题。校验程序逐一回放全部 10,100 份公布解，检查每位客户恰好被服务一次、车辆容量和逐边四舍五入的欧氏距离。忽略客户顺序和名称后，还会在两组内和组间查重。
- **资源受限项目调度** · [PSPLIB 单模式题库](https://www.om-db.wi.tum.de/psplib/getdata.php?mode=sm)（[Kolisch 和 Sprecher，1997](https://ideas.repec.org/a/eee/ejores/v96y1997i1p205-216.html)）。每个参数组合包含十道题，逐题检查工序先后关系、四种可再生资源和时间范围。J30 采用官方 `.opt` 表。其余三组将汇总表与 `.hrs` 上界及已有的 `.lb` 下界交叉核对，仅在上下界相等且官方标记为已证明时记录最优值。`j12018_3` 的可选字段 `optimal_makespan` 为空，但上下界均为 100，且已有证明标记。

## 复现

[路线导入程序](../../../tools/benchmarks/final_routes.py)和[调度导入程序](../../../tools/benchmarks/final_schedule.py)使用 Python 标准库。解压 XML100 还需要 `bsdtar`，可用 macOS 系统自带的 tar 或 Linux 的 `libarchive-tools`。使用和再分发时请遵守各发布方的要求，包括 [CVRPLIB 条款](https://galgos.inf.puc-rio.br/cvrplib/en/register/terms)。原题和参考解仅存放于本地 `artifacts/` 缓存。

`--check` 无需题库即可离线核对清单。`--download` 下载缺失的源文件并进行校验。`--verify` 离线复核缓存，逐题比对解压后输入的 SHA-256 和字节数。以下命令均不运行求解器。

```sh
python3 -S -m tools.benchmarks.final_routes --check
python3 -S -m tools.benchmarks.final_schedule --check
python3 -S -m tools.benchmarks.final_routes --download
python3 -S -m tools.benchmarks.final_schedule --download
python3 -S -m tools.benchmarks.final_routes --verify
python3 -S -m tools.benchmarks.final_schedule --verify
```

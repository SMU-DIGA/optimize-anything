# RSI 最终评测采用的 OR-Library 全量题组

[English](or.md) · [545 道题清单](or.csv) · [原始摘要和模型转换](../../../tools/benchmarks/final_or.py)

这里收录 RSI v43–55 用过的 **四类 OR-Library 题目的全部实例**。每行代表一道优化题，超出规模限制的题和开发阶段用过的题均计入分母。评测由本项目本地运行，题目来自布鲁内尔大学 J. E. Beasley 维护的 [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/info.html)。

| 官方类别 | 题组 | 题数 | 目标和参考值 |
|---|---|---:|---|
| [多维背包](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html) | `or-mknapcb` | 270 | Chu–Beasley 全部 9 份文件，每份 30 题。最大化收益转成最小化负收益。[mkcbres](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt) 仅第一张表给出可行收益，第二张表是连续松弛值。 |
| 多维背包 | `or-mknap1`、`or-mknap2` | 7 + 48 | 原文件标注了最优值。[mknap2](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknap2.txt) 开头的示例与正文 WEING1 重复，只计正文一次。该文件先给容量，再列系数矩阵。 |
| [广义分配](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/gapinfo.html) | `or-gap`、`or-gap-min` | 60 + 24 | 每项任务只分配一次，满足各方预算。第 1–12 份文件的收益及官网给出的最优值均取负。A–D 原本就最小化成本，官网表格未列参考值。 |
| [有容量的仓库选址](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/capinfo.html) | `or-cap` | 49 | 仓库开关为二元变量，客户需求可以按比例分配。40 份文件含 37 道普通题和 3 个模板，每个模板分别取 4 种容量。[capopt](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capopt.txt) 给出各档容量和保留三位小数的最优值。 |
| [集合覆盖](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/scpinfo.html) | `or-scp`、`or-rail` | 80 + 7 | 最小化入选列的总成本，保证每行至少覆盖一次。7 道铁路题的原始数据按列排列，全部保留，包括变量超过一百万的实例。 |

集合覆盖参考值来自 [Nan Li 的表 1.3 和 1.4](https://knight.cis.temple.edu/~latecki/Dissertations/DissertationNanLi.pdf#page=30)。50 道经典题采用文献报告的最优值。官网对 NRE–NRH 组提及启发式结果，因此保守地将 20 道题的成本标为可行值。10 道 CYC/CLR 和 7 道铁路题的参考值留空。合计 545 题中，165 题有最优参考值、49 题有舍入最优值、290 题有可行参考值、41 题无参考值。可行参考值可以被超越。单独达到文献中的数值不能算完成最优性证明。

转换程序用 SHA-256 核验 154 个原始数据文件和 3 个参考文件。清单中的题名只供计分。求解器接收匿名的最小化 MPS 模型，清单逐题记录该输入的字节数和摘要。Chu–Beasley 文件内部题号从 1 开始，匹配参考表时按资源数和变量数分组，组内编号从 0 开始。原始数据仅保存在本地。核对清单和运行转换测试无需安装求解器。

```sh
python3 -S -m tools.benchmarks.final_or --check
python3 -S -m tools.benchmarks.final_or --download
python3 -S -m tools.benchmarks.final_or --verify
python3 -S tests/benchmarks/test_final_or.py
```

下载命令将原始文件缓存到 `artifacts/benchmarks/final/or/source`，验证命令逐题重建模型。装好 highspy 后，运行 `python3 -m tools.benchmarks.final_or --crosscheck` 可对全部 325 道背包题逐项对照两个读取器的结果。准备题库与读取校验不计为求解成绩。

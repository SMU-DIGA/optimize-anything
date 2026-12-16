# RSI 最终评测中的二次规划题

[English](qp.md) · [591 道题的身份与参考值](qp.csv) · [导入程序](../../../tools/benchmarks/final_qp.py)

2026 年 12 月 17 日的快照收录**两套完整题库**，各自保留全量分母。CSV 记录了每个解压后原始输入的 SHA-256 和字节数，共 1,200,166,629 字节。清单中没有求解成绩。目标参考值只供运行后对照，求解期间不得传给搜索程序。

## Maros–Mészáros · 138 道凸二次规划题

[原始报告](https://www.doc.ic.ac.uk/rr2000/DTR97-6.pdf)列出 138 道题。[固定版本镜像](https://github.com/optimizers/maros-meszaros-mirror/tree/9adfb5707b1e0b83a2e0a26cc8310704ff01b7c1)用扩展名为 `.SIF` 的文件保存 QPS 文本，[镜像说明](https://github.com/optimizers/maros-meszaros-mirror/blob/9adfb5707b1e0b83a2e0a26cc8310704ff01b7c1/README)记录了格式调整。138 个名称及维度均与[历史 MAT 清单](../convex.csv)一致。HS268 和 S268 从 `ROWS` 起的数据完全相同。评测保留两个名称，共有 137 份不同的模型数据。开发时用过其中之一，另一个也算已见题。

[原作者的题目表](https://github.com/YimingYAN/QP-Test-Problems/blob/871cc300154cfb438acc20f52b2c585db3f11e31/QPS_Files/00README.QP)使用 CVXQP1S 等名称，对应镜像中的 CVXQP1_S。表中 138 个 BPMPD 目标值经过舍入，标为数值参考 `numerical`，不能据此断言严格界或精确最优。该镜像快照未列明再分发许可，原题由导入程序下载至本地。

引用 István Maros 与 Csaba Mészáros 的论文 [A repository of convex quadratic programming problems](https://doi.org/10.1080/10556789908805768)，发表于 *Optimization Methods and Software*（1999 年）。

## QPLIB · 453 道题

[官方清单](https://qplib.zib.de/instances.html)包含 25 道连续 QP、109 道连续 QCQP、144 道含整数变量的 QP 和 175 道含整数变量的 QCQP。398 道最小化与 55 道最大化问题全部保留，包括[历史连续非凸子集的 102 题](../nonconvex.csv)。导入时逐题检查 `.qplib` 原始文件头。只有变量边界或没有约束的模型按原格式省略约束数。

[参考文件](https://qplib.zib.de/qplib.solu)中 447 条 `=best=` 记录作为有数值容差的已报方案目标值，标为 `feasible`。另 6 个编号未列出数值，快照保留为 `unknown`。其中 0685 和 0687 在[官网动态](https://qplib.zib.de/)另有不可行报告。单凭参考值不能计为求解器已给出证明。

QPLIB 由 Fabio Furini 等人提供，采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可。论文 [QPLIB: a library of quadratic programming instances](https://doi.org/10.1007/s12532-018-0147-4) 发表于 *Mathematical Programming Computation* 第 11 卷第 237–265 页（2019 年）。本 CSV 合并原题清单和已报目标值，对题型分组，添加哈希与长度并统一元数据格式。

## 复现

在仓库根目录使用 Python 3.10 或更新版本。首条命令无需缓存。第二条下载全部输入并校验，复用验证通过的历史文件。第三条离线复核全部原题字节。

```sh
python3 -S -m tools.benchmarks.final_qp --check
python3 -S -m tools.benchmarks.final_qp --download
python3 -S -m tools.benchmarks.final_qp --verify
```

如需同时核对三张原始表，给后两条命令追加 `--sources`。这项可选的来源核验会拒绝与快照不一致的新表，保留原参考值。更换快照应另设评测版本。

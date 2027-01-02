# Third-party code

## HiGHS

Parts of `src/mip/` were written after the source of [HiGHS](https://github.com/ERGO-Code/HiGHS) 1.10.0 (commit `fd86653`), which is C++, and carried over to Rust. They are a derived work under the licence below. The rest of the crate is not.

| File here | Follows |
|---|---|
| `cuts.rs` | lifted mixed binary cover cuts, choice of cuts by efficacy and parallelism, a pool of cuts that were not taken (`HighsCutPool.cpp`); walks along tight rows after HiGHS 1.16.1 (`HighsPathSeparator.cpp`) |
| `order.rs` | HiGHS 1.16.1, `HighsMachineSchedSeparator.cpp`: the idea to find jobs that exclude each other among rows with one switch, and the cut on the start of a job. No code was carried over |
| `tree.rs` | score of branching candidates from pseudocosts, node queue with two orders, costs handed to sub-problems |
| `presolve.rs`, `presolve/probing.rs` | `HPresolve.cpp`, `HighsImplications.cpp`, `HighsCliqueTable.cpp`: dominated columns with signatures, bounds on row duals, sparsification, step of an integer column, probing and its substitutions, clique extension, order of the main loop |
| `simplex/factor.rs` | `HFactor.cpp`: update, row etas, switch between search and scan |
| `simplex/dual.rs` | `HEkkDualRHS.cpp`, `HEkkDualRow.cpp`, `HEkkDual.cpp`: infeasibility list, ratio test groups and tolerances, weight acceptance, cost shifts |
| `simplex/mod.rs` | `HEkk.cpp`, `HighsSparseMatrix.cpp`: perturbation, reuse of factors, row partition |

A comparison of the `mip` methods with HiGHS is therefore not a comparison of two independent methods.

```text
MIT License

Copyright (c) 2024 HiGHS

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

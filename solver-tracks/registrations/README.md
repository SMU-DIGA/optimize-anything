# Registered comparisons on new instances

A registration is published before its test. It fixes the solver program, the instance generators, the checkers, the interfaces to the other solvers, the runs and the rule for the verdict. The instances come from a round of the public randomness beacon [drand](https://drand.love) that lies after the publication, so nobody can know or choose them in advance. All results are published, whatever they are.

## `routing-unseen-1`

[Registration](routing-unseen-1.json). 40 new instances each of three kinds, one run per solver at 60 and at 300 seconds, one thread, shared host, all runs in random order.

| Kind | Customers | Other solvers |
|---|---|---|
| CVRP | 100 to 1000 | HGS-CVRP (commit `1a927955`, C++), PyVRP |
| VRPTW, least distance | 200 to 1000 | PyVRP |
| PDPTW, least distance | 200 to 1000 | OR-Tools |

What was known before the test: with the same generators and seeds 1 and 2, which are not used again, this program was compared at 8 and 60 seconds with all of these solvers except PyVRP on the CVRP, and at 300 seconds with HGS-CVRP. At 60 seconds it had the cheaper plan more often than each of them: 16 to 4 with 4 ties against HGS-CVRP, 16 to 0 against PyVRP on the VRPTW and 16 to 0 against OR-Tools. At 300 seconds it was level with HGS-CVRP, 9 to 10 with 5 ties and a mean difference of 0.001 %. Neither the program nor the generators were changed after that. The program also spends time on a lower bound, which this test does not count.

Corrected after the registration and before any result was read: the first text said that the bound takes the last quarter of the time. That holds for VRPTW and PDPTW. For the CVRP it is about 30 % of the time, and about half up to 250 customers. The registered program and rules are unchanged. OR-Tools is a general tool and not a specialist for PDPTW. LKH-3 is missing because its server did not answer.

```sh
nice python3 -m tools.tracks.unseen run solver-tracks/registrations/routing-unseen-1.json --binary PROGRAM --output FOLDER --jobs 8
```

`PROGRAM` is `oa-tracks` built from the source commit of the registration. Another compiler can give another hash, which the tool refuses. The instances can be made again from the beacon value in any case.

### Result

All 560 runs finished on 2026-12-24. [Runs](routing-unseen-1/runs.jsonl), [beacon value](routing-unseen-1/beacon.json). Negative differences are in favour of our program.

| Kind | Limit | Other solver | Ours better | same | worse | only ours | only other | mean difference | median | p | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| CVRP | 60 s | hgs | 27 | 4 | 9 | 0 | 0 | -0.47 % | -0.35 % | 0.0039 | ahead |
| CVRP | 60 s | pyvrp | 39 | 1 | 0 | 0 | 0 | -1.68 % | -1.69 % | 3.6e-12 | ahead |
| CVRP | 300 s | hgs | 20 | 6 | 14 | 0 | 0 | +0.02 % | -0.00 % | 0.39 | open |
| CVRP | 300 s | pyvrp | 37 | 2 | 1 | 0 | 0 | -1.06 % | -0.82 % | 2.8e-10 | ahead |
| VRPTW | 60 s | pyvrp | 39 | 0 | 1 | 0 | 0 | -2.21 % | -2.09 % | 7.5e-11 | ahead |
| VRPTW | 300 s | pyvrp | 32 | 0 | 8 | 0 | 0 | -0.74 % | -0.51 % | 0.00018 | ahead |
| PDPTW | 60 s | ortools | 38 | 0 | 0 | 2 | 0 | -23.66 % | -22.44 % | 7.3e-12 | ahead |
| PDPTW | 300 s | ortools | 25 | 0 | 0 | 15 | 0 | -18.36 % | -17.95 % | 6e-08 | ahead |

- **HGS-CVRP at 300 seconds is not beaten**: 20 to 14 with 6 ties, p = 0.39, mean difference +0.02 %.
- **At 60 seconds the lead over HGS-CVRP comes from large instances only.** Above 500 customers our program uses string removals (SISR, Christiaens and Vanden Berghe 2020): 23 to 1, mean −0.78 %. Below, both use hybrid genetic search: 4 to 8 with 4 ties, mean 0.00 %. This split was made after the test.
- **17 runs of OR-Tools have no plan because our tool stopped them**, not because OR-Tools failed: they were more than 10 seconds over the limit. The table leaves them out. Repeated after the test with 600 seconds of grace, all 17 gave a plan, up to 54 seconds late, and each costs more than ours, by 6.6 to 30.7 % of its own cost. [Repeated runs](routing-unseen-1/late.jsonl). They are not part of the registered result.
- **The bounds are weak with time windows.** The median distance between plan and checked bound at 300 seconds is 1.0 % for the CVRP (40 of 40 with a bound, 1 proved optimal), 28 % for the VRPTW (36 of 40) and 66 % for the PDPTW (37 of 40).

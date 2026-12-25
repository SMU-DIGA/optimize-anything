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

## `proof-unseen-1`

[Registration](proof-unseen-1.json). How many new instances does each solver prove optimal? 48 instances each of four integer programs, one run per solver at 30 seconds, one thread, shared host, all runs in random order. The seed is beacon round 35123413 of 2026-12-25 04:40 UTC.

| Problem | Sizes, in turn |
|---|---|
| multidimensional knapsack | 5×100, 5×250, 10×100, 10×250, 30×100, 5×500 (rows × items) |
| generalized assignment | a 10×100, b 10×100, b 20×100, c 10×100, c 20×100, c 20×200, d 5×100, d 10×100 (type, agents × jobs) |
| set cover | 200×1000, 200×2000, 300×3000, 400×4000 (rows × columns) at 2 %, the last two also at 5 % |
| capacitated warehouses | 16×50, 25×50, 50×50, 50×200, 100×500, 100×1000 (sites × customers) |

The other solvers are HiGHS 1.10.0, SCIP (PySCIPOpt 6.3.0) and CP-SAT (OR-Tools 9.15.6755), the last not on warehouses, whose shares are continuous. They are general solvers, ours has a method for each problem. Commercial solvers do not take part.

**The count is not symmetric.** Ours needs a certificate that `tree-checker` accepts, with a bound within one millionth of the cost of the plan. The others give no evidence and count with their own claim of an optimal solution. A run that is stopped more than 10 seconds after its limit proves nothing.

What was known before the test: the same program or a slightly older one ran on 18 instances per problem with the seed `dev1` and on 8 with `dev2`, neither used again. In `dev2` it proved 6, 5, 8 and 8 instances of the four problems, HiGHS claimed 3, 5, 7 and 6, SCIP 4, 6, 7 and 6, CP-SAT 2, 5 and 7. So we expect a lead on knapsacks and warehouses, and an open result on assignment and set cover, where most instances are proved by all. Assignment type d joined the sizes after `dev1`, because it is the hard one and was missing. The sizes are those where a proof is in reach for some solver. On larger knapsacks nobody proves anything in this time.

```sh
nice python3 -m tools.tracks.proof_unseen run solver-tracks/registrations/proof-unseen-1.json --binary PROGRAM --output FOLDER --jobs 8
```

### Result

All 720 runs finished on 2026-12-25. No certificate was refused and no run was stopped. [Runs](proof-unseen-1/runs.jsonl), [beacon value](proof-unseen-1/beacon.json). Seconds are medians over all instances of the row, proved or not.

| Problem | Instances | Proved by us | Seconds | Other solver | Claims | Seconds | only ours | only other | p | verdict | plan better | worse |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| knapsack | 48 | 38 | 1.8 | highs | 7 | 29.9 | 31 | 0 | 9.3e-10 | ahead | 25 | 1 |
| knapsack | 48 | 38 | 1.8 | scip | 14 | 30.0 | 24 | 0 | 1.2e-07 | ahead | 14 | 0 |
| knapsack | 48 | 38 | 1.8 | cpsat | 3 | 29.7 | 35 | 0 | 5.8e-11 | ahead | 31 | 0 |
| assignment | 48 | 34 | 3.4 | highs | 34 | 5.0 | 0 | 0 | 1 | open | 10 | 3 |
| assignment | 48 | 34 | 3.4 | scip | 33 | 2.9 | 1 | 0 | 1 | open | 14 | 1 |
| assignment | 48 | 34 | 3.4 | cpsat | 28 | 18.4 | 6 | 0 | 0.031 | open | 20 | 0 |
| set-cover | 48 | 46 | 3.8 | highs | 46 | 5.4 | 1 | 1 | 1 | open | 0 | 0 |
| set-cover | 48 | 46 | 3.8 | scip | 46 | 3.7 | 1 | 1 | 1 | open | 0 | 0 |
| set-cover | 48 | 46 | 3.8 | cpsat | 35 | 9.0 | 11 | 0 | 0.00098 | ahead | 7 | 0 |
| facility | 48 | 48 | 3.0 | highs | 33 | 4.0 | 15 | 0 | 6.1e-05 | ahead | 9 | 0 |
| facility | 48 | 48 | 3.0 | scip | 33 | 5.2 | 15 | 0 | 6.1e-05 | ahead | 15 | 0 |

- **The columns of ours and of the others are different things.** The others write no certificate in this test. SCIP 10 has an exact mode that writes VIPR certificates for the search after presolve, but the installed build lacks it, and CP-SAT has options for proofs that we did not use. A comparison with them is still to come.
- **Knapsacks and warehouses are ahead of all others that took part.** There is no instance of the two that another solver claims and ours does not prove. All 48 warehouse instances are proved, also those with 100 sites, where HiGHS and SCIP both claim only one and the same of 16.
- **Assignment and set cover are level with HiGHS and SCIP**, as expected. CP-SAT is behind on set cover and open on assignment.
- **Nobody proves an instance of assignment type d**, 0 of 12 for every solver. Of the 8 knapsacks with 10 rows and 250 items ours proves one.
- On one set cover instance with 400 rows at 5 %, HiGHS and SCIP claim an optimum that ours does not prove.
- The plan was more expensive than that of HiGHS on 4 instances and than that of SCIP on 1.
- Looked at after the test: ours may stop at one part in a million, the others count only with their own claim. Counting them also when their own bound is that close changes no number in the table.
- The others are general solvers with default settings apart from one thread, the seed and a gap of zero. A specialised or commercial solver could do better.

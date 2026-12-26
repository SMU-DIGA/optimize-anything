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

Four words, kept apart here:

- **Solving** finds a plan. A checker recomputes its cost. That does not show that no better plan exists.
- **The bounds meet** if a lower bound equals the cost of the plan, here up to one millionth of it. Then this instance has no plan that is better by more. Most solvers compute the bound with rounding and report the result themselves.
- **A certificate** is the written derivation of the lower bound. Another program checks it against the instance in exact arithmetic. It holds for this instance only. “Proved” in the tables below means: the bounds meet and the certificate was accepted.
- **A theorem** holds for all instances. `checkAll_sound` in [PricedTree.lean](../../proofs/OptimizeProofs/PricedTree.lean) says that a certificate which the rules accept never has a wrong lower bound. It is about the Lean program. `tree-checker`, which this test uses, is a separate program in Rust that agreed with it on 3000 certificates. No theorem says that the search finds the best plan.

[Registration](proof-unseen-1.json). On how many new instances does each solver find a plan and a lower bound that meet? 48 instances each of four integer programs, one run per solver at 30 seconds, one thread, shared host, all runs in random order. The seed is beacon round 35123413 of 2026-12-25 04:40 UTC.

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

- **The columns of ours and of the others are different things.** The others write no certificate in this test. SCIP 10 has an exact mode that writes certificates, which the installed build lacks, see below. **Found is not the same as guaranteed.** Of the 38 knapsacks where our bounds meet, SCIP has a plan of the same cost on 32 and HiGHS on 20. They claim optimality on 14 and 7.
- The proof options of CP-SAT work for pure SAT problems only, by its own documentation, so they do not apply here.
- **Knapsacks and warehouses are ahead of all others that took part.** There is no instance of the two that another solver claims and ours does not prove. All 48 warehouse instances are proved, also those with 100 sites, where HiGHS and SCIP both claim only one and the same of 16.
- **Assignment and set cover are level with HiGHS and SCIP**, as expected. CP-SAT is behind on set cover and open on assignment.
- **Nobody proves an instance of assignment type d**, 0 of 12 for every solver. Of the 8 knapsacks with 10 rows and 250 items ours proves one.
- On one set cover instance with 400 rows at 5 %, HiGHS and SCIP claim an optimum that ours does not prove.
- The plan was more expensive than that of HiGHS on 4 instances and than that of SCIP on 1.
- Looked at after the test: ours may stop at one part in a million, the others count only with their own claim. Counting them also when their own bound is that close changes no number in the table.
- The others are general solvers with default settings apart from one thread, the seed and a gap of zero. A specialised or commercial solver could do better.

### Exact SCIP, added after the test

SCIP can also solve without numerical tolerances and write a [VIPR](https://github.com/scipopt/vipr) certificate. Then both sides have to show evidence. This other solver was not registered. It was chosen after the result above was known, while our program, our runs and the instances stayed as they were. [Runs](proof-unseen-1/scip-exact.jsonl).

| Problem | Instances | Certified by us | Certified by exact SCIP | only ours | only SCIP | p |
|---|---|---|---|---|---|---|
| knapsack | 48 | 38 | 2 | 36 | 0 | 2.9e-11 |
| assignment | 48 | 34 | 8 | 26 | 0 | 3e-08 |
| set-cover | 48 | 46 | 40 | 6 | 0 | 0.031 |
| facility | 48 | 48 | 21 | 27 | 0 | 1.5e-08 |

- **166 against 71 of 192, if one millionth is allowed between the bounds**, as the registration does. Under its rule of the registration ours would be ahead on knapsacks, assignment and warehouses, and open on set cover. Where both have a certificate, the costs of the plans agree.
- **On warehouses our bounds are close, not equal.** All 48 stop within 1e-7 of the cost of the plan, because these costs have no common step. The 21 of exact SCIP are strictly equal. By strict equality it would be 0 against 21 there, and 118 against 71 in total. On the other three problems all our certified bounds equal the cost.
- **Changed since, outside of the test:** the current program counts prices on warehouses in parts of a common denominator of the shares, writes shares as fractions, and its bound then equals the cost. Rerun on the same 48 instances, on the same host and with 30 seconds, all 48 are strictly equal. On the 22 that exact SCIP solved, both programs give the same fraction as optimum. The instances were known by then, so this shows that the change works. It is no new comparison, which would need new instances and a new registration.
- **SCIP pays for its generality.** It certifies any mixed-integer program, ours has a method for each of these four problems. In normal mode the other SCIP claims 126 of the same 192.
- One more warehouse instance, `facility-025-25-50`, was solved by exact SCIP, but `viprchk` refuses its certificate: the solution in it is written in double precision and costs 9e-14 more than the optimum. Counting it would give 22 instead of 21.
- Three knapsack runs of SCIP ended with an internal error. Two of them, repeated with the same settings, reached the time limit without a proof, the third failed again.
- Only the 30 seconds of the search count for SCIP. Completing its certificates with `viprcomp` took up to 29 s and checking them with `viprchk` up to 93 s, median 8.7 s, for files of up to 294 MB. Checking a result of ours, plan and certificate, took a median of 0.13 s and at most 7.8 s.
- Nobody compared the problem inside the certificates of SCIP with the input file.
- SCIP 10.1.0 with SoPlex 8.1.0 from conda-forge, one thread, default settings, `exact/enable` on. VIPR at commit `35f6fbf`. Seven runs at a time on the shared host, later than the registered runs. The certificates went to memory, because a slow disk made SCIP several times slower.

```sh
nice python3 -m tools.tracks.scip_exact FOLDER/instances --scip PATH --vipr FOLDER_WITH_VIPRCOMP_AND_VIPRCHK --output RUNS.jsonl
python3 -m tools.tracks.scip_exact report --ours solver-tracks/registrations/proof-unseen-1/runs.jsonl --output solver-tracks/registrations/proof-unseen-1/scip-exact.jsonl
```

## `bound-unseen-1`

[Registration](bound-unseen-1.json). A run that only solves (`--bound no --until quiet`) does not search for a proof of the optimum. How close is the lower bound that it returns anyway? 48 new instances each of four integer programs, one run per solver, one thread, shared host. The seed is beacon round 35149887 of 2026-12-26 02:43:45 UTC. It also draws the sizes, which are not those of the development.

| Problem | Sizes, uniform in the logarithm except the density |
|---|---|
| multidimensional knapsack | 5 to 30 rows, 100 to 500 items |
| generalized assignment | types a, b, c, d in turn, 5 to 20 agents, 50 to 200 jobs |
| set cover | 100 to 800 rows, 500 to 5000 columns, 2 to 5 % dense, every fourth with equal costs |
| capacitated warehouses | 16 to 100 sites, 50 to 1000 customers |

Two questions, with a rule for each in the registration:

1. **Is the bound better than before?** The new program against the one of commit `310a4bf`, in the same mode. Only the part of a bound counts that a checker accepts.
2. **How does this compare with other solvers in the same time?** HiGHS, SCIP and CP-SAT (not on warehouses) get the time that our new program took on the same instance, at least one second. Ours counts if the checked bound meets the plan up to one millionth, the others with their own claim of an optimal solution. They were made for longer runs, so this says nothing about 30 seconds or an hour.

What was known before the test: 8 instances per problem with the seed `dev-bound-1`, not used again. The gap was smaller on 8 knapsacks, 6 assignments, 6 covers and 8 warehouses, and larger on none. The bounds met on 0, 5, 5 and 4 of 8. HiGHS claimed 0, 4, 4 and 2, SCIP 0, 5, 4 and 1, CP-SAT 0, 3 and 0. So we expect a clear yes to the first question. For the second we expect no verdict on assignment, and none on knapsacks, where hardly anybody closes an instance of these sizes in a few seconds. Large covers with equal costs keep large gaps. The program was not changed after that run.

```sh
nice python3 -m tools.tracks.bound_unseen run solver-tracks/registrations/bound-unseen-1.json --binary NEW --old OLD --output FOLDER --jobs 7
```

`NEW` and `OLD` are `oa-tracks` built from the two commits of the registration.

### Result

All 912 runs finished on 2026-12-26. No certificate was refused, no run failed or was stopped, and no plan lies below one of our bounds. [Runs](bound-unseen-1/runs.jsonl), [beacon value](bound-unseen-1/beacon.json).

New program against the old one:

| Problem | Instances | Mean gap, old | new | Median gap, old | new | Bounds meet, old | new | Mean seconds, old | new | gap smaller | larger | p | verdict | plan better | worse |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| knapsack | 48 | 0.421 % | 0.246 % | 0.338 % | 0.194 % | 0 | 0 | 2.50 | 2.74 | 48 | 0 | 7.1e-15 | ahead | 0 | 1 |
| assignment | 48 | 0.876 % | 0.188 % | 0.725 % | 0.000 % | 7 | 29 | 4.40 | 4.55 | 38 | 2 | 1.5e-09 | ahead | 2 | 2 |
| set-cover | 48 | 9.391 % | 8.496 % | 4.875 % | 3.474 % | 7 | 15 | 1.12 | 1.16 | 25 | 0 | 6e-08 | ahead | 0 | 0 |
| facility | 48 | 27.496 % | 0.163 % | 29.026 % | 0.049 % | 0 | 12 | 0.89 | 0.90 | 48 | 0 | 7.1e-15 | ahead | 0 | 0 |

New program against the other solvers in the same time:

| Problem | Instances | Bounds of ours meet | Other solver | Claims in the same time | only ours | only other | p | verdict | plan better | worse |
|---|---|---|---|---|---|---|---|---|---|---|
| knapsack | 48 | 0 | highs | 0 | 0 | 0 | 1 | open | 42 | 0 |
| knapsack | 48 | 0 | scip | 0 | 0 | 0 | 1 | open | 40 | 1 |
| knapsack | 48 | 0 | cpsat | 0 | 0 | 0 | 1 | open | 48 | 0 |
| assignment | 48 | 29 | highs | 21 | 9 | 1 | 0.021 | open | 19 | 2 |
| assignment | 48 | 29 | scip | 24 | 7 | 2 | 0.18 | open | 17 | 1 |
| assignment | 48 | 29 | cpsat | 14 | 16 | 1 | 0.00027 | ahead | 33 | 0 |
| set-cover | 48 | 15 | highs | 10 | 5 | 0 | 0.062 | open | 30 | 0 |
| set-cover | 48 | 15 | scip | 12 | 3 | 0 | 0.25 | open | 31 | 0 |
| set-cover | 48 | 15 | cpsat | 0 | 15 | 0 | 6.1e-05 | ahead | 48 | 0 |
| facility | 48 | 12 | highs | 10 | 8 | 6 | 0.79 | open | 33 | 0 |
| facility | 48 | 12 | scip | 8 | 7 | 3 | 0.34 | open | 38 | 0 |

- **The bound is better on all four problems.** The gap between plan and bound is smaller on 159 of 192 instances and larger on 2. The bound meets the plan on 56 instead of 14, for 0.1 s more on average. On those two, assignments of type d, the bound is not lower than before, but the new run found a slightly more expensive plan.
- **The gain is smaller than in development.** There the bounds met on 98 of 180 models instead of 11. The sizes here are wider: none of the 48 knapsacks closes, while 21 of 60 did in development.
- **In the same time ours is ahead of CP-SAT on assignment and set cover. The other nine comparisons are open.** On assignment against HiGHS it is 9 to 1, p = 0.021, which misses the limit of the rule. On warehouses HiGHS claims 6 optima that our bound does not reach, ours reaches 8 that HiGHS does not claim.
- **Plans count apart and have no verdict.** Ours were cheaper on 124 of 192 instances than those of HiGHS and more expensive on 2. Against SCIP it is 126 and 2, against CP-SAT 129 and 0 of 144.
- These are short runs: the median of ours is 1.1 s. The limit of the others includes the start of their Python interface, except the start of Python itself. With more time the general solvers catch up, see `proof-unseen-1`.

Looked at after the test:

- Covers with equal costs keep a mean gap of 25.7 % (26.6 % before), and none of 12 closes. The 9 covers with more than 600 rows did not change at all, because the step is switched off there.
- Of the assignments, 29 of 36 of the types a, b and c close, and none of the 12 of type d.
- One assignment of type d searched until the limit of 30 s, so no time was left to raise its bound.

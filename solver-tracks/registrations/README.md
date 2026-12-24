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

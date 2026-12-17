# External solver coverage

[简体中文](coverage.zh-CN.md) · [Frozen tracks](protocol.json) · [Validator](../../../tools/benchmarks/final_coverage.py)

**A passing audit means every scheduled attempt has a terminal record.** Even a journal consisting entirely of errors can pass. The audit always returns `coverage_only=true` and `publishable=false`. The records are self-reported. Performance claims require independent checks of the actual processes, inputs, timing, solutions, bounds and proofs.

## Run one complete track

From the repository root, export a fresh directory after preparing the inputs. Replace `example` with the peer's identifier, such as `highs` or `copt`. Use 1–32 lowercase ASCII letters, digits or hyphens, starting with a letter. The names `oa` and `all` are reserved.

```sh
python3 -S -m tools.benchmarks.final_eval export --track tsp --peer example --output artifacts/final-eval/tsp-export
```

The export contains `inputs/` and `plan.jsonl`. The adapter must actually run both engines and record the outcomes before the next command. Neither command runs a solver.

```sh
python3 -S -m tools.benchmarks.final_eval coverage --track tsp --peer example --journal artifacts/final-eval/tsp-trials.jsonl
```

The TSP example schedules all 111 named models, two engines and two cold starts per engine, giving 444 attempts. Each engine gets one thread and 30 seconds per attempt from process launch through exit, including reading and writing. Follow the plan's alternating engine order on each model. Start a fresh process even for a previously unsupported input. Keep references away from the solver.

## Journal format

Copy each task object from the plan unchanged and add exactly the fields below. Write a UTF-8 JSON object per line, up to 4,096 bytes including the newline. Completion order may differ. The audit reconstructs the plan from the frozen track and peer. Each zero-based `task_id` binds the model, relative input path, engine, repeat (0 or 1), population hash and limits. Missing tasks, duplicates, changed JSON types, renamed models, extra fields and `not_run` invalidate the journal.

| Field | Required value |
|---|---|
| `launch_id` | Unique per process, 32 lowercase hexadecimal digits. |
| `input_sha256` | SHA-256 of the exact input bytes read at launch. Check the byte count and digest against the plan. For BBOB the input is the COCO descriptor. |
| `engine_version` | Fixed release or build identifier per engine, matching `[A-Za-z0-9][A-Za-z0-9.+_-]{0,95}`. Avoid moving names such as `latest` and `main`. The MPS tracks require HiGHS 1.10.0 for peer `highs`. |
| `engine_sha256`, `config_sha256` | Fixed SHA-256 digests per engine, 64 lowercase hexadecimal digits each. Hash the solver build and its configuration separately. Preserve the adapter, flags, environment and digest inputs for review. |
| `elapsed_ns` | Positive integer measured with a monotonic clock. Log `timeout` when the external deadline expires (at least 10,000,000,000 ns). Other outcomes must fall within the cap. |
| `status` | Use `completed` for a normal return, `timeout` for the external limit, `error` for failures, or an observed rejection of type `unsupported_format`, `unsupported_size`, `unsupported_feature` or `license_limit`. A normal return alone establishes no solution quality. |

For **BBOB only**, use COCO 2.8.2. Retain the plan's `coco_version`, `dimension` and `evaluation_limit`. Add the integer `evaluations` from 0 through `100 × dimension` per attempt, with at least one call for `completed`. Add the boolean `final_target_hit` from COCO. Only a completed attempt with a positive call count may report `true`.

The report groups terminal counts by suite and engine, including every failure in the denominator. It also records build identities and the SHA-256 of the original journal. Store raw outputs and independent checks separately, keyed by task and launch. Keep model counts distinct from attempt counts in any subsequent report.

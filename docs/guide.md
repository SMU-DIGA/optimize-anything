# Optimize Anything · Terminal guide

**English** · [简体中文](guide.zh-CN.md) · [Project overview](../README.md) · [中文项目介绍](../README.zh-CN.md)

Start with a JSON model or a decision you need to make. The terminal shows you the model, solves it locally and checks the mathematical evidence. A modeling provider is optional. The terminal interface, messages and most example names are currently in Chinese. Commands and machine-readable JSON keys are the same in both guides.

[First run](#first-run) · [Installation](#installation) · [Modeling](#describe-your-decision) · [Commands](#terminal-reference) · [Providers](#modeling-providers-and-privacy) · [Dictation](#dictation) · [JSON](#write-a-model) · [Results](#read-and-verify-a-result) · [Troubleshooting](#troubleshooting)

**[RSI final evaluation](benchmarks/final/README.md)** · 12 tracks, 20 suites and 15,885 problems. Final reports must cover the entire relevant track, including timeouts and unsupported inputs. The earlier sample studies are development diagnostics.

**[RSI v57 · Matching inside a larger MIP](rsi-v57/README.md)** · On all 240 MIPLIB models, verified feasible solutions rose from 95 to 104 and proved optima from 13 to 14 relative to the packaged v56 rerun. Paired HiGHS reported 124 feasible and 19 optimal.

**[RSI v56 · All 240 MIPLIB benchmarks](rsi-v56/README.md)** · With 10 seconds per attempt, the default CLI found verified feasible solutions twice on 96 models, up from 72. Exact optima rose from 8 to 13. Standalone HiGHS reported 124 feasible solutions and 18 numerical optima. Four new optima required exact-cover exclusion.

**[RSI v55 · Batch pruning for multidimensional knapsack](rsi-v55/README.md)** · On 12 new ten-resource knapsacks, v55 `--adaptive` earned the same profits as v54 and proved 12 optima, up from zero. Median time fell from 7.84 s to 0.78 s. HiGHS reported one numerical optimum under the same wall limit and three with ten full seconds of solver time. All three left six larger 250-item cases open. v43 remains the default.

**[RSI v54 · Exact profit bounds for multidimensional knapsack](rsi-v54/README.md)** · On 12 new knapsacks with 100 binary variables and 10 seconds per run, v54 `--adaptive` proved 6 optimal and HiGHS reported 4 numerical optima. Profit comparison gave 3 wins and 9 ties. v54 left all six ten-resource cases open. This test covers one family. v43 remains the default.

**[RSI v44–v53 · Adaptive search](rsi-v53/README.md)** · On 25 new OR-Library models, both v43 and optional `--adaptive` proved 19 optimal. HiGHS reported 22 numerical optima. Only two knapsack bounds improved. Neither version proved an optimum on 20 earlier MIPLIB cases. v43 remains the default.

**[RSI v43 · Verified branch-and-cut](rsi-v43/README.md)** · Both versions matched all 16 OR-Library reference costs. Exact optimality proofs rose from 1 to 15. HiGHS reported 16 numerical optima. On 20 earlier MIPLIB models, 5 bounds improved and no optimum was proved. Eligible MPS models use the tree by default. Use `--no-tree` to skip it.

**[RSI v42 · Certified flow bounds](rsi-v42/README.md)** · The default CLI tightened 14 bounds on 20 new synthetic models with unchanged costs. The median gap fell from 9.02% to 3.33%. OA proved one optimum and HiGHS reported 20. Two earlier MIPLIB problems cost more.

**[RSI v41 · Joint decisions and quantities](rsi-v41/README.md)** · Try `--joint` on a blending model. On 20 new problems, OA matched 19 HiGHS costs and certified a gap of at most 1% on just one. The extra search saved no cost on this panel.

**[RSI v40 · Purchase plans and integer equality proofs](rsi-v40/README.md)** · Solve and verify two examples differing by one stock constraint. The default CLI delivered consistent plans on 22/38 earlier models, up from 18/38. On 20 new synthetic applications both versions delivered 19 plans and proved 5 optimal. HiGHS reported 20 and 15.

**[RSI v39 · Integer search against HiGHS](rsi-v39/README.md)** · The default CLI adds binary flips and LP-guided neighborhoods. On new models the number within 1% in every run rose from 1/38 to 5/38. HiGHS reached 7/38. One reference conflict limits the comparison to diagnostics.

**[RSI v24–v38 · Sparse MPS](rsi-v38/README.md)** · Run `oa solve model.mps --output proof.json` and keep the input file for `oa verify proof.json --model model.mps`. This proof for one model needs Python, NumPy and HiGHS. Without `--output` or `--prove` the built-in search checks the plan, gives a lower bound that a separate checker accepted, and needs none of them. Replay needs only the Python standard library. [Setup and shipping example](rsi-v31/README.md).

For example, a shipment of exactly three items in full two-item boxes is impossible. Run both commands from the repository root to generate and replay the contradiction. Both should return `exact_infeasible`.

```sh
oa solve examples/infeasible.mps --output empty.cert.json
oa verify empty.cert.json --model examples/infeasible.mps --json
```

## First run

Already built the CLI using the [project overview](../README.md)? Use `./target/debug/oa` in place of `./target/debug/optimize-anything` below. Both binaries share the same entry point.

On macOS or Linux, use a recent stable Rust toolchain with Cargo and a native build toolchain. On macOS the CLI also compiles an Objective-C microphone adapter. Run these commands in a terminal with Git installed. The first Cargo build downloads dependencies. With a populated Cargo cache, add `--offline` to the Cargo command.

```sh
git clone https://github.com/SMU-DIGA/optimize-anything.git
cd optimize-anything
cargo build --locked -j1 -p optimize-cli --bin optimize-anything
./target/debug/optimize-anything solve examples/production.json --json --output production.cert.json
./target/debug/optimize-anything verify production.cert.json --json
```

Look for these fields in the last command’s output. Other fields include the individual checks.

```json
{
  "accepted": true,
  "claim": "exact_optimal",
  "solution": ["1", "3"],
  "objective": "9",
  "global_bound": "9",
  "absolute_gap": "0"
}
```

The [production example](../examples/production.json) asks how many tonnes of two products to make each day. Each tonne earns 3 or 2 thousand yuan. The factory can handle 4 tonnes and has 5 units of machine time. The plan `x = 1`, `y = 3` uses both resources fully. Adding the two inequalities `x + y ≤ 4` and `2x + y ≤ 5` gives `3x + 2y ≤ 9`. That is the profit objective, so the plan reaches the highest possible profit of 9,000 yuan per day.

For an interactive run, start `./target/debug/optimize-anything --demo production`. Enter one command per line.

```text
/model
/solve
/resources
/export demo.cert.json
/verify demo.cert.json
/quit
```

These examples work without an API key, Python, Lean or a separate solver. The project website presents documentation and benchmarks. Computation runs in the terminal.

## Installation

### From source

To install the command for use outside the checkout, run this from the repository root.

```sh
CARGO_BUILD_JOBS=1 ./scripts/install.sh --source
optimize-anything --version
optimize-anything --demo quadratic
```

Use `/solve` to obtain `−9/2` for this demo. The source installer uses the first available prefix among `CARGO_INSTALL_ROOT`, `CARGO_HOME` and `$HOME/.cargo`. It puts executables in the prefix’s `bin` directory. Use `--prefix "$HOME/tools"` to choose another prefix, or `--no-shortcut` to skip `oa`. To run a release build in place, use `CARGO_BUILD_JOBS=1 ./scripts/start.sh --demo production`.

The guide uses `optimize-anything` below. You can substitute `./target/debug/optimize-anything` from the first run. The shortcut `oa` works only if installed and unambiguous. If a shell alias, function or other executable takes precedence, use the full name or path. Follow the installer’s printed `PATH` instructions if needed. Neither installer edits your shell profile.

### From a binary release

Check [GitHub Releases](https://github.com/SMU-DIGA/optimize-anything/releases) for an actual release with `install.sh`, the archive for your system and checksums. Until these assets exist, use the source instructions. The release workflow targets macOS and Linux on ARM64 and x86-64.

Once available, download `install.sh` and `install.sh.sha256` from the **same** release. Inspect the script, then check it from the download directory with `shasum -a 256 -c install.sh.sha256` on macOS or `sha256sum -c install.sh.sha256` on Linux. Proceed after a successful check.

```sh
bash install.sh
optimize-anything --version
```

The installer uses `curl`, `tar`, `mktemp` and a SHA-256 utility. It selects the platform, verifies the archive and installs under `${OA_INSTALL_PREFIX:-$HOME/.local}`. By default the script fetches the latest release. To match a specific release, pass `--version` with its published version. Rerun to update. If a different installer already owns the destination, choose a separate `--prefix`. See [release packaging](releasing.en.md) for platform details.

## Describe your decision

When you know your requirements, load a JSON file with `optimize-anything --load examples/production.json`. Otherwise start `optimize-anything` and describe what you would like to improve.

With [a modeling provider](#modeling-providers-and-privacy), a staffing discussion might begin with “Our weekend shifts feel unfair.” The next useful question is whether the priority is peak coverage, fair distribution or payroll. Here is one possible clarification.

> Cover a lunch shift on both Saturday and Sunday. At least two people must work each shift. Lin, Li and Chen are available both days. Each can work once per day. Their pay is 100, 120 and 150 yuan per shift respectively. Minimize total pay.

Review `/model` before running `/solve`. Check that a third worker is **allowed**, each assignment is binary, both days are covered and the pay is per shift. A model requiring exactly two workers can give the same minimum cost and still exclude a valid schedule. Try adding “Lin cannot work on Sunday.” Confirm that Saturday’s requirements stayed intact. The checker verifies the model you submit. Only you can confirm that it reflects the original decision.

Without a provider, `/guide` helps record decisions, constraints and data. It cannot turn arbitrary notes into a model. A local template accepts this specific six-field production problem in Chinese at the start of a new session.

```text
甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5。
```

The fields are profit A, profit B, output limit, hours per unit of A and B, and total hours. For general modeling, save your notes with `/save planning.json` and restart with `OA_AGENT=codex optimize-anything --load planning.json` after configuring the provider. Ask it to continue from the recorded answers.

## Terminal reference

| Action | Command |
| --- | --- |
| See available commands or revisit your notes | `/help`, `/guide` |
| Load a built-in problem or inspect the current one | `/demo production`, `/model` |
| Solve and check the model | `/solve` |
| Review resource usage and binding linear constraints after solving an LP, MILP or quadratic model | `/resources` |
| Show elapsed time, CPU and memory for this process | `/status` |
| Browse model versions or undo an answer, pending edit or revision | `/history`, `/undo` |
| Retry a failed or canceled modeling request | `/retry` |
| Save a conversation or load a session or model | `/save planning.json`, `/load planning.json` |
| Export the verified model and certificate or check a saved certificate | `/export plan.cert.json`, `/verify plan.cert.json` |
| Dictate an editable draft | `/voice` or **F8** |
| Clear the display, start a new problem or quit | `/clear`, `/new`, `/quit` |

**Save before switching problems.** There is no autosave. A session keeps the conversation and up to 20 model revisions. Loading it requires a fresh `/solve` to see results or export evidence. `/clear` keeps your work. `/demo`, `/load` and `/new` replace the active session. Paths are relative to the working directory. Use distinct filenames for the original model, session and certificate because an export can replace an existing file.

- **F1–F6** select overview, model, result, evidence, conversation and help. On empty input, **Tab** and **Shift-Tab** cycle views. **Page Up/Down** scroll.
- Use the arrow keys for history and editing. **Tab** completes slash commands. Check a multiline paste before pressing **Enter**.
- **Ctrl-C** clears input or cancels active work. A solve can take until the next iteration boundary to stop. **Ctrl-D** on empty input exits.
- `--inline` keeps a scrolling conversation. `--no-color` removes color. Redirected output uses plain text. Batch `solve` and `verify` skip the dashboard.
- A pending edit blocks solving the previous model. Answer the clarification, use `/retry` after a failed request, or `/undo` the pending change. An edit invalidates the previous result.

## Modeling providers and privacy

The CLI reads the environment of the launching process. [`.env.example`](../.env.example) documents the names. The app does not load `.env` automatically.

To start with local guidance only, clear the provider settings for this session.

```sh
unset OA_AGENT LLM_BASE_URL LLM_MODEL LLM_API_KEY
optimize-anything
```

Local guidance, demos, model import, solving and verification work without an external provider. **Dictation sends audio to Codex even in local guidance mode.** A provider can receive your submitted text, prior conversation and current model. Use sample data until you have decided what to share. Session files contain conversation and model history. Certificate bundles include the original problem. Check both before sending them to another person or committing them.

### Codex or Claude CLI

Install the selected CLI, sign in and ensure the executable is on `PATH`. Choose one command.

```sh
OA_AGENT=codex optimize-anything
OA_AGENT=claude optimize-anything
```

A recognized `OA_AGENT` takes precedence over the HTTP settings. The adapter requests structured output. It runs Codex in an ephemeral read-only sandbox or Claude with tools disabled. The local solver consumes model data.

| Optional variable | Effect |
| --- | --- |
| `OA_AGENT_MODEL` | Override the CLI’s default model. If the model in the Codex settings is not available to the account, the account’s default is used. |
| `OA_AGENT_TIMEOUT_SECONDS` | Timeout per CLI request, 180 seconds by default, clamped to 5–600. |
| `OA_AGENT_RUNS_DIR` | Parent of temporary request directories, normally the system temporary directory. |
| `OA_KEEP_AGENT_RUNS=1` | Keep request and response files for debugging. These may include sensitive input. Normally they are removed after the call. |

### Compatible HTTP endpoint

Supply `LLM_API_KEY` through your environment or secret manager. Set `LLM_MODEL` to the model identifier supported by your provider. Replace the example origin with the actual service address.

```sh
unset OA_AGENT
export LLM_BASE_URL='https://provider.example/v1'
export LLM_MODEL='your-model-id'
optimize-anything
```

All three `LLM_*` variables must be present and nonempty. The client appends `/chat/completions` and requests a JSON object. Use HTTPS for a remote service. Plain HTTP is allowed on loopback. Keep credentials out of the URL and repository. The HTTP client has a 60-second timeout and a 256 KiB response limit.

## Dictation

Dictation requires an interactive terminal, a microphone and the Codex CLI signed in with a ChatGPT account that supports audio. The app uses `codex app-server` and consumes Codex usage independently of the modeling provider. Grant the terminal microphone access on macOS. Linux uses `arecord`, typically provided by `alsa-utils`.

1. In the dashboard or `--inline` mode, press **F8** or enter `/voice`. Wait until `录音中` appears before speaking.
2. **F8** or **Enter** stops and sends the audio for transcription. At 60 seconds, recording stops automatically and waits for confirmation.
3. Edit the draft. Check numbers, negations, units and words such as “at least.” Press **Enter** again to submit the text for modeling. **F8** adds more speech.
4. **Esc** or **Ctrl-C** cancels recording or transcription. Canceling after transmission cannot retract audio already sent. The app cleans up the temporary WAV after completion, cancellation or failure. A saved session retains the submitted text.

For a custom recorder, set `OA_VOICE_RECORDER` to the absolute path of a trusted executable. It is called without arguments and must stream raw 16 kHz mono signed 16-bit little-endian PCM to stdout.

To use another transcriber, for example an offline model, set `OA_VOICE_TRANSCRIBER` to the absolute path of a trusted executable. It receives the path of a WAV file as its only argument, prints the transcript as UTF-8 text and must exit successfully within 90 seconds. The recording is then not sent to Codex, and no ChatGPT login is needed.

When you dictate a routing problem, say how much a vehicle holds, what each customer needs, all pairwise distances, whether they are the same in both directions, and whether vehicles return to the depot. For example:

> Each van holds ten parcels. I can use any number of vans, and all start at the depot and return to it. Anna needs four parcels and Ben needs five. The depot is seven kilometers from Anna and nine from Ben. Anna to Ben is three. Distances are the same in both directions. Minimize the total distance.

## Solve route files

`oa solve` reads `.tsp` files in the TSPLIB format and `.vrp` files in the CVRPLIB and VRPLIB formats with EUC_2D distances. The TYPE of a `.vrp` file decides: CVRP, VRPTW (time windows), PCVRPTW (customers that can be left out), MDVRPTW (several depots), SDVRPTW (customers tied to vehicles), HFVRP (kinds of vehicles), VRPB (collections on the way back) and PDPTW (pickups with deliveries).

```sh
oa solve examples/depot.vrp --time-limit 30 --output depot.cert.json
oa verify depot.cert.json --model examples/depot.vrp
oa solve examples/cities.tsp
```

The result gives the length of the plan and a bound that no plan can beat. If both are equal, the plan is proved optimal and the search stops early. Otherwise you see how much could still be saved at most. The checker is a separate implementation without solver code and recomputes everything from the original file. The limit is 30 seconds by default and can be 1 to 3600 seconds. Checking takes a little extra time. Bounds cover CVRP files with up to 1500 customers and TSP files with up to 2500 cities. For larger files only the plan is checked. For the other kinds of `.vrp` files bounds cover up to 1000 customers. Wide time windows and long routes often give weak bounds, so the gap that remains does not mean that the plan is bad. Unsupported fields give an error and are never ignored.

## Write a model

The following is a complete linear model. Save it as `factory.json` and run `optimize-anything solve factory.json --json`. The variable names in this version are English.

```json
{
  "name": "Daily production",
  "sense": "max",
  "variables": [
    {"name": "A", "lower": "0", "upper": "4"},
    {"name": "B", "lower": "0", "upper": "4"}
  ],
  "objective": ["3", "2"],
  "constraints": [
    {"name": "Capacity", "coefficients": ["1", "1"], "relation": "le", "rhs": "4"},
    {"name": "Machine hours", "coefficients": ["2", "1"], "relation": "le", "rhs": "5"}
  ]
}
```

- Choose `max` or `min`. Each coefficient array follows the declared variable order. Use `le`, `ge` or `eq` for ≤, ≥ or =.
- State finite lower and upper bounds. Variables are `continuous` by default. Other kinds are `integer` and `binary`. Use bounds `"0"` and `"1"` for binary choices.
- Coefficients and bounds are exact strings such as `"0.1"` and `"2/3"`. Scientific notation and infinity are unsupported. CLI input and export files have an 8 MiB limit each. A dense JSON matrix can hit this limit before reaching both dimension limits.
- Quadratic, polynomial and combinatorial models wrap their fields in `{"kind": "...", "model": {...}}`. The quadratic objective is `½ xᵀQx + cᵀx` with `Q = quadratic` and `c = linear.objective`. A polynomial term has a `coefficient` and an array of nonnegative integer `powers` in variable order. Use the linked examples for the full schemas.

### Examples and practical limits

Use `--demo NAME` or `/demo NAME` with the filename stem. Built-in demos are available after installation. The relative JSON files below live in the source checkout.

| Model type and examples | Input limits and default search budget |
| --- | --- |
| Continuous LP · [production](../examples/production.json), [transport](../examples/transport.json) | 1,024 variables, 2,048 explicit constraints, 10,000 pivots |
| MILP · [projects](../examples/projects.json), [facility](../examples/facility.json) | 64 variables, 128 explicit constraints, 512 nodes and 20,000 LP pivots in total |
| Convex quadratic · [quadratic](../examples/quadratic.json) | 8 variables, up to 64 normalized inequalities including bounds for the KKT path, 10,000 active sets |
| Bounded polynomial · [nonconvex](../examples/nonconvex.json), [integer-quadratic](../examples/integer-quadratic.json) | 8 variables, 64 constraints, degree 8, 128 terms per expression and 1,024 total, 2,047 nodes, depth 48, target absolute gap `1/1000` |
| [Knapsack](../examples/knapsack.json), [assignment](../examples/assignment.json) | 64 items, up to 8 × 8 assignments |
| Traveling salesperson · [four cities](../examples/tsp.json), [ten cities](../examples/tour.json) | Complete directed graph for 2–7 cities, symmetric integer distances for 8–150 cities |
| Capacitated vehicle routing · [depot deliveries](../examples/cvrp.json) | One depot, 1–256 customers, equal vehicle capacities, optional fleet limit and time windows |

The solver chooses the algorithm. Discrete or nonconvex quadratic models and continuous quadratic models lacking a KKT certificate can take the polynomial path. Polynomial search and verification each have a limit of 2,000,000 counted arithmetic steps. Checked `i128` rational arithmetic can reach its limit before the search budget. Input limits describe accepted sizes. See [scaling evidence](scaling/expanded/README.en.md) for measured success rates.

The Release build automatically uses [selected methods from RSI v1–v23](rsi.en.md#cli-integration). If exact LP arithmetic overflows, the solver can use floating-point calculations to suggest a basis, then reconstruct and check the primal solution and dual certificate with rational arithmetic. Integer search can repair candidate solutions, try local exchanges and certify a global bound after an early stop. Check `verification.claim` for the guarantee on each result.

Try `oa solve examples/knapsack.json --json --output pack.json` and `oa verify pack.json --json`. The example selects `exact_knapsack_branch_and_bound` and proves an objective of 16. Dynamic programming finds a selection. In this example the checker proves optimality from the whole tree. After an early stop, a separate integer bound can also certify the selection. Fractional weights or capacity select the [general integer search](../crates/solver-mip/README.md).

### Solve and verify routes

Enter `/demo tour` or `/demo cvrp`, review the model and enter `/solve`. To save and independently verify the evidence, run these commands from the repository root.

```sh
optimize-anything solve examples/tour.json --json --output tour.cert.json
optimize-anything verify tour.cert.json --json
optimize-anything solve examples/cvrp.json --json --output cvrp.cert.json
optimize-anything verify cvrp.cert.json --json
```

Both examples use `kind` set to `combinatorial`. The ten-city tour has minimum distance **391**. The depot deliveries have minimum total distance **308**. Both return `exact_integer_optimal`. On other inputs, a `certified_global_gap` claim means `absolute_gap` bounds how much distance you could still save.

- **Traveling salesperson** uses `type: "traveling_salesperson"`. Write `distances` in the order of `cities`, with numbers encoded as strings. For 8–150 cities the matrix must be symmetric with a zero diagonal and integer entries from 0 to 1,000,000,000. The checker recomputes a lower bound using minimum 1-trees and any branch evidence.
- **Vehicle routing** uses `type: "vehicle_routing"`. Use JSON integers for `capacity`, `demands` and `distances`. Capacity ranges from 1 to 1,000,000. The first demand is zero for the depot. Each customer demand ranges from zero to capacity. Supply a symmetric distance matrix in the same order, with a zero diagonal and entries from 0 to 1,000,000. Each customer must be visited exactly once. Each route must fit the vehicle capacity. Optional fields are `customers` (names, for display only), `vehicles` (a limit on the number of routes), `windows` (`[earliest, latest]` start of the service at each stop, with the earliest start and latest return for the depot) and `service` (time spent at each stop). With time windows the distances are travel times, and all times share one unit. A vehicle may wait and drives at most one route.

Inspect `result.routes` after solving and top-level `routes` after verification. The lists use zero-based indices and start and end at 0, the first city or the depot. The 2–7 city TSP still uses the MILP reduction and returns a decision vector.

## Read and verify a result

```sh
optimize-anything solve examples/nonconvex.json --json --output nonlinear.cert.json
optimize-anything verify nonlinear.cert.json --json
```

`solve --json` writes the result envelope to stdout. `--output` saves an accepted certificate bundle including the original model. Give it a path distinct from the input. Pass this bundle to `verify`. Verification rechecks evidence without rerunning search.

In scripts, check the exit status, then `verification.accepted` and `verification.claim` before reading `result.solution`, `result.objective`, `result.global_bound` and `result.absolute_gap`. In `verify --json` the corresponding fields are at the top level. A nonzero exit can indicate invalid input, rejected or missing evidence or a file error. A successful exit can mean a verified infeasibility proof or a feasible point alone.

| Accepted claim | Conclusion |
| --- | --- |
| `exact_optimal`, `exact_integer_optimal`, `exact_convex_quadratic_optimal` | The returned point is globally optimal. The gap is zero. |
| `certified_global_gap` | The point is feasible and has a verified absolute error bound. |
| `exact_infeasible`, `exact_integer_infeasible` | The evidence excludes every feasible point in the model’s domain. |
| `exact_feasible` | The point is feasible. The global bound and gap are `null`. |
| No accepted claim | No verified conclusion. A budget limit alone cannot establish infeasibility. |

For minimization, `global_bound ≤ optimum ≤ objective`. The inequalities reverse for maximization. The absolute gap is measured in objective units. For the nonconvex demo, a point with value `−1` can carry a small positive certified gap even if you can establish optimality another way. Report the guarantee the checker actually accepted.

The checker, JSON decoding, model conversions and shared arithmetic remain trusted code. `kernel_formally_verified` is `false`. See [mathematical guarantees](optimization-guarantees.en.md) and [formal verification status](formal-verification.en.md).

### Sparse MPS

Run this example at the repository root. Solving uses Python 3.10 or later with highspy and NumPy. Verification needs only the CLI, the Python standard library, the original MPS bytes and the certificate. Set `OA_MPS_PYTHON` to the Python executable in the environment you choose.

```sh
python3 -m venv artifacts/rsi/advance/env
export OA_MPS_PYTHON="$PWD/artifacts/rsi/advance/env/bin/python3"
"$OA_MPS_PYTHON" -m pip install highspy==1.10.0 numpy==2.2.6
cargo build --locked --release -p optimize-cli --bin optimize-anything
target/release/optimize-anything solve docs/rsi-v56/cover.mps --json --output proof56.json
target/release/optimize-anything verify proof56.json --model docs/rsi-v56/cover.mps --json
```

The example has a verified optimum and lower bound of 3. Default search detects pure binary exact covers with up to 128 rows. MPS limits are 64 MiB, 393,216 columns, 393,216 constraint rows and 2,400,000 constraint nonzeros. Certificates may use up to 24 MiB. See the [exact cover results](rsi-v56/README.md) and [updated input limits](rsi-v61/README.md).

Try a matching problem with extra compatibility rules. Each item and each slot must appear once. The optimum and the independently checked lower bound are both 4. The trace identifies the new search as `supported_matching`.

```sh
target/release/optimize-anything solve docs/rsi-v57/ring.mps --rsi-trace --json --output artifacts/proof57.json
target/release/optimize-anything verify artifacts/proof57.json --model docs/rsi-v57/ring.mps --json
```

## Troubleshooting

| Symptom | Next check |
| --- | --- |
| `command not found` | Check `command -v optimize-anything`, your installation prefix and `PATH`. Use the local debug binary from the repository root. |
| Only local guidance appears | Confirm `OA_AGENT` or all three HTTP variables are set **before** startup. Check the selected CLI is installed and signed in. |
| The old model cannot be solved | Answer the outstanding question, retry a canceled request or undo the pending edit. After loading a session run `/solve` again. |
| `verify` rejects a file | Supply the output of `--output` or `/export`. Check that you did not pass a saved conversation or a complete stdout result envelope. |
| An input fits the dimension limit but fails | Check byte size, number syntax and bounds. If the solver hits a time or arithmetic limit, retain only the accepted claim and inspect the termination reason. |

## Development

From the checkout, run the Rust tests and build all commands needed for the Python smoke tests. The optional standalone checker below accepts the bundle from the nonconvex example.

```sh
cargo test --locked --workspace -j1 -- --test-threads=1
cargo build --locked -j1 -p optimize-cli -p solver-checker -p solver-lab --bins
./target/debug/oa-check-all nonlinear.cert.json
python3 tests/cli/terminal_smoke.py
python3 tests/cli/dashboard_smoke.py
python3 tests/cli/voice_smoke.py
python3 tests/cli/optimization_smoke.py
python3 -S tests/cli/rsi_products.py
python3 -S tests/cli/rsi_routes.py
```

The voice test uses generated audio and a simulated Codex process. See [CI checks](../.github/workflows/checks.yml), [solver experiments](rsi.en.md) and [website deployment](deployment.md). The experimental search patches are separate from the installed solver.

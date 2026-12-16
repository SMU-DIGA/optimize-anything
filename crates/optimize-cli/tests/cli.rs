use serde_json::Value;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};

static NEXT_DIRECTORY: AtomicU64 = AtomicU64::new(0);

struct Workspace(PathBuf);

impl Workspace {
    fn new() -> Self {
        let directory = std::env::temp_dir().join(format!(
            "oa-cli-test-{}-{}",
            std::process::id(),
            NEXT_DIRECTORY.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&directory).unwrap();
        Self(directory)
    }

    fn command(&self, args: &[&str]) -> Command {
        self.command_for(env!("CARGO_BIN_EXE_oa"), args)
    }

    fn command_for(&self, binary: &str, args: &[&str]) -> Command {
        let mut command = Command::new(binary);
        command
            .args(args)
            .current_dir(&self.0)
            .env_remove("OA_AGENT")
            .env_remove("OA_AGENT_MODEL")
            .env_remove("LLM_BASE_URL")
            .env_remove("LLM_MODEL")
            .env_remove("LLM_API_KEY")
            .env("NO_COLOR", "1")
            .env("TERM", "dumb")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        command
    }

    fn run(&self, args: &[&str], input: &str) -> Output {
        run_command(self.command(args), input)
    }

    fn read(&self, name: &str) -> Value {
        serde_json::from_slice(&fs::read(self.0.join(name)).unwrap()).unwrap()
    }

    fn exists(&self, name: &str) -> bool {
        self.0.join(name).exists()
    }

    fn example(&self, name: &str, destination: &str) {
        let source = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../examples")
            .join(format!("{name}.json"));
        fs::copy(source, self.0.join(destination)).unwrap();
    }
}

fn run_command(mut command: Command, input: &str) -> Output {
    let mut child = command.spawn().unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(input.as_bytes())
        .unwrap();
    child.wait_with_output().unwrap()
}

impl Drop for Workspace {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn assert_success(output: &Output) {
    assert!(
        output.status.success(),
        "exit: {:?}\nstdout: {}\nstderr: {}",
        output.status.code(),
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
}

fn json_stdout(output: &Output) -> Value {
    serde_json::from_slice(&output.stdout).unwrap_or_else(|error| {
        panic!(
            "stdout must contain one JSON value: {error}\nstdout: {}\nstderr: {}",
            String::from_utf8_lossy(&output.stdout),
            String::from_utf8_lossy(&output.stderr)
        )
    })
}

#[test]
fn piped_voice_command_never_opens_a_microphone_or_adds_a_turn() {
    let workspace = Workspace::new();
    let output = workspace.run(
        &["--demo", "production"],
        "/voice\n/save voice.json\n/quit\n",
    );
    assert_success(&output);
    assert!(String::from_utf8_lossy(&output.stderr).contains("/voice 仅支持交互终端"));
    assert_eq!(
        workspace.read("voice.json")["history"],
        serde_json::json!([])
    );
}

#[test]
fn canonical_and_short_commands_share_help_version_and_solver() {
    let workspace = Workspace::new();
    workspace.example("production", "model.json");
    let canonical = env!("CARGO_BIN_EXE_optimize-anything");
    for args in [vec!["--help"], vec!["--version"]] {
        let long = run_command(workspace.command_for(canonical, &args), "");
        let short = workspace.run(&args, "");
        assert_success(&long);
        assert_success(&short);
        assert_eq!(long.stdout, short.stdout);
        assert!(String::from_utf8_lossy(&long.stdout).contains("optimize-anything"));
    }
    let args = ["solve", "model.json", "--json"];
    let long = run_command(workspace.command_for(canonical, &args), "");
    let short = workspace.run(&args, "");
    assert_success(&long);
    assert_success(&short);
    assert_eq!(json_stdout(&long), json_stdout(&short));
    let started = run_command(workspace.command_for(canonical, &[]), "/quit\n");
    assert_success(&started);
    assert!(String::from_utf8_lossy(&started.stdout).contains("Optimize Anything"));
}

#[test]
fn batch_examples_produce_known_optima_and_correct_verification_claims() {
    let workspace = Workspace::new();
    for (example, objective, claim) in [
        ("production", "9", "exact_optimal"),
        ("transport", "140", "exact_optimal"),
        ("projects", "70", "exact_integer_optimal"),
        ("facility", "160", "exact_integer_optimal"),
    ] {
        workspace.example(example, "model.json");
        let output = workspace.run(&["solve", "model.json", "--json"], "");
        assert_success(&output);
        let envelope = json_stdout(&output);
        assert_eq!(envelope["result"]["objective"], objective, "{example}");
        assert_eq!(envelope["verification"]["accepted"], true, "{example}");
        assert_eq!(envelope["verification"]["claim"], claim, "{example}");
        assert_eq!(envelope["verification"]["kernel_formally_verified"], false);
        assert!(envelope["bundle"]["model"].is_object());
    }
}

#[test]
fn verify_reports_exact_objectives_beyond_i128_in_both_directions() {
    let workspace = Workspace::new();
    let limit = i128::MAX.to_string();
    for (sense, coefficient, upper, expected, direction) in [
        (
            "max",
            limit.clone(),
            "2",
            "340282366920938463463374607431768211454",
            "上界",
        ),
        (
            "min",
            format!("-{limit}"),
            "3/2",
            "-510423550381407695195061911147652317181/2",
            "下界",
        ),
    ] {
        let bundle = serde_json::json!({
            "schema_version": 1,
            "model": {
                "name": "wide", "sense": sense, "objective": [coefficient],
                "variables": [{"name":"x", "lower":"0", "upper":upper}],
                "constraints": []
            },
            "certificate": {"version":1, "primal":[upper], "dual":[limit, "0"]}
        });
        fs::write(workspace.0.join("proof.json"), bundle.to_string()).unwrap();
        let replay = workspace.run(&["verify", "proof.json", "--json"], "");
        assert_success(&replay);
        let details = json_stdout(&replay);
        assert_eq!(details["accepted"], true);
        assert_eq!(details["claim"], "exact_optimal");
        assert_eq!(details["kernel_formally_verified"], false);
        assert_eq!(details["solution"][0], upper);
        assert_eq!(details["objective"], expected);
        assert_eq!(details["global_bound"], expected);
        assert_eq!(details["absolute_gap"], "0");

        for output in [
            workspace.run(&["verify", "proof.json"], ""),
            workspace.run(&[], "/verify proof.json\n/quit\n"),
        ] {
            assert_success(&output);
            let text = String::from_utf8_lossy(&output.stdout);
            assert!(
                text.contains(&format!("独立复算目标值  {expected}")),
                "{text}"
            );
            assert!(
                text.contains(&format!("已核验全局{direction}  {expected}")),
                "{text}"
            );
            assert!(text.contains("已核验绝对误差  0"), "{text}");
        }
    }
}

#[test]
fn verify_mip_keeps_wide_bounds_and_compares_them_to_the_incumbent() {
    // Clipping the right child against 1/2 requires (2^126)*2.
    // Both leaf bounds and both candidate objective values exceed i128.
    let workspace = Workspace::new();
    let split = 1_u128 << 126;
    let upper = (split + 1).to_string();
    let expected = (3 * (split + 1)).to_string();
    let mut bundle = serde_json::json!({
        "schema_version": 2,
        "model": {
            "name":"wide MIP", "sense":"max", "objective":["3"],
            "variables":[{"name":"x", "kind":"integer", "lower":"1/2", "upper":upper}],
            "constraints":[]
        },
        "mip_certificate": {
            "version":1, "incumbent":[upper],
            "nodes":[
                {"kind":"split", "variable":0, "floor":(split - 1).to_string(), "left":1, "right":2},
                {"kind":"bound", "dual":["3", "0"]},
                {"kind":"bound", "dual":["3", "0"]}
            ]
        }
    });
    let path = workspace.0.join("proof.json");
    fs::write(&path, bundle.to_string()).unwrap();
    let output = workspace.run(&["verify", "proof.json", "--json"], "");
    assert_success(&output);
    let checked = json_stdout(&output);
    assert_eq!(checked["claim"], "exact_integer_optimal");
    assert_eq!(checked["objective"], expected);
    assert_eq!(checked["global_bound"], expected);
    assert_eq!(checked["absolute_gap"], "0");

    bundle["mip_certificate"]["incumbent"][0] = split.to_string().into();
    fs::write(path, bundle.to_string()).unwrap();
    let forged = workspace.run(&["verify", "proof.json", "--json"], "");
    assert!(!forged.status.success());
    let rejected = json_stdout(&forged);
    assert_eq!(rejected["accepted"], false);
    assert!(rejected["objective"].is_null());
    assert!(rejected["global_bound"].is_null());
    assert!(rejected["absolute_gap"].is_null());
}

#[test]
fn wide_verification_only_reports_what_the_certificate_proves() {
    let workspace = Workspace::new();
    let limit = i128::MAX.to_string();
    let model = serde_json::json!({
        "name":"wide", "sense":"max", "objective":[limit],
        "variables":[{"name":"x", "lower":"0", "upper":"2"}], "constraints":[]
    });
    let verify = |bundle: Value, accepted: bool| {
        fs::write(workspace.0.join("proof.json"), bundle.to_string()).unwrap();
        let output = workspace.run(&["verify", "proof.json", "--json"], "");
        assert_eq!(output.status.success(), accepted);
        let details = json_stdout(&output);
        assert_eq!(details["accepted"], accepted);
        assert!(details["global_bound"].is_null());
        assert!(details["absolute_gap"].is_null());
        details
    };
    let feasible = verify(
        serde_json::json!({
            "schema_version":2, "model":model, "feasible_solution":["2"]
        }),
        true,
    );
    assert_eq!(feasible["claim"], "exact_feasible");
    assert_eq!(
        feasible["objective"],
        "340282366920938463463374607431768211454"
    );

    // Invalid optimality and an unrepresentable input must both fail closed.
    for primal in ["1", "170141183460469231731687303715884105728"] {
        let rejected = verify(
            serde_json::json!({
                "schema_version":1, "model":model,
                "certificate":{"version":1,"primal":[primal],"dual":[limit, "0"]}
            }),
            false,
        );
        assert!(rejected["solution"].is_null());
        assert!(rejected["objective"].is_null());
    }

    let mut impossible = model;
    impossible["constraints"] = serde_json::json!([
        {"name":"negative", "coefficients":["1"], "relation":"le", "rhs":format!("-{limit}")}
    ]);
    let infeasible = verify(
        serde_json::json!({
            "schema_version":2, "model":impossible,
            "infeasibility_certificate":{"version":1,"dual":["2", "0", "2"]}
        }),
        true,
    );
    assert_eq!(infeasible["claim"], "exact_infeasible");
    assert!(infeasible["solution"].is_null());
    assert!(infeasible["objective"].is_null());
}

#[test]
fn expanded_continuous_lp_exports_a_compact_replayable_bundle() {
    let workspace = Workspace::new();
    let variables: Vec<_> = (0..65)
        .map(|i| serde_json::json!({"name":format!("x{i}"), "kind":"continuous", "lower":"0", "upper":"1"}))
        .collect();
    let row = serde_json::json!({"name":"limit", "coefficients":vec!["1";65], "relation":"le", "rhs":"1/2"});
    let mut model = serde_json::json!({
        "name":"expanded", "sense":"max", "variables":variables,
        "objective":vec!["0";65], "constraints":vec![row;129]
    });
    model["objective"][64] = "1".into();
    let path = workspace.0.join("lp.json");
    fs::write(&path, serde_json::to_vec(&model).unwrap()).unwrap();
    let solved = workspace.run(
        &["solve", "lp.json", "--json", "--output", "proof.json"],
        "",
    );
    assert_success(&solved);
    assert_eq!(String::from_utf8_lossy(&solved.stdout).lines().count(), 1);
    let proof = fs::read_to_string(workspace.0.join("proof.json")).unwrap();
    assert_eq!(proof.lines().count(), 1);
    assert_eq!(workspace.read("proof.json")["model"], model);
    let replay = workspace.run(&["verify", "proof.json", "--json"], "");
    assert_success(&replay);
    let details = json_stdout(&replay);
    assert_eq!(details["claim"], "exact_optimal");
    assert_eq!(details["objective"], "1/2");
    assert_eq!(details["solution"][64], "1/2");

    model["variables"][0]["kind"] = "binary".into();
    model["constraints"].as_array_mut().unwrap().truncate(128);
    fs::write(path, serde_json::to_vec(&model).unwrap()).unwrap();
    let rejected = workspace.run(&["solve", "lp.json", "--json"], "");
    assert!(!rejected.status.success());
    assert!(String::from_utf8_lossy(&rejected.stderr).contains("64"));
}

#[test]
fn advanced_models_export_and_replay_evidence_against_original_input() {
    let workspace = Workspace::new();
    for example in [
        "quadratic",
        "nonconvex",
        "integer-quadratic",
        "knapsack",
        "assignment",
        "tsp",
    ] {
        workspace.example(example, "advanced.json");
        let original = workspace.read("advanced.json");
        let output = workspace.run(
            &[
                "solve",
                "advanced.json",
                "--json",
                "--output",
                "advanced-proof.json",
            ],
            "",
        );
        assert_success(&output);
        let solved = json_stdout(&output);
        assert_eq!(solved["verification"]["accepted"], true, "{example}");
        assert_eq!(solved["verification"]["kernel_formally_verified"], false);
        assert_eq!(solved["bundle"]["problem"], original);
        let replay = workspace.run(&["verify", "advanced-proof.json", "--json"], "");
        assert_success(&replay);
        assert_eq!(
            json_stdout(&replay)["claim"],
            solved["verification"]["claim"]
        );
        if example == "quadratic" {
            assert_eq!(
                solved["verification"]["claim"],
                "exact_convex_quadratic_optimal"
            );
            assert_eq!(solved["result"]["objective"], "-9/2");
        }
    }
}

#[test]
fn advanced_interactive_model_is_visible_and_pending_sessions_remain_safe() {
    let workspace = Workspace::new();
    let output = workspace.run(&["--no-color", "--demo", "quadratic"],
        "/model\n/solve\n/export qp-proof.json\n修改总量\n/save qp-pending.json\n/export stale-qp.json\n/quit\n");
    assert_success(&output);
    let text = String::from_utf8_lossy(&output.stdout);
    assert!(text.contains("1/2 xᵀ Q x"));
    assert!(text.contains("Q 矩阵"));
    assert!(!workspace.exists("stale-qp.json"));
    assert_eq!(
        workspace.read("qp-pending.json")["model"]["kind"],
        "quadratic"
    );
    let output = workspace.run(
        &["--no-color", "--load", "qp-pending.json"],
        "/solve\n/undo\n/solve\n/export qp-restored.json\n/quit\n",
    );
    assert_success(&output);
    assert_eq!(
        workspace.read("qp-restored.json")["problem"],
        workspace.read("qp-proof.json")["problem"]
    );
}

#[test]
fn exported_certificate_verifies_and_tampering_is_a_nonzero_json_rejection() {
    let workspace = Workspace::new();
    workspace.example("production", "model with spaces.json");
    let output = workspace.run(
        &[
            "solve",
            "model with spaces.json",
            "--json",
            "--output",
            "certificate with spaces.json",
        ],
        "",
    );
    assert_success(&output);
    let envelope = json_stdout(&output);
    let mut bundle = workspace.read("certificate with spaces.json");
    assert_eq!(bundle, envelope["bundle"]);

    let verified = workspace.run(&["verify", "certificate with spaces.json", "--json"], "");
    assert_success(&verified);
    assert_eq!(json_stdout(&verified)["accepted"], true);

    bundle["certificate"]["primal"][0] = Value::String("999".into());
    fs::write(
        workspace.0.join("tampered.json"),
        serde_json::to_vec(&bundle).unwrap(),
    )
    .unwrap();
    let rejected = workspace.run(&["verify", "tampered.json", "--json"], "");
    assert!(!rejected.status.success());
    let report = json_stdout(&rejected);
    assert_eq!(report["accepted"], false);
    assert_eq!(report["claim"], "unverified");
}

#[test]
fn vague_problem_can_be_explored_and_revised_without_faking_a_model() {
    let workspace = Workspace::new();
    let first = workspace.run(
        &["周末排班总觉得不合理"],
        "/guide\n忙时没人接单\n/save draft.json\n/solve\n/export too-early.json\n/quit\n",
    );
    assert_success(&first);
    let text = String::from_utf8_lossy(&first.stdout);
    assert!(text.contains("忙时缺人"));
    assert!(!text.contains("甲利润"));
    let draft = workspace.read("draft.json");
    assert_eq!(draft["pending"], true);
    assert!(draft["model"].is_null());
    assert_eq!(draft["history"].as_array().unwrap().len(), 4);
    assert!(!workspace.exists("too-early.json"));
    let resumed = workspace.run(
        &["--load", "draft.json"],
        concat!(
            "每班三个人\n/undo\n每班至少两个人\n周六周日都能来\n不确定\n",
            "/guide\n/save updated.json\n/solve\n/quit\n",
        ),
    );
    assert_success(&resumed);
    let text = String::from_utf8_lossy(&resumed.stdout);
    let (_, recap) = text.split_once("需求回顾").unwrap();
    assert!(recap.contains("忙时没人接单"));
    assert!(recap.contains("每班至少两个人"));
    assert!(!recap.contains("每班三个人"));
    assert!(recap.contains("尚未生成数学模型"));
    let updated = workspace.read("updated.json");
    assert_eq!(updated["history"].as_array().unwrap().len(), 10);
    assert!(updated["model"].is_null());
    assert!(updated["revisions"].as_array().unwrap().is_empty());
}

#[test]
fn local_template_answers_resume_after_reload_and_recover_from_mistakes() {
    let workspace = Workspace::new();
    let first = workspace.run(&[], "甲利润=3；乙利润=2\n4\n/save partial.json\n/quit\n");
    assert_success(&first);
    let partial = workspace.read("partial.json");
    assert!(partial["history"][3]["content"]
        .as_str()
        .unwrap()
        .contains("甲工时"));
    let resumed = workspace.run(
        &["--load", "partial.json"],
        concat!(
            "2\n乙工时=1；总工时=5；甲必须是整数\n/solve\n/export stale.json\n",
            "/undo\n1\n5\n/solve\n/export proof.json\n/quit\n",
        ),
    );
    assert_success(&resumed);
    assert!(!workspace.exists("stale.json"));
    assert_eq!(
        workspace.read("proof.json")["certificate"]["primal"],
        serde_json::json!(["1", "3"])
    );
}

#[test]
fn pending_revision_stays_blocked_after_save_load_and_undo_restores_the_model() {
    let workspace = Workspace::new();
    let initial = workspace.run(
        &["--no-color", "--demo", "production"],
        "/solve\n/export initial certificate.json\n/save ready session.json\n总产量改成3\n/export stale certificate.json\n/save pending session.json\n/quit\n",
    );
    assert_success(&initial);
    assert!(
        !initial.stdout.contains(&0x1b),
        "piped output should have no ANSI escapes"
    );
    let original = workspace.read("initial certificate.json");
    let ready = workspace.read("ready session.json");
    let pending = workspace.read("pending session.json");
    assert_eq!(ready["pending"], false);
    assert_eq!(pending["pending"], true);
    assert_eq!(pending["model"], original["model"]);
    assert!(pending["history"]
        .as_array()
        .unwrap()
        .iter()
        .any(|turn| { turn["role"] == "user" && turn["content"] == "总产量改成3" }));
    assert!(!workspace.exists("stale certificate.json"));

    let resumed = workspace.run(
        &["--no-color", "--load", "pending session.json"],
        "/solve\n/export still stale.json\n/undo\n/solve\n/export restored certificate.json\n/save restored session.json\n/quit\n",
    );
    assert_success(&resumed);
    assert!(!workspace.exists("still stale.json"));
    assert_eq!(
        workspace.read("restored certificate.json")["model"],
        original["model"]
    );
    let restored = workspace.read("restored session.json");
    assert_eq!(restored["pending"], false);
    assert_eq!(restored["history"], ready["history"]);
    let verified = workspace.run(&["verify", "restored certificate.json", "--json"], "");
    assert_success(&verified);
    assert_eq!(json_stdout(&verified)["accepted"], true);
}

#[test]
fn new_clears_model_and_result_and_slash_load_accepts_a_model() {
    let workspace = Workspace::new();
    workspace.example("production", "model with spaces.json");
    let output = workspace.run(
        &["--no-color", "--load", "model with spaces.json"],
        "/solve\n/new\n/solve\n/export cleared.json\n/save empty session.json\n/load model with spaces.json\n/solve\n/export loaded certificate.json\n/quit\n",
    );
    assert_success(&output);
    assert!(!workspace.exists("cleared.json"));
    let empty = workspace.read("empty session.json");
    assert!(empty["model"].is_null());
    assert_eq!(empty["history"], serde_json::json!([]));
    assert_eq!(empty["revisions"], serde_json::json!([]));
    let verified = workspace.run(&["verify", "loaded certificate.json", "--json"], "");
    assert_success(&verified);
    assert_eq!(json_stdout(&verified)["claim"], "exact_optimal");
}

#[test]
fn batch_output_cannot_overwrite_the_input_model() {
    let workspace = Workspace::new();
    workspace.example("production", "model.json");
    let path = workspace.0.join("model.json");
    let original = fs::read(&path).unwrap();
    let assert_protected = |target: &str| {
        let output = workspace.run(&["solve", "model.json", "--json", "--output", target], "");
        assert!(!output.status.success());
        assert!(String::from_utf8_lossy(&output.stderr).contains("--output"));
        assert_eq!(fs::read(workspace.0.join(target)).unwrap(), original);
    };
    assert_protected("model.json");
    assert_protected("./model.json");
    #[cfg(unix)]
    {
        fs::hard_link(&path, workspace.0.join("alias.json")).unwrap();
        assert_protected("alias.json");
        std::os::unix::fs::symlink(&path, workspace.0.join("link.json")).unwrap();
        assert_protected("link.json");
    }
}

#[cfg(unix)]
#[test]
fn closing_the_json_pipe_still_allows_certificate_export() {
    let workspace = Workspace::new();
    workspace.example("projects", "model.json");
    let mut child = workspace
        .command(&["solve", "model.json", "--json", "--output", "proof.json"])
        .spawn()
        .unwrap();
    drop(child.stdout.take());
    assert_success(&child.wait_with_output().unwrap());
    assert_success(&workspace.run(&["verify", "proof.json", "--json"], ""));
}

#[test]
fn malformed_arguments_and_files_fail_without_a_certificate() {
    let workspace = Workspace::new();
    fs::write(workspace.0.join("malformed.json"), "{not json}").unwrap();
    workspace.example("production", "model.json");
    for args in [
        vec!["--unknown"],
        vec!["solve"],
        vec!["verify"],
        vec!["solve", "model.json", "--unknown"],
        vec!["solve", "missing.json", "--json"],
        vec!["solve", "malformed.json", "--output", "bad.json"],
        vec!["verify", "malformed.json", "--json"],
        vec!["--load", "malformed.json"],
    ] {
        let output = workspace.run(&args, "");
        assert!(
            !output.status.success(),
            "arguments unexpectedly accepted: {args:?}"
        );
        assert!(!output.stderr.is_empty() || !output.stdout.is_empty());
    }
    assert!(!workspace.exists("bad.json"));
}

fn capacity_lines(output: &Output) -> Vec<String> {
    String::from_utf8_lossy(&output.stdout)
        .lines()
        .map(|line| {
            line.chars()
                .filter(|c| !c.is_whitespace())
                .collect::<String>()
        })
        .filter(|line| line.contains("已用4/上限4") || line.contains("已用5/上限5"))
        .collect()
}

#[test]
fn resource_view_reports_real_solution_usage_and_clear_preserves_the_solution() {
    let workspace = Workspace::new();
    let output = workspace.run(
        &["--no-color", "--demo", "production"],
        "/status\n/resources\n/solve\n/resources\n/clear\n/status\n/export after clear.json\n/quit\n",
    );
    assert_success(&output);
    assert!(!output.stdout.contains(&0x1b));
    assert!(!output.stderr.contains(&0x1b));
    assert!(String::from_utf8_lossy(&output.stderr).contains("请先 /solve"));
    let rows = capacity_lines(&output);
    assert!(rows.iter().any(|line| line.contains("已用4/上限4")));
    assert!(rows.iter().any(|line| line.contains("已用5/上限5")));
    assert!(rows
        .iter()
        .all(|line| line.contains("剩余0") && line.contains("已用满")));
    let stdout = String::from_utf8_lossy(&output.stdout);
    for constraint in ["每日处理量", "设备运行时间"] {
        assert!(stdout
            .lines()
            .any(|line| line.contains(constraint) && line.contains("100.0%")));
    }
    assert!(stdout.contains("运行状态"));
    assert!(stdout.contains("仅统计 oa 进程"));
    assert!(stdout.contains("不包含 Codex / Claude 子进程与远程服务"));
    #[cfg(unix)]
    {
        let cpu_values: Vec<f64> = stdout
            .lines()
            .filter_map(|line| line.trim().strip_prefix("CPU  "))
            .filter_map(|line| {
                line.split_whitespace()
                    .next()?
                    .strip_suffix('%')?
                    .parse()
                    .ok()
            })
            .collect();
        assert!(
            !cpu_values.is_empty(),
            "a sample after solving must contain a measured CPU rate"
        );
        assert!(cpu_values
            .iter()
            .all(|value| value.is_finite() && *value >= 0.0));
    }
    #[cfg(any(target_os = "macos", target_os = "linux"))]
    {
        let resident_values: Vec<f64> = stdout
            .lines()
            .filter_map(|line| line.trim().strip_prefix("RSS  "))
            .filter_map(|line| line.split_whitespace().next()?.parse().ok())
            .collect();
        assert!(
            !resident_values.is_empty(),
            "supported platforms must show resident memory"
        );
        assert!(resident_values
            .iter()
            .all(|value| value.is_finite() && *value > 0.0));
    }

    let checked = workspace.run(&["verify", "after clear.json", "--json"], "");
    assert_success(&checked);
    assert_eq!(json_stdout(&checked)["claim"], "exact_optimal");
    assert_eq!(
        workspace.read("after clear.json")["certificate"]["primal"],
        serde_json::json!(["1", "3"])
    );
}

#[test]
fn pending_revision_cannot_display_stale_resource_usage() {
    let workspace = Workspace::new();
    let baseline = workspace.run(&["--no-color", "--demo", "production"], "/solve\n/quit\n");
    assert_success(&baseline);
    assert!(!capacity_lines(&baseline).is_empty());
    let pending = workspace.run(
        &["--no-color", "--demo", "production"],
        "/solve\n总产量改成3\n/resources\n/quit\n",
    );
    assert_success(&pending);
    assert!(String::from_utf8_lossy(&pending.stderr).contains("最新需求尚未形成模型"));
    assert_eq!(
        capacity_lines(&pending),
        capacity_lines(&baseline),
        "the unanswered revision must not add a report for the previous solution"
    );
}

#[test]
fn infeasibility_certificate_does_not_imply_resource_utilization() {
    let workspace = Workspace::new();
    workspace.example("production", "infeasible.json");
    let mut model = workspace.read("infeasible.json");
    model["constraints"][0]["rhs"] = Value::String("-1".into());
    fs::write(
        workspace.0.join("infeasible.json"),
        serde_json::to_vec(&model).unwrap(),
    )
    .unwrap();
    let output = workspace.run(
        &["--no-color", "--load", "infeasible.json"],
        "/solve\n/resources\n/export infeasible certificate.json\n/quit\n",
    );
    assert_success(&output);
    assert!(capacity_lines(&output).is_empty());
    assert!(
        String::from_utf8_lossy(&output.stdout).contains("当前结果没有可行方案，无法计算资源占用")
    );
    for line in String::from_utf8_lossy(&output.stdout).lines() {
        if line.contains("每日处理量") || line.contains("设备运行时间") {
            assert!(
                !line.contains('%'),
                "no solution exists for a usage percentage: {line}"
            );
        }
    }
    let checked = workspace.run(&["verify", "infeasible certificate.json", "--json"], "");
    assert_success(&checked);
    assert_eq!(json_stdout(&checked)["claim"], "exact_infeasible");
}

#[cfg(unix)]
#[test]
fn scripted_provider_clarifies_models_retries_and_restores_matching_conversation() {
    use std::os::unix::fs::PermissionsExt;

    let workspace = Workspace::new();
    workspace.example("production", "model.json");
    let original_model = workspace.read("model.json");
    let mut revised_model = original_model.clone();
    revised_model["constraints"][0]["rhs"] = Value::String("3".into());
    let question = "每天最多处理多少吨，设备最多运行多少小时？";
    for (number, response) in [
        (
            1,
            serde_json::json!({"model":null,"questions":[question],"message":"需要补充容量"}),
        ),
        (
            2,
            serde_json::json!({"model":original_model,"questions":[],"message":"已生成生产模型"}),
        ),
        (
            4,
            serde_json::json!({"model":revised_model,"questions":[],"message":"总产量上限已改为3"}),
        ),
    ] {
        fs::write(
            workspace.0.join(format!("response-{number}.json")),
            serde_json::to_vec(&response).unwrap(),
        )
        .unwrap();
    }

    // Exercise the real CLI adapter and its stdin/output-file protocol, without
    // an installed provider, credentials, shell interpolation, or network access.
    let script = workspace.0.join("codex");
    fs::write(
        &script,
        r#"#!/bin/sh
set -eu
output=
schema=
while [ "$#" -gt 0 ]; do
    case "$1" in
        --output-schema) schema=$2; shift 2 ;;
        --output-last-message) output=$2; shift 2 ;;
        *) shift ;;
    esac
done
test -s "$schema"
count=0
if [ -f "$OA_TEST_FIXTURES/calls" ]; then
    count=$(cat "$OA_TEST_FIXTURES/calls")
fi
count=$((count + 1))
printf '%s' "$count" > "$OA_TEST_FIXTURES/calls"
cat > "$OA_TEST_FIXTURES/prompt-$count.txt"
if [ "$count" -eq 3 ]; then
    exit 17
fi
test -n "$output"
cp "$OA_TEST_FIXTURES/response-$count.json" "$output"
"#,
    )
    .unwrap();
    fs::set_permissions(&script, fs::Permissions::from_mode(0o700)).unwrap();
    let mut paths = vec![workspace.0.clone()];
    paths.extend(std::env::split_paths(
        &std::env::var_os("PATH").unwrap_or_default(),
    ));
    let mut command = workspace.command(&["--no-color"]);
    command
        .env("PATH", std::env::join_paths(paths).unwrap())
        .env("OA_AGENT", "codex")
        .env("OA_AGENT_RUNS_DIR", "runs")
        .env("OA_TEST_FIXTURES", &workspace.0)
        .env_remove("OA_KEEP_AGENT_RUNS");
    let output = run_command(
        command,
        concat!(
            "优化甲乙每天生产量，利润分别为3和2，工时分别为2和1。\n/solve\n/export incomplete.json\n",
            "总产量最多4吨，设备每天最多5小时，产量允许小数。\n/solve\n/export initial.json\n/save first session.json\n",
            "总产量改成3\n/solve\n/export failed.json\n/save failed session.json\n",
            "/new\n/load failed session.json\n/retry\n/solve\n/export revised.json\n/save revised session.json\n",
            "/undo\n/solve\n/export restored.json\n/save restored session.json\n/quit\n",
        ),
    );
    assert_success(&output);
    assert_eq!(fs::read_to_string(workspace.0.join("calls")).unwrap(), "4");
    assert!(!workspace.exists("incomplete.json"));
    assert!(!workspace.exists("failed.json"));
    assert_eq!(workspace.read("failed session.json")["pending"], true);
    assert_eq!(workspace.read("initial.json")["model"], original_model);
    assert_eq!(workspace.read("revised.json")["model"], revised_model);
    assert_eq!(workspace.read("restored.json")["model"], original_model);
    assert_eq!(
        workspace.read("initial.json")["certificate"]["primal"],
        serde_json::json!(["1", "3"])
    );
    assert_eq!(
        workspace.read("revised.json")["certificate"]["primal"],
        serde_json::json!(["2", "1"])
    );

    let first = workspace.read("first session.json");
    let revised = workspace.read("revised session.json");
    let restored = workspace.read("restored session.json");
    assert_eq!(first["history"].as_array().unwrap().len(), 4);
    assert_eq!(revised["history"].as_array().unwrap().len(), 6);
    assert_eq!(revised["pending"], false);
    assert_eq!(restored["history"], first["history"]);
    assert_eq!(restored["revisions"], first["revisions"]);
    assert_eq!(restored["pending"], false);

    let request = |number| -> Value {
        let prompt = fs::read_to_string(workspace.0.join(format!("prompt-{number}.txt"))).unwrap();
        let encoded = prompt.split_once("USER REQUIREMENT DATA:\n").unwrap().1;
        let serialized: String = serde_json::from_str(encoded).unwrap();
        serde_json::from_str(&serialized).unwrap()
    };
    assert!(request(1).get("context").is_none());
    let completed = request(2);
    assert!(completed["context"]["current_model"].is_null());
    assert!(completed["context"]["history"][1]["content"]
        .as_str()
        .unwrap()
        .contains(question));
    let refinement = request(3);
    assert_eq!(refinement["context"]["current_model"], original_model);
    assert_eq!(refinement["context"]["history"], first["history"]);
    assert_eq!(request(4), refinement, "retry must reuse the same turn");

    for certificate in ["initial.json", "revised.json", "restored.json"] {
        let checked = workspace.run(&["verify", certificate, "--json"], "");
        assert_success(&checked);
        assert_eq!(json_stdout(&checked)["accepted"], true);
    }
}

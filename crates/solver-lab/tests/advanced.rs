use serde_json::{json, Value};
use std::{
    io::Write,
    path::PathBuf,
    process::{Command, Output, Stdio},
    sync::atomic::{AtomicU64, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

static NEXT: AtomicU64 = AtomicU64::new(0);
struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "oa-lab-advanced-{}-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn candidate(&self, problem: &Value, rule: &str, extra: &[&str]) -> Output {
        let input = self.0.join("problem.json");
        std::fs::write(&input, serde_json::to_vec(problem).unwrap()).unwrap();
        Command::new(env!("CARGO_BIN_EXE_oa-solver-lab"))
            .args(["--rule", rule, "solve"])
            .arg(input)
            .arg("--json")
            .args(extra)
            .output()
            .unwrap()
    }
    fn check(&self, bundle: &Value, stdin: bool) -> Output {
        if stdin {
            let mut child = Command::new(env!("CARGO_BIN_EXE_oa-check-all"))
                .arg("-")
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn()
                .unwrap();
            child
                .stdin
                .take()
                .unwrap()
                .write_all(&serde_json::to_vec(bundle).unwrap())
                .unwrap();
            child.wait_with_output().unwrap()
        } else {
            let input = self.0.join("bundle.json");
            std::fs::write(&input, serde_json::to_vec(bundle).unwrap()).unwrap();
            Command::new(env!("CARGO_BIN_EXE_oa-check-all"))
                .arg(input)
                .output()
                .unwrap()
        }
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn decoded(output: Output) -> Value {
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    serde_json::from_slice(&output.stdout).unwrap()
}
fn quadratic() -> Value {
    json!({"kind":"quadratic","model":{
        "linear":{"name":"bounded convex quadratic","sense":"min",
            "variables":[{"name":"x","lower":"0","upper":"2","kind":"continuous"}],
            "objective":["-2"],"constraints":[]},"quadratic":[["2"]]
    }})
}
fn polynomial() -> Value {
    json!({"kind":"polynomial","model":{
        "name":"nonconvex quartic maximization","sense":"max",
        "variables":[{"name":"x","lower":"-2","upper":"2","kind":"continuous"}],
        "objective":[{"coefficient":"1","powers":[4]}],"constraints":[]
    }})
}
fn nonconvex_quadratic() -> Value {
    let mut problem = quadratic();
    problem["model"]["linear"]["name"] = json!("nonconvex QP fallback");
    problem["model"]["linear"]["variables"][0]["lower"] = json!("-2");
    problem["model"]["linear"]["objective"] = json!(["0"]);
    problem["model"]["quadratic"] = json!([["-2"]]);
    problem
}
fn combinatorial() -> Value {
    json!({"kind":"combinatorial","model":{
        "type":"knapsack","name":"tiny knapsack","capacity":"3",
        "items":[{"name":"a","value":"4","weight":"2"},{"name":"b","value":"3","weight":"3"}]
    }})
}

#[test]
fn continuous_lp_dimension_endpoints_replay_through_frozen_checker() {
    let fixture = Fixture::new();
    for (n, m, rule) in [(1024, 0, "bland"), (1, 2048, "dantzig")] {
        let variables: Vec<_> = (0..n)
            .map(|i| json!({"name":format!("x{i}"), "lower":"0", "upper":"1"}))
            .collect();
        let row = json!({"name":"cap", "coefficients":["1"], "relation":"le", "rhs":"1"});
        let mut objective = vec!["0"; n];
        objective[n - 1] = "1";
        let problem = json!({
            "name":"endpoint", "sense":"max", "variables":variables,
            "objective":objective, "constraints":vec![row; m]
        });
        let output = decoded(fixture.candidate(&problem, rule, &[]));
        let checked = decoded(fixture.check(&output["bundle"], true));
        assert_eq!(checked["claim"], "exact_optimal");
        assert_eq!(checked["objective"], "1");
        assert_eq!(checked["solution"].as_array().unwrap().len(), n);
        assert_eq!(checked["solution"][n - 1], "1");
    }
}

#[test]
fn native_candidates_and_external_checker_cover_all_advanced_families() {
    let fixture = Fixture::new();
    for (problem, objective, claim) in [
        (quadratic(), "-1", "exact_convex_quadratic_optimal"),
        (nonconvex_quadratic(), "-4", "exact_optimal"),
        (polynomial(), "16", "exact_optimal"),
        (combinatorial(), "4", "exact_integer_optimal"),
    ] {
        for rule in ["bland", "dantzig"] {
            let envelope = decoded(fixture.candidate(&problem, rule, &[]));
            assert_eq!(envelope["result"]["objective"], objective);
            assert_eq!(envelope["bundle"]["schema_version"], 3);
            assert_eq!(envelope["bundle"]["problem"], problem);
            let checked = decoded(fixture.check(&envelope["bundle"], rule == "dantzig"));
            assert_eq!(checked["accepted"], true);
            assert_eq!(checked["claim"], claim);
            assert_eq!(checked["objective"], objective);
            assert_eq!(checked["kernel_formally_verified"], false);
        }
    }
}

#[test]
fn all_family_checker_keeps_legacy_linear_json_compatible() {
    let fixture = Fixture::new();
    for name in ["production", "projects"] {
        let input = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../examples")
            .join(format!("{name}.json"));
        let problem: Value = serde_json::from_slice(&std::fs::read(input).unwrap()).unwrap();
        let envelope = decoded(fixture.candidate(&problem, "bland", &[]));
        assert!(envelope["bundle"].get("model").is_some());
        assert!(envelope["bundle"].get("problem").is_none());
        let checked = decoded(fixture.check(&envelope["bundle"], true));
        assert_eq!(checked["accepted"], true);
        assert_eq!(checked["objective"], envelope["result"]["objective"]);
    }
}

#[test]
fn checker_recomputes_original_problem_binding_and_never_trusts_candidate_numbers() {
    let fixture = Fixture::new();
    for problem in [polynomial(), combinatorial()] {
        let mut envelope = decoded(fixture.candidate(&problem, "dantzig", &[]));
        envelope["result"]["objective"] = json!("999999");
        envelope["result"]["absolute_gap"] = json!("0");
        envelope["verification"]["accepted"] = json!(false);
        // The checker consumes evidence alone, not the forged candidate report.
        let checked = decoded(fixture.check(&envelope["bundle"], false));
        assert_ne!(checked["objective"], "999999");
        let mut changed = envelope["bundle"].clone();
        if problem["kind"] == "polynomial" {
            changed["problem"]["model"]["variables"][0]["upper"] = json!("3");
        } else {
            changed["problem"]["model"]["capacity"] = json!("0");
        }
        assert!(!fixture.check(&changed, false).status.success());
    }
}

#[test]
fn checker_recomputes_gap_and_feasible_only_has_no_global_bound() {
    let fixture = Fixture::new();
    let problem = json!({"kind":"polynomial","model":{
        "name":"square","sense":"min",
        "variables":[{"name":"x","lower":"-1","upper":"1","kind":"continuous"}],
        "objective":[{"coefficient":"1","powers":[2]}],"constraints":[]
    }});
    let mut bundle = json!({"schema_version":3,"problem":problem,"evidence":{
        "type":"polynomial","certificate":{"version":1,"epsilon":"1","incumbent":["1"],"nodes":[{"kind":"bound"}]}
    }});
    let checked = decoded(fixture.check(&bundle, true));
    assert_eq!(checked["claim"], "certified_global_gap");
    assert_eq!(checked["solution"], json!(["1"]));
    assert_eq!(checked["objective"], "1");
    assert_eq!(checked["global_bound"], "0");
    assert_eq!(checked["absolute_gap"], "1");
    bundle["evidence"]["certificate"]["epsilon"] = json!("0");
    assert!(!fixture.check(&bundle, false).status.success());
    bundle["evidence"] = json!({"type":"feasible","certificate":["1"]});
    let feasible = decoded(fixture.check(&bundle, false));
    assert_eq!(feasible["claim"], "exact_feasible");
    assert_eq!(feasible["objective"], "1");
    assert!(feasible["global_bound"].is_null() && feasible["absolute_gap"].is_null());
}

#[test]
fn lp_only_budget_flag_is_rejected_for_advanced_problems() {
    let fixture = Fixture::new();
    for problem in [quadratic(), polynomial(), combinatorial()] {
        let output = fixture.candidate(&problem, "bland", &["--iterations", "1"]);
        assert!(!output.status.success());
        assert!(output.stdout.is_empty());
    }
}

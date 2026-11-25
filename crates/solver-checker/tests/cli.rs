use serde_json::json;
use std::io::Write;
use std::process::{Command, Stdio};

fn check(input: &[u8]) -> std::process::Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_oa-check"))
        .arg("-")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(input).unwrap();
    child.wait_with_output().unwrap()
}
#[test]
fn accepts_a_valid_bundle_from_stdin_and_rejects_tampering() {
    let mut bundle = json!({"schema_version":1,"model":{"name":"box","sense":"max","variables":[{"name":"x","lower":"-2","upper":"3"}],"objective":["1"],"constraints":[]},"certificate":{"version":1,"primal":["3"],"dual":["1","0"]}});
    let output = check(&serde_json::to_vec(&bundle).unwrap());
    assert!(output.status.success());
    let report: serde_json::Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(report["accepted"], true);
    assert_eq!(report["kernel_formally_verified"], false);
    bundle["certificate"]["primal"][0] = json!("4");
    let rejected = check(&serde_json::to_vec(&bundle).unwrap());
    assert_eq!(rejected.status.code(), Some(1));
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&rejected.stdout).unwrap()["accepted"],
        false
    );
}
#[test]
fn malformed_json_is_a_rejection() {
    let output = check(b"{not valid json}");
    assert_eq!(output.status.code(), Some(1));
    assert!(!output.stderr.is_empty());
}

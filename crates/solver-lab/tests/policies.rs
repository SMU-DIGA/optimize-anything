use serde_json::Value;
use std::path::Path;
use std::process::Command;

fn run(rule: &str, example: &str, extra: &[&str]) -> std::process::Output {
    let input = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../examples")
        .join(format!("{example}.json"));
    Command::new(env!("CARGO_BIN_EXE_oa-solver-lab"))
        .args(["--rule", rule, "solve"])
        .arg(input)
        .arg("--json")
        .args(extra)
        .output()
        .unwrap()
}

#[test]
fn both_policies_return_independently_valid_certificates_and_unchanged_mip_results() {
    for (name, optimum) in [
        ("production", "9"),
        ("transport", "140"),
        ("projects", "70"),
        ("facility", "160"),
    ] {
        for rule in ["bland", "dantzig"] {
            let output = run(rule, name, &[]);
            assert!(
                output.status.success(),
                "{}",
                String::from_utf8_lossy(&output.stderr)
            );
            let envelope: Value = serde_json::from_slice(&output.stdout).unwrap();
            let bundle: solver_checker::CertificateBundle =
                serde_json::from_value(envelope["bundle"].clone()).unwrap();
            // Recheck the evidence, never accept the candidate's claimed report.
            let checked = solver_checker::verify_bundle(&bundle).unwrap();
            assert!(checked.accepted, "{name} / {rule}: {checked:?}");
            assert!(!checked.kernel_formally_verified);
            assert_eq!(envelope["result"]["objective"], optimum);
        }
    }
}

#[test]
fn limits_carry_no_certificate_and_invalid_policy_is_not_silently_accepted() {
    for rule in ["bland", "dantzig"] {
        let output = run(rule, "production", &["--iterations", "0"]);
        assert!(!output.status.success());
        let envelope: Value = serde_json::from_slice(&output.stdout).unwrap();
        assert_eq!(envelope["result"]["status"], "iteration_limit");
        assert!(envelope.get("bundle").is_none());
        assert!(envelope.get("verification").is_none());
    }
    let invalid = run("unknown", "production", &[]);
    assert!(!invalid.status.success());
    assert!(invalid.stdout.is_empty());
}

//! `route_check TRACK INPUT PROPOSAL.json` checks proposals of `oa-tracks`, one per line, for the comparison with the Python checkers.
use serde_json::{json, Value};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [track, input, proposals] = &args[..] else { panic!("route_check TRACK INPUT PROPOSALS") };
    let raw = std::fs::read(input).expect("input");
    for line in std::fs::read_to_string(proposals).expect("proposals").lines() {
        let p: Value = serde_json::from_str(line).expect("JSON");
        println!("{}", match route_checker::check(track, &raw, &p["solution"], &p["evidence"]) {
            Ok(c) => json!({"objective": c.objective, "bound": c.bound, "bound_kind": c.bound_kind}),
            Err(e) => json!({ "error": e }),
        });
    }
}

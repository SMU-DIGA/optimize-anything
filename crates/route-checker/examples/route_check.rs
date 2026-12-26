//! `route_check TRACK INPUT PROPOSAL.json` checks proposals of `oa-tracks`, one per line, for the comparison with the Python checkers.
use route_checker::program::{text, Program};
use serde_json::{json, Value};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [track, input, proposals] = &args[..] else { panic!("route_check TRACK INPUT PROPOSALS") };
    let raw = std::fs::read(input).expect("input");
    for line in std::fs::read_to_string(proposals).expect("proposals").lines() {
        let p: Value = serde_json::from_str(line).expect("JSON");
        if track == "mip" {
            let out = Program::read(&raw).and_then(|m| m.check(&p["solution"], p["evidence"].get("row_prices"), p["evidence"].get("tree")));
            println!("{}", match out {
                Ok(c) => json!({"objective": c.objective.to_string(), "violation": text(&c.violation), "bound": c.bound.map(|b| b.to_string())}),
                Err(e) => json!({ "error": e }),
            });
            continue;
        }
        println!("{}", match route_checker::check(track, &raw, &p["solution"], &p["evidence"]) {
            Ok(c) => json!({"objective": c.objective, "bound": c.bound, "bound_kind": c.bound_kind}),
            Err(e) => json!({ "error": e }),
        });
    }
}

//! General mixed-integer programs in MPS form, minimised.
pub mod bound;
pub mod branch;
pub mod certify;
pub mod cliques;
pub mod cuts;
pub mod dive;
pub mod exact;
pub mod exchange;
pub mod fix;
pub mod implied;
pub mod jump;
pub mod lns;
pub mod local;
pub mod order;
pub mod parity;
pub mod portfolio;
pub mod presolve;
pub mod problem;
pub mod simplex;
pub mod slope;
pub mod state;
pub mod structured;
pub mod tree;

use crate::mps::{self, Model};
use crate::util::{Clock, Rng};
use crate::{Context, Outcome};
use bound::Relaxation;
use problem::{Board, Completion, Pool, Problem};
use serde_json::{json, Value};
use std::sync::{mpsc, Arc, Mutex};
use std::time::Duration;

/// `auto` gives a model with a known structure to its own method and the rest to `portfolio`.
const OWN: [&str; 9] = ["auto", "portfolio", "branch-and-cut", "local-mip", "feasibility-jump", "fix-propagate-repair", "dive", "slope-scaling", "relaxation"];
const COUNT: usize = OWN.len() + structured::METHODS.len();
const ALL: [&str; COUNT] = {
    let mut all = [""; COUNT];
    let mut i = 0;
    while i < COUNT {
        all[i] = if i < OWN.len() { OWN[i] } else { structured::METHODS[i - OWN.len()] };
        i += 1;
    }
    all
};
pub const METHODS: &[&str] = &ALL;

/// The search runs in a second thread and publishes its best point, so that one long
/// step on a huge model cannot delay the answer. The first thread only waits.
pub fn run(data: &[u8], context: &Context) -> Result<Outcome, String> {
    solve(mps::parse(data)?, context)
}

/// `run` for a model in memory.
pub fn solve(model: Model, context: &Context) -> Result<Outcome, String> {
    if !model.sizes.is_empty() && context.bound {
        // The rows were rewritten, so no evidence about them can be checked against the file.
        return solve(model, &Context { bound: false, ..context.clone() });
    }
    let rewritten = !model.sizes.is_empty();
    let mut method = context.method.as_deref().unwrap_or(METHODS[0]).to_string();
    if method == "auto" {
        if !rewritten && structured::detect(&model).is_some() {
            // A model beyond the size limits of its method is refused there.
            if let Ok(outcome) = structured::run(&model, &Context { method: None, ..context.clone() }) {
                return Ok(outcome);
            }
        }
        method = "portfolio".into();
    }
    if structured::METHODS.contains(&method.as_str()) {
        if rewritten {
            return Err("This method does not support indicator rows".into());
        }
        return structured::run(&model, context);
    }
    let clock = context.clock;
    let read = clock.elapsed();
    let board = Arc::new(Mutex::new(Board::default()));
    let (done, finished) = mpsc::channel();
    let reserve = 0.02 + 5e-7 * (model.cost.len() + model.rows.len()) as f64;
    let (shared, name, context) = (board.clone(), method.clone(), context.clone());
    std::thread::Builder::new()
        .stack_size(64 << 20)
        .spawn(move || {
            search(&model, &name, &context, &shared);
            // The receiver is gone when the deadline came first.
            let _ = done.send(());
            // Freeing a huge model may take longer than the time that is left.
            std::mem::forget(model);
        })
        .map_err(|e| e.to_string())?;
    let end = finished.recv_timeout(Duration::from_secs_f64((clock.left() - reserve).max(0.0)));
    let mut b = board.lock().map(|b| b.clone()).unwrap_or_default();
    if rewritten {
        (b.bound, b.evidence) = (None, Value::Null);
        b.stats.insert("indicators".into(), json!("rewritten as plain rows, so there is no bound with evidence"));
    }
    b.stats.insert("read".into(), json!(read));
    b.stats.insert("source".into(), json!(b.source));
    b.stats.insert("cut_off".into(), json!(end == Err(mpsc::RecvTimeoutError::Timeout)));
    if end == Err(mpsc::RecvTimeoutError::Disconnected) {
        b.stats.insert("status".into(), json!("The search stopped on an internal error"));
    }
    Ok(Outcome {
        method,
        objective: b.point.as_ref().map(|p| p.objective),
        bound: b.bound,
        solution: b.point.as_ref().map_or(Value::Null, |p| p.x.iter().map(|v| v.json()).collect()),
        evidence: b.evidence,
        trace: b.trace,
        stats: Value::Object(b.stats),
    })
}

/// Share of the time for a bound with evidence if the search does not finish.
/// On 63 library models 0.08 cost no measurable quality of the plans, and 0.15 did.
const PROOF: f64 = 0.08;
/// Time for the bound of a run that ends by itself, as a share of the time before.
const AFTER: f64 = 0.2;

/// Solves the relaxation or goes on with it, and publishes the bound.
fn relax(model: &Model, r: &mut Relaxation, pool: &mut Pool, clock: &Clock) {
    let start = clock.elapsed();
    r.solve(clock);
    let stats = json!({"status": format!("{:?}", r.status), "iterations": r.lp.iterations,
        "objective": r.lp.objective() + model.offset, "seconds": clock.elapsed() - start});
    let (value, evidence) = bound::prove(model, r, clock);
    pool.floor = pool.floor.max(value.unwrap_or(f64::NEG_INFINITY));
    pool.publish(|b| {
        if value.is_some_and(|v| b.bound.is_none_or(|old| v > old)) {
            (b.bound, b.evidence) = (value, evidence);
        }
        b.stats.insert("relaxation".into(), stats);
    });
}

fn search(model: &Model, method: &str, context: &Context, board: &Arc<Mutex<Board>>) {
    let whole = context.clock;
    // The search would take all the time. A quiet run looks for no proof of the optimum, but still tells how far off it may be.
    let bounded = (context.bound || whole.is_quiet()) && model.sizes.is_empty() && matches!(method, "portfolio" | "branch-and-cut");
    let clock = if bounded {
        whole.slice(1.0 - PROOF)
    } else {
        whole
    };
    let mut pool = Pool::new(model, clock, board.clone());
    if method == "portfolio" {
        // The presolve of a large model takes long, and it may drop the easy points.
        let glance = clock.slice(0.04);
        if let Some(mut o) = portfolio::Outside::new(model, &glance) {
            o.glance(&mut pool, &glance, &mut Rng::new(context.seed ^ 77));
        }
    }
    // The methods on their own keep the original columns, so that they stay comparable.
    let reduced = matches!(method, "portfolio" | "branch-and-cut").then(|| presolve::presolve(model, &clock));
    let mut small = None;
    let mut implied = Vec::new();
    let mut claims = Vec::new();
    match reduced {
        Some(Ok(mut r)) => {
            pool.publish(|b| drop(b.stats.insert("presolve".into(), r.stats.clone())));
            small = Some(r.model.clone());
            implied = std::mem::take(&mut r.implied);
            claims = r.claims();
            pool.through(r);
        }
        // Presolve rounds, so its verdict is only noted and the search goes on without it.
        Some(Err(e)) => pool.publish(|b| drop(b.stats.insert("presolve".into(), json!(e)))),
        None => {}
    }
    let p = match Problem::new(small.as_ref().unwrap_or(model), &clock) {
        Ok(mut p) => {
            p.whole.iter_mut().zip(&implied).for_each(|(w, &i)| *w |= i);
            p
        }
        // Presolve rounds, so this is a statement about the search and not a proof.
        Err(e) => return pool.publish(|b| drop(b.stats.insert("status".into(), json!(e)))),
    };
    let sizes = json!({"rows": p.m, "columns": p.n, "continuous": p.continuous, "nonzeros": p.rows.index.len(), "seconds": clock.elapsed()});
    pool.publish(|b| drop(b.stats.insert("presolved".into(), sizes)));
    let mut rng = Rng::new(context.seed);
    let mut completion = if method == "relaxation" { None } else { Completion::new(&p) };
    match method {
        "portfolio" => {
            // A point from before the presolve that has no counterpart is still kept as the answer.
            if pool.top().is_some() && pool.is_reduced() && !portfolio::settle(&p, &mut pool, &mut completion, &clock.slice(0.03), &mut rng) {
                pool.forget();
            }
            portfolio::run(model, small.as_ref().unwrap_or(model), &p, &mut pool, &mut completion, &clock, &mut rng);
        }
        "local-mip" => local::run(&p, &mut pool, &mut completion, &clock, &mut rng),
        "feasibility-jump" => jump::run(&p, &mut pool, &mut completion, &clock, &mut rng),
        "fix-propagate-repair" => {
            fix::rounds(&p, &mut pool, &mut completion, None, 0..usize::MAX, &clock, &mut rng);
        }
        "branch-and-cut" => {
            let mut t = tree::Tree::new(&p, false);
            while !t.done() && !clock.over() {
                let mut sink = tree::Main { p: &p, pool: &mut pool, completion: &mut completion, source: "branch-and-cut" };
                t.run(&mut tree::Tools { sink: &mut sink, clock: clock.slice(0.5), rng: &mut rng, nodes: usize::MAX });
                let stats = t.stats(pool.offset);
                pool.publish(|b| drop(b.stats.insert("tree".into(), stats)));
            }
        }
        "slope-scaling" => {
            let x = jump::start(&p, 0, &mut rng);
            // Without a fixed charge this is the only point.
            dive::finish(&p, x.clone(), &mut pool, &mut completion, &clock.slice(0.1), &mut rng, "start");
            slope::run(&p, &x, usize::MAX, &mut pool, &mut completion, &clock, &mut rng);
        }
        "dive" => {
            let mut r = Relaxation::new(model);
            relax(model, &mut r, &mut pool, &clock.slice(0.6));
            fix::rounds(&p, &mut pool, &mut completion, Some(&r.guide), 0..3, &clock.slice(0.3), &mut rng);
            let (mut round, mut memory) = (0, lns::Memory::new());
            while !r.root.is_empty() && !clock.over() && !pool.proven(local::grain(&p, 0.0)) {
                dive::round(&p, &mut r, round, &mut memory, &mut pool, &mut completion, &clock, &mut rng);
                round += 1;
            }
        }
        _ => {
            let mut r = Relaxation::new(model);
            relax(model, &mut r, &mut pool, &clock.slice(0.95));
            if !r.root.is_empty() && r.root.iter().zip(&model.integer).all(|(v, &i)| !i || (v - v.round()).abs() < 1e-7) {
                pool.offer(&r.root, "relaxation");
            }
        }
    }
    let hopeful = !clock.over();
    let whole = if context.bound { whole } else { whole.after(AFTER) };
    if bounded && !whole.over() {
        let value = pool.top().or(pool.wide.as_ref()).map(|b| b.objective);
        let mut stats = json!({});
        let proof = certify::prove(model, value, hopeful && value.is_some(), &claims, &whole.slice(0.95), &mut stats);
        let mut done = false;
        pool.publish(|b| {
            if let Some((evidence, bound)) = proof.filter(|p| b.bound.is_none_or(|old| p.1 > old)) {
                (b.evidence, b.bound) = (evidence, Some(bound));
            }
            b.stats.insert("proof".into(), stats);
            done = b.bound.is_some();
        });
        if !done && !whole.over() {
            // Prices of the plain relaxation need no whole numbers, and those of an unfinished one count too.
            relax(model, &mut Relaxation::new(model), &mut pool, &whole.slice(0.8));
        }
    }
    let rejected = pool.rejected;
    pool.publish(|b| drop(b.stats.insert("rejected".into(), json!(rejected))));
}

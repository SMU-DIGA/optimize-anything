//! Symmetric travelling salesman problem in TSPLIB95 format, FIXED_EDGES included.
//!
//! `eax`: genetic search with edge assembly crossover (Nagata and Kobayashi 2013),
//! or `lin-kernighan` when the time does not suffice for a population.
//! `lin-kernighan`: iterated Lin-Kernighan search with sequential moves of up
//! to five exchanges (Lin and Kernighan 1973; Johnson and McGeoch 1997; the
//! breadth-limited 5-opt basis move follows Helsgaun 2000).
//! `or-opt`: the same search restricted to sequential 3-opt, which contains
//! 2-opt and the segment insertion of Or 1976.
//! Both repeat localized double-bridge kicks (Martin, Otto and Felten 1991;
//! Applegate, Cook and Rohe 2003) and undo every kick that does not pay.
//! The first bound is the 1-tree ascent of Held and Karp 1970/71 with integer prices. After
//! `eax` has settled, branch and cut over subtour and comb inequalities raises it
//! (`cuts.rs`, `lp.rs`, `tree.rs`). A bound that meets the tour ends the search.
//!
//! Solution: 1-based city numbers in visiting order. Evidence of the first bound:
//! `scale`, `special` (1-based) and one integer price `pi` per city. Evidence of the second:
//! `scale`, `sets`, `cuts` and `nodes` as in `tools/tracks/check/tsp.py`.
use crate::{util::Rng, Context, Outcome};
use serde_json::{json, Value};

mod bound;
mod cuts;
mod eax;
mod lp;
mod neighbours;
mod search;
mod tree;

pub const METHODS: &[&str] = &["eax", "lin-kernighan", "or-opt"];

#[derive(Clone, Copy, Debug, PartialEq)]
enum Metric {
    Euclid,
    Ceil,
    Att,
    Geo,
    Explicit,
}

/// Cities are renumbered along a space-filling curve, so that arrays indexed
/// by city stay local in memory. `city` maps back to the input.
pub(crate) struct Problem {
    n: usize,
    metric: Metric,
    xy: Vec<[f64; 2]>,
    matrix: Vec<i32>,
    city: Vec<u32>,
    /// Up to two fixed neighbours per city, `NONE` when absent. Empty without fixed edges.
    fixed: Vec<[u32; 2]>,
}

const NONE: u32 = u32::MAX;
/// Largest instance whose distances are all kept in memory.
const DENSE: usize = 1500;
/// Most cities for the tour by nearest addition.
const SAFE_LIMIT: usize = 10_000;
/// Largest instance with a bound. The checker needs quadratic time.
const BOUND_LIMIT: usize = 2500;

impl Problem {
    #[inline]
    fn d(&self, a: u32, b: u32) -> i64 {
        let (a, b) = (a as usize, b as usize);
        if !self.matrix.is_empty() {
            return i64::from(self.matrix[a * self.n + b]);
        }
        self.compute(a, b)
    }

    #[inline]
    fn compute(&self, a: usize, b: usize) -> i64 {
        let (p, q) = (self.xy[a], self.xy[b]);
        let (x, y) = (p[0] - q[0], p[1] - q[1]);
        match self.metric {
            Metric::Euclid => ((x * x + y * y).sqrt() + 0.5) as i64,
            Metric::Ceil => (x * x + y * y).sqrt().ceil() as i64,
            Metric::Att => {
                let r = ((x * x + y * y) / 10.0).sqrt();
                let t = (r + 0.5) as i64;
                if (t as f64) < r { t + 1 } else { t }
            }
            // Coordinates were converted to radians by the parser.
            Metric::Geo => {
                let q1 = y.cos();
                let q2 = x.cos();
                let q3 = (p[0] + q[0]).cos();
                (6378.388 * (0.5 * ((1.0 + q1) * q2 - (1.0 - q1) * q3)).acos() + 1.0) as i64
            }
            Metric::Explicit => 0,
        }
    }

    #[inline]
    fn is_fixed(&self, a: u32, b: u32) -> bool {
        !self.fixed.is_empty() && self.fixed[a as usize].contains(&b)
    }

    fn length(&self, tour: &[u32]) -> i64 {
        (0..tour.len()).map(|i| self.d(tour[i], tour[(i + 1) % tour.len()])).sum()
    }
}

fn number(s: &str) -> Result<f64, String> {
    s.parse::<f64>().ok().filter(|v| v.is_finite()).ok_or_else(|| format!("Invalid number {s}"))
}

fn parse(data: &[u8]) -> Result<Problem, String> {
    let text = std::str::from_utf8(data).map_err(|_| "Input is not UTF-8 text")?;
    let (mut n, mut kind, mut format) = (0usize, String::new(), String::new());
    let (mut xy, mut weights, mut fixed_pairs) = (Vec::new(), Vec::new(), Vec::new());
    let mut lines = text.lines().peekable();
    while let Some(line) = lines.next() {
        let line = line.trim();
        let key = line.split([':', ' ', '\t']).next().unwrap_or("");
        let value = line.split_once(':').map_or("", |p| p.1).trim();
        match key {
            "" => {}
            "EOF" => break,
            "TYPE" if value.split([' ', '(']).next() != Some("TSP") => return Err(format!("Unsupported TYPE {value}")),
            "DIMENSION" => n = value.parse().map_err(|_| "Invalid DIMENSION")?,
            "EDGE_WEIGHT_TYPE" => kind = value.into(),
            "EDGE_WEIGHT_FORMAT" => format = value.into(),
            _ if key.ends_with("_SECTION") => {
                let mut tokens = Vec::new();
                while let Some(next) = lines.peek() {
                    if next.trim_start().starts_with(|c: char| c.is_ascii_alphabetic()) {
                        break;
                    }
                    tokens.extend(lines.next().unwrap_or("").split_whitespace());
                }
                let values = |t: &[&str]| t.iter().map(|s| number(s)).collect::<Result<Vec<f64>, _>>();
                match key {
                    "NODE_COORD_SECTION" => xy = values(&tokens)?,
                    "EDGE_WEIGHT_SECTION" => weights = values(&tokens)?,
                    "FIXED_EDGES_SECTION" => fixed_pairs = values(&tokens)?,
                    _ => {}
                }
            }
            _ => {}
        }
    }
    if n == 0 || n > 10_000_000 {
        return Err("Missing or unsupported DIMENSION".into());
    }
    let metric = match kind.as_str() {
        "EUC_2D" => Metric::Euclid,
        "CEIL_2D" => Metric::Ceil,
        "ATT" => Metric::Att,
        "GEO" => Metric::Geo,
        "EXPLICIT" => Metric::Explicit,
        _ => return Err(format!("Unsupported EDGE_WEIGHT_TYPE {kind}")),
    };
    let mut points = vec![[0.0; 2]; n];
    let mut matrix = Vec::new();
    if metric == Metric::Explicit {
        matrix = explicit(n, &format, &weights)?;
    } else {
        if xy.len() != 3 * n {
            return Err("NODE_COORD_SECTION does not match DIMENSION".into());
        }
        let mut seen = vec![false; n];
        for row in xy.chunks(3) {
            let i = row[0] as usize;
            if row[0].fract() != 0.0 || i == 0 || i > n || seen[i - 1] {
                return Err("Invalid city number".into());
            }
            if row[1].abs().max(row[2].abs()) > 5e8 {
                return Err("Coordinates are too large".into());
            }
            seen[i - 1] = true;
            points[i - 1] = [row[1], row[2]];
        }
        if metric == Metric::Geo {
            for v in points.iter_mut().flatten() {
                *v = 3.141592 * (v.trunc() + 5.0 * (*v - v.trunc()) / 3.0) / 180.0;
            }
        }
    }
    let city = if metric == Metric::Explicit { (0..n as u32).collect() } else { neighbours::curve(&points) };
    let mut place = vec![0u32; n];
    for (i, &c) in city.iter().enumerate() {
        place[c as usize] = i as u32;
    }
    let xy = city.iter().map(|&c| points[c as usize]).collect();
    let mut p = Problem { n, metric, xy, matrix, city, fixed: Vec::new() };
    let mut ends = fixed_pairs.into_iter().take_while(|&v| v != -1.0);
    while let Some(a) = ends.next() {
        let b = ends.next().ok_or("Odd number of cities in FIXED_EDGES_SECTION")?;
        let valid = |v: f64| v.fract() == 0.0 && v >= 1.0 && v <= n as f64;
        if !valid(a) || !valid(b) || a == b {
            return Err("Invalid fixed edge".into());
        }
        let (a, b) = (place[a as usize - 1], place[b as usize - 1]);
        if p.fixed.is_empty() {
            p.fixed = vec![[NONE; 2]; n];
        }
        if p.is_fixed(a, b) {
            continue;
        }
        for (x, y) in [(a, b), (b, a)] {
            let slot = p.fixed[x as usize].iter_mut().find(|s| **s == NONE);
            *slot.ok_or("A city has more than two fixed edges")? = y;
        }
    }
    if p.matrix.is_empty() && (n <= DENSE || metric == Metric::Geo && n <= 5000) {
        p.matrix = (0..n * n).map(|i| if i / n == i % n { 0 } else { p.compute(i / n, i % n) as i32 }).collect();
    }
    Ok(p)
}

fn explicit(n: usize, format: &str, w: &[f64]) -> Result<Vec<i32>, String> {
    if w.iter().any(|v| v.fract() != 0.0 || v.abs() > 1e9) {
        return Err("Edge weights must be integers below 1e9".into());
    }
    // A column-wise triangle lists the same pairs as the opposite triangle by rows.
    let (upper, diagonal) = match format {
        "FULL_MATRIX" => {
            if w.len() != n * n {
                return Err("EDGE_WEIGHT_SECTION does not match DIMENSION".into());
            }
            let m: Vec<i32> = w.iter().map(|&v| v as i32).collect();
            if (0..n).any(|i| (0..i).any(|j| m[i * n + j] != m[j * n + i])) {
                return Err("The matrix is not symmetric".into());
            }
            return Ok(m);
        }
        "UPPER_ROW" | "LOWER_COL" => (true, 0),
        "UPPER_DIAG_ROW" | "LOWER_DIAG_COL" => (true, 1),
        "LOWER_ROW" | "UPPER_COL" => (false, 0),
        "LOWER_DIAG_ROW" | "UPPER_DIAG_COL" => (false, 1),
        _ => return Err(format!("Unsupported EDGE_WEIGHT_FORMAT {format}")),
    };
    if w.len() != n * (n - 1) / 2 + diagonal * n {
        return Err("EDGE_WEIGHT_SECTION does not match DIMENSION".into());
    }
    let mut m = vec![0i32; n * n];
    let mut next = w.iter();
    for i in 0..n {
        let columns = if upper { i + 1 - diagonal..n } else { 0..i + diagonal };
        for j in columns {
            let v = *next.next().unwrap_or(&0.0) as i32;
            (m[i * n + j], m[j * n + i]) = (v, v);
        }
    }
    Ok(m)
}

/// Objective trace, thinned to one entry per 20 ms.
#[derive(Default)]
pub(crate) struct Trace(Vec<(f64, f64)>);

impl Trace {
    fn push(&mut self, seconds: f64, value: i64) {
        if self.0.last().is_none_or(|l| value < l.1 as i64 && seconds >= l.0 + 0.02) {
            self.0.push((seconds, value as f64));
        }
    }
}

/// All tours of a tiny instance by depth-first search. City 0 stays first.
fn enumerate(p: &Problem) -> Option<Vec<u32>> {
    fn extend(p: &Problem, tour: &mut Vec<u32>, cost: i64, best: &mut Option<(i64, Vec<u32>)>) {
        if tour.len() == p.n {
            let held = |a: u32, b: u32| (0..p.n).any(|i| {
                let (x, y) = (tour[i], tour[(i + 1) % p.n]);
                (x, y) == (a, b) || (x, y) == (b, a)
            });
            let ok = p.fixed.iter().enumerate().all(|(a, l)| l.iter().all(|&b| b == NONE || held(a as u32, b)));
            let total = cost + p.d(tour[p.n - 1], tour[0]);
            if ok && best.as_ref().is_none_or(|b| total < b.0) {
                *best = Some((total, tour.clone()));
            }
            return;
        }
        for c in 0..p.n as u32 {
            if !tour.contains(&c) {
                let step = p.d(tour[tour.len() - 1], c);
                tour.push(c);
                extend(p, tour, cost + step, best);
                tour.pop();
            }
        }
    }
    let mut best = None;
    extend(p, &mut vec![0], 0, &mut best);
    best.map(|b| b.1)
}

/// Nearest addition from city 0: the city nearest to the tour goes behind its neighbour in it. Returns the tour and the sum of these
/// least distances. No tour is shorter than the sum, and this one is at most twice as long as the shortest, up to the error
/// of rounded distances in the triangle inequality (`TourInsertion.lean`).
pub(crate) fn addition(n: usize, d: impl Fn(u32, u32) -> i64) -> (Vec<u32>, i64) {
    let mut next: Vec<u32> = vec![0; n];
    // Cities outside with their least distance to the tour and the city that has it.
    let mut out: Vec<(i64, u32, u32)> = (1..n as u32).map(|c| (d(0, c), c, 0)).collect();
    let mut sum = 0;
    while let Some(k) = (0..out.len()).min_by_key(|&k| out[k].0) {
        let (least, c, at) = out.swap_remove(k);
        sum += least;
        next[c as usize] = std::mem::replace(&mut next[at as usize], c);
        for o in &mut out {
            let e = d(c, o.1);
            if e < o.0 {
                (o.0, o.2) = (e, c);
            }
        }
    }
    let mut tour = vec![0u32];
    while tour.len() < n {
        tour.push(next[tour[tour.len() - 1] as usize]);
    }
    (tour, sum)
}

pub fn run(data: &[u8], context: &Context) -> Result<Outcome, String> {
    let method = context.method.as_deref().unwrap_or(METHODS[0]);
    let p = parse(data)?;
    let mut trace = Trace::default();
    let mut proof = None;
    let mut grown: Option<tree::Tree> = None;
    let mut work = None;
    let mut stats = json!({});
    let tour = if p.n <= 8 {
        enumerate(&p).ok_or("The fixed edges allow no tour")?
    } else {
        let mut near = neighbours::Near::new(&p, if p.n <= 20_000 { 10 } else { 8 });
        let start = neighbours::greedy(&p, &near, None)?;
        // A tour with a proved ratio stands behind the search. It ignores fixed edges, and it takes quadratic time.
        let safe = (p.n <= SAFE_LIMIT && p.fixed.is_empty()).then(|| addition(p.n, |a, b| p.d(a, b)));
        let clock = &context.clock;
        trace.push(clock.elapsed(), p.length(&start));
        let mut rng = Rng::new(context.seed);
        let mut search = search::Search::new(&p, start, if method == "or-opt" { 3 } else { 5 });
        search.descend(&near, clock);
        trace.push(clock.elapsed(), search.length);
        let cuts = method == "eax" && p.n <= BOUND_LIMIT;
        if p.n <= BOUND_LIMIT && !clock.over() {
            let ascent = bound::ascend(&p, &near, search.length, &clock.slice(if cuts { 0.06 } else { 0.12 }));
            near.reorder(&p, &ascent.pi, ascent.scale);
            proof = Some(ascent);
        }
        let mut proved = proof.as_ref().map_or(i64::MIN, |a| a.bound);
        if method == "eax" {
            let mut log = eax::Log::default();
            if let (true, Some(a)) = (cuts, &proof) {
                // A population without a better tour rarely leaves anything to find, and the cuts need a good one.
                let opened = clock.elapsed();
                eax::run(&p, &near, &mut search, proved, clock, &clock.slice(0.6), true, &mut rng, &mut trace, &mut log);
                if proved < search.length && !clock.over() {
                    let start = clock.elapsed();
                    // The search keeps time for one more population, which takes longer than those before.
                    let rest = (1.5 * (start - opened) / clock.left().max(1e-9)).clamp(0.2, 0.6);
                    let tree = tree::grow(&p, &near, &a.pi, a.scale, &search.tour, &clock.slice(1.0 - rest));
                    if p.length(&tree.tour) < search.length {
                        search.tour.clone_from(&tree.tour);
                        search.adopt();
                        trace.push(clock.elapsed(), search.length);
                    }
                    work = Some((tree.root, tree.size(), tree.rounds, clock.elapsed() - start));
                    if tree.bound > proved {
                        proved = tree.bound;
                        grown = Some(tree);
                    }
                }
            }
            eax::run(&p, &near, &mut search, proved, clock, clock, false, &mut rng, &mut trace, &mut log);
            stats = log.stats();
            if let Some((root, nodes, rounds, seconds)) = work {
                stats["bound"] = json!({"root": root, "nodes": nodes, "rounds": rounds, "seconds": seconds});
            }
        } else {
            let kicks = search.iterate(&near, clock, proved, u64::MAX, &mut rng, &mut trace);
            stats = json!({"kicks": kicks});
        }
        match safe {
            Some((tour, least)) => {
                // Up to this much the triangle inequality can fail. It is unknown for a matrix and for GEO.
                let defect = match p.metric {
                    Metric::Euclid => Some(1),
                    Metric::Ceil | Metric::Att => Some(0),
                    _ => None,
                };
                let length = p.length(&tour);
                if let Some(d) = defect {
                    stats["guarantee"] = json!({"factor": 2, "extra": d * (p.n as i64 - 1), "first": length, "lower": least});
                }
                if length < search.length { tour } else { search.tour }
            }
            None => search.tour,
        }
    };
    let length = p.length(&tour);
    trace.push(context.clock.elapsed().max(trace.0.last().map_or(0.0, |l| l.0 + 0.02)), length);
    let mut outcome = Outcome {
        method: method.into(),
        objective: Some(length as f64),
        solution: tour.iter().map(|&c| p.city[c as usize] + 1).collect::<Vec<_>>().into(),
        trace: trace.0,
        stats,
        ..Outcome::default()
    };
    if let Some(a) = proof {
        let mut pi = vec![0i64; p.n];
        for (i, &c) in p.city.iter().enumerate() {
            pi[c as usize] = a.pi[i];
        }
        outcome.bound = Some(a.bound as f64);
        outcome.evidence = json!({"scale": a.scale, "special": p.city[a.special as usize] + 1, "pi": Value::from(pi)});
    }
    if let Some(t) = grown {
        outcome.bound = Some(t.bound as f64);
        outcome.evidence = t.evidence(&p);
    }
    Ok(outcome)
}

#[cfg(test)]
mod tests;

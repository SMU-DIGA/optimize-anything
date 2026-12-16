//! Integer search and replay for the optional binary packing path.
//! The embedded Python verifier supplies *original* data and the recipe.
//! Neither an index, its summaries, nor a traversal result is accepted as input.
use serde::{Deserialize, Serialize};
use std::io::Read;

const ROWS: usize = 12;
const SCALE: i64 = 1_000_000;
const MAX_DATA: i32 = 1_000_000_000;
const MAX_VISITS: u64 = 8_000_000;
const MAX_NODES: u64 = 220_000_000;
type Loads = [i32; ROWS];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    profit: Vec<i32>,
    columns: Vec<Vec<i32>>,
    capacity: Vec<i32>,
    weights: Vec<i32>,
    prices: Vec<Vec<i32>>,
    width: usize,
    target: i64,
    slack: bool,
}

#[derive(Clone, Copy, Default)]
struct Point {
    load: Loads,
    loss: i64,
    gain: i64,
    bits: u128,
}

#[derive(Clone, Copy, Default)]
struct Batch {
    lo: Loads,
    hi: Loads,
    min_loss: i64,
    max_gain: i64,
    start: usize,
    len: usize,
    right: usize,
}

#[derive(Serialize, Default)]
struct Report {
    visits: u64,
    nodes: u64,
    singles: u64,
    filtered: u64,
    point: Option<Vec<u8>>,
    target: i64,
}

struct Scan {
    weights: Loads,
    planes: Vec<(Loads, i64)>,
    core: Vec<Point>,
    tree: Vec<Batch>,
    flips: Vec<Point>,
    slack: bool,
    best: Option<u128>,
    report: Report,
}

fn dot(x: &Loads, y: &Loads) -> i64 {
    (0..ROWS).map(|i| i64::from(x[i]) * i64::from(y[i])).sum()
}

impl Scan {
    // The layout affects work only. Both children exactly partition the slice.
    // The first child immediately follows its parent in preorder.
    fn build(&mut self, start: usize, len: usize) -> usize {
        let slice = &mut self.core[start..start + len];
        let index = self.tree.len();
        let mut b = Batch {
            lo: [i32::MAX; ROWS],
            min_loss: i64::MAX,
            start,
            len,
            ..Default::default()
        };
        let mut low = i64::MAX;
        for a in slice.iter() {
            for k in 0..ROWS {
                b.lo[k] = b.lo[k].min(a.load[k]);
                b.hi[k] = b.hi[k].max(a.load[k]);
            }
            b.min_loss = b.min_loss.min(a.loss);
            b.max_gain = b.max_gain.max(a.gain);
            low = low.min(a.gain);
        }
        self.tree.push(b);
        if len > 8 {
            let spread = |i: usize| i64::from(b.hi[i] - b.lo[i]) * i64::from(self.weights[i]);
            let axis = (0..ROWS).max_by_key(|&i| spread(i)).unwrap();
            if (b.max_gain - low) * SCALE / 4 > spread(axis) {
                slice.select_nth_unstable_by_key(len / 2, |a| a.gain);
            } else {
                slice.select_nth_unstable_by_key(len / 2, |a| a.load[axis]);
            }
            self.build(start, len / 2);
            self.tree[index].right = self.build(start + len / 2, len - len / 2);
        }
        index
    }

    fn query(&mut self, node: usize, tail: &Point) -> Result<(), &'static str> {
        self.report.nodes += 1;
        if self.report.nodes > MAX_NODES {
            return Err("Batch box limit");
        }
        let b = &self.tree[node];
        if b.min_loss > tail.loss || b.max_gain + tail.gain < self.report.target {
            return Ok(());
        }
        let mut impossible = false;
        for i in 0..ROWS {
            impossible |= tail.load[i] < b.lo[i];
        }
        if impossible {
            return Ok(());
        }
        if self.slack {
            // Every feasible member leaves at least this much slack in each
            // row. Even the sum of separate lower bounds may exhaust the
            // budget. Equality MUST survive, since the target is inclusive.
            let mut loss = b.min_loss;
            for i in 0..ROWS {
                loss += i64::from(self.weights[i]) * i64::from((tail.load[i] - b.hi[i]).max(0));
            }
            if loss > tail.loss {
                return Ok(());
            }
        }
        let right = b.right;
        if right != 0 {
            self.query(node + 1, tail)?;
            self.query(right, tail)?;
        } else {
            self.report.singles += b.len as u64;
            for a in &self.core[b.start..b.start + b.len] {
                let profit = a.gain + tail.gain;
                let mut ok = profit >= self.report.target;
                for k in 0..ROWS {
                    ok &= a.load[k] <= tail.load[k];
                }
                if ok {
                    self.best = Some(a.bits | tail.bits);
                    self.report.target = profit + 1;
                }
            }
        }
        Ok(())
    }

    // tail.load is residual capacity, tail.loss the remaining budget
    // at the original target. Raising the search target only makes this
    // budget conservative. Replay always starts again at the claimed target.
    fn search(&mut self, next: usize, tail: Point) -> Result<(), &'static str> {
        self.report.visits += 1;
        if self.report.visits > MAX_VISITS {
            return Err("Batch traversal limit");
        }
        let need = SCALE * (self.report.target - tail.gain);
        if self
            .planes
            .iter()
            .any(|(y, free)| dot(y, &tail.load) + free < need)
        {
            self.report.filtered += 1;
        } else {
            self.query(0, &tail)?;
        }
        // A rejected fixed tail says nothing about its supersets of flips.
        for j in next..self.flips.len() {
            let a = self.flips[j];
            if a.loss > tail.loss {
                break;
            }
            let mut child = tail;
            for k in 0..ROWS {
                child.load[k] -= a.load[k];
            }
            child.loss -= a.loss;
            child.gain += a.gain;
            child.bits ^= a.bits;
            self.search(j + 1, child)?;
        }
        Ok(())
    }
}

fn vector(raw: &[i32], m: usize) -> Result<Loads, &'static str> {
    if raw.len() != m || raw.iter().any(|&v| !(0..=MAX_DATA).contains(&v)) {
        return Err("Invalid batch vector");
    }
    let mut v = [0; ROWS];
    v[..m].copy_from_slice(raw);
    Ok(v)
}

fn run(data: Input) -> Result<Report, &'static str> {
    let n = data.profit.len();
    let m = data.capacity.len();
    if !(1..=128).contains(&n)
        || !(1..=ROWS).contains(&m)
        || data.columns.len() != n
        || !(1..=19.min(n)).contains(&data.width)
        || !(1..=128_000_000_001).contains(&data.target)
        || data.profit.iter().any(|&v| !(0..=MAX_DATA).contains(&v))
        || data.prices.len() > 24
    {
        return Err("Invalid batch input");
    }
    let cap = vector(&data.capacity, m)?;
    let mut total = [0_i32; ROWS];
    let mut items = Vec::with_capacity(n);
    for (j, column) in data.columns.iter().enumerate() {
        let load = vector(column, m)?;
        for k in 0..ROWS {
            total[k] = total[k].checked_add(load[k]).ok_or("Batch load overflow")?;
        }
        items.push((
            0,
            Point {
                load,
                gain: i64::from(data.profit[j]),
                loss: 0,
                bits: 1 << j,
            },
        ));
    }
    // A load or difference fits i32 because each column occurs only once.
    // Bound all price products plus all scaled profit and target terms in
    // i128 before entering the i64 kernel, including on adversarial inputs.
    let price = |row: &[i32]| {
        let y = vector(row, m)?;
        let bound = (0..m)
            .map(|i| i128::from(y[i]) * (i128::from(cap[i]) + i128::from(total[i])))
            .sum::<i128>();
        if bound + 2 * 128_000_000_001_i128 * i128::from(SCALE) > i128::from(i64::MAX) {
            return Err("Batch price overflow");
        }
        Ok(y)
    };
    let weights = price(&data.weights)?;
    let mut budget = dot(&weights, &cap) - SCALE * data.target;
    for (r, a) in &mut items {
        *r = SCALE * a.gain - dot(&weights, &a.load);
        budget += (*r).max(0);
        a.loss = r.abs();
    }
    items.sort_by_key(|a| a.1.loss);
    let mut planes = Vec::new();
    for row in &data.prices {
        let y = price(row)?;
        let free = items[..data.width]
            .iter()
            .map(|(_, a)| (SCALE * a.gain - dot(&y, &a.load)).max(0))
            .sum();
        planes.push((y, free));
    }
    let report = Report {
        target: data.target,
        ..Default::default()
    };
    if budget < 0 {
        return Ok(report);
    }
    let size = 1 << data.width;
    let mut core = Vec::with_capacity(size);
    core.push(Point::default());
    let mut flips = Vec::new();
    let mut root = Point {
        load: cap,
        loss: budget,
        ..Default::default()
    };
    for (i, (r, a)) in items.into_iter().enumerate() {
        if i < data.width {
            for j in 0..core.len() {
                let mut included = core[j];
                included.loss += (-r).max(0);
                core[j].loss += r.max(0);
                for k in 0..ROWS {
                    included.load[k] += a.load[k];
                }
                included.gain += a.gain;
                included.bits |= a.bits;
                core.push(included);
            }
        } else if r > 0 {
            root.bits |= a.bits;
            root.gain += a.gain;
            for k in 0..ROWS {
                root.load[k] -= a.load[k];
            }
            flips.push(Point {
                gain: -a.gain,
                load: a.load.map(|v| -v),
                ..a
            });
        } else {
            flips.push(a);
        }
    }
    let mut scan = Scan {
        weights,
        core,
        tree: Vec::with_capacity(size / 4),
        flips,
        planes,
        slack: data.slack,
        best: None,
        report,
    };
    scan.build(0, size);
    scan.search(0, root)?;
    scan.report.point = scan
        .best
        .map(|mask| (0..n).map(|i| ((mask >> i) & 1) as u8).collect());
    Ok(scan.report)
}

pub fn entry() {
    if std::env::args_os().nth(1).as_deref() != Some(std::ffi::OsStr::new("__oa_batch55")) {
        return optimize_cli::run_cli();
    }
    let mut bytes = Vec::new();
    let result = std::io::stdin()
        .take(65537)
        .read_to_end(&mut bytes)
        .ok()
        .filter(|&n| n <= 65536)
        .and_then(|_| serde_json::from_slice(&bytes).ok())
        .ok_or("Invalid batch request")
        .and_then(run);
    match result {
        Ok(report) => println!("{}", serde_json::to_string(&report).unwrap()),
        Err(reason) => {
            eprintln!("{reason}");
            std::process::exit(1);
        }
    }
}

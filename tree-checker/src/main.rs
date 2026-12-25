//! `tree-checker MODEL PROOF` replays a priced search tree and prints `accepted` or the reason why not.
//!
//! Second implementation of `tools/tracks/check/tree.py`, where the rules and both formats are described.
//! The model has 64-bit numbers. Scales, targets, prices and sums have 128 bits, and what does not fit is refused.
#![forbid(unsafe_code)]
use std::process::ExitCode;

type Result<T> = std::result::Result<T, String>;
type Side = [Option<i64>; 2];

struct Column {
    cost: i64,
    whole: bool,
    rows: Vec<(u32, i64)>,
}

struct Model {
    columns: Vec<Column>,
    sides: Vec<Side>,
    boxes: Vec<Side>,
    /// Rows of the model. The forms follow.
    rows: usize,
    /// Rows in which only integral columns occur.
    integral: Vec<bool>,
    scale: i128,
    target: i128,
    lemmas: Vec<Lemma>,
}

/// A lower side of a form, proved like the bound of the cost.
struct Lemma {
    form: usize,
    scale: i128,
    target: i128,
    bytes: usize,
}

/// A part of the model: open columns with their boxes, the sides without the settled columns, and their cost.
#[derive(Clone)]
struct Node {
    open: Vec<(u32, Option<i64>, Option<i64>)>,
    /// Columns that are settled, if `open` lists only those that matter. See `Model::wake`.
    gone: Option<Vec<u32>>,
    sides: Vec<Side>,
    paid: i128,
    prices: Vec<i128>,
}

struct Steps<'a>(std::slice::Iter<'a, u8>);

impl Steps<'_> {
    fn long(&mut self) -> Result<u128> {
        let mut out = 0u128;
        for shift in (0..133).step_by(7) {
            let b = *self.0.next().ok_or("the proof ends early")?;
            let part = u128::from(b & 127);
            if shift == 126 && part > 3 {
                break;
            }
            out |= part << shift;
            if b < 128 {
                return Ok(out);
            }
        }
        Err("a number in the proof is too long".into())
    }

    fn natural(&mut self) -> Result<u64> {
        u64::try_from(self.long()?).map_err(|_| "a number in the proof is too long".into())
    }

    fn integer(&mut self) -> Result<i128> {
        let v = self.long()?;
        Ok((v >> 1) as i128 ^ -((v & 1) as i128))
    }
}

fn leave(gone: &mut Option<Vec<u32>>, j: u32) {
    if let Some(gone) = gone {
        let at = gone.partition_point(|&g| g < j);
        gone.insert(at, j);
    }
}

/// Product with a number of the model. Most factors are short, and then nothing can overflow.
fn times(a: i128, b: i64) -> Result<i128> {
    match i64::try_from(a) {
        Ok(a) => Ok(i128::from(a) * i128::from(b)),
        Err(_) => a.checked_mul(i128::from(b)).ok_or_else(|| "a product is too large".into()),
    }
}

fn plus(a: i128, b: i128) -> Result<i128> {
    a.checked_add(b).ok_or_else(|| "a sum is too large".into())
}

fn minus(a: i128, b: i128) -> Result<i128> {
    a.checked_sub(b).ok_or_else(|| "a sum is too large".into())
}

fn narrow(v: i128) -> Result<i64> {
    i64::try_from(v).map_err(|_| "a number does not fit into 64 bits".into())
}

impl Model {
    fn settle(&self, node: &mut Node, j: u32, v: i64) -> Result<()> {
        if v != 0 {
            let c = &self.columns[j as usize];
            node.paid = plus(node.paid, i128::from(c.cost) * i128::from(v))?;
            for &(i, a) in &c.rows {
                for end in node.sides[i as usize].iter_mut().flatten() {
                    *end = narrow(i128::from(*end) - i128::from(a) * i128::from(v))?;
                }
            }
        }
        Ok(())
    }

    /// Bound of the node under its prices, and the reduced costs of its open columns.
    fn price(&self, node: &Node, reduced: &mut Vec<i128>) -> Result<i128> {
        let mut bound = self.scale.checked_mul(node.paid).ok_or("the cost is too large")?;
        for (&y, side) in node.prices.iter().zip(&node.sides) {
            if y != 0 {
                let end = side[usize::from(y < 0)].ok_or("a price on a side that does not exist")?;
                bound = plus(bound, times(y, end)?)?;
            }
        }
        reduced.clear();
        for &(j, low, high) in &node.open {
            let c = &self.columns[j as usize];
            let mut r = times(self.scale, c.cost)?;
            for &(i, a) in &c.rows {
                r = minus(r, times(node.prices[i as usize], a)?)?;
            }
            if r != 0 {
                let end = if r > 0 { low } else { high }.ok_or("a reduced cost on an open side")?;
                bound = plus(bound, times(r, end)?)?;
            }
            reduced.push(r);
        }
        Ok(bound)
    }

    /// Drops values whose reduced cost alone closes the gap, and settles columns with one value.
    fn tighten(&self, node: &mut Node, reduced: &[i128], gap: i128) -> Result<()> {
        let open = std::mem::take(&mut node.open);
        let mut kept = Vec::with_capacity(open.len());
        for ((j, mut low, mut high), &r) in open.into_iter().zip(reduced) {
            if self.columns[j as usize].whole && r != 0 {
                let room = (gap - 1) / r.checked_abs().ok_or("a reduced cost is too large")?;
                let wide = match (low, high) {
                    (Some(a), Some(b)) => i128::from(b) - i128::from(a) > room,
                    _ => true,
                };
                if wide && r > 0 {
                    high = Some(narrow(i128::from(low.ok_or("no low end")?) + room)?);
                } else if wide {
                    low = Some(narrow(i128::from(high.ok_or("no high end")?) - room)?);
                }
            }
            match (low, high) {
                (Some(a), Some(b)) if a == b => {
                    leave(&mut node.gone, j);
                    self.settle(node, j, a)?;
                }
                _ => kept.push((j, low, high)),
            }
        }
        node.open = kept;
        Ok(())
    }

    /// Replays the lemmas and the tree.
    fn check(&mut self, mut proof: &[u8]) -> Result<u64> {
        let mut priced = 0;
        let costs: Vec<i64> = self.columns.iter().map(|c| c.cost).collect();
        let last = (self.scale, self.target);
        let mut rows = vec![Vec::new(); self.sides.len()];
        for (j, c) in self.columns.iter().enumerate() {
            for &(i, a) in &c.rows {
                rows[i as usize].push((j, a));
            }
        }
        // A column with a single value is settled by the first price, whatever its row.
        let short = self.boxes.iter().all(|b| b[0] != b[1]);
        for lemma in std::mem::take(&mut self.lemmas) {
            let f = lemma.form.checked_add(self.rows).filter(|&f| f < self.sides.len()).ok_or("a lemma about a form that does not exist")?;
            if lemma.scale <= 0 || lemma.scale != 1 && !self.integral[f] {
                return Err("a lemma has a wrong scale".into());
            }
            self.columns.iter_mut().for_each(|c| c.cost = 0);
            for &(j, a) in &rows[f] {
                let c = &mut self.columns[j].cost;
                *c = c.checked_add(a).ok_or("a coefficient is too large")?;
            }
            (self.scale, self.target) = (lemma.scale, lemma.target);
            let (own, rest) = proof.split_at_checked(lemma.bytes).ok_or("the proof ends early")?;
            proof = rest;
            priced += self.replay(own, short.then_some((&rows, f)))?;
            let side = narrow(lemma.target.div_euclid(lemma.scale) + i128::from(lemma.target.rem_euclid(lemma.scale) > 0))?;
            let low = &mut self.sides[f][0];
            *low = Some(low.map_or(side, |v| v.max(side)));
        }
        for (c, cost) in self.columns.iter_mut().zip(costs) {
            c.cost = cost;
        }
        (self.scale, self.target) = last;
        Ok(priced + self.replay(proof, None)?)
    }

    /// Lists the columns of a row, which now has a price. A lemma has many columns without cost
    /// or price. They change nothing, so its nodes leave them out, and only count them for places.
    fn wake(&self, node: &mut Node, row: &[(usize, i64)]) {
        let Some(gone) = &node.gone else { return };
        for &(j, _) in row {
            let j = j as u32;
            if let Err(at) = node.open.binary_search_by_key(&j, |e| e.0) {
                if gone.binary_search(&j).is_err() {
                    let b = self.boxes[j as usize];
                    node.open.insert(at, (j, b[0], b[1]));
                }
            }
        }
    }

    /// Index in `open` of the open column at a place.
    fn find(&self, node: &mut Node, place: usize) -> Result<usize> {
        let missing = "a split on a column that is not open";
        let Some(gone) = &node.gone else {
            return if place < node.open.len() { Ok(place) } else { Err(missing.into()) };
        };
        let mut j = u32::try_from(place).map_err(|_| missing)?;
        for &g in gone {
            if g > j {
                break;
            }
            j = j.checked_add(1).ok_or(missing)?;
        }
        if j as usize >= self.columns.len() {
            return Err(missing.into());
        }
        self.wake(node, &[(j as usize, 0)]);
        node.open.binary_search_by_key(&j, |e| e.0).map_err(|_| missing.into())
    }

    /// With the rows of the model as `lemma`, columns join only when their row gets a price.
    fn replay(&self, proof: &[u8], lemma: Option<(&[Vec<(usize, i64)>], usize)>) -> Result<u64> {
        let mut steps = Steps(proof.iter());
        let mut root = Node { open: Vec::new(), gone: None, sides: self.sides.clone(), paid: 0, prices: vec![0; self.sides.len()] };
        if let Some((rows, own)) = lemma {
            root.gone = Some(Vec::new());
            self.wake(&mut root, &rows[own]);
        } else {
            root.open = (0u32..).zip(&self.boxes).map(|(j, b)| (j, b[0], b[1])).collect();
        }
        let mut waiting = vec![root];
        let (mut priced, mut reduced) = (0, Vec::new());
        while let Some(mut node) = waiting.pop() {
            loop {
                let code = steps.natural()?;
                if code < 2 {
                    let add = |y: &mut i128, d: i128| y.checked_add(d).map(|v| *y = v).ok_or("a price is too large");
                    if code == 0 {
                        for y in &mut node.prices {
                            add(y, steps.integer()?)?;
                        }
                    } else {
                        let mut next = 0;
                        for _ in 0..steps.natural()? {
                            next = steps.natural()?.checked_add(next).ok_or("a gap is too large")?;
                            let y = usize::try_from(next).ok().and_then(|i| node.prices.get_mut(i));
                            add(y.ok_or("a price for a row that does not exist")?, steps.integer()?)?;
                            next += 1;
                        }
                    }
                    priced += 1;
                    if let Some((rows, _)) = lemma {
                        for i in (0..node.prices.len()).filter(|&i| node.prices[i] != 0).collect::<Vec<_>>() {
                            self.wake(&mut node, &rows[i]);
                        }
                    }
                    let gap = minus(self.target, self.price(&node, &mut reduced)?)?;
                    if gap <= 0 {
                        break;
                    }
                    self.tighten(&mut node, &reduced, gap)?;
                } else if code == 2 {
                    let f = usize::try_from(steps.natural()?).ok().and_then(|f| f.checked_add(self.rows));
                    let f = f.filter(|&f| f < self.sides.len()).ok_or("a split on a form that does not exist")?;
                    if !self.integral[f] {
                        return Err("a split on a form with a column that is not integral".into());
                    }
                    let k = narrow(steps.integer()?)?;
                    let mut above = node.clone();
                    let next = k.checked_add(1).ok_or("a split is too large")?;
                    above.sides[f][0] = Some(above.sides[f][0].map_or(next, |v| v.max(next)));
                    node.sides[f][1] = Some(node.sides[f][1].map_or(k, |v| v.min(k)));
                    waiting.push(above);
                } else {
                    let place = usize::try_from((code - 3) / 2).map_err(|_| "a place is too large")?;
                    let place = self.find(&mut node, place)?;
                    let (j, low, high) = node.open[place];
                    let (Some(low), Some(high), true) = (low, high, self.columns[j as usize].whole) else {
                        return Err("a split needs an integer column with a finite box".into());
                    };
                    let wide = i128::from(high) - i128::from(low) > 1;
                    let k = narrow(i128::from(low) + if wide { i128::from(steps.natural()?) } else { 0 })?;
                    if k >= high {
                        return Err("a split without an upper part".into());
                    }
                    let mut other = node.clone();
                    let (below, above) = if code % 2 == 0 { (&mut other, &mut node) } else { (&mut node, &mut other) };
                    for (part, a, b) in [(below, low, k), (above, k + 1, high)] {
                        if a == b {
                            part.open.remove(place);
                            leave(&mut part.gone, j);
                            self.settle(part, j, a)?;
                        } else {
                            part.open[place] = (j, Some(a), Some(b));
                        }
                    }
                    waiting.push(other);
                }
            }
        }
        if steps.0.next().is_some() {
            return Err("the proof goes on after its end".into());
        }
        Ok(priced)
    }
}

fn read(text: &str) -> Result<Model> {
    fn number<T: std::str::FromStr>(word: Option<&str>) -> Result<T> {
        word.and_then(|w| w.parse().ok()).ok_or_else(|| "a number of the model is missing or too large".into())
    }
    fn end(word: Option<&str>) -> Result<Option<i64>> {
        if word == Some("-") { Ok(None) } else { number(word).map(Some) }
    }
    let mut lines = text.lines();
    let mut head = lines.next().ok_or("the model is empty")?.split(' ');
    let (n, m, rows): (usize, usize, usize) = (number(head.next())?, number(head.next())?, number(head.next())?);
    let (scale, target) = (number(head.next())?, number(head.next())?);
    if scale <= 0 || rows > m {
        return Err("the scale or the number of rows is wrong".into());
    }
    let mut model = Model { columns: Vec::new(), sides: Vec::new(), boxes: Vec::new(), rows, integral: vec![true; m], scale, target, lemmas: Vec::new() };
    for _ in 0..m {
        let mut words = lines.next().ok_or("a row is missing")?.split(' ');
        model.sides.push([end(words.next())?, end(words.next())?]);
    }
    for _ in 0..n {
        let mut words = lines.next().ok_or("a column is missing")?.split(' ');
        let cost = number(words.next())?;
        let whole = number::<u8>(words.next())? == 1;
        model.boxes.push([end(words.next())?, end(words.next())?]);
        let mut column = Column { cost, whole, rows: Vec::new() };
        while let Some(i) = words.next() {
            let i: u32 = number(Some(i))?;
            if i as usize >= m {
                return Err("an entry in a row that does not exist".into());
            }
            column.rows.push((i, number(words.next())?));
        }
        model.columns.push(column);
    }
    for c in model.columns.iter().filter(|c| !c.whole) {
        for e in &c.rows {
            model.integral[e.0 as usize] = false;
        }
    }
    for line in lines {
        let mut words = line.split(' ');
        let (form, scale, target, bytes) = (number(words.next())?, number(words.next())?, number(words.next())?, number(words.next())?);
        model.lemmas.push(Lemma { form, scale, target, bytes });
    }
    Ok(model)
}

fn main() -> ExitCode {
    let paths: Vec<String> = std::env::args().skip(1).collect();
    let run = || -> Result<u64> {
        let [model, proof] = &paths[..] else { return Err("usage: tree-checker MODEL PROOF".into()) };
        let text = std::fs::read_to_string(model).map_err(|e| e.to_string())?;
        let proof = std::fs::read(proof).map_err(|e| e.to_string())?;
        read(&text)?.check(&proof)
    };
    match run() {
        Ok(count) => {
            println!("accepted {count} price steps");
            ExitCode::SUCCESS
        }
        Err(reason) => {
            eprintln!("refused: {reason}");
            ExitCode::FAILURE
        }
    }
}

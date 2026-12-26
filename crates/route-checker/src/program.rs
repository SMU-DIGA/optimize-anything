//! Plans and bounds for linear programs with integer columns, checked in exact fractions from the text of an MPS file.
//!
//! A plan is one value per column. Bounds and integrality have no tolerance, and rows may be missed by `TOLERANCE`
//! relative to their side, which is reported. A bound comes from one price per row: by weak duality no prices whatever
//! give a bound above the optimum. A row of `INDICATORS` counts only while its 0-1 column has the given value, and a
//! model with such rows gets no bound. A priced tree proves more than one set of prices: the model is turned into
//! whole numbers here, and `tree-checker` replays the tree. The rules are those of `tools/tracks/check/mip.py`, and the tests compare both.
use num_rational::BigRational;
use serde_json::Value;
use std::collections::{HashMap, HashSet};

type Q = BigRational;
type Side = Option<Q>;

/// The most entries for which the prices are worth their time.
const MOST: usize = 1_000_000;
const DIGITS: usize = 36;

/// `m * 10^e`, so that large files stay small in memory.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Decimal {
    m: i128,
    e: i32,
}

fn whole(v: i128) -> Q {
    Q::from_integer(v.into())
}

fn zero() -> Q {
    whole(0)
}

impl Decimal {
    fn read(text: &str) -> Result<Self, String> {
        let bad = || format!("Invalid number {}", text.chars().take(40).collect::<String>());
        let (body, power) = text.split_once(['e', 'E', 'd', 'D']).unwrap_or((text, "0"));
        let (sign, body) = match body.as_bytes().first() {
            Some(b'-') => (-1, &body[1..]),
            Some(b'+') => (1, &body[1..]),
            _ => (1, body),
        };
        let (front, back) = body.split_once('.').unwrap_or((body, ""));
        let back = back.trim_end_matches('0');
        let digits = format!("{front}{back}");
        if front.len() + back.len() == 0 && !body.contains('0') || !digits.bytes().all(|b| b.is_ascii_digit()) {
            return Err(bad());
        }
        let short = digits.trim_start_matches('0');
        let power: i32 = power.parse().map_err(|_| bad())?;
        if short.len() > DIGITS || power.abs() > 400 {
            return Err(bad());
        }
        let m = if short.is_empty() { 0 } else { short.parse::<i128>().map_err(|_| bad())? };
        Ok(Self { m: sign * m, e: power - back.len() as i32 })
    }

    /// The factors of ten that are missing for a whole number.
    fn places(self) -> i32 {
        let mut v = self;
        while v.m != 0 && v.m % 10 == 0 {
            (v.m, v.e) = (v.m / 10, v.e + 1);
        }
        if v.m == 0 { 0 } else { (-v.e).max(0) }
    }

    /// `self * 10^by`, which has to be whole.
    fn shifted(self, by: i32) -> Option<i64> {
        let e = self.e + by;
        let ten = 10i128.checked_pow(e.unsigned_abs());
        let v = match ten {
            _ if self.m == 0 => 0,
            Some(ten) if e < 0 => (self.m % ten == 0).then(|| self.m / ten)?,
            ten => self.m.checked_mul(ten?)?,
        };
        i64::try_from(v).ok()
    }

    fn exact(self) -> Q {
        let ten = whole(10).pow(self.e);
        whole(self.m) * ten
    }
}

/// A JSON number stands for the decimal that is printed, a string for a decimal or a fraction such as `3/7`.
fn number(v: &Value) -> Result<Q, String> {
    let text = match v {
        Value::Number(n) => n.to_string(),
        Value::String(s) if s.len() <= 400 => s.clone(),
        _ => return Err("Expected a number".into()),
    };
    match text.split_once('/') {
        None => Ok(Decimal::read(&text)?.exact()),
        Some((a, b)) => {
            let below: i128 = b.parse().map_err(|_| "Invalid fraction")?;
            let above: i128 = a.parse().map_err(|_| "Invalid fraction")?;
            if below <= 0 { Err("Invalid fraction".into()) } else { Ok(Q::new(above.into(), below.into())) }
        }
    }
}

struct Row {
    entries: Vec<(u32, Decimal)>,
    sides: [Side; 2],
    /// The row counts only while this 0-1 column has this value.
    only: Option<(usize, bool)>,
}

pub struct Program {
    pub columns: Vec<String>,
    cost: Vec<Q>,
    offset: Q,
    integer: Vec<bool>,
    boxes: Vec<[Side; 2]>,
    rows: Vec<Row>,
}

#[derive(Clone, Debug)]
pub struct Checked {
    pub objective: Q,
    /// The most by which a row is missed. Zero for an exactly feasible plan.
    pub violation: Q,
    /// No plan costs less.
    pub bound: Option<Q>,
}

/// Fields of a line in the old format with fixed places, whose names may hold blanks.
fn places(line: &str) -> Vec<&str> {
    [(1, 3), (4, 12), (14, 22), (24, 36), (39, 47), (49, 61)]
        .iter()
        .filter_map(|&(a, b)| line.get(a..b.min(line.len())).map(str::trim))
        .filter(|w| !w.is_empty())
        .collect()
}

impl Program {
    pub fn read(raw: &[u8]) -> Result<Self, String> {
        let text = std::str::from_utf8(raw).map_err(|_| "The model is not UTF-8")?;
        Self::parse(text, false).or_else(|e| Self::parse(text, true).map_err(|_| e))
    }

    fn parse(text: &str, fixed: bool) -> Result<Self, String> {
        let mut p = Self { columns: Vec::new(), cost: Vec::new(), offset: zero(), integer: Vec::new(), boxes: Vec::new(), rows: Vec::new() };
        let mut kinds: Vec<char> = Vec::new();
        let (mut sides, mut ranges): (Vec<Q>, Vec<Side>) = (Vec::new(), Vec::new());
        let (mut row, mut column): (HashMap<&str, usize>, HashMap<&str, usize>) = Default::default();
        let mut free: HashSet<&str> = HashSet::new();
        let mut goal: Option<&str> = None;
        // Whether a bound was given for the lower and the upper end.
        let mut given: Vec<[bool; 2]> = Vec::new();
        let (mut section, mut waiting, mut marked, mut done) = ("", false, false, false);
        for (k, line) in text.lines().enumerate() {
            let fail = |what: &str| format!("Line {}: {what}", k + 1);
            if line.starts_with('*') {
                continue;
            }
            let inside = line.starts_with([' ', '\t']);
            let mut words: Vec<&str> = if fixed && line.starts_with(' ') { places(line) } else { line.split_whitespace().collect() };
            if let Some(end) = words.iter().position(|w| w.starts_with('$')) {
                words.truncate(end);
            }
            let Some(&first) = words.first() else { continue };
            if waiting {
                waiting = false;
                match section {
                    "OBJNAME" => goal = Some(first),
                    _ if first.to_ascii_uppercase().starts_with("MIN") => {}
                    _ => return Err(fail("only minimization is supported")),
                }
                continue;
            }
            if !inside {
                section = if first == "LAZYCONS" { "ROWS" } else { first };
                match (section, words.get(1)) {
                    ("NAME" | "ROWS" | "COLUMNS" | "RHS" | "RANGES" | "BOUNDS" | "INDICATORS", _) => {}
                    ("OBJSENSE" | "OBJNAME", None) => waiting = true,
                    ("OBJSENSE", Some(w)) if w.to_ascii_uppercase().starts_with("MIN") => {}
                    ("OBJNAME", Some(w)) => goal = Some(w),
                    ("ENDATA", _) => {
                        done = true;
                        break;
                    }
                    _ => return Err(fail("unsupported section")),
                }
                continue;
            }
            match section {
                "ROWS" => {
                    let [kind, name] = words[..] else { return Err(fail("invalid row")) };
                    match kind {
                        "N" => {
                            goal = goal.or(Some(name));
                            free.insert(name);
                        }
                        "E" | "L" | "G" => {
                            if row.insert(name, kinds.len()).is_some() {
                                return Err(fail("repeated row"));
                            }
                            kinds.push(kind.chars().next().unwrap_or('E'));
                            sides.push(zero());
                            ranges.push(None);
                            p.rows.push(Row { entries: Vec::new(), sides: [None, None], only: None });
                        }
                        _ => return Err(fail("invalid row type")),
                    }
                }
                "COLUMNS" => {
                    let bare = |w: &str| w.trim_matches(['\'', '"']).to_string();
                    if words.len() == 3 && bare(words[1]) == "MARKER" {
                        marked = bare(words[2]) == "INTORG";
                        continue;
                    }
                    if words.len() != 3 && words.len() != 5 {
                        return Err(fail("invalid column"));
                    }
                    if p.columns.last().is_none_or(|c| c != first) {
                        if column.insert(first, p.columns.len()).is_some() {
                            return Err(fail("column opened twice"));
                        }
                        p.columns.push(first.into());
                        p.cost.push(zero());
                        p.integer.push(marked);
                        p.boxes.push([Some(zero()), None]);
                        given.push([false; 2]);
                    }
                    let j = p.columns.len() - 1;
                    for pair in words[1..].chunks(2) {
                        let v = Decimal::read(pair[1]).map_err(|e| fail(&e))?;
                        if let Some(&i) = row.get(pair[0]) {
                            if p.rows[i].entries.last().is_some_and(|e| e.0 as usize == j) {
                                return Err(fail("repeated entry"));
                            }
                            if v.m != 0 {
                                p.rows[i].entries.push((j as u32, v));
                            }
                        } else if goal == Some(pair[0]) {
                            p.cost[j] = v.exact();
                        } else if !free.contains(pair[0]) {
                            return Err(fail("unknown row"));
                        }
                    }
                }
                "RHS" | "RANGES" => {
                    for pair in words[words.len() % 2..].chunks(2) {
                        let v = Decimal::read(pair[1]).map_err(|e| fail(&e))?.exact();
                        match (row.get(pair[0]), section == "RHS") {
                            (Some(&i), true) => sides[i] = v,
                            (Some(&i), false) => ranges[i] = Some(v),
                            (None, true) if goal == Some(pair[0]) => p.offset = -v,
                            (None, true) if free.contains(pair[0]) => {}
                            _ => return Err(fail("unknown row")),
                        }
                    }
                }
                "BOUNDS" => {
                    let valued = matches!(first, "UP" | "LO" | "UI" | "LI" | "FX");
                    if !valued && !matches!(first, "MI" | "PL" | "FR" | "BV") {
                        return Err(fail("unsupported bound"));
                    }
                    // Some writers put a number after a type that takes none. It has no meaning.
                    if !valued && words.len() == 4 && Decimal::read(words[3]).is_ok() {
                        words.pop();
                    }
                    let least = 2 + usize::from(valued);
                    if words.len() != least && words.len() != least + 1 {
                        return Err(fail("invalid bound"));
                    }
                    let name = words[words.len() - 1 - usize::from(valued)];
                    let &j = column.get(name).ok_or_else(|| fail("unknown column"))?;
                    let v = if valued { Decimal::read(words[words.len() - 1]).map_err(|e| fail(&e))?.exact() } else { zero() };
                    let (low, high) = match first {
                        "UP" | "UI" => (None, Some(Some(v))),
                        "LO" | "LI" => (Some(Some(v)), None),
                        "FX" => (Some(Some(v.clone())), Some(Some(v))),
                        "BV" => (Some(Some(zero())), Some(Some(whole(1)))),
                        "FR" => (Some(None), Some(None)),
                        "MI" => (Some(None), None),
                        _ => (None, Some(None)),
                    };
                    for (end, side) in [low, high].into_iter().enumerate() {
                        if let Some(side) = side {
                            p.boxes[j][end] = side;
                            given[j][end] = true;
                        }
                    }
                    p.integer[j] |= matches!(first, "LI" | "UI" | "BV");
                }
                "INDICATORS" => {
                    let ["IF", name, switch, value] = words[..] else { return Err(fail("invalid indicator")) };
                    let (&i, &j) = row.get(name).zip(column.get(switch)).ok_or_else(|| fail("unknown row or column"))?;
                    let v = Decimal::read(value).map_err(|e| fail(&e))?.exact();
                    if (v != zero() && v != whole(1)) || p.rows[i].only.replace((j, v != zero())).is_some() {
                        return Err(fail("invalid indicator"));
                    }
                }
                _ => return Err(fail("stray data")),
            }
        }
        if !done || p.columns.is_empty() {
            return Err("The model is incomplete".into());
        }
        for (j, given) in given.iter().enumerate() {
            // An integer column without any bound is binary.
            if p.integer[j] && *given == [false; 2] {
                p.boxes[j][1] = Some(whole(1));
            }
        }
        for (j, _) in p.rows.iter().filter_map(|r| r.only) {
            let [low, high] = &p.boxes[j];
            if !p.integer[j] || low.as_ref().is_none_or(|v| *v < zero()) || high.as_ref().is_none_or(|v| *v > whole(1)) {
                return Err(format!("The indicator {} is not a 0-1 column", p.columns[j]));
            }
        }
        for (i, kind) in kinds.iter().enumerate() {
            let side = &sides[i];
            let (mut low, mut high) = ((*kind != 'L').then(|| side.clone()), (*kind != 'G').then(|| side.clone()));
            if let Some(r) = &ranges[i] {
                let size = if *r < zero() { -r.clone() } else { r.clone() };
                if *kind == 'L' || (*kind == 'E' && *r < zero()) {
                    low = Some(side - size);
                } else {
                    high = Some(side + size);
                }
            }
            p.rows[i].sides = [low, high];
        }
        Ok(p)
    }

    /// `prices` and `tree` may be absent, and the better bound counts. A plan has to respect the box and the integers exactly, and the rows within the tolerance.
    pub fn check(&self, solution: &Value, prices: Option<&Value>, tree: Option<&Value>) -> Result<Checked, String> {
        let x = solution.as_array().filter(|x| x.len() == self.columns.len()).ok_or("The plan needs one value per column")?;
        let x: Vec<Q> = x.iter().map(number).collect::<Result<_, _>>()?;
        for (j, v) in x.iter().enumerate() {
            let [low, high] = &self.boxes[j];
            if low.as_ref().is_some_and(|l| v < l) || high.as_ref().is_some_and(|h| v > h) {
                return Err(format!("Column {} is outside its bounds", self.columns[j]));
            }
            if self.integer[j] && !v.is_integer() {
                return Err(format!("Column {} is not integral", self.columns[j]));
            }
        }
        let tolerance = Q::new(1.into(), 1_000_000.into());
        let mut violation = zero();
        for (i, row) in self.rows.iter().enumerate() {
            // The switch is integral and within 0 and 1 here.
            if row.only.is_some_and(|(j, on)| (x[j] != zero()) != on) {
                continue;
            }
            let mut sum = zero();
            for &(j, a) in &row.entries {
                if x[j as usize] != zero() {
                    sum += a.exact() * &x[j as usize];
                }
            }
            for (end, side) in row.sides.iter().enumerate() {
                let Some(side) = side else { continue };
                let away = if end == 0 { side - &sum } else { &sum - side };
                if away > zero() {
                    let size = if *side < zero() { -side.clone() } else { side.clone() };
                    if away > &tolerance * size.max(whole(1)) {
                        return Err(format!("Row {} is violated", i + 1));
                    }
                    violation = violation.max(away);
                }
            }
        }
        let objective = self.cost.iter().zip(&x).filter(|(c, v)| **c != zero() && **v != zero()).fold(self.offset.clone(), |t, (c, v)| t + c * v);
        if (prices.is_some() || tree.is_some()) && self.rows.iter().any(|r| r.only.is_some()) {
            return Err("Evidence proves nothing for a model with indicator rows".into());
        }
        let small = self.rows.iter().map(|r| r.entries.len()).sum::<usize>() <= MOST;
        let mut bound = match prices {
            Some(y) if small => self.bound(y)?,
            _ => None,
        };
        if let Some(tree) = tree.filter(|_| small) {
            let other = self.tree(tree)?;
            bound = Some(bound.map_or(other.clone(), |b| b.max(other)));
        }
        if violation == zero() && bound.as_ref().is_some_and(|b| *b > objective) {
            return Err("The bound is above the cost of a plan".into());
        }
        Ok(Checked { objective, violation, bound })
    }

    /// The least cost over the box once missed rows cost their price. `None` if that is unbounded.
    fn bound(&self, prices: &Value) -> Result<Side, String> {
        let y = prices.as_array().filter(|y| y.len() == self.rows.len()).ok_or("One price per row is needed")?;
        let mut left = self.cost.clone();
        let mut total = self.offset.clone();
        for (y, row) in y.iter().zip(&self.rows) {
            let y = number(y)?;
            if y == zero() {
                continue;
            }
            let Some(side) = &row.sides[usize::from(y < zero())] else { return Ok(None) };
            total += &y * side;
            for &(j, a) in &row.entries {
                left[j as usize] -= &y * a.exact();
            }
        }
        for (d, ends) in left.iter().zip(&self.boxes) {
            if *d != zero() {
                let Some(side) = &ends[usize::from(*d < zero())] else { return Ok(None) };
                total += d * side;
            }
        }
        Ok(Some(self.lifted(total)))
    }

    /// The target of a priced tree, once `tree-checker` accepted it. `tools/tracks/check/tree.py` describes the evidence.
    fn tree(&self, evidence: &Value) -> Result<Q, String> {
        let object = evidence.as_object().ok_or("A tree is an object")?;
        if object.keys().any(|k| !["scale", "target", "forms", "lemmas", "proof"].contains(&k.as_str())) {
            return Err("A tree has an unknown part".into());
        }
        let long = |key: &str| -> Result<i128, String> {
            let text = match &evidence[key] {
                Value::Number(n) => n.to_string(),
                Value::String(s) => s.clone(),
                _ => String::new(),
            };
            text.parse().map_err(|_| "Scale and target are integers of 128 bits".into())
        };
        let (scale, target) = (long("scale")?, long("target")?);
        if scale <= 0 {
            return Err("The scale has to be positive".into());
        }
        let far = |what: &str| format!("{what} has too many digits or is too large");
        let n = self.columns.len();
        let end = |v: Option<i64>| v.map_or("-".to_string(), |v| v.to_string());
        // Continuous columns count in parts of ten, a hundred and so on. The box of a whole column is rounded inwards.
        let mut part = vec![0i32; n];
        let mut boxes = Vec::with_capacity(n);
        for (j, [low, high]) in self.boxes.iter().enumerate() {
            if !self.integer[j] {
                part[j] = digits([low, high].into_iter().flatten()).ok_or_else(|| far("A box"))?;
            }
            let by = whole(10).pow(part[j]);
            let side = |v: &Side, up: bool| -> Result<Option<i64>, String> {
                let Some(v) = v else { return Ok(None) };
                let v = v * &by;
                let v = if up { v.ceil() } else { v.floor() }.to_integer();
                i64::try_from(v).map(Some).map_err(|_| far("A box"))
            };
            boxes.push([side(low, true)?, side(high, false)?]);
        }
        let costs: Vec<Q> = self.cost.iter().zip(&part).map(|(c, &p)| c / whole(10).pow(p)).collect();
        let unit = whole(10).pow(digits(&costs).ok_or_else(|| far("The cost"))?);
        let mut lines = Vec::with_capacity(self.rows.len() + n + 1);
        let mut entries = vec![String::new(); n];
        for (i, row) in self.rows.iter().enumerate() {
            let sides = digits(row.sides.iter().flatten()).ok_or_else(|| far("A row"))?;
            let by = row.entries.iter().fold(sides, |by, &(j, a)| by.max(shift(a, -part[j as usize]).places()));
            if by >= PLACES {
                return Err(far("A row"));
            }
            for &(j, a) in &row.entries {
                let a = shift(a, -part[j as usize]).shifted(by).ok_or_else(|| far("A row"))?;
                entries[j as usize] += &format!(" {i} {a}");
            }
            let ten = whole(10).pow(by);
            let side = |v: &Side| v.as_ref().map(|v| i64::try_from((v * &ten).to_integer()).map_err(|_| far("A row"))).transpose();
            lines.push(format!("{} {}", end(side(&row.sides[0])?), end(side(&row.sides[1])?)));
        }
        for (f, form) in evidence["forms"].as_array().ok_or("Forms are a list")?.iter().enumerate() {
            let mut seen = HashSet::new();
            for entry in form.as_array().ok_or("A form is a list")? {
                let pair = entry.as_array().filter(|e| e.len() == 2).and_then(|e| Some((usize::try_from(e[0].as_u64()?).ok()?, e[1].as_i64()?)));
                let (j, a) = pair.filter(|e| e.0 < n && seen.insert(e.0)).ok_or("A form needs integers and distinct columns")?;
                entries[j] += &format!(" {} {a}", self.rows.len() + f);
            }
            lines.push("- -".into());
        }
        let head = format!("{n} {} {} {scale} {target}", lines.len(), self.rows.len());
        lines.insert(0, head);
        for (j, (cost, [low, high])) in costs.iter().zip(boxes).enumerate() {
            let cost = i64::try_from((cost * &unit).to_integer()).map_err(|_| far("The cost"))?;
            lines.push(format!("{cost} {} {} {}{}", u8::from(self.integer[j]), end(low), end(high), entries[j]));
        }
        let mut proof = Vec::new();
        let steps = |v: &Value| v.as_str().and_then(base64).ok_or("A proof is not base64");
        for lemma in evidence["lemmas"].as_array().into_iter().flatten() {
            let whole = |k: usize| lemma[k].as_i64().ok_or("A lemma needs integers");
            let own = steps(&lemma[3])?;
            lines.push(format!("{} {} {} {}", whole(0)?, whole(1)?, whole(2)?, own.len()));
            proof.extend(own);
        }
        proof.extend(steps(&evidence["proof"])?);
        lines.push(String::new());
        tree_checker::accept(&lines.join("\n"), &proof).map_err(|e| format!("The tree is refused: {e}"))?;
        Ok(self.lifted(&self.offset + Q::from_integer(target.into()) / (Q::from_integer(scale.into()) * unit)))
    }

    /// The least possible cost at or above `bound`, if only integer columns have a cost.
    fn lifted(&self, bound: Q) -> Q {
        let costs: Vec<&Q> = self.cost.iter().filter(|c| **c != zero()).collect();
        if costs.is_empty() || self.cost.iter().zip(&self.integer).any(|(c, &w)| !w && *c != zero()) {
            return bound;
        }
        // The greatest common divisor of fractions, by Euclid.
        let step = costs.iter().fold(zero(), |a, c| {
            let (mut a, mut b) = (a, if **c < zero() { -(*c).clone() } else { (*c).clone() });
            while b != zero() {
                (a, b) = (b.clone(), &a % &b);
            }
            a
        });
        &self.offset + &step * ((bound - &self.offset) / &step).ceil()
    }
}

/// More places after the point than any number of a proved model may have.
const PLACES: i32 = 13;

fn shift(v: Decimal, by: i32) -> Decimal {
    Decimal { m: v.m, e: v.e + by }
}

/// The least power of ten that makes all numbers whole.
fn digits<'a>(values: impl IntoIterator<Item = &'a Q>) -> Option<i32> {
    let mut most = 0;
    for v in values {
        most = (most..PLACES).find(|&p| (v * whole(10).pow(p)).is_integer())?;
    }
    Some(most)
}

fn base64(text: &str) -> Option<Vec<u8>> {
    let text = text.as_bytes();
    if text.len() % 4 != 0 {
        return None;
    }
    let body = text.strip_suffix(b"==").or_else(|| text.strip_suffix(b"=")).unwrap_or(text);
    let mut out = Vec::with_capacity(body.len() / 4 * 3 + 2);
    for group in body.chunks(4) {
        let mut v = 0u32;
        for &b in group {
            let digit = match b {
                b'A'..=b'Z' => b - b'A',
                b'a'..=b'z' => b - b'a' + 26,
                b'0'..=b'9' => b - b'0' + 52,
                b'+' => 62,
                b'/' => 63,
                _ => return None,
            };
            v = v << 6 | u32::from(digit);
        }
        v <<= 6 * (4 - group.len());
        out.extend(&v.to_be_bytes()[1..group.len()]);
    }
    Some(out)
}

/// The decimal, if it ends within 30 places, or else the fraction.
pub fn text(v: &Q) -> String {
    let (mut scaled, mut places) = (v.clone(), 0);
    while !scaled.is_integer() && places < 30 {
        scaled *= whole(10);
        places += 1;
    }
    if !scaled.is_integer() {
        return v.to_string();
    }
    let digits = scaled.to_integer().to_string();
    let (sign, digits) = digits.strip_prefix('-').map_or(("", digits.as_str()), |d| ("-", d));
    if places == 0 {
        return format!("{sign}{digits}");
    }
    let digits = format!("{digits:0>width$}", width = places + 1);
    let (front, back) = digits.split_at(digits.len() - places);
    format!("{sign}{front}.{back}")
}

/// Close enough for people to read.
pub fn float(v: &Q) -> f64 {
    let digits = text(v);
    digits.parse().unwrap_or_else(|_| {
        let (a, b) = digits.split_once('/').unwrap_or(("0", "1"));
        a.parse::<f64>().unwrap_or(0.0) / b.parse::<f64>().unwrap_or(1.0)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    const TEXT: &str = "NAME T\nROWS\n N C\n L A\n G B\n E D\nCOLUMNS\n M1 'MARKER' 'INTORG'\n x C 1 A 2\n x B 1\n \
                        M2 'MARKER' 'INTEND'\n y C -1.5D0 D 1\nRHS\n R C 3 A 4\n R D 5\nRANGES\n G A 1 D -2\nBOUNDS\n UP W y 9\nENDATA\n";

    #[test]
    fn plans_and_bounds_are_checked() {
        let p = Program::read(TEXT.as_bytes()).unwrap();
        // The range asks for 3 <= 2 x, so x = 1 misses row 1.
        assert!(p.check(&json!([1, 4]), None, None).unwrap_err().contains("Row 1"));
        assert!(p.check(&json!([2, 4]), None, None).unwrap_err().contains("bounds"));
        let p = Program::read(TEXT.replace("G A 1 D", "G A 2 D").as_bytes()).unwrap();
        let c = p.check(&json!([1, "14/3"]), Some(&json!([0, 0, -1.5])), None).unwrap();
        assert_eq!((text(&c.objective), text(&c.violation), text(&c.bound.unwrap())), ("-9".into(), "0".into(), "-10.5".into()));
        assert!(p.check(&json!([0.5, 4]), None, None).unwrap_err().contains("integral"));
        assert!(p.check(&json!([1, 5.1]), None, None).is_err());
        assert_eq!(text(&p.check(&json!([1, 5.000001]), None, None).unwrap().violation), "0.000001");
        // A price of the wrong sign for a one-sided row gives no bound.
        assert!(p.check(&json!([1, 4]), Some(&json!([0, -1, 0])), None).unwrap().bound.is_none());
    }

    #[test]
    fn numbers_keep_their_value() {
        for (a, b) in [("-1.50e2", "-150"), (".5", "0.5"), ("1D-3", "0.001"), ("0.0", "0"), ("+7", "7"), ("12.", "12")] {
            assert_eq!(text(&Decimal::read(a).unwrap().exact()), b);
        }
        for bad in ["", "-", ".", "1e", "nan", "inf", "1 2", "1e999", "--1", "0x1"] {
            assert!(Decimal::read(bad).is_err(), "{bad}");
        }
        assert_eq!((text(&Q::new((-1).into(), 3.into())), float(&Q::new(1.into(), 4.into()))), ("-1/3".into(), 0.25));
    }

    #[test]
    fn a_tree_is_replayed_on_the_model_in_whole_numbers() {
        // min 0.5 x with 0.2 x >= 0.1. The price 1/2 per unit of the scaled row 2 x >= 1 shows a cost of 1/4, and x is whole.
        let text = "NAME S\nROWS\n N C\n G A\nCOLUMNS\n M 'MARKER' 'INTORG'\n x C 0.5 A 0.2\n N 'MARKER' 'INTEND'\nRHS\n R A 0.1\nBOUNDS\n UP B x 1\nENDATA\n";
        let p = Program::read(text.as_bytes()).unwrap();
        // Scale 2 and costs 5 for tenths: 2 * 5 - 5 * 2 = 0, so the bound is 5 of 20 parts.
        let tree = |target: i64, proof: &str| json!({"scale": 2, "target": target, "forms": [], "proof": proof});
        let run = |t: &Value| p.check(&json!([1]), None, Some(t));
        assert_eq!(text_of(run(&tree(5, "AQEACg==")).unwrap().bound), "0.5");
        for bad in [tree(6, "AQEACg=="), tree(5, "AQEACg="), tree(5, "AQEA"), tree(5, "AQEADA==")] {
            assert!(run(&bad).is_err(), "{bad}");
        }
    }

    fn text_of(v: Side) -> String {
        v.map_or(String::new(), |v| super::text(&v))
    }
}

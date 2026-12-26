//! Plans and bounds for linear programs with integer columns, checked in exact fractions from the text of an MPS file.
//!
//! A plan is one value per column. Bounds and integrality have no tolerance, and rows may be missed by `TOLERANCE`
//! relative to their side, which is reported. A bound comes from one price per row: by weak duality no prices whatever
//! give a bound above the optimum. A row of `INDICATORS` counts only while its 0-1 column has the given value, and a
//! model with such rows gets no bound. The rules are those of `tools/tracks/check/mip.py`, and the tests compare both.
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

    /// `prices` may be absent. A plan has to respect the box and the integers exactly, and the rows within the tolerance.
    pub fn check(&self, solution: &Value, prices: Option<&Value>) -> Result<Checked, String> {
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
        let bound = match prices {
            Some(_) if self.rows.iter().any(|r| r.only.is_some()) => return Err("Prices prove nothing for a model with indicator rows".into()),
            Some(y) if self.rows.iter().map(|r| r.entries.len()).sum::<usize>() <= MOST => self.bound(y)?,
            _ => None,
        };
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
        assert!(p.check(&json!([1, 4]), None).unwrap_err().contains("Row 1"));
        assert!(p.check(&json!([2, 4]), None).unwrap_err().contains("bounds"));
        let p = Program::read(TEXT.replace("G A 1 D", "G A 2 D").as_bytes()).unwrap();
        let c = p.check(&json!([1, "14/3"]), Some(&json!([0, 0, -1.5]))).unwrap();
        assert_eq!((text(&c.objective), text(&c.violation), text(&c.bound.unwrap())), ("-9".into(), "0".into(), "-10.5".into()));
        assert!(p.check(&json!([0.5, 4]), None).unwrap_err().contains("integral"));
        assert!(p.check(&json!([1, 5.1]), None).is_err());
        assert_eq!(text(&p.check(&json!([1, 5.000001]), None).unwrap().violation), "0.000001");
        // A price of the wrong sign for a one-sided row gives no bound.
        assert!(p.check(&json!([1, 4]), Some(&json!([0, -1, 0]))).unwrap().bound.is_none());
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
}

//! MPS and QPS reader shared by the `convex` and `mip` scenarios.
//!
//! Same semantics as the exact Python reader in `tools/rsi/milp/model.py`: an
//! integer column between markers without any bound record is binary, the
//! objective constant is minus its RHS entry. `QUADOBJ` holds one triangle of Q
//! in `1/2 x'Qx`. Values are `f64`, so results are proposals.
//!
//! `LAZYCONS` holds ordinary rows. A row of `INDICATORS` counts only while its 0-1 column has the given value.
//! It is rewritten as a plain row, see `Model::rewrite`.
use std::collections::{HashMap, HashSet};

/// `lower[i] <= rows[i] * x <= upper[i]`, minimised. Infinite ends are `±INFINITY`.
#[derive(Clone, Debug, Default)]
pub struct Model {
    pub columns: Vec<String>,
    pub row_names: Vec<String>,
    pub cost: Vec<f64>,
    pub offset: f64,
    pub integer: Vec<bool>,
    pub lower: Vec<f64>,
    pub upper: Vec<f64>,
    /// Entries `(column, value)` per row in input order, zeros dropped.
    pub rows: Vec<Vec<(usize, f64)>>,
    pub row_lower: Vec<f64>,
    pub row_upper: Vec<f64>,
    /// Full symmetric Q as `(i, j, value)`, both triangles, duplicates summed by the user.
    pub quadratic: Vec<(usize, usize, f64)>,
    /// Sides that the row tolerance refers to, where rewriting has changed the row. Empty without indicators,
    /// and otherwise the rows are not those of the file, so prices for them prove nothing about it.
    pub sizes: Vec<f64>,
}

impl Model {
    pub fn objective(&self, x: &[f64]) -> f64 {
        let linear: f64 = self.cost.iter().zip(x).map(|(c, v)| c * v).sum();
        let square: f64 = self.quadratic.iter().map(|&(i, j, q)| q * x[i] * x[j]).sum();
        self.offset + linear + 0.5 * square
    }

    /// Rewrites row `i`, which counts only while the 0-1 column `z` is `on`. With the most `M` that the row can
    /// reach inside the box, `a x <= u` becomes `a x + (M-u) z <= M` for `on = 1` and `a x - (M-u) z <= u` for
    /// `on = 0`. These have the same integer points. A second side goes into a new row at the end.
    fn rewrite(&mut self, i: usize, z: usize, on: bool) -> Result<(), String> {
        let row = std::mem::take(&mut self.rows[i]);
        let (low, high) = (self.row_lower[i], self.row_upper[i]);
        let mut place = Some(i);
        for (sign, side) in [(1.0, high), (-1.0, -low)] {
            if side == f64::INFINITY {
                continue;
            }
            let (mut most, mut size, mut whole) = (0.0, side.abs(), side == side.trunc());
            for &(j, a) in &row {
                let end = if sign * a > 0.0 { self.upper[j] } else { self.lower[j] };
                let v = sign * a * end;
                (most, size, whole) = (most + v, size + v.abs(), whole && a == a.trunc() && end == end.trunc());
            }
            if !size.is_finite() {
                return Err(format!("The indicator row {} needs bounds on its columns", self.row_names[i]));
            }
            // Whole numbers have no rounding error here. Otherwise some room is added.
            let gap = most - side;
            let gap = if whole && size < 9e15 { gap } else { (gap + 1e-9 * size).ceil() }.max(0.0);
            let mut out: Vec<(usize, f64)> = row.iter().map(|&(j, a)| (j, sign * a)).collect();
            let step = if on { gap } else { -gap };
            match out.iter_mut().find(|e| e.0 == z) {
                Some(e) => e.1 += step,
                None => out.push((z, step)),
            }
            out.retain(|e| e.1 != 0.0);
            let k = place.take().unwrap_or_else(|| {
                self.rows.push(Vec::new());
                self.row_names.push(format!("{} (lower side)", self.row_names[i]));
                (self.row_lower.push(0.0), self.row_upper.push(0.0), self.sizes.push(0.0));
                self.rows.len() - 1
            });
            self.rows[k] = out;
            (self.row_lower[k], self.row_upper[k]) = (f64::NEG_INFINITY, if on { side + gap } else { side });
            self.sizes[k] = side.abs();
        }
        Ok(())
    }

    /// Entries `(row, value)` per column.
    pub fn by_column(&self) -> Vec<Vec<(usize, f64)>> {
        let mut out = vec![Vec::new(); self.cost.len()];
        for (i, row) in self.rows.iter().enumerate() {
            for &(j, a) in row {
                out[j].push((i, a));
            }
        }
        out
    }
}

fn number(text: &str) -> Result<f64, String> {
    let parsed = if text.contains(['D', 'd']) {
        text.replace(['D', 'd'], "e").parse::<f64>()
    } else {
        text.parse::<f64>()
    };
    parsed.ok().filter(|v| v.is_finite()).ok_or_else(|| format!("Invalid number {text}"))
}

/// Number of significant digits, without zeros at either end.
fn digits(text: &str) -> usize {
    let mantissa = text.split(['e', 'E', 'd', 'D']).next().unwrap_or("");
    let all: String = mantissa.chars().filter(char::is_ascii_digit).collect();
    all.trim_matches('0').len()
}

/// Fields of a data line in the original column layout, where names may hold spaces.
fn fixed_fields(line: &str) -> Vec<&str> {
    [(1, 3), (4, 12), (14, 22), (24, 36), (39, 47), (49, 61)]
        .iter()
        .filter_map(|&(a, b)| line.get(a..b.min(line.len())))
        .map(str::trim)
        .filter(|w| !w.is_empty())
        .collect()
}

/// Reads free format first and falls back to the fixed column layout.
pub fn parse(data: &[u8]) -> Result<Model, String> {
    let text = std::str::from_utf8(data).map_err(|_| "MPS is not UTF-8")?;
    read(text, false).or_else(|e| read(text, true).map_err(|_| e))
}

fn read(text: &str, fixed: bool) -> Result<Model, String> {
    let mut m = Model::default();
    let mut section = "";
    let mut rows: HashMap<&str, usize> = HashMap::new();
    let mut kinds: Vec<u8> = Vec::new();
    let mut free: HashSet<&str> = HashSet::new();
    let mut columns: HashMap<&str, usize> = HashMap::new();
    let mut objective: Option<&str> = None;
    let (mut rhs, mut ranges): (Vec<f64>, Vec<Option<f64>>) = (Vec::new(), Vec::new());
    let mut long: Vec<(usize, bool)> = Vec::new();
    let (mut lo, mut hi): (Vec<Option<f64>>, Vec<Option<f64>>) = (Vec::new(), Vec::new());
    let (mut marked, mut last) = (false, "");
    let mut pending = "";
    // Row, column and value that switches the row on.
    let mut switches: Vec<(usize, usize, bool)> = Vec::new();
    for (no, line) in text.lines().enumerate() {
        if line.starts_with('*') {
            continue;
        }
        let mut f: Vec<&str> =
            if fixed && line.starts_with(' ') { fixed_fields(line) } else { line.split_whitespace().collect() };
        if let Some(k) = f.iter().position(|w| w.starts_with('$')) {
            f.truncate(k);
        }
        if f.is_empty() {
            continue;
        }
        let bad = |what: &str| format!("MPS line {}: {what}", no + 1);
        if !pending.is_empty() {
            if pending == "OBJSENSE" {
                if !f[0].to_ascii_uppercase().starts_with("MIN") {
                    return Err(bad("expected minimization"));
                }
            } else {
                objective = Some(f[0]);
            }
            pending = "";
            continue;
        }
        if !line.starts_with([' ', '\t']) {
            section = if f[0] == "LAZYCONS" { "ROWS" } else { f[0] };
            match section {
                "NAME" | "ROWS" | "COLUMNS" | "RHS" | "RANGES" | "BOUNDS" | "QUADOBJ" | "INDICATORS" => {}
                "OBJSENSE" | "OBJNAME" if f.len() == 1 => pending = section,
                "OBJSENSE" if f[1].to_ascii_uppercase().starts_with("MIN") => {}
                "OBJNAME" => objective = Some(f[1]),
                "ENDATA" => break,
                _ => return Err(bad("unsupported section")),
            }
            continue;
        }
        match section {
            "ROWS" => {
                let [kind, name] = f[..] else { return Err(bad("invalid row")) };
                if kind == "N" {
                    objective = objective.or(Some(name));
                    free.insert(name);
                } else if matches!(kind, "E" | "L" | "G") {
                    if rows.insert(name, kinds.len()).is_some() {
                        return Err(bad("repeated row"));
                    }
                    kinds.push(kind.as_bytes()[0]);
                    m.row_names.push(name.to_string());
                    m.rows.push(Vec::new());
                    rhs.push(0.0);
                    ranges.push(None);
                } else {
                    return Err(bad("invalid row type"));
                }
            }
            "COLUMNS" => {
                if f.len() == 3 && f[1].trim_matches(['\'', '"']) == "MARKER" {
                    marked = f[2].trim_matches(['\'', '"']) == "INTORG";
                    continue;
                }
                if f.len() != 3 && f.len() != 5 {
                    return Err(bad("invalid column entry"));
                }
                if f[0] != last || m.cost.is_empty() {
                    last = f[0];
                    if columns.insert(last, m.cost.len()).is_some() {
                        return Err(bad("column reopened"));
                    }
                    m.columns.push(last.to_string());
                    m.cost.push(0.0);
                    m.integer.push(marked);
                    lo.push(None);
                    hi.push(None);
                }
                let j = m.cost.len() - 1;
                for pair in f[1..].chunks(2) {
                    let v = number(pair[1]).map_err(|e| bad(&e))?;
                    if let Some(&i) = rows.get(pair[0]) {
                        if v != 0.0 {
                            m.rows[i].push((j, v));
                        }
                    } else if objective == Some(pair[0]) {
                        m.cost[j] = v;
                    } else if !free.contains(pair[0]) {
                        return Err(bad("unknown row"));
                    }
                }
            }
            "RHS" | "RANGES" => {
                let start = f.len() % 2;
                for pair in f[start..].chunks(2) {
                    let v = number(pair[1]).map_err(|e| bad(&e))?;
                    match rows.get(pair[0]) {
                        Some(&i) if section == "RHS" => rhs[i] = v,
                        Some(&i) => ranges[i] = Some(v),
                        None if section == "RHS" && objective == Some(pair[0]) => m.offset = -v,
                        None if section == "RHS" && free.contains(pair[0]) => {}
                        None => return Err(bad("unknown row")),
                    }
                }
            }
            "BOUNDS" => {
                let valued = matches!(f[0], "UP" | "LO" | "UI" | "LI" | "FX");
                if !valued && !matches!(f[0], "MI" | "PL" | "FR" | "BV") {
                    return Err(bad("unsupported bound"));
                }
                // Some writers put a number after a type that takes none. It has no meaning.
                let f = if !valued && f.len() == 4 && number(f[3]).is_ok() { &f[..3] } else { &f[..] };
                let want = if valued { 3 } else { 2 };
                if f.len() != want && f.len() != want + 1 {
                    return Err(bad("invalid bound"));
                }
                let name = f[f.len() - 1 - usize::from(valued)];
                let &j = columns.get(name).ok_or_else(|| bad("unknown column"))?;
                let v = if valued { number(f[f.len() - 1]).map_err(|e| bad(&e))? } else { 0.0 };
                if valued && f[0] != "FX" && digits(f[f.len() - 1]) > 15 {
                    long.push((j, matches!(f[0], "UP" | "UI")));
                }
                match f[0] {
                    "UP" | "UI" => hi[j] = Some(v),
                    "LO" | "LI" => lo[j] = Some(v),
                    "FX" => (lo[j], hi[j]) = (Some(v), Some(v)),
                    "BV" => (lo[j], hi[j]) = (Some(0.0), Some(1.0)),
                    "FR" => (lo[j], hi[j]) = (Some(f64::NEG_INFINITY), Some(f64::INFINITY)),
                    "MI" => lo[j] = Some(f64::NEG_INFINITY),
                    _ => hi[j] = Some(f64::INFINITY),
                }
                if matches!(f[0], "LI" | "UI" | "BV") {
                    m.integer[j] = true;
                }
            }
            "QUADOBJ" => {
                let [a, b, v] = f[..] else { return Err(bad("invalid quadratic entry")) };
                let (Some(&i), Some(&j)) = (columns.get(a), columns.get(b)) else {
                    return Err(bad("unknown column"));
                };
                let v = number(v).map_err(|e| bad(&e))?;
                m.quadratic.push((i, j, v));
                if i != j {
                    m.quadratic.push((j, i, v));
                }
            }
            "INDICATORS" => {
                let ["IF", name, switch, value] = f[..] else { return Err(bad("invalid indicator")) };
                let (Some(&i), Some(&z)) = (rows.get(name), columns.get(switch)) else {
                    return Err(bad("unknown row or column"));
                };
                let on = number(value).map_err(|e| bad(&e))?;
                if on != 0.0 && on != 1.0 {
                    return Err(bad("an indicator is 0 or 1"));
                }
                switches.push((i, z, on == 1.0));
            }
            _ => return Err(bad("stray data")),
        }
    }
    if section != "ENDATA" || m.cost.is_empty() {
        return Err("Incomplete MPS".into());
    }
    for j in 0..m.cost.len() {
        let binary = m.integer[j] && lo[j].is_none() && hi[j].is_none();
        let (a, b) = (lo[j].unwrap_or(0.0), hi[j].unwrap_or(if binary { 1.0 } else { f64::INFINITY }));
        if a > b {
            return Err("Inconsistent bounds".into());
        }
        m.lower.push(a);
        m.upper.push(b);
    }
    // The nearest double of a long decimal can lie outside the bound by less than one step.
    for (j, upper) in long {
        let (a, b) = (m.lower[j], m.upper[j]);
        if !m.integer[j] && a.next_up() < b.next_down() {
            if upper {
                m.upper[j] = b.next_down();
            } else {
                m.lower[j] = a.next_up();
            }
        }
    }
    for (i, &kind) in kinds.iter().enumerate() {
        let b = rhs[i];
        let mut low = if kind == b'L' { f64::NEG_INFINITY } else { b };
        let mut high = if kind == b'G' { f64::INFINITY } else { b };
        if let Some(r) = ranges[i] {
            if kind == b'L' || (kind == b'E' && r < 0.0) {
                low = b - r.abs();
            } else {
                high = b + r.abs();
            }
        }
        m.row_lower.push(low);
        m.row_upper.push(high);
    }
    if !switches.is_empty() {
        m.sizes = vec![f64::INFINITY; m.rows.len()];
        let mut seen = HashSet::new();
        for (i, z, on) in switches {
            if !m.integer[z] || m.lower[z] < 0.0 || m.upper[z] > 1.0 {
                return Err(format!("The indicator {} is not a 0-1 column", m.columns[z]));
            }
            if !seen.insert(i) {
                return Err(format!("Row {} has two indicators", m.row_names[i]));
            }
            m.rewrite(i, z, on)?;
        }
    }
    Ok(m)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_every_section() {
        let text = "NAME T\nROWS\n N C\n L A\n G B\n E D\nCOLUMNS\n M1 'MARKER' 'INTORG'\n x C 1 A 2\n x B 1\n \
                    M2 'MARKER' 'INTEND'\n y C -1.5D0 D 1\nRHS\n R C 3 A 4\n R D 5\nRANGES\n G A 1 D -2\nBOUNDS\n MI W y\n \
                    UP W y 9\nQUADOBJ\n x x 2\n x y 1\nENDATA\n";
        let m = parse(text.as_bytes()).unwrap();
        assert_eq!((m.lower[0], m.upper[0], m.integer[0]), (0.0, 1.0, true));
        assert_eq!((m.lower[1], m.upper[1]), (f64::NEG_INFINITY, 9.0));
        assert_eq!(m.row_lower, [3.0, 0.0, 3.0]);
        assert_eq!(m.row_upper, [4.0, f64::INFINITY, 5.0]);
        assert_eq!(m.objective(&[1.0, 2.0]), -3.0 + 1.0 - 3.0 + 0.5 * (2.0 + 4.0));
        assert!(parse(b"NAME\nROWS\n N C\n").is_err());
    }

    #[test]
    fn indicator_rows_keep_their_points() {
        use crate::util::Rng;
        let mut rng = Rng::new(5);
        let mut switched = 0;
        for _ in 0..300 {
            // Three columns in 0..=3, 0..=2 and 0..=1, where the last one switches both rows.
            let a: Vec<i64> = (0..6).map(|_| rng.below(9) as i64 - 4).collect();
            let kinds = [["E", "L", "G"][rng.below(3)], ["E", "L", "G"][rng.below(3)]];
            let sides = [rng.below(9) as i64 - 4, rng.below(9) as i64 - 4];
            let range = rng.below(4) as i64;
            let on = [rng.below(2) as i64, rng.below(2) as i64];
            let tenth = if rng.below(2) == 0 { 1 } else { 10 };
            let show = |v: i64| format!("{}", v as f64 / tenth as f64);
            let mut text = format!("NAME\nROWS\n N C\n {} A\nLAZYCONS\n {} B\nCOLUMNS\n M 'MARKER' 'INTORG'\n", kinds[0], kinds[1]);
            for j in 0..3 {
                text += &format!(" x{j} C 1\n x{j} A {} B {}\n", show(a[j]), show(a[3 + j]));
            }
            text += &format!("RHS\n R A {} B {}\nRANGES\n G A {}\nBOUNDS\n UP b x0 3\n UP b x1 2\n UP b x2 1\n", show(sides[0]), show(sides[1]), show(range));
            text += &format!("INDICATORS\n IF A x2 {}\n IF B x2 {}\nENDATA\n", on[0], on[1]);
            let m = parse(text.as_bytes()).unwrap();
            for code in 0..24i64 {
                let x = [code % 4, code / 4 % 3, code / 12];
                let sum = |r: &[i64]| r.iter().zip(&x).map(|(a, v)| a * v).sum::<i64>();
                let holds = |k: usize| {
                    let (v, b) = (sum(&a[3 * k..3 * k + 3]), sides[k]);
                    let (low, high) = match kinds[k] {
                        "L" => (if k == 0 { b - range } else { i64::MIN }, b),
                        "G" => (b, if k == 0 { b + range } else { i64::MAX }),
                        _ => (b, if k == 0 { b + range } else { b }),
                    };
                    v >= low && v <= high
                };
                let want = (0..2).all(|k| x[2] != on[k] || holds(k));
                let got = m.rows.iter().zip(&m.row_upper).all(|(r, u)| r.iter().map(|&(j, a)| a * x[j] as f64).sum::<f64>() <= u + 1e-9);
                assert_eq!(got, want, "{x:?} {text}");
                switched += usize::from(want && !(0..2).all(holds));
            }
        }
        assert!(switched > 1000);
        let text = "NAME\nROWS\n N C\n L A\nCOLUMNS\n x A 1\n M 'MARKER' 'INTORG'\n z C 1\nRHS\n R A 4\nINDICATORS\n IF A z 1\nENDATA\n";
        assert!(parse(text.as_bytes()).unwrap_err().contains("needs bounds"));
        assert!(parse(text.replace("IF A z", "IF A x").as_bytes()).unwrap_err().contains("0-1"));
    }

    #[test]
    fn long_bounds_stay_inside() {
        let text = b"NAME\nROWS\n N C\n L A\nCOLUMNS\n x C 1 A 1\n y C 1 A 1\nRHS\n R A 9\nBOUNDS\n UP B x 6.6498800594918436e+001\n UP B y 7.0000000000000000\nENDATA\n";
        let m = parse(text).unwrap();
        assert!(m.upper[0] < 66.49880059491844 && m.upper[0] > 66.498800594918);
        assert_eq!(m.upper[1], 7.0);
    }
}

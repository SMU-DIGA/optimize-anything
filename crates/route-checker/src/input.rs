//! Sections of TSPLIB and CVRPLIB files.
use std::collections::HashMap;

pub struct File<'a> {
    pub head: HashMap<&'a str, &'a str>,
    pub sections: HashMap<&'a str, Vec<&'a str>>,
}

impl<'a> File<'a> {
    pub fn read(raw: &'a [u8]) -> Result<Self, String> {
        let text = std::str::from_utf8(raw).map_err(|_| "The input is not UTF-8 text")?;
        let (mut head, mut sections, mut name) = (HashMap::new(), HashMap::<&str, Vec<&str>>::new(), None);
        for line in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
            if line == "EOF" {
                break;
            }
            if line.starts_with(char::is_alphabetic) {
                if let Some((key, value)) = line.split_once(':') {
                    head.insert(key.trim(), value.trim());
                    name = None;
                } else {
                    let key = line.split_whitespace().next().unwrap_or(line);
                    if sections.insert(key, Vec::new()).is_some() {
                        return Err(format!("Two sections {key}"));
                    }
                    name = Some(key);
                }
            } else {
                let key = name.ok_or("Data outside a section")?;
                sections.entry(key).or_default().extend(line.split_whitespace());
            }
        }
        Ok(Self { head, sections })
    }

    pub fn value(&self, key: &str) -> Result<&'a str, String> {
        self.head.get(key).copied().ok_or_else(|| format!("The input has no {key}"))
    }

    pub fn number(&self, key: &str) -> Result<i64, String> {
        self.value(key)?.parse().map_err(|_| format!("Invalid {key}"))
    }

    pub fn section(&self, key: &str) -> Result<&[&'a str], String> {
        self.sections.get(key).map(Vec::as_slice).ok_or_else(|| format!("The input has no {key}"))
    }

    /// Rows `number values...` for the nodes `1..=n`, each once, in the order of the numbers.
    pub fn rows(&self, key: &str, n: usize, width: usize) -> Result<Vec<Vec<f64>>, String> {
        let data = self.section(key)?;
        if data.len() != n * (width + 1) {
            return Err(format!("{key} does not match the dimension"));
        }
        let mut rows = vec![Vec::new(); n];
        for row in data.chunks(width + 1) {
            let at: usize = row[0].parse().map_err(|_| format!("Invalid number in {key}"))?;
            if !(1..=n).contains(&at) || !rows[at - 1].is_empty() {
                return Err(format!("Wrong node number in {key}"));
            }
            rows[at - 1] = row[1..].iter().map(|t| match t.parse::<f64>() {
                Ok(v) if v.abs() <= 1e9 => Ok(v),
                _ => Err(format!("Invalid number in {key}")),
            }).collect::<Result<_, _>>()?;
        }
        Ok(rows)
    }
}

/// Euclidean distance rounded to the nearest integer.
pub fn euclid(a: &[f64], b: &[f64]) -> i64 {
    let (x, y) = (a[0] - b[0], a[1] - b[1]);
    ((x * x + y * y).sqrt() + 0.5) as i64
}

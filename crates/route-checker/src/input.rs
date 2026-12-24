//! Sections of TSPLIB and CVRPLIB files.
use std::collections::HashMap;

pub struct File<'a> {
    pub head: HashMap<&'a str, &'a str>,
    pub sections: HashMap<&'a str, Vec<&'a str>>,
    /// The data lines of the only section whose rows differ in length.
    pub allowed: Vec<Vec<&'a str>>,
    /// Whether a field other than a comment occurs twice. The last one counts.
    pub repeated: bool,
}

impl<'a> File<'a> {
    pub fn read(raw: &'a [u8]) -> Result<Self, String> {
        let text = std::str::from_utf8(raw).map_err(|_| "The input is not UTF-8 text")?;
        let (mut head, mut sections, mut name) = (HashMap::new(), HashMap::<&str, Vec<&str>>::new(), None);
        let (mut allowed, mut repeated) = (Vec::new(), false);
        for line in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
            if line == "EOF" {
                break;
            }
            if line.starts_with(char::is_alphabetic) {
                if let Some((key, value)) = line.split_once(':') {
                    repeated |= head.insert(key.trim(), value.trim()).is_some() && key.trim() != "COMMENT";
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
                if key == "VEHICLES_ALLOWED_CLIENTS_SECTION" {
                    allowed.push(line.split_whitespace().collect());
                }
                sections.entry(key).or_default().extend(line.split_whitespace());
            }
        }
        Ok(Self { head, sections, allowed, repeated })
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

/// A decimal number as written: `value / 10^digits`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Decimal {
    value: i128,
    digits: u32,
}

impl Decimal {
    pub fn read(text: &str) -> Result<Self, String> {
        let wrong = || format!("Invalid number {}", text.chars().take(40).collect::<String>());
        let (number, power) = match text.split_once(['e', 'E']) {
            Some((n, p)) => (n, p.parse::<i32>().ok().filter(|p| p.abs() <= 12).ok_or_else(wrong)?),
            None => (text, 0),
        };
        let (sign, plain) = match number.strip_prefix('-') {
            Some(rest) => (-1, rest),
            None => (1, number.strip_prefix('+').unwrap_or(number)),
        };
        let (whole, part) = plain.split_once('.').unwrap_or((plain, ""));
        let all = format!("{whole}{part}");
        if all.is_empty() || all.len() > 24 || !all.bytes().all(|b| b.is_ascii_digit()) {
            return Err(wrong());
        }
        let mut out = Self { value: sign * all.parse::<i128>().map_err(|_| wrong())?, digits: 0 };
        let digits = part.len() as i32 - power;
        if digits < 0 {
            out.value *= 10i128.pow(-digits as u32);
        } else {
            out.digits = digits as u32;
        }
        while out.digits > 0 && out.value % 10 == 0 {
            out = Self { value: out.value / 10, digits: out.digits - 1 };
        }
        Ok(out)
    }

    /// `scale` times the number, if that is a whole one below 10^15.
    pub fn times(self, scale: i64) -> Result<i64, String> {
        let (value, below) = (self.value * i128::from(scale), 10i128.pow(self.digits));
        if value % below != 0 || (value / below).abs() > 1_000_000_000_000_000 {
            return Err("Expected a whole number after scaling".into());
        }
        Ok((value / below) as i64)
    }

    pub fn digits(self) -> u32 {
        self.digits
    }

    /// `10^digits` times the number, for at least the digits it has.
    pub fn shifted(self, digits: u32) -> Result<i64, String> {
        self.times(10i64.checked_pow(digits).ok_or("Too many digits")?)
    }
}

/// Euclidean distance times `scale`, rounded to the nearest integer or down, from coordinates times
/// `10^digits`. Integers only.
pub fn exact(a: [i64; 2], b: [i64; 2], digits: u32, scale: i64, nearest: bool) -> i64 {
    let square: u128 = (0..2).map(|i| u128::from(a[i].abs_diff(b[i])).pow(2)).sum::<u128>() * (scale as u128).pow(2);
    let below = 10u128.pow(2 * digits);
    if nearest { ((4 * square / below).isqrt() as i64 + 1) / 2 } else { (square / below).isqrt() as i64 }
}

/// Euclidean distance rounded to the nearest integer.
pub fn euclid(a: &[f64], b: &[f64]) -> i64 {
    let (x, y) = (a[0] - b[0], a[1] - b[1]);
    ((x * x + y * y).sqrt() + 0.5) as i64
}

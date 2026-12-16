//! Arithmetic for certificate replay. The parser and the solver keep their
//! original bounds. Only overflowing operations on parsed values promote.
use num_rational::BigRational;
use solver_core::{ModelError, Rational};
use std::{cmp::Ordering, fmt};

#[derive(Clone)]
pub(super) enum Exact {
    Small(Rational),
    Wide(Box<BigRational>),
}

fn lift(q: Rational) -> BigRational {
    // Rational is already reduced and its denominator is strictly positive.
    BigRational::new_raw(q.numerator().into(), q.denominator().into())
}

impl Exact {
    pub const ZERO: Self = Self::Small(Rational::ZERO);

    fn wide(&self) -> BigRational {
        match self {
            Self::Small(q) => lift(*q),
            Self::Wide(q) => (**q).clone(),
        }
    }

    pub fn product(a: Rational, b: Rational) -> Self {
        match a.checked_mul(b) {
            Ok(v) => Self::Small(v),
            Err(_) => Self::Wide(Box::new(lift(a) * lift(b))),
        }
    }

    pub fn plus(&self, other: Self) -> Self {
        if let (Self::Small(a), Self::Small(b)) = (self, &other) {
            if let Ok(v) = a.checked_add(*b) {
                return Self::Small(v);
            }
        }
        Self::Wide(Box::new(self.wide() + other.wide()))
    }

    pub fn compare(&self, other: &Self) -> Ordering {
        if let (Self::Small(a), Self::Small(b)) = (self, other) {
            if let Ok(v) = a.checked_cmp(*b) {
                return v;
            }
        }
        self.wide().cmp(&other.wide())
    }
}

impl PartialEq for Exact {
    fn eq(&self, other: &Self) -> bool {
        self.compare(other).is_eq()
    }
}

impl fmt::Display for Exact {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Small(q) => q.fmt(f),
            Self::Wide(q) => q.fmt(f),
        }
    }
}

pub(super) fn dot(left: &[Rational], right: &[Rational]) -> Result<Exact, ModelError> {
    if left.len() != right.len() {
        return Err(ModelError::unsupported("向量长度不一致。"));
    }
    Ok(left
        .iter()
        .zip(right)
        .fold(Exact::ZERO, |s, (&a, &b)| s.plus(Exact::product(a, b))))
}

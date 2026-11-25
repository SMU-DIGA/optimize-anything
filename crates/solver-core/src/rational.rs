use crate::ModelError;
use std::{cmp::Ordering, fmt, str::FromStr};

/// Reduced exact fraction. Values outside checked i128 operations are rejected.
/// Excluding i128::MIN keeps absolute values and sign normalization checked.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Rational {
    numerator: i128,
    denominator: i128,
}
impl Rational {
    pub const ZERO: Self = Self {
        numerator: 0,
        denominator: 1,
    };
    pub const ONE: Self = Self {
        numerator: 1,
        denominator: 1,
    };
    pub const NEG_ONE: Self = Self {
        numerator: -1,
        denominator: 1,
    };
    pub fn new(numerator: i128, denominator: i128) -> Result<Self, ModelError> {
        if denominator == 0 {
            return Err(ModelError::unsupported("有理数分母不能为 0。"));
        }
        let n = numerator.checked_abs().ok_or_else(limit)?;
        let d = denominator.checked_abs().ok_or_else(limit)?;
        let gcd = gcd(n, d);
        let sign = if (numerator < 0) != (denominator < 0) {
            -1
        } else {
            1
        };
        Ok(Self {
            numerator: (n / gcd) * sign,
            denominator: d / gcd,
        })
    }
    pub fn is_zero(self) -> bool {
        self.numerator == 0
    }
    pub fn is_negative(self) -> bool {
        self.numerator < 0
    }
    pub fn is_integer(self) -> bool {
        self.denominator == 1
    }
    pub fn numerator(self) -> i128 {
        self.numerator
    }
    pub fn denominator(self) -> i128 {
        self.denominator
    }
    pub fn floor(self) -> Result<i128, ModelError> {
        let q = self.numerator / self.denominator;
        if self.numerator < 0 && self.numerator % self.denominator != 0 {
            q.checked_sub(1).ok_or_else(limit)
        } else {
            Ok(q)
        }
    }
    pub fn ceil(self) -> Result<i128, ModelError> {
        let q = self.numerator / self.denominator;
        if self.numerator > 0 && self.numerator % self.denominator != 0 {
            q.checked_add(1).ok_or_else(limit)
        } else {
            Ok(q)
        }
    }
    pub fn checked_neg(self) -> Result<Self, ModelError> {
        Self::new(
            self.numerator.checked_neg().ok_or_else(limit)?,
            self.denominator,
        )
    }
    pub fn checked_add(self, rhs: Self) -> Result<Self, ModelError> {
        if self.is_zero() {
            return Ok(rhs);
        }
        if rhs.is_zero() {
            return Ok(self);
        }
        let g = gcd(self.denominator, rhs.denominator);
        let left = self
            .numerator
            .checked_mul(rhs.denominator / g)
            .ok_or_else(limit)?;
        let right = rhs
            .numerator
            .checked_mul(self.denominator / g)
            .ok_or_else(limit)?;
        let numerator = left.checked_add(right).ok_or_else(limit)?;
        let denominator = (self.denominator / g)
            .checked_mul(rhs.denominator)
            .ok_or_else(limit)?;
        Self::new(numerator, denominator)
    }
    pub fn checked_sub(self, rhs: Self) -> Result<Self, ModelError> {
        self.checked_add(rhs.checked_neg()?)
    }
    pub fn checked_mul(self, rhs: Self) -> Result<Self, ModelError> {
        if self.is_zero() || rhs.is_zero() {
            return Ok(Self::ZERO);
        }
        if self == Self::ONE {
            return Ok(rhs);
        }
        if rhs == Self::ONE {
            return Ok(self);
        }
        let g1 = gcd(
            self.numerator.checked_abs().ok_or_else(limit)?,
            rhs.denominator,
        );
        let g2 = gcd(
            rhs.numerator.checked_abs().ok_or_else(limit)?,
            self.denominator,
        );
        Self::new(
            (self.numerator / g1)
                .checked_mul(rhs.numerator / g2)
                .ok_or_else(limit)?,
            (self.denominator / g2)
                .checked_mul(rhs.denominator / g1)
                .ok_or_else(limit)?,
        )
    }
    pub fn checked_div(self, rhs: Self) -> Result<Self, ModelError> {
        if rhs.is_zero() {
            return Err(ModelError::unsupported("精确算术遇到除零。"));
        }
        self.checked_mul(Self::new(rhs.denominator, rhs.numerator)?)
    }
    pub fn checked_cmp(self, rhs: Self) -> Result<Ordering, ModelError> {
        if self == rhs {
            return Ok(Ordering::Equal);
        }
        if self.is_negative() != rhs.is_negative() {
            return Ok(self.numerator.cmp(&rhs.numerator));
        }
        let g = gcd(self.denominator, rhs.denominator);
        let left = self
            .numerator
            .checked_mul(rhs.denominator / g)
            .ok_or_else(limit)?;
        let right = rhs
            .numerator
            .checked_mul(self.denominator / g)
            .ok_or_else(limit)?;
        Ok(left.cmp(&right))
    }
}
fn gcd(mut a: i128, mut b: i128) -> i128 {
    while b != 0 {
        let r = a % b;
        a = b;
        b = r;
    }
    a
}
fn limit() -> ModelError {
    ModelError::arithmetic("超出精确 i128 算术范围；结果未知，未使用浮点近似。")
}
fn integer(text: &str) -> Result<i128, ModelError> {
    let digits = text
        .strip_prefix('-')
        .or_else(|| text.strip_prefix('+'))
        .unwrap_or(text);
    if digits.is_empty() || !digits.bytes().all(|c| c.is_ascii_digit()) {
        return Err(ModelError::unsupported(
            "数值必须为整数、十进制或整数分数；不支持 NaN/Inf/科学计数法。",
        ));
    }
    text.parse().map_err(|_| limit())
}
impl FromStr for Rational {
    type Err = ModelError;
    fn from_str(input: &str) -> Result<Self, Self::Err> {
        let text = input.trim();
        if text.len() > 160 {
            return Err(ModelError::arithmetic(
                "数值字符串过长；超出本原型的精确算术输入预算。",
            ));
        }
        if let Some((n, d)) = text.split_once('/') {
            return Self::new(integer(n.trim())?, integer(d.trim())?);
        }
        if let Some((whole, fraction)) = text.split_once('.') {
            let negative = whole.starts_with('-');
            let unsigned = whole
                .strip_prefix('-')
                .or_else(|| whole.strip_prefix('+'))
                .unwrap_or(whole);
            if (!unsigned.is_empty() && !unsigned.bytes().all(|c| c.is_ascii_digit()))
                || fraction.is_empty()
                || !fraction.bytes().all(|c| c.is_ascii_digit())
            {
                return Err(ModelError::unsupported("无效的十进制数值。"));
            }
            let magnitude = format!("{unsigned}{fraction}");
            let numerator = integer(&magnitude)?;
            let denominator = 10_i128
                .checked_pow(fraction.len() as u32)
                .ok_or_else(limit)?;
            Self::new(
                if negative {
                    numerator.checked_neg().ok_or_else(limit)?
                } else {
                    numerator
                },
                denominator,
            )
        } else {
            Self::new(integer(text)?, 1)
        }
    }
}
impl fmt::Display for Rational {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.denominator == 1 {
            write!(f, "{}", self.numerator)
        } else {
            write!(f, "{}/{}", self.numerator, self.denominator)
        }
    }
}

// Generated from crates/solver-core/src/rational.rs; run verify.py --refresh.
// Only the function set in the receipt is verified, under listed preconditions.
use vstd::prelude::*;
verus! {
// Ghost-only mathematical specification and proved lemmas. No executable code.
spec fn euclid(a: int, b: int) -> int
    decreases b,
{
    if b <= 0 { a } else { euclid(b, a % b) }
}
proof fn common_divisor_step(a: int, b: int, d: int)
    requires a >= 0, b > 0, d > 0,
    ensures
        (a % d == 0 && b % d == 0) <==> (b % d == 0 && (a % b) % d == 0),
{
    if b % d == 0 {
        vstd::arithmetic::div_mod::lemma_mul_mod_noop_left(b, a / b, d);
        vstd::arithmetic::div_mod::lemma_sub_mod_noop(a, b * (a / b), d);
        vstd::arithmetic::div_mod::lemma_fundamental_div_mod(a, b);
        assert(b * (a / b) == (a / b) * b) by(nonlinear_arith);
        assert((b % d) * (a / b) == 0) by(nonlinear_arith) requires b % d == 0;
        assert((b * (a / b)) % d == 0);
        vstd::arithmetic::div_mod::lemma_mod_twice(a, d);
        assert((a % b) % d == a % d);
    }
}
proof fn euclid_divisors(a: int, b: int, d: int)
    requires a >= 0, b >= 0, d > 0,
    ensures (euclid(a, b) % d == 0) <==> (a % d == 0 && b % d == 0),
    decreases b,
{
    if b > 0 {
        common_divisor_step(a, b, d);
        euclid_divisors(b, a % b, d);
    }
}
proof fn euclid_positive(a: int, b: int)
    requires a >= 0, b >= 0, a > 0 || b > 0,
    ensures euclid(a, b) > 0,
    decreases b,
{
    if b > 0 { euclid_positive(b, a % b); }
}
proof fn euclid_greatest(a: int, b: int)
    requires a >= 0, b >= 0, a > 0 || b > 0,
    ensures
        euclid(a, b) > 0,
        a % euclid(a, b) == 0,
        b % euclid(a, b) == 0,
        forall|d: int| d > 0 && #[trigger] (a % d) == 0 && #[trigger] (b % d) == 0 ==> d <= euclid(a, b),
{
    euclid_positive(a, b);
    let g = euclid(a, b);
    euclid_divisors(a, b, g);
    assert forall|d: int| d > 0 && #[trigger] (a % d) == 0 && #[trigger] (b % d) == 0 implies d <= g by {
        euclid_divisors(a, b, d);
        vstd::arithmetic::div_mod::lemma_mod_is_zero(g as nat, d as nat);
    }
}


pub struct Rational { numerator: i128, denominator: i128, }
impl Rational {
pub fn is_zero(self) -> (result: bool)
    ensures result == (self.numerator == 0),
{
        self.numerator == 0
    }
pub fn is_negative(self) -> (result: bool)
    ensures result == (self.numerator < 0),
{
        self.numerator < 0
    }
pub fn is_integer(self) -> (result: bool)
    ensures result == (self.denominator == 1),
{
        self.denominator == 1
    }
pub fn numerator(self) -> (result: i128)
    ensures result == self.numerator,
{
        self.numerator
    }
pub fn denominator(self) -> (result: i128)
    ensures result == self.denominator,
{
        self.denominator
    }
}
fn gcd(mut a: i128, mut b: i128) -> (result: i128)
    requires a >= 0, b >= 0,
    ensures
        result == euclid(a as int, b as int), result >= 0,
        (a == 0 && b == 0) ==> result == 0,
        (a > 0 || b > 0) ==> (
            result > 0 && a % result == 0 && b % result == 0 &&
            forall|d: int| d > 0 && #[trigger] (a % d) == 0 && #[trigger] (b % d) == 0 ==> d <= result
        ),
{
/* OA_GHOST_BEGIN */
    let ghost original = euclid(a as int, b as int);
    proof { if a > 0 || b > 0 { euclid_greatest(a as int, b as int); } }
/* OA_GHOST_END */

    while b != 0
/* OA_GHOST_BEGIN */
        invariant a >= 0, b >= 0, euclid(a as int, b as int) == original,
        decreases b,
/* OA_GHOST_END */
 {
        let r = a % b;
        a = b;
        b = r;
    }
    a
}
}
fn main() {}

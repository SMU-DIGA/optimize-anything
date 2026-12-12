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

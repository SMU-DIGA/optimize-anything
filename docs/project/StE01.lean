import Std

/-!
# A global optimality certificate for a bilinear program

Download this file and run `lean StE01.lean` with Lean 4.34.1. Only the
bundled standard library is required. With elan, the command from the
repository root is

    lean +leanprover/lean4:v4.34.1 docs/project/StE01.lean

Both theorems should pass. The final commands list their logical
dependencies so readers can check which axioms the proofs use.

## Model and scope

The source is MINLPLib's st_e01, https://minlplib.org/gms/st_e01.gms
SHA-256 of the source used for this example
8a9b6c590f1b142b1436040ed94bdbced0b5c8fba8edfba46d6d99a95e18bce9

Minimize z subject to 0 ≤ x ≤ 6, 0 ≤ y ≤ 4, x*y ≤ 4 and x+y+z = 0.
The variables x, y and z correspond to x1, x2 and objvar in the GAMS file.

The model was transcribed by hand. Lean checks the mathematical claims
below over any linearly ordered field. Comparing this transcription with
the source remains a separate check. The proof makes no assumptions about
the solver, its search procedure or a published optimum.
-/

open Std Lean.Grind

namespace BilinearBox

variable {R : Type} [Field R] [LE R] [LT R] [LawfulOrderLT R]
  [IsLinearOrder R] [OrderedRing R]

/-- Generalize the two box limits to a and b, and the product limit to c. -/
def feasible (a b c x y z : R) : Prop :=
  0 ≤ x ∧ x ≤ a ∧ 0 ≤ y ∧ y ≤ b ∧ x * y ≤ c ∧ x + y + z = 0

/-- If a > 0 and a ≥ b, a witness t in [0,b] with a*t = c certifies
    that (a,t) is feasible and attains the global minimum of z. -/
theorem cornerOptimal (a b c t : R)
    (ha : 0 < a) (hba : b ≤ a) (ht : 0 ≤ t) (htb : t ≤ b) (hc : a * t = c) :
    feasible a b c a t (-(a + t)) ∧
    ∀ x y z : R, feasible a b c x y z → -(a + t) ≤ z := by
  constructor
  · -- First verify the proposed point.
    unfold feasible
    grind
  · -- Now bound the objective of every feasible point.
    intro x y z h
    obtain ⟨_, hx, _, hy, hxy, hz⟩ := h
    have hbox : 0 ≤ (a - x) * (a - y) := OrderedRing.mul_nonneg (by grind) (by grind)
    -- Each summand on the left is nonnegative. Their sum equals a times
    -- the difference between the arbitrary objective z and our candidate.
    have cert : (a - x) * (a - y) + (c - x * y) = a * (a + t + z) := by
      rw [← hc, show z = -(x + y) by grind]
      grind
    have nonneg : 0 ≤ a * (a + t + z) := by
      rw [← cert]
      grind
    -- A smaller objective would make that same product negative.
    apply Classical.byContradiction
    intro hneg
    have neg : a * (a + t + z) < a * 0 :=
      OrderedRing.mul_lt_mul_of_pos_left (by grind) ha
    grind

/-- For st_e01 the witness (6, 2/3) attains the lower bound −20/3. -/
theorem stE01Optimal :
    feasible (6 : R) 4 4 6 (2 / 3) (-(20 / 3)) ∧
    ∀ x y z : R, feasible 6 4 4 x y z → -(20 / 3 : R) ≤ z := by
  have h := cornerOptimal (6 : R) 4 4 (2 / 3) (by grind) (by grind) (by grind)
    (by grind) (by grind)
  rw [show (20 / 3 : R) = 6 + 2 / 3 by grind]
  exact h

#print axioms BilinearBox.cornerOptimal
#print axioms BilinearBox.stE01Optimal

end BilinearBox

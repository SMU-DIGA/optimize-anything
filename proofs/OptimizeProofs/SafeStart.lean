/-!
A guarantee for the first plan is a guarantee for the last one.

The search after the start is an arbitrary function. Each of its proposals has to pass a test and
to be no dearer than the plan it replaces.
-/

namespace OptimizeProofs.SafeStart

variable {P : Type}

def improve (cost : P → Rat) (accept : P → Bool) (start : P) (next : Nat → P → P) : Nat → P
  | 0 => start
  | n + 1 =>
    let old := improve cost accept start next n
    let new := next n old
    if accept new && decide (cost new ≤ cost old) then new else old

theorem improve_keeps {cost : P → Rat} {accept : P → Bool} {start : P} {Good : P → Prop} (sound : ∀ p, accept p = true → Good p)
    (first : Good start) (next : Nat → P → P) (n : Nat) :
    Good (improve cost accept start next n) ∧ cost (improve cost accept start next n) ≤ cost start := by
  induction n with
  | zero => exact ⟨first, Rat.le_refl⟩
  | succ n ih =>
    simp only [improve]
    split
    · next h =>
      simp only [Bool.and_eq_true, decide_eq_true_eq] at h
      exact ⟨sound _ h.1, Rat.le_trans h.2 ih.2⟩
    · exact ih

end OptimizeProofs.SafeStart

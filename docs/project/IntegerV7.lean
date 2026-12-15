import Std
import Init.Data.Rat.Lemmas

/-!
# An exact root relaxation bound for integer programs

Run `lean IntegerV7.lean` with Lean 4.34.1 and its bundled libraries.
Variables are nonnegative rationals. Each has an explicit upper bound or
no upper bound. The theorem covers all points in this relaxation, hence
every feasible mixed-integer point. The row pricing lemmas follow NetlibV6.

The proof covers the rational bound and optional objective lattice rounding.
It excludes parsing, solver implementations and the exhaustive residual rule.
-/

namespace IntegerV7

abbrev Vec := Nat → Rat

def dot : Nat → Vec → Vec → Rat
  | 0, _, _ => 0
  | k+1, u, v => dot k u v + u k * v k

private theorem dot_le (k : Nat) (a b c d : Vec)
    (h : ∀ i : Fin k, a i * b i ≤ c i * d i) : dot k a b ≤ dot k c d := by
  induction k with
  | zero => exact Rat.le_refl
  | succ k ih =>
    have prev := ih fun i => h i.castSucc
    have last := h (Fin.last k)
    exact Rat.le_trans (Rat.add_le_add_right.mpr prev) (Rat.add_le_add_left.mpr last)

private theorem add_row (n : Nat) (a r x : Vec) (p : Rat) :
    dot n (fun j => a j + p * r j) x = dot n a x + p * dot n r x := by
  induction n with
  | zero => simp [dot, Rat.add_zero]
  | succ n ih =>
    simp only [dot, ih, Rat.add_mul, Rat.mul_add, Rat.mul_assoc]
    simp only [Rat.add_assoc, Rat.add_comm, Rat.add_left_comm]

/-- Collecting the priced rows by column gives the same total as pricing
    each constraint separately. -/
theorem transpose (m n : Nat) (A : Nat → Vec) (x y : Vec) :
    dot m y (fun i => dot n (A i) x) =
    dot n (fun j => dot m y (fun i => A i j)) x := by
  induction m with
  | zero =>
    simp only [dot]
    induction n with
    | zero => rfl
    | succ n ih => simp only [dot, ← ih, Rat.zero_mul, Rat.add_zero]
  | succ m ih => simp only [dot, ih, add_row]

inductive Sense where
  | E | G | L

def holds (a b : Rat) : Sense → Bool
  | .E => decide (a = b)
  | .G => decide (b ≤ a)
  | .L => decide (a ≤ b)

def signOK (p : Rat) : Sense → Bool
  | .E => true
  | .G => decide (0 ≤ p)
  | .L => decide (p ≤ 0)

private theorem price_row (a b p : Rat) (s : Sense)
    (row : holds a b s) (sign : signOK p s) : p * b ≤ p * a := by
  cases s <;> simp only [holds, signOK, decide_eq_true_eq] at row sign
  · rw [row]
    exact Rat.le_refl
  · exact Rat.mul_le_mul_of_nonneg_left row sign
  · have hp : 0 ≤ -p := by simpa using Rat.neg_le_neg sign
    have h := Rat.mul_le_mul_of_nonneg_left row hp
    simpa only [Rat.neg_mul, Rat.neg_le_neg_iff] using h

structure LP where
  m : Nat
  n : Nat
  A : Nat → Vec
  sense : Nat → Sense
  b : Vec
  c : Vec
  upper : Nat → Option Rat

def within (v : Rat) : Option Rat → Bool
  | none => true
  | some u => decide (v ≤ u)

abbrev Feasible (P : LP) (x : Vec) : Prop :=
  (∀ j : Fin P.n, 0 ≤ x j ∧ within (x j) (P.upper j)) ∧
  (∀ i : Fin P.m, holds (dot P.n (P.A i) x) (P.b i) (P.sense i))

def priced (P : LP) (y : Vec) : Vec :=
  fun j => dot P.m y (fun i => P.A i j)

def reduced (P : LP) (y : Vec) : Vec :=
  fun j => P.c j - priced P y j

/-- Without an upper bound the reduced cost must be nonnegative. -/
def admissible (r : Rat) : Option Rat → Bool
  | none => decide (0 ≤ r)
  | some _ => true

def endpoint (r : Rat) (u : Option Rat) : Rat :=
  if r < 0 then u.getD 0 else 0

private theorem price_column (r v : Rat) (u : Option Rat) (hv : 0 ≤ v)
    (valid : within v u) (ok : admissible r u) :
    r * endpoint r u ≤ r * v := by
  unfold endpoint
  split
  · rename_i h
    cases u with
    | none =>
      simp only [admissible, decide_eq_true_eq] at ok
      exact False.elim ((Rat.not_lt.mpr ok) h)
    | some bound =>
      simp only [within, decide_eq_true_eq] at valid
      have hr : 0 ≤ -r := by simpa using Rat.neg_le_neg (Rat.le_of_lt h)
      have hyp := Rat.mul_le_mul_of_nonneg_left valid hr
      simpa only [Option.getD, Rat.neg_mul, Rat.neg_le_neg_iff] using hyp
  · rename_i h
    exact Rat.mul_le_mul_of_nonneg_left hv (Rat.not_lt.mp h)

abbrev ValidPrices (P : LP) (y : Vec) : Prop :=
  (∀ i : Fin P.m, signOK (y i) (P.sense i)) ∧
  (∀ j : Fin P.n, admissible (reduced P y j) (P.upper j))

/-- bᵀy plus the minimum contribution of each reduced cost on its interval. -/
def lower (P : LP) (y : Vec) : Rat :=
  dot P.m y P.b + dot P.n (reduced P y) (fun j => endpoint (reduced P y j) (P.upper j))

theorem root_bound (P : LP) (y x : Vec) (hy : ValidPrices P y) (hx : Feasible P x) :
    lower P y ≤ dot P.n P.c x := by
  have rows : dot P.m y P.b ≤ dot P.n (priced P y) x := by
    unfold priced
    rw [← transpose]
    exact dot_le _ _ _ _ _ fun i => price_row _ _ _ _ (hx.2 i) (hy.1 i)
  have cols : dot P.n (reduced P y) (fun j => endpoint (reduced P y j) (P.upper j))
              ≤ dot P.n (reduced P y) x :=
    dot_le _ _ _ _ _ fun j => price_column _ _ _ (hx.1 j).1 (hx.1 j).2 (hy.2 j)
  have total : dot P.n (priced P y) x + dot P.n (reduced P y) x = dot P.n P.c x := by
    rw [Rat.add_comm]
    have combined := add_row P.n (reduced P y) (priced P y) x 1
    simp only [reduced, Rat.one_mul, Rat.sub_add_cancel] at combined
    exact combined.symm
  unfold lower
  rw [← total]
  exact Rat.le_trans (Rat.add_le_add_right.mpr rows) (Rat.add_le_add_left.mpr cols)

def verify (P : LP) (y : Vec) (bound : Rat) : Bool :=
  decide (ValidPrices P y ∧ lower P y = bound)

theorem certificate_sound (P : LP) (y : Vec) (bound : Rat) (ok : verify P y bound) :
    ∀ x, Feasible P x → bound ≤ dot P.n P.c x := by
  simp only [verify, decide_eq_true_eq] at ok
  rw [← ok.2]
  exact fun x hx => root_bound P y x ok.1 hx

def rounded (q L : Rat) : Rat := q * ((L / q).ceil : Rat)

/-- A lower bound may be rounded up to the next attainable lattice point. -/
theorem lattice_bound (q L cost : Rat) (hq : 0 < q) (hL : L ≤ cost)
    (hc : ∃ t : Int, cost = q * (t : Rat)) : rounded q L ≤ cost := by
  obtain ⟨t, rfl⟩ := hc
  apply Rat.mul_le_mul_of_nonneg_left _ (Rat.le_of_lt hq)
  apply Rat.intCast_le_intCast.mpr
  apply Rat.ceil_le_iff.mpr
  apply Rat.le_of_mul_le_mul_right _ hq
  rw [Rat.div_mul_cancel (Rat.ne_of_gt hq), Rat.mul_comm (t : Rat)]
  exact hL

abbrev IntegralAt (n : Nat) (integer : Nat → Bool) (x : Vec) : Prop :=
  ∀ j : Fin n, integer j → x j = ((x j).floor : Rat)

/-- Integer variables may have any multiple of q as coefficient. Continuous
    variables must have zero cost. The choice q = 1 covers integral costs. -/
abbrev CostGrid (n : Nat) (integer : Nat → Bool) (c : Vec) (q : Rat) : Prop :=
  ∀ j : Fin n, if integer j then c j = q * ((c j / q).floor : Rat) else c j = 0

theorem objective_lattice (n : Nat) (integer : Nat → Bool) (c x : Vec) (q : Rat)
    (hc : CostGrid n integer c q) (hx : IntegralAt n integer x) :
    ∃ t : Int, dot n c x = q * (t : Rat) := by
  induction n with
  | zero => exact ⟨0, by simp [dot, Rat.mul_zero]⟩
  | succ n ih =>
    obtain ⟨u, hu⟩ := ih (fun i => hc i.castSucc) (fun i => hx i.castSucc)
    have last : ∃ v : Int, c n * x n = q * (v : Rat) := by
      have cn : if integer n then c n = q * ((c n / q).floor : Rat) else c n = 0 :=
        hc (Fin.last n)
      split at cn
      · rename_i hi
        have xn : x n = ((x n).floor : Rat) := hx (Fin.last n) hi
        refine ⟨(c n / q).floor * (x n).floor, ?_⟩
        rw [Rat.intCast_mul, ← Rat.mul_assoc, ← cn, ← xn]
      · exact ⟨0, by rw [cn, Rat.zero_mul, Rat.intCast_zero, Rat.mul_zero]⟩
    obtain ⟨v, hv⟩ := last
    exact ⟨u + v, by rw [dot, hu, hv, Rat.intCast_add, Rat.mul_add]⟩

def verifyLattice (P : LP) (integer : Nat → Bool) (y : Vec) (q bound : Rat) : Bool :=
  decide (ValidPrices P y ∧ 0 < q ∧ CostGrid P.n integer P.c q ∧
          rounded q (lower P y) = bound)

theorem lattice_sound (P : LP) (integer : Nat → Bool) (y : Vec) (q bound : Rat)
    (ok : verifyLattice P integer y q bound) :
    ∀ x, Feasible P x → IntegralAt P.n integer x → bound ≤ dot P.n P.c x := by
  simp only [verifyLattice, decide_eq_true_eq] at ok
  obtain ⟨hy, hq, hc, rfl⟩ := ok
  intro x hx hi
  exact lattice_bound _ _ _ hq (root_bound P y x hy hx) (objective_lattice _ _ _ _ _ hc hi)

/- Minimize 2a + 5b with a + b ≥ 4, 0 ≤ a ≤ 3, b ≥ 0.
   Price 5 proves 20 on the row. Column a has reduced cost −3 and
   contributes −9 at its upper bound, giving 11, attained at (3, 1). -/
def sample : LP where
  m := 1
  n := 2
  A _ _ := 1
  sense _ := .G
  b _ := 4
  c j := if j == 0 then 2 else 5
  upper j := if j == 0 then some 3 else none

def point : Vec := fun j => if j == 0 then 3 else 1
def prices : Vec := fun _ => 5

theorem example_optimal :
    Feasible sample point ∧ dot sample.n sample.c point = 11 ∧
    ∀ z, Feasible sample z → 11 ≤ dot sample.n sample.c z :=
  ⟨by decide +kernel, by decide +kernel, certificate_sound sample prices 11 (by decide +kernel)⟩

-- Ignoring the upper-bound charge would claim the false bound 20.
example : verify sample prices 20 = false := by decide +kernel
-- Removing the upper bound makes the negative reduced cost inadmissible.
example : verify { sample with upper := fun _ => none } prices 11 = false := by decide +kernel

/- Minimize (3/2)x with 2x ≥ 3 and x a nonnegative integer.
   The relaxation gives 9/4, which rounds up to 3 on the 3/2 grid. -/
def scaled : LP where
  m := 1
  n := 1
  A _ _ := 2
  sense _ := .G
  b _ := 3
  c _ := 3/2
  upper _ := none

theorem scaled_bound : ∀ x, Feasible scaled x → IntegralAt scaled.n (fun _ => true) x →
    3 ≤ dot scaled.n scaled.c x :=
  lattice_sound scaled (fun _ => true) (fun _ => 3/4) (3/2) 3 (by decide +kernel)

-- The unrounded objective 9/4 is attainable when x is continuous.
example : verifyLattice scaled (fun _ => false) (fun _ => 3/4) (3/2) 3 = false := by decide +kernel
-- Step 2 does not divide the cost. Rounding to 4 would exceed the integer optimum.
example : verifyLattice scaled (fun _ => true) (fun _ => 3/4) 2 4 = false := by decide +kernel
example : rounded (3/2) (-9/4) = -3/2 := by decide +kernel

#print axioms IntegerV7.root_bound
#print axioms IntegerV7.certificate_sound
#print axioms IntegerV7.lattice_bound
#print axioms IntegerV7.objective_lattice
#print axioms IntegerV7.lattice_sound
#print axioms IntegerV7.example_optimal
#print axioms IntegerV7.scaled_bound

end IntegerV7

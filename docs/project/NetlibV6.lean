import Std
import Init.Data.Rat.Lemmas

/-!
# A lower bound and an exact optimum for linear minimization

Run `lean NetlibV6.lean` with Lean 4.34.1 and its bundled libraries.
The model has nonnegative rational variables and no assumed upper bounds.
Rows may be equalities, lower bounds or upper bounds. Only the stated
numbers of rows and columns enter the sums.

The proof covers the mathematical certificate encoded here. MPS parsing,
file translation, Python and Rust implementations are outside its scope.
-/

namespace NetlibV6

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

abbrev Feasible (P : LP) (x : Vec) : Prop :=
  (∀ j : Fin P.n, 0 ≤ x j) ∧
  (∀ i : Fin P.m, holds (dot P.n (P.A i) x) (P.b i) (P.sense i))

abbrev DualFeasible (P : LP) (y : Vec) : Prop :=
  (∀ i : Fin P.m, signOK (y i) (P.sense i)) ∧
  (∀ j : Fin P.n, dot P.m y (fun i => P.A i j) ≤ P.c j)

theorem weak_duality (P : LP) (x y : Vec)
    (hx : Feasible P x) (hy : DualFeasible P y) :
    dot P.m y P.b ≤ dot P.n P.c x := by
  calc
    _ ≤ dot P.m y (fun i => dot P.n (P.A i) x) :=
      dot_le _ _ _ _ _ fun i => price_row _ _ _ _ (hx.2 i) (hy.1 i)
    _ = dot P.n (fun j => dot P.m y (fun i => P.A i j)) x := transpose _ _ _ _ _
    _ ≤ _ := dot_le _ _ _ _ _ fun j => Rat.mul_le_mul_of_nonneg_right (hy.2 j) (hx.1 j)

/-- Recompute both objectives and compare each with the proposed value. -/
def verify (P : LP) (x y : Vec) (value : Rat) : Bool :=
  decide (Feasible P x ∧ DualFeasible P y ∧
    dot P.n P.c x = value ∧ dot P.m y P.b = value)

theorem optimality_sound (P : LP) (x y : Vec) (value : Rat)
    (ok : verify P x y value = true) :
    Feasible P x ∧ dot P.n P.c x = value ∧
    ∀ z, Feasible P z → value ≤ dot P.n P.c z := by
  simp only [verify, decide_eq_true_eq] at ok
  obtain ⟨hx, hy, cost, bound⟩ := ok
  refine ⟨hx, cost, ?_⟩
  intro z hz
  rw [← bound]
  exact weak_duality P z y hz hy

/- Minimize 3a + b + z with a+b = 3, a-b ≥ 0, b ≤ 3/2 and a,b,z ≥ 0.
   The unused column z can grow arbitrarily large. Its reduced cost is 1. -/
def triple (u v w : Rat) : Vec := fun j => if j = 0 then u else if j = 1 then v else w

def sample : LP where
  m := 3
  n := 3
  A i := if i = 0 then triple 1 1 0 else if i = 1 then triple 1 (-1) 0 else triple 0 1 0
  sense i := if i = 0 then .E else if i = 1 then .G else .L
  b := triple 3 0 (3/2)
  c := triple 3 1 1

def point := triple (3/2) (3/2) 0
def prices := triple (9/4) (3/4) (-1/2)

theorem example_optimal :
    Feasible sample point ∧ dot sample.n sample.c point = 6 ∧
    ∀ z, Feasible sample z → 6 ≤ dot sample.n sample.c z :=
  optimality_sound sample point prices 6 (by decide +kernel)

-- Matching objective values cannot excuse an invalid sign or a negative reduced cost.
example : verify sample point (triple (3/2) (3/2) 1) 6 = false := by decide +kernel
example : verify { sample with c := triple 3 1 (-1) } point prices 6 = false := by decide +kernel

#print axioms NetlibV6.weak_duality
#print axioms NetlibV6.optimality_sound
#print axioms NetlibV6.example_optimal

end NetlibV6

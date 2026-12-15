import Std
import Init.Data.Rat.Lemmas

/-!
# Certifying a lower bound by exhaustive integer splits

Each leaf supplies rational prices for the original rows. We evaluate the
reduced costs at endpoints of the box on that path. The two children of a
split cover all integral values of that column. A common bound at all leaves
therefore holds globally, regardless of the search order or stopping rule.

This standalone file reuses the rational algebra and row conventions of
IntegerV7.lean. The kernel checks the mathematical tree. The MPS parser,
preorder decoder and floating point search are outside the theorem.
-/

namespace MixedV10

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
  integer : Nat → Bool

structure Bounds where
  lo : Vec
  hi : Nat → Option Rat

def within (v : Rat) : Option Rat → Bool
  | none => true
  | some u => decide (v ≤ u)

abbrev InBox (P : LP) (B : Bounds) (x : Vec) : Prop :=
  ∀ j : Fin P.n, B.lo j ≤ x j ∧ within (x j) (B.hi j)

abbrev Feasible (P : LP) (x : Vec) : Prop :=
  (∀ i : Fin P.m, holds (dot P.n (P.A i) x) (P.b i) (P.sense i)) ∧
  (∀ j : Fin P.n, P.integer j → x j = ((x j).floor : Rat))

def priced (P : LP) (y : Vec) : Vec :=
  fun j => dot P.m y (fun i => P.A i j)

def reduced (P : LP) (y : Vec) : Vec :=
  fun j => P.c j - priced P y j

/-- Without an upper bound the reduced cost must be nonnegative. -/
def admissible (r : Rat) : Option Rat → Bool
  | none => decide (0 ≤ r)
  | some _ => true

def endpoint (r lo : Rat) (u : Option Rat) : Rat :=
  if r < 0 then u.getD 0 else lo

private theorem price_column (r lo v : Rat) (u : Option Rat) (hv : lo ≤ v)
    (valid : within v u) (ok : admissible r u) :
    r * endpoint r lo u ≤ r * v := by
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

def lower (P : LP) (B : Bounds) (y : Vec) : Rat :=
  dot P.m y P.b +
  dot P.n (reduced P y) (fun j => endpoint (reduced P y j) (B.lo j) (B.hi j))

abbrev ValidPrices (P : LP) (B : Bounds) (y : Vec) : Prop :=
  (∀ i : Fin P.m, signOK (y i) (P.sense i)) ∧
  (∀ j : Fin P.n, admissible (reduced P y j) (B.hi j))

theorem leaf_bound (P : LP) (B : Bounds) (y x : Vec)
    (hy : ValidPrices P B y) (hx : Feasible P x) (hb : InBox P B x) :
    lower P B y ≤ dot P.n P.c x := by
  have rows : dot P.m y P.b ≤ dot P.n (priced P y) x := by
    unfold priced
    rw [← transpose]
    exact dot_le _ _ _ _ _ fun i => price_row _ _ _ _ (hx.1 i) (hy.1 i)
  have cols : dot P.n (reduced P y)
      (fun j => endpoint (reduced P y j) (B.lo j) (B.hi j)) ≤ dot P.n (reduced P y) x :=
    dot_le _ _ _ _ _ fun j => price_column _ _ _ _ (hb j).1 (hb j).2 (hy.2 j)
  have total : dot P.n (priced P y) x + dot P.n (reduced P y) x = dot P.n P.c x := by
    rw [Rat.add_comm]
    have combined := add_row P.n (reduced P y) (priced P y) x 1
    simp only [reduced, Rat.one_mul, Rat.sub_add_cancel] at combined
    exact combined.symm
  unfold lower
  rw [← total]
  exact Rat.le_trans (Rat.add_le_add_right.mpr rows) (Rat.add_le_add_left.mpr cols)

inductive Tree where
  | leaf (y : Vec)
  | split (j : Nat) (k : Int) (left right : Tree)

def upperChild (B : Bounds) (j : Nat) (k : Int) : Bounds :=
  { B with hi := fun i => if i = j then some (k : Rat) else B.hi i }

def lowerChild (B : Bounds) (j : Nat) (k : Int) : Bounds :=
  { B with lo := fun i => if i = j then ((k+1 : Int) : Rat) else B.lo i }

def check (P : LP) (target : Rat) (B : Bounds) : Tree → Bool
  | .leaf y => decide (ValidPrices P B y ∧ target ≤ lower P B y)
  | .split j k a b =>
    decide (j < P.n) && P.integer j &&
    check P target (upperChild B j k) a && check P target (lowerChild B j k) b

theorem sound (P : LP) (target : Rat) (B : Bounds) (t : Tree)
    (ok : check P target B t) (x : Vec) (hx : Feasible P x) (hb : InBox P B x) :
    target ≤ dot P.n P.c x := by
  induction t generalizing B with
  | leaf y =>
    simp only [check, decide_eq_true_eq] at ok
    exact Rat.le_trans ok.2 (leaf_bound P B y x ok.1 hx hb)
  | split j k a b left right =>
    simp only [check, Bool.and_eq_true, decide_eq_true_eq] at ok
    obtain ⟨⟨⟨hj, hi⟩, ha⟩, hd⟩ := ok
    have eq : x j = ((x j).floor : Rat) := hx.2 ⟨j, hj⟩ hi
    by_cases h : (x j).floor ≤ k
    · apply left _ ha
      intro i
      refine ⟨(hb i).1, ?_⟩
      by_cases e : i.val = j
      · have le : x j ≤ (k : Rat) := eq ▸ Rat.intCast_le_intCast.mpr h
        simpa only [upperChild, e, ite_true, within, decide_eq_true_eq] using le
      · simpa only [upperChild, ite_eq_right e] using (hb i).2
    · apply right _ hd
      intro i
      refine ⟨?_, (hb i).2⟩
      by_cases e : i.val = j
      · have h' : k + 1 ≤ (x j).floor := by omega
        have le : ((k+1 : Int) : Rat) ≤ x j := eq ▸ Rat.intCast_le_intCast.mpr h'
        simpa only [lowerChild, e, ite_true] using le
      · simpa only [lowerChild, ite_eq_right e] using (hb i).1

#print axioms sound
end MixedV10

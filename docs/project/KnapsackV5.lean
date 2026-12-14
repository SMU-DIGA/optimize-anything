import Std
import Init.Data.Rat.Lemmas

/-!
# Checking a binary knapsack proof with exact rational prices

Run `lean KnapsackV5.lean` with Lean 4.34.1 and its bundled libraries.
Maximize the profit of selected items subject to a single capacity constraint.
A branch fixes an item to zero or one. A leaf proves either an upper bound
on the profit or that the items already selected exceed capacity.

The theorem concerns the mathematical certificate. It does not verify the
Rust implementation, its arithmetic limits, or a translation from a file.
-/

namespace KnapsackV5

/-- Only the first n entries are used. -/
abbrev Vec := Nat → Rat

def dot : Nat → Vec → Vec → Rat
  | 0, _, _ => 0
  | n+1, a, b => dot n a b + a n * b n

def InBox (n : Nat) (lo hi x : Vec) : Prop :=
  ∀ i, i < n → lo i ≤ x i ∧ x i ≤ hi i

def Feasible (n : Nat) (weight : Vec) (capacity : Rat) (x : Vec) : Prop :=
  (∀ i, i < n → x i = 0 ∨ x i = 1) ∧ dot n weight x ≤ capacity

/-- At price q the reduced profit r of an item is profit minus q times weight.
    To bound r times its quantity, choose the endpoint favored by its sign. -/
def endpoint (r l u : Rat) : Rat := if 0 ≤ r then u else l

theorem endpoint_bound (r l u z : Rat) (hl : l ≤ z) (hu : z ≤ u) :
    r * z ≤ r * endpoint r l u := by
  unfold endpoint
  split
  · exact Rat.mul_le_mul_of_nonneg_left hu (by assumption)
  · have h : 0 ≤ -r := by grind
    have hmul := Rat.mul_le_mul_of_nonneg_left hl h
    grind

def residual (profit weight : Vec) (q : Rat) : Vec := fun i => profit i - q * weight i

def allowance (n : Nat) (r lo hi : Vec) : Rat :=
  dot n r (fun i => endpoint (r i) (lo i) (hi i))

def upper (n : Nat) (profit weight lo hi : Vec) (capacity q : Rat) : Rat :=
  q * capacity + allowance n (residual profit weight q) lo hi

theorem box_bound (n : Nat) (r lo hi x : Vec) (hx : InBox n lo hi x) :
    dot n r x ≤ allowance n r lo hi := by
  unfold allowance
  induction n with
  | zero => exact Rat.le_refl
  | succ n ih =>
    have prev := ih (fun i hi => hx i (by omega))
    obtain ⟨hl, hu⟩ := hx n (by omega)
    have last := endpoint_bound (r n) _ _ _ hl hu
    simp only [dot]
    grind

theorem price_identity (n : Nat) (profit weight x : Vec) (q : Rat) :
    dot n profit x = q * dot n weight x + dot n (residual profit weight q) x := by
  induction n with
  | zero => simp [dot, Rat.mul_zero, Rat.zero_add]
  | succ n ih =>
    simp only [dot, ih, residual]
    grind

/-- Weak duality for the price bound, even for fractional quantities.
    The price may be the density of the fractional break item or any other
    nonnegative rational. This bound never rounds an objective value. -/
theorem fractional_bound (n : Nat) (profit weight lo hi x : Vec) (capacity q : Rat)
    (hq : 0 ≤ q) (hx : InBox n lo hi x) (hc : dot n weight x ≤ capacity) :
    dot n profit x ≤ upper n profit weight lo hi capacity q := by
  rw [price_identity n profit weight x q]
  unfold upper
  have budget := Rat.mul_le_mul_of_nonneg_left hc hq
  have box := box_bound n (residual profit weight q) lo hi x hx
  grind

theorem forced_weight (n : Nat) (weight lo hi x : Vec)
    (hw : ∀ i, i < n → 0 ≤ weight i) (hx : InBox n lo hi x) :
    dot n weight lo ≤ dot n weight x := by
  induction n with
  | zero => exact Rat.le_refl
  | succ n ih =>
    have prev := ih (fun i hi => hw i (by omega)) (fun i hi => hx i (by omega))
    have last := Rat.mul_le_mul_of_nonneg_left (hx n (by omega)).1 (hw n (by omega))
    simp only [dot]
    grind

/-- The two children set exactly one quantity to zero and one, respectively. -/
def fixAt (v : Vec) (i : Nat) (z : Rat) : Vec := fun j => if j = i then z else v j

theorem fix_preserves {n : Nat} {lo hi x : Vec} (hx : InBox n lo hi x)
    {i : Nat} {z : Rat} (h : x i = z) :
    InBox n (fixAt lo i z) (fixAt hi i z) x := by
  intro j hj
  by_cases eq : j = i
  · subst j
    simp only [fixAt, ↓reduceIte, h]
    exact ⟨Rat.le_refl, Rat.le_refl⟩
  · simpa only [fixAt, eq, ↓reduceIte] using hx j hj

/-- A finite proof. Every split requires both subtrees, with indices in range. -/
inductive Tree (n : Nat) where
  | bound (price : Rat)
  | overweight
  | split (item : Fin n) (zero one : Tree n)

variable {n : Nat}

/-- The caller supplies the incumbent value. The checker reconstructs all
    child boxes and evaluates each bound itself. -/
def accepts (profit weight : Vec) (capacity best : Rat) : Tree n → Vec → Vec → Bool
  | .bound q, lo, hi => decide (0 ≤ q ∧ upper n profit weight lo hi capacity q ≤ best)
  | .overweight, lo, _ => decide (capacity < dot n weight lo)
  | .split i left right, lo, hi =>
    accepts profit weight capacity best left (fixAt lo i 0) (fixAt hi i 0) &&
    accepts profit weight capacity best right (fixAt lo i 1) (fixAt hi i 1)

theorem tree_sound (profit weight : Vec) (capacity best : Rat) (tree : Tree n)
    (hw : ∀ i, i < n → 0 ≤ weight i) (x : Vec) (hx : Feasible n weight capacity x) :
    ∀ lo hi, accepts profit weight capacity best tree lo hi = true →
      InBox n lo hi x → dot n profit x ≤ best := by
  induction tree with
  | bound q =>
    intro lo hi ok box
    simp only [accepts, decide_eq_true_eq] at ok
    exact Rat.le_trans (fractional_bound _ _ _ _ _ _ _ _ ok.1 box hx.2) ok.2
  | overweight =>
    intro lo hi ok box
    simp only [accepts, decide_eq_true_eq] at ok
    have h := Rat.le_trans (forced_weight _ _ _ _ _ hw box) hx.2
    exact False.elim (Rat.not_lt.mpr h ok)
  | split i left right ihl ihr =>
    intro lo hi ok box
    simp only [accepts, Bool.and_eq_true] at ok
    rcases hx.1 i i.isLt with hz | ho
    · exact ihl _ _ ok.1 (fix_preserves box hz)
    · exact ihr _ _ ok.2 (fix_preserves box ho)

/-- Check the model assumptions, validate the witness, recompute its profit,
    and check a complete tree from the free binary box. -/
def verify (profit weight : Vec) (capacity : Rat) (witness : Vec) (tree : Tree n) : Bool :=
  decide ((∀ i : Fin n, 0 ≤ weight i) ∧
    (∀ i : Fin n, witness i = 0 ∨ witness i = 1) ∧ dot n weight witness ≤ capacity) &&
  accepts profit weight capacity (dot n profit witness) tree (fun _ => 0) (fun _ => 1)

theorem optimal_of_verified (profit weight : Vec) (capacity : Rat)
    (witness : Vec) (tree : Tree n) (ok : verify profit weight capacity witness tree = true) :
    Feasible n weight capacity witness ∧
    ∀ x, Feasible n weight capacity x → dot n profit x ≤ dot n profit witness := by
  simp only [verify, Bool.and_eq_true, decide_eq_true_eq] at ok
  obtain ⟨⟨hw, hb, hc⟩, root⟩ := ok
  refine ⟨⟨fun i hi => hb ⟨i, hi⟩, hc⟩, ?_⟩
  intro x hx
  apply tree_sound _ _ _ _ tree (fun i hi => hw ⟨i, hi⟩) x hx _ _ root
  intro i hi
  rcases hx.1 i hi with hz | ho <;> grind

section Example

/- Weights (2, 2, 3), profits (5, 4, 2), capacity 3. The LP can attain 7
   by taking one unit of the first item and half of the second. Binary
   feasibility rules out this point. Without the first item, a price of
   2/3 gives an upper bound of 14/3. With it, either additional item would
   exceed capacity. The first item alone earns 5. -/
def gains : Vec := fun i => if i = 0 then 5 else if i = 1 then 4 else 2
def weights : Vec := fun i => if i = 2 then 3 else 2
def firstOnly : Vec := fun i => if i = 0 then 1 else 0

def exampleTree : Tree 3 :=
  .split 0 (.bound (2/3)) (.split 1 (.split 2 (.bound 0) .overweight) .overweight)

theorem example_optimal :
    Feasible 3 weights 3 firstOnly ∧
    ∀ x, Feasible 3 weights 3 x → dot 3 gains x ≤ 5 := by
  have proof := optimal_of_verified gains weights 3 firstOnly exampleTree (by decide +kernel)
  rw [show dot 3 gains firstOnly = 5 by decide +kernel] at proof
  exact proof

/-- The root capacity by itself cannot certify optimality at price zero. -/
example : verify gains weights 3 firstOnly (.bound 0 : Tree 3) = false := by decide +kernel

end Example

#print axioms KnapsackV5.optimal_of_verified
#print axioms KnapsackV5.example_optimal

end KnapsackV5

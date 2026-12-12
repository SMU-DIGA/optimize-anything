import OptimizeProofs.Certificate

namespace OptimizeProofs

inductive VariableKind where
  | continuous | integer | binary
  deriving DecidableEq

/-- This decidable representation is exactly membership in the integer casts. -/
theorem integer_value_iff (x : Rat) : x = (x.num : Rat) ↔ ∃ z : Int, x = (z : Rat) := by
  constructor
  · intro h
    exact ⟨x.num, h⟩
  · intro ⟨z, hz⟩
    cases hz
    rfl

/-- Discrete coordinates are integers; binary coordinates are exactly zero or one. -/
def CoordinateDomain (kind : VariableKind) (x : Rat) : Prop :=
  match kind with
    | .continuous => True
    | .integer => x = (x.num : Rat)
    | .binary => x = 0 ∨ x = 1

instance (kind : VariableKind) (x : Rat) : Decidable (CoordinateDomain kind x) := by
  cases kind <;> unfold CoordinateDomain <;> infer_instance

def MixedDomain (n : Nat) (kinds : Nat → VariableKind) (x : Nat → Rat) : Prop :=
  ∀ j : Fin n, CoordinateDomain (kinds j.val) (x j.val)

theorem mixed_domain_integral (n : Nat) (kinds : Nat → VariableKind) (x : Nat → Rat)
    (domain : MixedDomain n kinds x) (j : Fin n) (discrete : kinds j.val ≠ .continuous) :
    ∃ z : Int, x j.val = (z : Rat) := by
  have hj := domain j
  cases hk : kinds j.val with
  | continuous => exact False.elim (discrete hk)
  | integer => exact ⟨(x j.val).num, by simpa only [hk, CoordinateDomain] using hj⟩
  | binary =>
    have hb : x j.val = 0 ∨ x j.val = 1 := by simpa only [hk, CoordinateDomain] using hj
    rcases hb with h | h
    · exact ⟨0, h⟩
    · exact ⟨1, h⟩

theorem rational_integer_split (x : Rat) (k : Int)
    (integral : ∃ z : Int, x = (z : Rat)) :
    x ≤ (k : Rat) ∨ ((k + 1 : Int) : Rat) ≤ x := by
  rcases integral with ⟨z, rfl⟩
  rcases integer_split_covers z k with h | h
  · exact Or.inl (Rat.intCast_le_intCast.mpr h)
  · exact Or.inr (Rat.intCast_le_intCast.mpr h)

/-- Replace one RHS only when the new row inequality has independently been shown. -/
theorem feasible_replace_row (m n : Nat) (A : Nat → Nat → Rat) (b : Nat → Rat)
    (row : Fin m) (rhs : Rat) (x : Nat → Rat) (hx : Feasible m n A b x)
    (new_row : dot n (A row.val) x ≤ rhs) :
    Feasible m n A (fun i => if i = row.val then rhs else b i) x := by
  intro i
  by_cases h : i.val = row.val
  · simpa only [h, ↓reduceIte] using new_row
  · simpa only [h, ↓reduceIte] using hx i

/-- A complete proof tree. Split constructors require both branches and kernel-checked
    feasibility inclusions; a child cannot silently strengthen unrelated constraints. -/
inductive CertifiedTree (m n : Nat) (A : Nat → Nat → Rat) (c : Nat → Rat)
    (kinds : Nat → VariableKind) : (Nat → Rat) → Option Rat → Prop where
  | infeasible {b : Nat → Rat} {cutoff : Option Rat} (y : Nat → Rat)
      (nonnegative : ∀ i : Fin m, 0 ≤ y i.val)
      (zero_columns : ∀ j : Fin n, qsum m (fun i => y i * A i j.val) = 0)
      (negative_rhs : dot m y b < 0) : CertifiedTree m n A c kinds b cutoff
  | boundLeaf {b : Nat → Rat} {cutoff : Rat} (y : Nat → Rat)
      (dual : DualFeasible m n A c y) (bound : dot m y b ≤ cutoff) :
      CertifiedTree m n A c kinds b (some cutoff)
  | split {b : Nat → Rat} {cutoff : Option Rat} (coordinate : Fin n) (floor : Int)
      (left_b right_b : Nat → Rat) (discrete : kinds coordinate.val ≠ .continuous)
      (left_inclusion : ∀ x, Feasible m n A b x → x coordinate.val ≤ (floor : Rat) →
        Feasible m n A left_b x)
      (right_inclusion : ∀ x, Feasible m n A b x → ((floor + 1 : Int) : Rat) ≤ x coordinate.val →
        Feasible m n A right_b x)
      (left : CertifiedTree m n A c kinds left_b cutoff)
      (right : CertifiedTree m n A c kinds right_b cutoff) : CertifiedTree m n A c kinds b cutoff

def TreeConclusion (cutoff : Option Rat) (objective : Rat) : Prop :=
  match cutoff with | none => False | some value => objective ≤ value

/-- Induction proves coverage of every original feasible mixed-integer assignment. -/
theorem tree_sound {m n : Nat} {A : Nat → Nat → Rat} {c : Nat → Rat}
    {kinds : Nat → VariableKind} {b : Nat → Rat} {cutoff : Option Rat}
    (tree : CertifiedTree m n A c kinds b cutoff) :
    ∀ x, Feasible m n A b x → MixedDomain n kinds x → TreeConclusion cutoff (dot n c x) := by
  induction tree with
  | infeasible y nonnegative zero_columns negative_rhs =>
    intro x hx _
    exact False.elim (farkas_sound _ _ _ _ y nonnegative zero_columns negative_rhs ⟨x, hx⟩)
  | boundLeaf y dual bound =>
    intro x hx _
    exact Rat.le_trans (weak_duality _ _ _ _ _ x y hx dual) bound
  | split coordinate floor left_b right_b discrete left_inclusion right_inclusion left right ihl ihr =>
    intro x hx domain
    rcases rational_integer_split (x coordinate.val) floor
      (mixed_domain_integral _ _ x domain coordinate discrete) with hleft | hright
    · exact ihl x (left_inclusion x hx hleft) domain
    · exact ihr x (right_inclusion x hx hright) domain

def IsMixedOptimal (m n : Nat) (A : Nat → Nat → Rat) (b c : Nat → Rat)
    (kinds : Nat → VariableKind) (x : Nat → Rat) : Prop :=
    Feasible m n A b x ∧ MixedDomain n kinds x ∧
      ∀ z, Feasible m n A b z → MixedDomain n kinds z → dot n c z ≤ dot n c x

theorem mip_optimality_sound (m n : Nat) (A : Nat → Nat → Rat) (b c : Nat → Rat)
    (kinds : Nat → VariableKind) (incumbent : Nat → Rat)
    (feasible : Feasible m n A b incumbent) (domain : MixedDomain n kinds incumbent)
    (tree : CertifiedTree m n A c kinds b (some (dot n c incumbent))) :
    IsMixedOptimal m n A b c kinds incumbent := by
  exact ⟨feasible, domain, tree_sound tree⟩

theorem mip_infeasibility_sound (m n : Nat) (A : Nat → Nat → Rat) (b c : Nat → Rat)
    (kinds : Nat → VariableKind) (tree : CertifiedTree m n A c kinds b none) :
    ¬ ∃ x, Feasible m n A b x ∧ MixedDomain n kinds x := by
  intro ⟨x, feasible, domain⟩
  exact tree_sound tree x feasible domain

end OptimizeProofs

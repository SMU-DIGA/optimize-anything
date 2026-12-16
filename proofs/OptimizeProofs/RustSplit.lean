import OptimizeProofs.RustRational
import OptimizeProofs.Mip

/-!
Decoded Split nodes from `solver-checker/src/mip.rs`. The input endpoints
and cut have already been parsed as reduced machine rationals. The two
children retain all coordinates other than the selected one. The result
observes their mathematical bounds, with every arithmetic rejection mapped
to none. Node traversal, string spelling and diagnostics are separate.
-/
namespace OptimizeProofs.RustSplit

open RustRational
set_option autoImplicit false

abbrev Bound := Rat × Rat
abbrev Box := Nat → Bound

def checkedSplit (split lower upper : Rat) : Option (Bound × Bound) := do
  if split.den ≠ 1 then return ← none
  let successor ← checkedAdd split 1
  let u ← checkedCmp split upper
  let l ← checkedCmp successor lower
  return ((lower, if u = .lt then split else upper),
    (if l = .gt then successor else lower, upper))

def exactSplit (split lower upper : Rat) : Bound × Bound :=
  ((lower, min upper split), (max lower (split + 1), upper))

abbrev SplitSafe (split lower upper : Rat) : Prop :=
  split.den = 1 ∧ AddSafe split 1 ∧ CmpSafe split upper ∧ CmpSafe (split + 1) lower

private theorem chooseUpper (s u : Rat) :
    (if orderOf s u = .lt then s else u) = min u s := by
  rw [Rat.min_def, orderOf]
  grind

private theorem chooseLower (s l : Rat) :
    (if orderOf s l = .gt then s else l) = max l s := by
  rw [Rat.max_def, orderOf]
  grind

/-- This includes both comparison overflows even if the endpoint would
    remain unchanged in unlimited precision. No nonempty-box premise. -/
theorem checkedSplit_spec (split lower upper : Rat) :
    checkedSplit split lower upper =
      if SplitSafe split lower upper then some (exactSplit split lower upper) else none := by
  by_cases integral : split.den = 1
  · by_cases add : AddSafe split 1
    · by_cases cmp : CmpSafe split upper
      · by_cases succ : CmpSafe (split + 1) lower <;>
          simp [checkedSplit, SplitSafe, checkedAdd_spec, checkedCmp_spec,
            integral, add, cmp, succ, chooseUpper, chooseLower, exactSplit]
      · simp [checkedSplit, SplitSafe, checkedAdd_spec, checkedCmp_spec, integral, add, cmp]
    · simp [checkedSplit, SplitSafe, checkedAdd_spec, integral, add]
  · simp [checkedSplit, SplitSafe, integral]

theorem success_iff (s lo hi : Rat) (out : Bound × Bound) :
    checkedSplit s lo hi = some out ↔ SplitSafe s lo hi ∧ out = exactSplit s lo hi := by
  rw [checkedSplit_spec]
  split <;> grind

theorem rejected_iff (s lo hi : Rat) :
    checkedSplit s lo hi = none ↔ ¬ SplitSafe s lo hi := by
  rw [checkedSplit_spec]
  split <;> simp_all

theorem integer_cut {s : Rat} : s.den = 1 ↔ ∃ k : Int, s = (k : Rat) := by
  constructor
  · intro h
    have e := Rat.num_divInt_den s
    rw [h, Rat.divInt_ofNat, Rat.mkRat_one] at e
    exact ⟨s.num, e.symm⟩
  · rintro ⟨k, rfl⟩
    exact Rat.den_intCast k

def Within (b : Bound) (x : Rat) : Prop := b.1 ≤ x ∧ x ≤ b.2

theorem endpoints {s lo hi : Rat} {out : Bound × Bound}
    (ok : checkedSplit s lo hi = some out) (x : Rat) :
    (Within out.1 x ↔ Within (lo, hi) x ∧ x ≤ s) ∧
    (Within out.2 x ↔ Within (lo, hi) x ∧ s + 1 ≤ x) := by
  obtain ⟨_, rfl⟩ := (success_iff _ _ _ _).mp ok
  simp only [exactSplit, Within, Rat.min_def, Rat.max_def]
  grind

/-- All integral coordinates, including binary ones, fall on exactly one
    side of a successful split when they are in the parent interval. -/
theorem endpoint_cover {s lo hi : Rat} {out : Bound × Bound}
    (ok : checkedSplit s lo hi = some out) {x : Rat} (integral : ∃ z : Int, x = (z : Rat)) :
    (Within (lo, hi) x ↔ Within out.1 x ∨ Within out.2 x) ∧
      ¬(Within out.1 x ∧ Within out.2 x) := by
  obtain ⟨hl, hr⟩ := endpoints ok x
  obtain ⟨k, hk⟩ := integer_cut.mp ((success_iff _ _ _ _).mp ok).1.1
  have side := rational_integer_split x k integral
  rw [Rat.intCast_add, Rat.intCast_one, ← hk] at side
  rw [hl, hr]
  grind

def replace (b : Box) (j : Nat) (bound : Bound) : Box :=
  fun i => if i = j then bound else b i

def inside (n : Nat) (b : Box) (x : Nat → Rat) : Prop :=
  ∀ i : Fin n, Within (b i.val) (x i.val)

/-- Check index, variable kind, distinct child identifiers and arithmetic.
    Bounds for all other coordinates are copied unchanged. -/
def dispatch (n : Nat) (kinds : Nat → VariableKind) (j left right : Nat) (s : Rat)
    (b : Box) : Option (Box × Box) := do
  if j ≥ n ∨ kinds j = .continuous then return ← none
  if left = right then return ← none
  let out ← checkedSplit s (b j).1 (b j).2
  return (replace b j out.1, replace b j out.2)

abbrev Admitted (n : Nat) (kinds : Nat → VariableKind) (j left right : Nat) (s : Rat)
    (b : Box) : Prop :=
  j < n ∧ kinds j ≠ .continuous ∧ left ≠ right ∧ SplitSafe s (b j).1 (b j).2

def children (b : Box) (j : Nat) (s : Rat) : Box × Box :=
  let out := exactSplit s (b j).1 (b j).2
  (replace b j out.1, replace b j out.2)

theorem dispatch_spec (n : Nat) (kinds : Nat → VariableKind) (j left right : Nat)
    (s : Rat) (b : Box) :
    dispatch n kinds j left right s b =
      if Admitted n kinds j left right s b then some (children b j s) else none := by
  by_cases idx : j < n
  · by_cases kind : kinds j = .continuous
    · simp [dispatch, Admitted, kind]
    · by_cases distinct : left = right
      · simp [dispatch, Admitted, distinct, kind, Nat.not_le.mpr idx]
      · simp only [dispatch, Admitted, checkedSplit_spec, idx, kind, distinct,
          Nat.not_le.mpr idx, ne_eq, not_false_eq_true, true_and, or_self,
          ↓reduceIte, children]
        split <;> rfl
  · simp [dispatch, Admitted, idx, Nat.not_lt.mp idx]

theorem unchanged {n j left right : Nat} {kinds : Nat → VariableKind}
    {s : Rat} {b : Box} {out : Box × Box} (h : dispatch n kinds j left right s b = some out)
    (i : Nat) (other : i ≠ j) : out.1 i = b i ∧ out.2 i = b i := by
  rw [dispatch_spec] at h
  split at h
  · cases h
    simp [children, replace, other]
  · contradiction

private theorem side_iff {n j : Nat} {b : Box} {x : Nat → Rat} {p : Prop} (idx : j < n)
    (q : Bound) (test : Within q (x j) ↔ Within (b j) (x j) ∧ p) :
    inside n (replace b j q) x ↔ inside n b x ∧ p := by
  constructor
  · intro h
    have hj := h ⟨j, idx⟩
    simp [replace] at hj
    refine ⟨?_, (test.mp hj).2⟩
    intro i
    by_cases eq : i.val = j
    · rw [eq]
      exact (test.mp hj).1
    · simpa [replace, eq] using h i
  · rintro ⟨h, hp⟩ i
    by_cases eq : i.val = j
    · simp only [replace, eq, ↓reduceIte]
      exact test.mpr ⟨h ⟨j, idx⟩, hp⟩
    · simpa [replace, eq] using h i

variable {n j left right : Nat} {kinds : Nat → VariableKind} {s : Rat}
  {b : Box} {out : Box × Box}

/-- Exact child semantics for arbitrary rational assignments. -/
theorem child_domains (h : dispatch n kinds j left right s b = some out) (x : Nat → Rat) :
    (inside n out.1 x ↔ inside n b x ∧ x j ≤ s) ∧
    (inside n out.2 x ↔ inside n b x ∧ s + 1 ≤ x j) := by
  rw [dispatch_spec] at h
  split at h
  · rename_i safe
    cases h
    have exact_result : checkedSplit s (b j).1 (b j).2 =
        some (exactSplit s (b j).1 (b j).2) :=
      (success_iff _ _ _ _).mpr ⟨safe.2.2.2, rfl⟩
    have both := endpoints exact_result (x j)
    exact ⟨side_iff safe.1 _ both.1, side_iff safe.1 _ both.2⟩
  · contradiction

theorem disjoint (h : dispatch n kinds j left right s b = some out) (x : Nat → Rat) :
    ¬(inside n out.1 x ∧ inside n out.2 x) := by
  rw [(child_domains h x).1, (child_domains h x).2]
  grind

theorem coverage (h : dispatch n kinds j left right s b = some out) (x : Nat → Rat)
    (domain : MixedDomain n kinds x) :
    inside n b x ↔ inside n out.1 x ∨ inside n out.2 x := by
  rw [(child_domains h x).1, (child_domains h x).2]
  rw [dispatch_spec] at h
  split at h
  · rename_i safe
    obtain ⟨k, hk⟩ := integer_cut.mp safe.2.2.2.1
    have integral := mixed_domain_integral n kinds x domain ⟨j, safe.1⟩ safe.2.1
    have side := rational_integer_split (x j) k integral
    rw [Rat.intCast_add, Rat.intCast_one, ← hk] at side
    exact ⟨fun parent => side.imp (And.intro parent) (And.intro parent),
           fun either => either.elim And.left And.left⟩
  · contradiction


def BoundFits (q : Bound) : Prop := Fits q.1 ∧ Fits q.2

theorem checkedSplit_fits {lo hi : Rat} {pair : Bound × Bound}
    (cut : Fits s) (lower : Fits lo) (upper : Fits hi)
    (ok : checkedSplit s lo hi = some pair) : BoundFits pair.1 ∧ BoundFits pair.2 := by
  obtain ⟨safe, rfl⟩ := (success_iff _ _ _ _).mp ok
  have succ : Fits (s + 1) := by
    apply checkedAdd_fits cut (show Fits 1 by unfold Fits; decide)
    rw [checkedAdd_spec, ite_eq_left safe.2.1]
  simp only [BoundFits, exactSplit, Rat.min_def, Rat.max_def]
  split <;> split <;> exact ⟨⟨lower, by assumption⟩, ⟨by assumption, upper⟩⟩

/-- The representation invariant needed by the next node survives every split. -/
theorem dispatch_fits (h : dispatch n kinds j left right s b = some out)
    (cut : Fits s) (parent : ∀ i : Fin n, BoundFits (b i)) (i : Fin n) :
    BoundFits (out.1 i) ∧ BoundFits (out.2 i) := by
  by_cases same : i.val = j
  · rw [dispatch_spec] at h
    split at h
    · rename_i safe
      cases h
      have allowed := (success_iff s (b j).1 (b j).2 _).mpr ⟨safe.2.2.2, rfl⟩
      have old := parent ⟨j, safe.1⟩
      simpa only [children, replace, same, ↓reduceIte] using
        checkedSplit_fits cut old.1 old.2 allowed
    · contradiction
  · obtain ⟨hl, hr⟩ := unchanged h i same
    rw [hl, hr]
    exact ⟨parent i, parent i⟩

/-- A comparison can overflow even if all endpoints, the cut and its
    successor fit. The exact split in this example has two nonempty children. -/
theorem comparison_overflow :
    let k : Rat := ((2 ^ 126 - 1 : Nat) : Rat)
    let limitHi : Rat := ((2 ^ 126 + 1 : Nat) : Rat)
    let lo : Rat := 1/2
    Fits k ∧ Fits lo ∧ Fits limitHi ∧ Fits (k+1) ∧
    checkedAdd k 1 = some (k+1) ∧ checkedCmp k limitHi = some .lt ∧
    checkedCmp (k+1) lo = none ∧ checkedSplit k lo limitHi = none ∧
    Within (exactSplit k lo limitHi).1 k ∧ Within (exactSplit k lo limitHi).2 (k+1) := by
  unfold Within Fits
  decide +kernel

end OptimizeProofs.RustSplit

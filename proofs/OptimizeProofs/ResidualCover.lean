import OptimizeProofs.PythonEquivalence

/-!
Mixed integer rounding of a residual demand. Terms may have signed
coefficients, but the integer coordinates are measured from nonnegative
origins. The unrounded continuous contribution must be nonnegative.

Every statement concerns all rational assignments satisfying the source
rows. Separation, floating LP calculations and the choice of step need not
be exact. Parsing and extraction of the input rows are outside this model.
-/

namespace OptimizeProofs.ResidualCover

set_option autoImplicit false

def quotient (δ a : Rat) : Int := (a / δ).floor

def residue (δ a : Rat) : Rat := a - δ * (quotient δ a : Rat)

def coeff (δ r a : Rat) : Rat :=
  (quotient δ a : Rat) * r + min (residue δ a) r

def rhs (δ d : Rat) : Rat := ((quotient δ d + 1 : Int) : Rat) * residue δ d

theorem residue_range {δ : Rat} (hδ : 0 < δ) (a : Rat) :
    0 ≤ residue δ a ∧ residue δ a < δ := by
  have lower := Rat.mul_le_mul_of_nonneg_right (Rat.floor_le (a / δ)) (Rat.le_of_lt hδ)
  have upper := Rat.mul_lt_mul_of_pos_right (Rat.lt_floor_add_one (a / δ)) hδ
  rw [Rat.div_mul_cancel (Rat.ne_of_gt hδ)] at lower upper
  rw [Rat.intCast_add, Rat.intCast_one] at upper
  unfold residue quotient
  grind

/-- A large residue is absorbed into the next integer unit. A small
residue remains in the nonnegative continuous part of the inequality. -/
theorem split_term {δ r : Rat} (hδ : 0 < δ) (a : Rat) (y : Nat) :
    ∃ z : Int, ∃ u : Rat, 0 ≤ u ∧
      a * y ≤ δ * (z : Rat) + u ∧ coeff δ r a * y = r * (z : Rat) + u := by
  obtain ⟨hn, hlt⟩ := residue_range hδ a
  unfold coeff
  rw [Rat.min_def]
  split
  · refine ⟨quotient δ a * (y : Int), residue δ a * y,
            Rat.mul_nonneg hn Rat.natCast_nonneg, ?_⟩
    rw [Rat.intCast_mul, Rat.intCast_natCast]
    unfold residue
    grind
  · refine ⟨(quotient δ a + 1) * (y : Int), 0, Rat.le_refl, ?_⟩
    rw [Rat.intCast_mul, Rat.intCast_natCast, Rat.intCast_add, Rat.intCast_one]
    have ub : a ≤ δ * ((quotient δ a : Rat) + 1) := by
      unfold residue at hlt
      grind
    have := Rat.mul_le_mul_of_nonneg_right ub (Rat.natCast_nonneg (a := y))
    grind

def activity (n : Nat) (a : Nat → Rat) (y : Nat → Nat) : Rat :=
  qsum n fun i => a i * y i

theorem split_row {δ r : Rat} (hδ : 0 < δ) (n : Nat) (a : Nat → Rat) (y : Nat → Nat) :
    ∃ z : Int, ∃ u : Rat, 0 ≤ u ∧
      activity n a y ≤ δ * (z : Rat) + u ∧
      activity n (fun i => coeff δ r (a i)) y = r * (z : Rat) + u := by
  induction n with
  | zero => exact ⟨0, 0, Rat.le_refl, by simp [activity, qsum, Rat.add_zero]⟩
  | succ n ih =>
    obtain ⟨j, v, hv, old, oldCut⟩ := ih
    obtain ⟨k, w, hw, last, lastCut⟩ := split_term (r := r) hδ (a n) (y n)
    refine ⟨j + k, v + w, Rat.add_nonneg hv hw, ?_⟩
    rw [Rat.intCast_add]
    unfold activity at *
    simp only [qsum]
    grind

/-- If the integral part is at most k, the residual must pay for the
entire shortfall. Above k it already contributes at least k+1 units. -/
theorem round_integer {δ r u : Rat} {k z : Int}
    (hr : 0 ≤ r) (hs : r ≤ δ) (hu : 0 ≤ u)
    (h : δ * (k : Rat) + r ≤ δ * (z : Rat) + u) :
    ((k + 1 : Int) : Rat) * r ≤ r * (z : Rat) + u := by
  rcases integer_split_covers z k with small | large
  · have hz : (z : Rat) ≤ (k : Rat) := Rat.intCast_le_intCast.mpr small
    have hprod := Rat.mul_nonneg (show 0 ≤ δ - r by grind)
      (show 0 ≤ (k : Rat) - (z : Rat) by grind)
    rw [Rat.intCast_add, Rat.intCast_one]
    grind
  · have hprod := Rat.mul_le_mul_of_nonneg_right (Rat.intCast_le_intCast.mpr large) hr
    grind

theorem mir {δ d s : Rat} (n : Nat) (a : Nat → Rat) (y : Nat → Nat)
    (hδ : 0 < δ) (hs : 0 ≤ s) (source : d ≤ activity n a y + s) :
    rhs δ d ≤ activity n (fun i => coeff δ (residue δ d) (a i)) y + s := by
  obtain ⟨z, u, hu, hrow, hcut⟩ := split_row (r := residue δ d) hδ n a y
  obtain ⟨hr, hlt⟩ := residue_range hδ d
  rw [hcut, Rat.add_assoc]
  apply round_integer hr (Rat.le_of_lt hlt) (Rat.add_nonneg hu hs)
  unfold residue
  grind


private theorem small {δ a : Rat} (ha : 0 ≤ a) (hu : a < δ) :
    quotient δ a = 0 ∧ residue δ a = a := by
  have hδ : 0 < δ := by grind
  have lo : 0 ≤ (a / δ).floor := by
    rw [Rat.le_floor_iff, Rat.intCast_zero]
    apply Rat.le_of_mul_le_mul_right _ hδ
    rwa [Rat.div_mul_cancel (Rat.ne_of_gt hδ), Rat.zero_mul]
  have hi : a / δ < ((1 : Int) : Rat) := by
    rwa [Rat.div_lt_iff hδ, Rat.intCast_one, Rat.one_mul]
  have he : ¬ 1 ≤ (a / δ).floor := fun h => Rat.not_le.mpr hi (Rat.le_floor_iff.mp h)
  have hq : quotient δ a = 0 := by unfold quotient; omega
  exact ⟨hq, by simp [residue, hq]; grind⟩

theorem cap_formula {δ d a : Rat} (hd : 0 < d) (hdu : d < δ)
    (ha : 0 ≤ a) (hau : a < δ) :
    coeff δ (residue δ d) a = min a d ∧ rhs δ d = d := by
  obtain ⟨qd, rd⟩ := small (Rat.le_of_lt hd) hdu
  obtain ⟨qa, ra⟩ := small ha hau
  simp [coeff, rhs, qd, rd, qa, ra, Rat.zero_add, Rat.one_mul]

/-- If the step exceeds demand and all capacities, the cut caps each
integer coefficient at the demand, keeping the continuous slack. -/
theorem capacity_cover {δ d s : Rat} (n : Nat) (a : Nat → Rat) (y : Nat → Nat)
    (hd : 0 < d) (hu : d < δ) (hs : 0 ≤ s)
    (bounds : ∀ i, i < n → 0 ≤ a i ∧ a i < δ)
    (source : d ≤ activity n a y + s) :
    d ≤ activity n (fun i => min (a i) d) y + s := by
  have h := mir n a y (show 0 < δ by grind) hs source
  rw [(cap_formula hd hu (Rat.le_of_lt hd) hu).2] at h
  have eq : activity n (fun i => coeff δ (residue δ d) (a i)) y =
      activity n (fun i => min (a i) d) y := by
    apply qsum_congr
    intro i hi
    dsimp only
    rw [(cap_formula hd hu (bounds i hi).1 (bounds i hi).2).1]
  rwa [eq] at h

/-- The gate may take any natural value. A separate absolute upper bound
also bounds the flow per open unit, because a positive gate buys ≥ 1 unit. -/
theorem flow_cap {x M L : Rat} {y : Nat} (gate : x ≤ M * y) (bound : x ≤ L)
    (hL : 0 ≤ L) : x ≤ min M L * y := by
  rw [Rat.min_def]
  split
  · exact gate
  · by_cases hy : y = 0
    · simpa [hy] using gate
    have one : (1 : Rat) ≤ (y : Rat) := by
      have : (1 : Nat) ≤ y := by omega
      simpa using Rat.natCast_le_natCast.mpr this
    have := Rat.mul_le_mul_of_nonneg_left one hL
    grind

/-- A contribution v of a signed source row is dominated by a priced gate,
nonnegative free slack, and credit to subtract from the residual demand. -/
structure Term where
  v : Rat
  a : Rat
  s : Rat
  credit : Rat

def Valid (t : Term) (y : Nat) : Prop :=
  0 ≤ t.s ∧ t.v ≤ t.a * y + t.s + t.credit

theorem integer_term (a : Rat) (y : Nat) : Valid ⟨a * y, a, 0, 0⟩ y := by
  simp [Valid, Rat.add_zero]

theorem positive_link {a x M : Rat} {y : Nat} (ha : 0 ≤ a) (gate : x ≤ M * y) :
    Valid ⟨a * x, a * M, 0, 0⟩ y := by
  have := Rat.mul_le_mul_of_nonneg_left gate ha
  simp only [Valid]
  grind

theorem negative_link {a x M : Rat} {y : Nat} (ha : a ≤ 0) (gate : x ≤ M * y) :
    Valid ⟨a * x, a * M, -a * (M * y - x), 0⟩ y := by
  have := Rat.mul_nonneg (show 0 ≤ -a by grind) (show 0 ≤ M * y - x by grind)
  simp only [Valid]
  grind

theorem keep_slack {a x : Rat} (y : Nat) (ha : 0 ≤ a) (hx : 0 ≤ x) :
    Valid ⟨a * x, 0, a * x, 0⟩ y := by
  simp [Valid, Rat.mul_nonneg ha hx, Rat.zero_add, Rat.add_zero]

theorem drop_negative {a x : Rat} (y : Nat) (ha : a ≤ 0) (hx : 0 ≤ x) :
    Valid ⟨a * x, 0, 0, 0⟩ y := by
  have := Rat.mul_le_mul_of_nonneg_right ha hx
  simp only [Valid]
  grind

theorem fixed_credit {v c : Rat} (y : Nat) (h : v ≤ c) :
    Valid ⟨v, 0, 0, c⟩ y := by
  simp [Valid, h, Rat.zero_add]

/-- Reflect any gate about an integral upper bound, moving the constant
contribution into the credit. Apply consistently before merging like terms. -/
def reflect (t : Term) (U : Nat) : Term :=
  ⟨t.v, -t.a, t.s, t.credit + t.a * U⟩

theorem reflect_valid {t : Term} {y U : Nat} (h : Valid t y) (cap : y ≤ U) :
    Valid (reflect t U) (U - y) := by
  have sum : ((U - y : Nat) : Rat) + (y : Rat) = (U : Rat) := by
    rw [← Rat.natCast_add, Nat.sub_add_cancel cap]
  have eq := congrArg (fun z => t.a * z) sum
  simp only [Valid, reflect] at *
  grind


theorem fixed_negative {a x U : Rat} (y : Nat) (ha : a ≤ 0) (bound : x ≤ U) :
    Valid ⟨a * x, 0, a * x - a * U, a * U⟩ y := by
  have := Rat.mul_nonneg (show 0 ≤ -a by grind) (show 0 ≤ U - x by grind)
  simp only [Valid]
  grind

/-- Combining several contributions charged to one gate happens before
rounding. In particular, opposite signed contributions can cancel. -/
def combine (m : Nat) (t : Nat → Term) : Term :=
  ⟨qsum m (fun j => (t j).v), qsum m (fun j => (t j).a),
    qsum m (fun j => (t j).s), qsum m (fun j => (t j).credit)⟩

theorem combine_valid (m : Nat) (t : Nat → Term) (y : Nat)
    (h : ∀ j, j < m → Valid (t j) y) : Valid (combine m t) y := by
  have a := qsum_le m (fun _ => 0) _ (fun j hj => (h j hj).1)
  have b := qsum_le m _ _ (fun j hj => (h j hj).2)
  rw [qsum_zero] at a
  rw [qsum_add, qsum_add, qsum_mul_right] at b
  exact ⟨a, b⟩

/-- Derive the cut from the original row contributions. A zero coefficient
can represent any unpriced term without a gate. -/
theorem projected_mir {δ d : Rat} (n : Nat) (t : Nat → Term) (y : Nat → Nat)
    (hδ : 0 < δ) (h : ∀ i, i < n → Valid (t i) (y i))
    (source : d ≤ qsum n (fun i => (t i).v)) :
    let demand := d - qsum n (fun i => (t i).credit)
    rhs δ demand ≤ activity n (fun i => coeff δ (residue δ demand) (t i).a) y +
      qsum n (fun i => (t i).s) := by
  dsimp only
  have a := qsum_le n (fun _ => 0) _ (fun i hi => (h i hi).1)
  have b := qsum_le n _ _ (fun i hi => (h i hi).2)
  rw [qsum_zero] at a
  rw [qsum_add, qsum_add] at b
  apply mir n (fun i => (t i).a) y hδ a
  unfold activity
  grind

/-- Return a rounded coefficient to original coordinates. The group
has either an original variable or its upper complement. -/
def back (b : Bool) (U : Nat) (q : Rat) : Rat × Rat :=
  if b then (-q, q * U) else (q, 0)

theorem back_eq (b : Bool) (q : Rat) {U y : Nat} (ok : b = true → y ≤ U) :
    q * (if b then U - y else y : Nat) =
      (back b U q).1 * y + (back b U q).2 := by
  cases b with
  | false => simp [back, Rat.add_zero]
  | true =>
    have sum : ((U - y : Nat) : Rat) + (y : Rat) = (U : Rat) := by
      rw [← Rat.natCast_add, Nat.sub_add_cancel (ok rfl)]
    have eq := congrArg (fun z => q * z) sum
    simp only [back, ↓reduceIte]
    grind

/-- Isolate one positive summand of a capacity inequality. The remaining
nonnegative sum can include every other user of the same switch. -/
theorem isolate {a x B other : Rat} (ha : 0 < a) (hr : 0 ≤ other)
    (row : a * x + other ≤ B) : x ≤ B / a := by
  apply Rat.le_of_mul_le_mul_right _ ha
  rw [Rat.div_mul_cancel (Rat.ne_of_gt ha)]
  grind

theorem isolate_gate {a x B other : Rat} {y : Nat} (ha : 0 < a) (hr : 0 ≤ other)
    (row : a * x + other ≤ B * y) : x ≤ B / a * y := by
  apply Rat.le_of_mul_le_mul_right _ ha
  rw [Rat.mul_assoc, Rat.mul_comm (y : Rat), ← Rat.mul_assoc,
      Rat.div_mul_cancel (Rat.ne_of_gt ha)]
  grind

theorem integer_cap {U : Rat} {y : Nat} (h : (y : Rat) ≤ U) :
    (y : Rat) ≤ (U.floor : Rat) := by
  rw [← Rat.intCast_natCast, Rat.intCast_le_intCast, Rat.le_floor_iff,
      Rat.intCast_natCast]
  exact h


/-- A lower endpoint contributes with a positive multiplier. An upper
endpoint contributes with a negative multiplier. Zero price uses neither.
The signs +1 and -1 in particular handle signed source rows. -/
theorem signed_row {p b v : Rat} (lo : 0 < p → b ≤ v) (hi : p < 0 → v ≤ b) :
    p * b ≤ p * v := by
  by_cases hp : 0 < p
  · exact Rat.mul_le_mul_of_nonneg_left (lo hp) (Rat.le_of_lt hp)
  by_cases hn : p < 0
  · have := Rat.mul_le_mul_of_nonneg_left (hi hn) (show 0 ≤ -p by grind)
    grind
  have : p = 0 := by grind
  simp [this]

/-- The linear combination may use overlapping terms. Zero multipliers
remove rows, so it also describes a selected subset of the input. -/
theorem aggregate (m n : Nat) (A : Nat → Nat → Rat) (b w x : Nat → Rat)
    (lo : ∀ i, i < m → 0 < w i → b i ≤ dot n (A i) x)
    (hi : ∀ i, i < m → w i < 0 → dot n (A i) x ≤ b i) :
    dot m w b ≤ dot n (fun j => qsum m (fun i => w i * A i j)) x := by
  have h := qsum_le m _ _ (fun i h => signed_row (lo i h) (hi i h))
  rw [weighted_transpose] at h
  exact h

def reduced (m : Nat) (A : Nat → Nat → Rat) (w c : Nat → Rat) (j : Nat) : Rat :=
  c j - qsum m (fun i => w i * A i j)

/-- The bound on the augmented relaxation includes an endpoint for each
nonzero reduced cost. This applies to all original and derived rows at
once. A lower-only derived row must have nonnegative price. -/
theorem dual_bound (m n : Nat) (A : Nat → Nat → Rat) (b w c x e : Nat → Rat)
    (offset : Rat)
    (lo : ∀ i, i < m → 0 < w i → b i ≤ dot n (A i) x)
    (hi : ∀ i, i < m → w i < 0 → dot n (A i) x ≤ b i)
    (lower : ∀ j, j < n → 0 < reduced m A w c j → e j ≤ x j)
    (upper : ∀ j, j < n → reduced m A w c j < 0 → x j ≤ e j) :
    offset + dot m w b + dot n (reduced m A w c) e ≤ offset + dot n c x := by
  have rows := aggregate m n A b w x lo hi
  have cols := qsum_le n _ _ (fun j h => signed_row (lower j h) (upper j h))
  have split : dot n c x =
      dot n (fun j => qsum m (fun i => w i * A i j)) x +
      dot n (reduced m A w c) x := by
    unfold dot
    rw [← qsum_add]
    apply qsum_congr
    intro j _
    dsimp only [reduced]
    grind
  change dot n (reduced m A w c) e ≤ dot n (reduced m A w c) x at cols
  grind

/-- A family of gaps for a paid gate. Demand d is half the capacity.
The relaxation can buy half a unit, whereas every integral gate needs
one unit and the residual cut excludes the fractional assignment. -/
theorem separation_family {d : Rat} (hd : 0 < d) :
    let δ := 3 * d
    let a := 2 * d
    let q := coeff δ (residue δ d) a
    d ≤ a * (1/2 : Rat) ∧ q * (1/2 : Rat) < rhs δ d ∧
      ∀ y : Nat, d ≤ a * y → rhs δ d ≤ q * y ∧ (1 : Rat) ≤ (y : Rat) := by
  dsimp only
  obtain ⟨h, k⟩ := cap_formula (δ := 3 * d) (a := 2 * d) hd
    (by grind) (by grind) (by grind)
  rw [h, k, Rat.min_def, ite_eq_right (show ¬2 * d ≤ d by grind)]
  refine ⟨by grind, by grind, ?_⟩
  intro y hy
  have hp : 1 ≤ y := by
    by_cases hz : y = 0
    · simp [hz] at hy
      grind
    omega
  have one : (1 : Rat) ≤ (y : Rat) := by simpa using Rat.natCast_le_natCast.mpr hp
  have := Rat.mul_le_mul_of_nonneg_left one (Rat.le_of_lt hd)
  grind



/-- A choice of orientation for each integer column. The upper bound is
used only when the column is reflected. -/
structure Orientation where
  flip : Bool
  cap : Nat

def adjusted (g : Orientation) (t : Term) : Term :=
  if g.flip then reflect t g.cap else t

def demand (n : Nat) (g : Nat → Orientation) (t : Nat → Term) (d : Rat) :=
  d - qsum n (fun i => (adjusted (g i) (t i)).credit)

def expanded (g : Orientation) (t : Term) (δ r : Rat) : Rat × Rat :=
  back g.flip g.cap (coeff δ r (adjusted g t).a)

/-- From a row with credit and free slack to the final lower inequality in
the original coordinates. Subtract any constant term of the slack on both
sides before storing the linear row. -/
theorem expanded_valid {δ d : Rat} (n : Nat) (g : Nat → Orientation) (t : Nat → Term)
    (y : Nat → Nat) (offset : Rat)
    (hδ : 0 < δ) (h : ∀ i, i < n → Valid (t i) (y i))
    (caps : ∀ i, i < n → (g i).flip = true → y i ≤ (g i).cap)
    (source : d ≤ qsum n (fun i => (t i).v)) :
    let D := demand n g t d
    let row := fun i => expanded (g i) (t i) δ (residue δ D)
    rhs δ D - qsum n (fun i => (row i).2) - offset ≤
      activity n (fun i => (row i).1) y + qsum n (fun i => (t i).s) - offset := by
  let z := fun i => if (g i).flip then (g i).cap - y i else y i
  let u := fun i => adjusted (g i) (t i)
  have hv : ∀ i, i < n → Valid (u i) (z i) := by
    intro i hi
    dsimp only [u, z, adjusted]
    split
    · rename_i hb
      exact reflect_valid (h i hi) (caps i hi hb)
    · exact h i hi
  have orig : d ≤ qsum n (fun i => (u i).v) := by
    apply Rat.le_trans source
    apply qsum_le
    intro i _
    dsimp only [u, adjusted]
    split <;> exact Rat.le_refl
  have cut := projected_mir n u z hδ hv orig
  let r := residue δ (demand n g t d)
  let row := fun i => expanded (g i) (t i) δ r
  have slack : qsum n (fun i => (u i).s) = qsum n (fun i => (t i).s) := by
    apply qsum_congr
    intro i _
    dsimp only [u, adjusted]
    split <;> rfl
  have terms : activity n (fun i => coeff δ r (u i).a) z =
      activity n (fun i => (row i).1) y + qsum n (fun i => (row i).2) := by
    unfold activity
    rw [← qsum_add]
    apply qsum_congr
    intro i hi
    exact back_eq (g i).flip (coeff δ r (u i).a) (caps i hi)
  change rhs δ (demand n g t d) ≤ activity n (fun i => coeff δ r (u i).a) z +
      qsum n (fun i => (u i).s) at cut
  rw [slack, terms] at cut
  change rhs δ (demand n g t d) - qsum n (fun i => (row i).2) - offset ≤
      activity n (fun i => (row i).1) y + qsum n (fun i => (t i).s) - offset
  grind



/-! Composition with the existing translation of the sparse Python price
kernel. The added sparse rows must denote valid cuts at the input point.
This does not assume the original model was already in standard form. -/

open PythonSparse (Problem Row val col cost costs contains)

def added (p : Problem) (cuts : List Row) : Problem := {p with rows := p.rows ++ cuts}

def Satisfied (n : Nat) (cuts : List Row) (x : List Rat) : Prop :=
  ∀ r ∈ cuts, contains r.lo r.hi (dot n (PythonSparse.coeff r.terms) (val x))

theorem augmented_bound {p : Problem} {cuts : List Row} {prices x : List Rat} {l : Rat}
    (checked : FromPython.bound (added p cuts) prices = some l)
    (feasible : PythonSparse.Feasible p x) (valid : Satisfied p.cols.length cuts x) :
    l ≤ cost p x := by
  rw [PythonEquivalence.bound_eq] at checked
  apply PythonSparse.bound_sound checked x
  refine ⟨feasible.1, feasible.2.1, ?_⟩
  intro r hr
  rcases List.mem_append.mp hr with old | extra
  · exact feasible.2.2 r old
  · exact valid r extra

/-- The left child replaces the upper endpoint. The right child replaces
the lower endpoint. Both preserve costs and all original and added rows. -/
def child (p : Problem) (j : Nat) (k : Int) (left : Bool) : Problem :=
  let c := col p j
  let c' := if left then {c with hi := some (k : Rat)}
            else {c with lo := some ((k + 1 : Int) : Rat)}
  {p with cols := p.cols.set j c'}

private theorem restrict {p : Problem} {j : Nat} {k : Int} {x : List Rat}
    (left : Bool) (idx : j < p.cols.length) (hx : PythonSparse.Feasible p x)
    (side : if left then val x j ≤ (k : Rat) else ((k + 1 : Int) : Rat) ≤ val x j) :
    PythonSparse.Feasible (child p j k left) x ∧ cost (child p j k left) x = cost p x := by
  have size : (child p j k left).cols.length = p.cols.length := List.length_set
  have other : ∀ i, j ≠ i → col (child p j k left) i = col p i := by
    intro i hi
    simp only [col, child, List.getD_eq_getElem?_getD, List.getElem?_set_ne hi]
  have here : col (child p j k left) j =
      if left then {col p j with hi := some (k : Rat)}
      else {col p j with lo := some ((k + 1 : Int) : Rat)} := by
    simp only [col, child, List.getD_eq_getElem?_getD, List.getElem?_set_self idx,
      Option.getD_some]
  constructor
  · unfold PythonSparse.Feasible
    rw [size]
    refine ⟨hx.1, ?_, hx.2.2⟩
    intro i hi
    by_cases eq : j = i
    · subst i
      rw [here]
      obtain ⟨⟨lo, hi'⟩, disc⟩ := hx.2.1 j idx
      cases left with
      | true =>
        simp only [↓reduceIte] at *
        exact ⟨⟨lo, fun b h => (Option.some.inj h) ▸ side⟩, disc⟩
      | false =>
        simp only [Bool.false_eq_true, ↓reduceIte] at *
        exact ⟨⟨fun a h => (Option.some.inj h) ▸ side, hi'⟩, disc⟩
    · rw [other i eq]
      exact hx.2.1 i hi
  · unfold cost
    rw [size]
    have same : costs (child p j k left) = costs p := by
      funext i
      unfold costs
      by_cases eq : j = i
      · subst i
        rw [here]
        split <;> rfl
      · rw [other i eq]
    rw [same]
    rfl

theorem split_bound {p : Problem} {cuts : List Row} {x left right : List Rat}
    {j : Nat} {k : Int} {a b : Rat} (idx : j < p.cols.length)
    (discrete : (col p j).discrete = true)
    (checkedL : FromPython.bound (added (child p j k true) cuts) left = some a)
    (checkedR : FromPython.bound (added (child p j k false) cuts) right = some b)
    (feasible : PythonSparse.Feasible p x) (valid : Satisfied p.cols.length cuts x) :
    min a b ≤ cost p x := by
  obtain ⟨z, hz⟩ := (feasible.2.1 j idx).2 discrete
  rcases integer_split_covers z k with low | high
  · obtain ⟨hx, costEq⟩ := restrict (k := k) true idx feasible (by
      simp only [↓reduceIte, hz, Rat.intCast_le_intCast, low])
    have h := augmented_bound checkedL hx (by simpa only [child, List.length_set] using valid)
    rw [costEq] at h
    grind
  · obtain ⟨hx, costEq⟩ := restrict (k := k) false idx feasible (by
      simp only [Bool.false_eq_true, ↓reduceIte, hz, Rat.intCast_le_intCast, high])
    have h := augmented_bound checkedR hx (by simpa only [child, List.length_set] using valid)
    rw [costEq] at h
    grind

end OptimizeProofs.ResidualCover

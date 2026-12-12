import OptimizeProofs.Mip

namespace OptimizeProofs

inductive ObjectiveSense where
  | maximize | minimize
  deriving DecidableEq

inductive RawRelation where
  | le | ge | eq
  deriving DecidableEq

structure RawRow where
  coefficients : Nat → Rat
  relation : RawRelation
  rhs : Rat

structure RawModel where
  n : Nat
  rows : List RawRow
  lower : Nat → Rat
  upper : Nat → Rat
  objective : Nat → Rat
  kinds : Nat → VariableKind
  sense : ObjectiveSense

structure CanonicalRow where
  coefficients : Nat → Rat
  rhs : Rat

def zeroCanonicalRow : CanonicalRow := ⟨fun _ => 0, 0⟩

def RawRowHolds (n : Nat) (row : RawRow) (x : Nat → Rat) : Prop :=
  match row.relation with
  | .le => dot n row.coefficients x ≤ row.rhs
  | .ge => row.rhs ≤ dot n row.coefficients x
  | .eq => dot n row.coefficients x = row.rhs

/-- Raw bounds and relation tags have their original, direct meanings. -/
def RawFeasible (model : RawModel) (x : Nat → Rat) : Prop :=
  (∀ row, row ∈ model.rows → RawRowHolds model.n row x) ∧
  (∀ j : Fin model.n, model.lower j.val ≤ x j.val ∧ x j.val ≤ model.upper j.val)

def RawMixedFeasible (model : RawModel) (x : Nat → Rat) : Prop :=
  RawFeasible model x ∧ MixedDomain model.n model.kinds x

def normalizeRow (row : RawRow) : List CanonicalRow :=
  let direct : CanonicalRow := ⟨row.coefficients, row.rhs⟩
  let reverse : CanonicalRow := ⟨fun j => -row.coefficients j, -row.rhs⟩
  match row.relation with
  | .le => [direct]
  | .ge => [reverse]
  | .eq => [direct, reverse]

def basis (coordinate index : Nat) : Rat := if index = coordinate then 1 else 0

def boundPair (lower upper : Nat → Rat) (j : Nat) : List CanonicalRow :=
  [⟨basis j, upper j⟩, ⟨fun i => -(basis j i), -(lower j)⟩]

/-- Explicit rows retain their order; each variable then contributes upper, lower. -/
def normalizeRows (model : RawModel) : List CanonicalRow :=
  model.rows.flatMap normalizeRow ++ (List.range model.n).flatMap (boundPair model.lower model.upper)

def normalizedA (model : RawModel) (i j : Nat) : Rat :=
  ((normalizeRows model).getD i zeroCanonicalRow).coefficients j

def normalizedB (model : RawModel) (i : Nat) : Rat :=
  ((normalizeRows model).getD i zeroCanonicalRow).rhs

def normalizedC (model : RawModel) (j : Nat) : Rat :=
  match model.sense with
  | .maximize => model.objective j
  | .minimize => -model.objective j

private def RowsFeasible (n : Nat) (rows : List CanonicalRow) (x : Nat → Rat) : Prop :=
  ∀ row, row ∈ rows → dot n row.coefficients x ≤ row.rhs

private theorem rows_append (n : Nat) (left right : List CanonicalRow) (x : Nat → Rat) :
    RowsFeasible n (left ++ right) x ↔ RowsFeasible n left x ∧ RowsFeasible n right x := by
  constructor
  · intro h
    exact ⟨fun row hr => h row (List.mem_append_left right hr),
      fun row hr => h row (List.mem_append_right left hr)⟩
  · intro ⟨hl, hr⟩ row hrow
    rcases List.mem_append.mp hrow with h | h
    · exact hl row h
    · exact hr row h

private theorem rows_flatMap {α : Type} (n : Nat) (rows : List α)
    (f : α → List CanonicalRow) (x : Nat → Rat) :
    RowsFeasible n (rows.flatMap f) x ↔ ∀ row, row ∈ rows → RowsFeasible n (f row) x := by
  constructor
  · intro h row hrow item hitem
    exact h item (List.mem_flatMap.mpr ⟨row, hrow, hitem⟩)
  · intro h item hitem
    rcases List.mem_flatMap.mp hitem with ⟨row, hrow, hitem⟩
    exact h row hrow item hitem

private theorem qsum_neg (n : Nat) (f : Nat → Rat) :
    qsum n (fun j => -f j) = -(qsum n f) := by
  induction n with
  | zero => rfl
  | succ n ih => simp only [qsum, ih, Rat.neg_add]

theorem dot_neg_coefficients (n : Nat) (a x : Nat → Rat) :
    dot n (fun j => -a j) x = -(dot n a x) := by
  simp only [dot, Rat.neg_mul, qsum_neg]

private theorem qsum_pick (n j : Nat) (x : Nat → Rat) (hj : j < n) :
    qsum n (fun i => if i = j then x i else 0) = x j := by
  induction n with
  | zero => omega
  | succ n ih =>
    by_cases hlt : j < n
    · have hne : n ≠ j := by omega
      simp only [qsum, hne, ↓reduceIte, Rat.add_zero]
      exact ih hlt
    · have heq : j = n := by omega
      subst j
      have hz : qsum n (fun i => if i = n then x i else 0) = 0 := by
        calc
          _ = qsum n (fun _ => 0) := by
            apply qsum_congr
            intro i hi
            have hne : i ≠ n := by omega
            simp only [hne, ↓reduceIte]
          _ = 0 := qsum_zero n
      simp only [qsum, hz, ↓reduceIte, Rat.zero_add]

theorem dot_basis (n j : Nat) (x : Nat → Rat) (hj : j < n) :
    dot n (basis j) x = x j := by
  unfold dot
  calc
    _ = qsum n (fun i => if i = j then x i else 0) := by
      apply qsum_congr
      intro i _
      by_cases h : i = j <;> simp [basis, h]
    _ = x j := qsum_pick n j x hj

private theorem row_normalization_correct (n : Nat) (row : RawRow) (x : Nat → Rat) :
    RowsFeasible n (normalizeRow row) x ↔ RawRowHolds n row x := by
  cases row with
  | mk coefficients relation rhs =>
    cases relation with
    | le => simp [RowsFeasible, normalizeRow, RawRowHolds]
    | ge => simp [RowsFeasible, normalizeRow, RawRowHolds, dot_neg_coefficients, Rat.neg_le_neg_iff]
    | eq =>
      simp only [RowsFeasible, normalizeRow, List.mem_cons, List.not_mem_nil, or_false,
        forall_eq_or_imp, forall_eq, dot_neg_coefficients, Rat.neg_le_neg_iff, RawRowHolds]
      exact ⟨fun h => Rat.le_antisymm h.1 h.2, fun h => ⟨h ▸ Rat.le_refl, h ▸ Rat.le_refl⟩⟩

private theorem bound_pair_correct (n j : Nat) (lower upper x : Nat → Rat) (hj : j < n) :
    RowsFeasible n (boundPair lower upper j) x ↔ lower j ≤ x j ∧ x j ≤ upper j := by
  simp [RowsFeasible, boundPair, dot_neg_coefficients, dot_basis n j x hj,
    Rat.neg_le_neg_iff, and_comm]

private theorem bounds_correct (n : Nat) (lower upper x : Nat → Rat) :
    RowsFeasible n ((List.range n).flatMap (boundPair lower upper)) x ↔
      ∀ j : Fin n, lower j.val ≤ x j.val ∧ x j.val ≤ upper j.val := by
  rw [rows_flatMap]
  constructor
  · intro h j
    exact (bound_pair_correct n j.val lower upper x j.isLt).mp
      (h j.val (List.mem_range.mpr j.isLt))
  · intro h j hj
    exact (bound_pair_correct n j lower upper x (List.mem_range.mp hj)).mpr
      (h ⟨j, List.mem_range.mp hj⟩)

private theorem rows_indexed (n : Nat) (rows : List CanonicalRow) (x : Nat → Rat) :
    RowsFeasible n rows x ↔ Feasible rows.length n
      (fun i => (rows.getD i zeroCanonicalRow).coefficients)
      (fun i => (rows.getD i zeroCanonicalRow).rhs) x := by
  constructor
  · intro h i
    have hi : rows.getD i.val zeroCanonicalRow = rows[i.val] := by
      simp [List.getD_eq_getElem?_getD, i.isLt]
    simpa only [hi] using h rows[i.val] (List.getElem_mem i.isLt)
  · intro h row hr
    rcases List.mem_iff_getElem.mp hr with ⟨i, hi, heq⟩
    have hd : rows.getD i zeroCanonicalRow = rows[i] := by
      simp [List.getD_eq_getElem?_getD, hi]
    simpa only [hd, heq] using h ⟨i, hi⟩

/-- Normalization preserves and reflects feasibility of all original rows and bounds. -/
theorem normalize_feasible_iff (model : RawModel) (x : Nat → Rat) :
    RawFeasible model x ↔
      Feasible (normalizeRows model).length model.n (normalizedA model) (normalizedB model) x := by
  unfold normalizedA normalizedB
  rw [← rows_indexed]
  unfold normalizeRows
  rw [rows_append, rows_flatMap, bounds_correct]
  unfold RawFeasible
  constructor
  · intro ⟨rows, bounds⟩
    exact ⟨fun row hr => (row_normalization_correct model.n row x).mpr (rows row hr), bounds⟩
  · intro ⟨rows, bounds⟩
    exact ⟨fun row hr => (row_normalization_correct model.n row x).mp (rows row hr), bounds⟩

theorem normalize_mixed_feasible_iff (model : RawModel) (x : Nat → Rat) :
    RawMixedFeasible model x ↔
      Feasible (normalizeRows model).length model.n (normalizedA model) (normalizedB model) x ∧
      MixedDomain model.n model.kinds x := by
  exact and_congr (normalize_feasible_iff model x) Iff.rfl

def ObjectiveAtLeast (sense : ObjectiveSense) (incumbent candidate : Rat) : Prop :=
  match sense with
  | .maximize => candidate ≤ incumbent
  | .minimize => incumbent ≤ candidate

def RawOptimal (model : RawModel) (x : Nat → Rat) : Prop :=
  RawFeasible model x ∧ ∀ z, RawFeasible model z →
    ObjectiveAtLeast model.sense (dot model.n model.objective x) (dot model.n model.objective z)

def RawMixedOptimal (model : RawModel) (x : Nat → Rat) : Prop :=
  RawMixedFeasible model x ∧ ∀ z, RawMixedFeasible model z →
    ObjectiveAtLeast model.sense (dot model.n model.objective x) (dot model.n model.objective z)

theorem normalized_objective_value (model : RawModel) (x : Nat → Rat) :
    dot model.n (normalizedC model) x = match model.sense with
      | .maximize => dot model.n model.objective x
      | .minimize => -(dot model.n model.objective x) := by
  unfold normalizedC
  cases model.sense <;> simp only [dot_neg_coefficients]

theorem normalize_objective_order (model : RawModel) (x z : Nat → Rat) :
    ObjectiveAtLeast model.sense (dot model.n model.objective x) (dot model.n model.objective z) ↔
      dot model.n (normalizedC model) z ≤ dot model.n (normalizedC model) x := by
  rw [normalized_objective_value, normalized_objective_value]
  cases model.sense <;> simp [ObjectiveAtLeast, Rat.neg_le_neg_iff]

theorem normalize_optimal_iff (model : RawModel) (x : Nat → Rat) :
    RawOptimal model x ↔ IsOptimal (normalizeRows model).length model.n
      (normalizedA model) (normalizedB model) (normalizedC model) x := by
  constructor
  · intro ⟨hx, optimum⟩
    refine ⟨(normalize_feasible_iff model x).mp hx, ?_⟩
    intro z hz
    exact (normalize_objective_order model x z).mp (optimum z ((normalize_feasible_iff model z).mpr hz))
  · intro ⟨hx, optimum⟩
    refine ⟨(normalize_feasible_iff model x).mpr hx, ?_⟩
    intro z hz
    exact (normalize_objective_order model x z).mpr (optimum z ((normalize_feasible_iff model z).mp hz))

theorem normalize_mixed_optimal_iff (model : RawModel) (x : Nat → Rat) :
    RawMixedOptimal model x ↔ IsMixedOptimal (normalizeRows model).length model.n
      (normalizedA model) (normalizedB model) (normalizedC model) model.kinds x := by
  constructor
  · intro ⟨hx, optimum⟩
    have h := (normalize_mixed_feasible_iff model x).mp hx
    refine ⟨h.1, h.2, ?_⟩
    intro z hz domain
    exact (normalize_objective_order model x z).mp
      (optimum z ((normalize_mixed_feasible_iff model z).mpr ⟨hz, domain⟩))
  · intro ⟨hx, domain, optimum⟩
    refine ⟨(normalize_mixed_feasible_iff model x).mpr ⟨hx, domain⟩, ?_⟩
    intro z hz
    have h := (normalize_mixed_feasible_iff model z).mp hz
    exact (normalize_objective_order model x z).mpr (optimum z h.1 h.2)

theorem normalize_infeasible_iff (model : RawModel) :
    (¬ ∃ x, RawFeasible model x) ↔
      ¬ ∃ x, Feasible (normalizeRows model).length model.n (normalizedA model) (normalizedB model) x := by
  constructor
  · intro h ⟨x, hx⟩
    exact h ⟨x, (normalize_feasible_iff model x).mpr hx⟩
  · intro h ⟨x, hx⟩
    exact h ⟨x, (normalize_feasible_iff model x).mp hx⟩

theorem normalize_mixed_infeasible_iff (model : RawModel) :
    (¬ ∃ x, RawMixedFeasible model x) ↔
      ¬ ∃ x, Feasible (normalizeRows model).length model.n (normalizedA model) (normalizedB model) x ∧
        MixedDomain model.n model.kinds x := by
  constructor
  · intro h ⟨x, hx⟩
    exact h ⟨x, (normalize_mixed_feasible_iff model x).mpr hx⟩
  · intro h ⟨x, hx⟩
    exact h ⟨x, (normalize_mixed_feasible_iff model x).mp hx⟩

end OptimizeProofs

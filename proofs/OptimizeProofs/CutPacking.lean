import Std
import Init.Data.Rat.Lemmas

/-!
Replay of the disjoint paid cuts in v37. The input is the retained part
of the original minimization problem: equality rows, two-term upper rows,
nonnegative coordinates, integrality and the original objective. The
checker works for every list of proposed row groups, regardless of how
they were found. All indices in certificates are zero-based.
-/
namespace OptimizeProofs.CutPacking

set_option autoImplicit false

/-- The original inequality is `a * x[flow] ≤ b * x[gate]`. -/
structure Link where
  flow : Nat
  gate : Nat
  a : Rat
  b : Rat
  deriving DecidableEq, Inhabited

structure Model where
  cols : Nat
  rows : Nat
  coeff : Nat → Nat → Rat
  rhs : Nat → Rat
  links : List Link
  integral : Nat → Bool
  cost : Nat → Rat
  offset : Rat

def total (f : Nat → Rat) : List Nat → Rat
  | [] => 0
  | j :: js => f j + total f js

def columns (p : Model) := List.range p.cols

structure Feasible (p : Model) (x : Nat → Rat) : Prop where
  nonneg : ∀ j ∈ columns p, 0 ≤ x j
  discrete : ∀ j ∈ columns p, p.integral j = true → ∃ z : Int, x j = (z : Rat)
  equality : ∀ i < p.rows, total (fun j => p.coeff i j * x j) (columns p) = p.rhs i
  link : ∀ l ∈ p.links, l.a * x l.flow ≤ l.b * x l.gate

def objective (p : Model) (x : Nat → Rat) : Rat :=
  p.offset + total (fun j => p.cost j * x j) (columns p)

def balance (p : Model) (group : List Nat) := total p.rhs group

def aggregate (p : Model) (group : List Nat) (j : Nat) :=
  total (fun i => p.coeff i j) group

def active (p : Model) (group : List Nat) :=
  (columns p).filter fun j => decide (0 < balance p group * aggregate p group j)

/-- The last eligible link is retained for each flow column. -/
def eligible (p : Model) (j : Nat) (l : Link) : Bool :=
  decide (l.flow = j ∧ l.gate < p.cols ∧ 0 < l.a ∧ 0 < l.b ∧
          p.integral l.gate = true ∧ 0 < p.cost l.gate)

def chosen (p : Model) (j : Nat) :=
  (p.links.reverse.find? (eligible p j)).getD default

def linked (p : Model) (j : Nat) : Bool :=
  decide (chosen p j ∈ p.links) && eligible p j (chosen p j)

def support (p : Model) (group : List Nat) :=
  (active p group).map fun j => (chosen p j).gate

private theorem add_le {a b c d : Rat} (ha : a ≤ b) (hc : c ≤ d) : a + c ≤ b + d :=
  Rat.le_trans (Rat.add_le_add_right.mpr ha) (Rat.add_le_add_left.mpr hc)

private theorem total_add (f g : Nat → Rat) (js : List Nat) :
    total (fun j => f j + g j) js = total f js + total g js := by
  induction js with
  | nil => simp [total, Rat.add_zero]
  | cons j js ih =>
    simp only [total, ih, Rat.add_assoc, Rat.add_left_comm]

private theorem total_scale (a : Rat) (f : Nat → Rat) (js : List Nat) :
    total (fun j => a * f j) js = a * total f js := by
  induction js with
  | nil => simp [total]
  | cons j js ih => simp only [total, ih, Rat.mul_add]

private theorem positive_term (f : Nat → Rat) (js : List Nat) (h : 0 < total f js) :
    ∃ j ∈ js, 0 < f j := by
  induction js with
  | nil => exact False.elim (Rat.lt_irrefl h)
  | cons j js ih =>
    by_cases hj : 0 < f j
    · exact ⟨j, by simp, hj⟩
    have rest : 0 < total f js := by
      apply Rat.not_le.mp
      intro hn
      have zero := add_le (Rat.not_lt.mp hj) hn
      rw [Rat.add_zero] at zero
      exact Rat.not_lt.mpr zero h
    obtain ⟨i, hi, hv⟩ := ih rest
    exact ⟨i, List.mem_cons_of_mem _ hi, hv⟩

private theorem square_pos {a : Rat} (h : a ≠ 0) : 0 < a * a := by
  rcases Rat.le_total (a := 0) (b := a) with h₁ | h₁
  · have hp := Rat.lt_of_le_of_ne h₁ (Ne.symm h)
    exact Rat.mul_pos hp hp
  · have hn := Rat.neg_lt_neg (Rat.lt_of_le_of_ne h₁ h)
    rw [Rat.neg_zero] at hn
    simpa only [Rat.neg_mul, Rat.mul_neg, Rat.neg_neg] using Rat.mul_pos hn hn

variable {p : Model} {x : Nat → Rat}

/-- Cancellation of internal columns is computed before testing signs. -/
theorem aggregate_eq (hx : Feasible p x) (group : List Nat)
    (valid : ∀ i ∈ group, i < p.rows) :
    total (fun j => aggregate p group j * x j) (columns p) = balance p group := by
  induction group with
  | nil =>
    simp only [aggregate, total, Rat.zero_mul, balance]
    induction columns p with
    | nil => rfl
    | cons j js ih => simp [total, ih, Rat.add_zero]
  | cons i is ih =>
    have tail := ih (fun k hk => valid k (List.mem_cons_of_mem i hk))
    simp only [aggregate, total, Rat.add_mul, balance] at tail ⊢
    rw [total_add, hx.equality i (valid i (by simp)), tail]

/-- The common sign of the balance and a coefficient is forced on a
positive coordinate, even if the balance and that coefficient are negative. -/
theorem active_positive (hx : Feasible p x) (group : List Nat)
    (valid : ∀ i ∈ group, i < p.rows) (nz : balance p group ≠ 0) :
    ∃ j ∈ active p group, 0 < x j := by
  have pos : 0 < total (fun j => balance p group * (aggregate p group j * x j)) (columns p) := by
    rw [total_scale, aggregate_eq hx group valid]
    exact square_pos nz
  obtain ⟨j, hj, h⟩ := positive_term _ _ pos
  rw [← Rat.mul_assoc] at h
  have xp : 0 < x j := by
    apply Rat.lt_of_le_of_ne (hx.nonneg j hj)
    intro hz
    rw [← hz, Rat.mul_zero] at h
    exact Rat.lt_irrefl h
  exact ⟨j, List.mem_filter.mpr ⟨hj, decide_eq_true (Rat.mul_pos_iff_of_pos_right xp |>.mp h)⟩, xp⟩

/-- A positive linked flow forces the corresponding integer charge. -/
theorem paid_gate (hx : Feasible p x) (j : Nat) (positive : 0 < x j)
    (ok : linked p j = true) : 1 ≤ x (chosen p j).gate := by
  simp only [linked, Bool.and_eq_true, eligible, decide_eq_true_eq] at ok
  obtain ⟨mem, src, idx, ha, hb, discrete, _⟩ := ok
  have row := hx.link _ mem
  rw [src] at row
  have hp : 0 < (chosen p j).b * x (chosen p j).gate := by
    apply Rat.not_le.mp
    intro h
    exact Rat.not_lt.mpr (Rat.le_trans row h) (Rat.mul_pos ha positive)
  have h := (Rat.mul_pos_iff_of_pos_left hb).mp hp
  obtain ⟨z, hz⟩ := hx.discrete _ (List.mem_range.mpr idx) discrete
  rw [hz] at h ⊢
  have zi := Rat.intCast_pos.mp h
  exact Rat.intCast_le_intCast.mpr (show (1 : Int) ≤ z by omega)

/-- No charge is counted more than once within a support. Repeated
gate IDs are harmless both in the minimum and the membership tests. -/
def fee (cost : Nat → Rat) : List Nat → Rat
  | [] => 0
  | j :: js => js.foldr (fun k v => min (cost k) v) (cost j)

private theorem min_left (a b : Rat) : min a b ≤ a := by
  rw [Rat.min_def]
  split
  · exact Rat.le_refl
  · exact Rat.le_of_lt (Rat.not_le.mp (by assumption))

private theorem min_right (a b : Rat) : min a b ≤ b := by
  rw [Rat.min_def]
  split
  · assumption
  · exact Rat.le_refl

private theorem fold_min_le (cost : Nat → Rat) (j : Nat) (js : List Nat) :
    ∀ k ∈ j :: js, js.foldr (fun l v => min (cost l) v) (cost j) ≤ cost k := by
  induction js with
  | nil =>
    intro k hk
    simp only [List.mem_singleton] at hk
    subst k
    exact Rat.le_refl
  | cons i js ih =>
    intro k hk
    simp only [List.mem_cons] at hk
    simp only [List.foldr_cons]
    rcases hk with h | h | h
    · exact Rat.le_trans (min_right _ _) (ih _ (List.mem_cons.mpr (Or.inl h)))
    · subst k
      exact min_left _ _
    · exact Rat.le_trans (min_right _ _) (ih _ (List.mem_cons_of_mem _ h))

theorem fee_le (cost : Nat → Rat) (gates : List Nat) (j : Nat) (hj : j ∈ gates) :
    fee cost gates ≤ cost j := by
  cases gates with
  | nil => simp at hj
  | cons i is => exact fold_min_le cost i is j hj

/-- Partition the remaining objective into charged and still available columns. -/
def spent (avail gates : List Nat) := avail.filter fun j => decide (j ∈ gates)
def left (avail gates : List Nat) := avail.filter fun j => decide (j ∉ gates)

private theorem partition (f : Nat → Rat) (avail gates : List Nat) :
    total f (spent avail gates) + total f (left avail gates) = total f avail := by
  induction avail with
  | nil => simp [spent, left, total, Rat.add_zero]
  | cons i is ih =>
    unfold spent left at ih ⊢
    by_cases h : i ∈ gates
    · simp only [List.filter_cons, h, not_true_eq_false, decide_true, decide_false,
        Bool.false_eq_true, ↓reduceIte, total, Rat.add_assoc, ih]
    · simp only [List.filter_cons, h, not_false_eq_true, decide_true, decide_false,
        Bool.false_eq_true, ↓reduceIte, total]
      rw [Rat.add_left_comm, ih]

private theorem total_nonneg (f : Nat → Rat) (js : List Nat)
    (hn : ∀ j ∈ js, 0 ≤ f j) : 0 ≤ total f js := by
  induction js with
  | nil => exact Rat.le_refl
  | cons i is ih =>
    exact Rat.add_nonneg (hn i (by simp)) (ih fun j hj => hn j (List.mem_cons_of_mem _ hj))

private theorem term_le (f : Nat → Rat) (js : List Nat)
    (hn : ∀ j ∈ js, 0 ≤ f j) (k : Nat) (hk : k ∈ js) :
    f k ≤ total f js := by
  induction js with
  | nil => simp at hk
  | cons i is ih =>
    have rest := fun j hj => hn j (List.mem_cons_of_mem i hj)
    rw [total]
    rcases List.mem_cons.mp hk with h | h
    · subst k
      have a := (Rat.add_le_add_left (c := f i)).mpr (total_nonneg f is rest)
      rwa [Rat.add_zero] at a
    · have a := add_le (hn i (by simp)) (ih rest h)
      rwa [Rat.zero_add] at a

def valid (p : Model) (avail group : List Nat) : Prop :=
  group.Pairwise (· < ·) ∧ (∀ i ∈ group, i < p.rows) ∧ balance p group ≠ 0 ∧
  active p group ≠ [] ∧ (∀ j ∈ active p group, linked p j = true) ∧
  ∀ k ∈ support p group, k ∈ avail

instance (p : Model) (avail group : List Nat) : Decidable (valid p avail group) := by
  unfold valid
  infer_instance

/-- Accepted groups require a fresh paid gate. The proof chooses one
using the feasible assignment, while the algorithm only uses the minimum. -/
theorem charge_sound (hx : Feasible p x) (avail group : List Nat)
    (subset : ∀ j ∈ avail, j ∈ columns p)
    (costs : ∀ j ∈ columns p, 0 ≤ p.cost j)
    (ok : valid p avail group) :
    fee p.cost (support p group) ≤
      total (fun j => p.cost j * x j) (spent avail (support p group)) := by
  obtain ⟨_, rows, nz, _, gates, fresh⟩ := ok
  obtain ⟨j, activeJ, positive⟩ := active_positive hx group rows nz
  let k := (chosen p j).gate
  have hk : k ∈ support p group := List.mem_map.mpr ⟨j, activeJ, rfl⟩
  have ha := fresh k hk
  have paid : 1 ≤ x k := paid_gate hx j positive (gates j activeJ)
  have price := Rat.mul_le_mul_of_nonneg_left paid (costs k (subset k ha))
  rw [Rat.mul_one] at price
  refine Rat.le_trans (fee_le _ _ k hk) (Rat.le_trans price ?_)
  apply term_le
  · intro i hi
    have mem := subset i (List.mem_filter.mp hi).1
    exact Rat.mul_nonneg (costs _ mem) (hx.nonneg _ mem)
  · exact List.mem_filter.mpr ⟨ha, decide_eq_true hk⟩

/-- Replay in order, removing the entire support after charging one minimum. -/
def pack (p : Model) (avail : List Nat) : List (List Nat) → Option Rat
  | [] => some 0
  | group :: groups =>
      if valid p avail group then
        let gates := support p group
        (pack p (left avail gates) groups).map (fun v => fee p.cost gates + v)
      else none

/-- The only inputs are the model and proposed equality row indices.
An empty or rejected certificate produces no numerical bound. -/
def check (p : Model) (groups : List (List Nat)) : Option Rat :=
  if groups ≠ [] ∧ (∀ j ∈ columns p, 0 ≤ p.cost j) then
    (pack p (columns p) groups).map (fun v => p.offset + v)
  else none

theorem pack_sound (hx : Feasible p x) (costs : ∀ j ∈ columns p, 0 ≤ p.cost j)
    (groups : List (List Nat)) (avail : List Nat) (v : Rat)
    (subset : ∀ j ∈ avail, j ∈ columns p)
    (accepted : pack p avail groups = some v) :
    v ≤ total (fun j => p.cost j * x j) avail := by
  induction groups generalizing avail v with
  | nil =>
    simp only [pack, Option.some.injEq] at accepted
    subst v
    exact total_nonneg _ avail fun j hj =>
      Rat.mul_nonneg (costs j (subset j hj)) (hx.nonneg j (subset j hj))
  | cons group groups ih =>
    rw [pack] at accepted
    split at accepted
    · rename_i ok
      let gates := support p group
      have first := charge_sound hx avail group subset costs ok
      cases ht : pack p (left avail gates) groups with
      | none =>
        simp only [gates] at ht
        simp [ht] at accepted
      | some t =>
        have tail := ih (left avail gates) t
          (fun j hj => subset j (List.mem_filter.mp hj).1) ht
        simp only [gates] at ht
        simp [ht] at accepted
        subst v
        have sum := add_le first tail
        rw [partition] at sum
        exact sum
    · contradiction

/-- Soundness for arbitrary rational feasible assignments. The fixed objective
offset is added once. The checker never needs to know the assignment. -/
theorem check_sound (p : Model) (groups : List (List Nat)) (lower : Rat)
    (accepted : check p groups = some lower) :
    ∀ x, Feasible p x → lower ≤ objective p x := by
  intro x hx
  unfold check at accepted
  split at accepted
  · rename_i ok
    cases h : pack p (columns p) groups with
    | none => simp [h] at accepted
    | some v =>
      simp [h] at accepted
      subst lower
      exact Rat.add_le_add_left.mpr (pack_sound hx ok.2 groups (columns p) v (fun _ hj => hj) h)
  · contradiction

/-- An independently feasible matching point is a global minimum. -/
theorem optimality_sound (p : Model) (groups : List (List Nat)) (x : Nat → Rat)
    (hx : Feasible p x) (accepted : check p groups = some (objective p x)) :
    Feasible p x ∧ ∀ z, Feasible p z → objective p x ≤ objective p z :=
  ⟨hx, check_sound p groups (objective p x) accepted⟩


/-! Extract the relaxation directly from a two-sided rational matrix.
    Extra inequalities and finite upper bounds are allowed. -/

structure Problem where
  cols : Nat
  rows : Nat
  coeff : Nat → Nat → Rat
  lo : Nat → Option Rat
  hi : Nat → Option Rat
  lower : Nat → Option Rat
  upper : Nat → Option Rat
  integral : Nat → Bool
  cost : Nat → Rat
  offset : Rat

def within (lo hi : Option Rat) (v : Rat) : Prop :=
  (∀ a, lo = some a → a ≤ v) ∧ (∀ b, hi = some b → v ≤ b)

structure Solution (q : Problem) (x : Nat → Rat) : Prop where
  box : ∀ j < q.cols, within (q.lower j) (q.upper j) (x j)
  discrete : ∀ j < q.cols, q.integral j = true → ∃ z : Int, x j = (z : Rat)
  row : ∀ i < q.rows, within (q.lo i) (q.hi i)
    (total (fun j => q.coeff i j * x j) (List.range q.cols))

def value (q : Problem) (x : Nat → Rat) :=
  q.offset + total (fun j => q.cost j * x j) (List.range q.cols)

def candidate (q : Problem) (i : Nat) : Link :=
  let js := List.range q.cols
  let f := (js.find? fun j => decide (0 < q.coeff i j)).getD q.cols
  let y := (js.find? fun j => decide (q.coeff i j < 0)).getD q.cols
  ⟨f, y, q.coeff i f, -q.coeff i y⟩

def term (k : Nat) (c : Rat) (j : Nat) := if j = k then c else (0 : Rat)

/-- Check the entire row so that a third column cannot be silently dropped. -/
def matchesRow (q : Problem) (i : Nat) (l : Link) : Prop :=
  q.hi i = some 0 ∧ l.flow < q.cols ∧ l.gate < q.cols ∧ l.flow ≠ l.gate ∧
  0 < l.a ∧ 0 < l.b ∧
  ∀ j ∈ List.range q.cols, q.coeff i j = term l.flow l.a j + term l.gate (-l.b) j

instance (q : Problem) (i : Nat) (l : Link) : Decidable (matchesRow q i l) := by
  unfold matchesRow
  infer_instance

def linksOf (q : Problem) : List Link :=
  (List.range q.rows).filterMap fun i =>
    if matchesRow q i (candidate q i) then some (candidate q i) else none

def rightSide (q : Problem) (i : Nat) := (q.lo i).getD 0

def equalityRow (q : Problem) (i : Nat) : Bool :=
  decide (q.lo i = some (rightSide q i) ∧ q.hi i = some (rightSide q i))

def extract (q : Problem) : Model where
  cols := q.cols
  rows := q.rows
  coeff i := if equalityRow q i then q.coeff i else fun _ => 0
  rhs i := if equalityRow q i then rightSide q i else 0
  links := linksOf q
  integral := q.integral
  cost := q.cost
  offset := q.offset

private theorem total_congr (js : List Nat) (f g : Nat → Rat)
    (h : ∀ j ∈ js, f j = g j) : total f js = total g js := by
  induction js with
  | nil => rfl
  | cons i is ih =>
    rw [total, total, h i (by simp), ih (fun j hj => h j (List.mem_cons_of_mem _ hj))]

private theorem total_zeros (js : List Nat) : total (fun _ => 0) js = 0 := by
  induction js with
  | nil => rfl
  | cons i is ih => rw [total, ih, Rat.add_zero]

private theorem one_term (js : List Nat) (hn : js.Nodup) (k : Nat) (hk : k ∈ js)
    (c : Rat) (x : Nat → Rat) :
    total (fun j => term k c j * x j) js = c * x k := by
  induction js with
  | nil => simp at hk
  | cons i is ih =>
    obtain ⟨fresh, tail⟩ := List.nodup_cons.mp hn
    rw [total]
    by_cases h : i = k
    · subst i
      have zero : total (fun j => term k c j * x j) is = 0 := by
        rw [← total_zeros is]
        apply total_congr
        intro j hj
        have ne : j ≠ k := fun he => fresh (he ▸ hj)
        simp [term, ne]
      rw [zero, Rat.add_zero]
      simp [term]
    · have mem := (List.mem_cons.mp hk).resolve_left (Ne.symm h)
      rw [ih tail mem]
      simp [term, h, Rat.zero_add]

variable {q : Problem}

theorem link_sound (hx : Solution q x) (l : Link) (hl : l ∈ linksOf q) :
    l.a * x l.flow ≤ l.b * x l.gate := by
  obtain ⟨i, hi, found⟩ := List.mem_filterMap.mp hl
  split at found
  · rename_i ok
    simp only [Option.some.injEq] at found
    rw [found] at ok
    obtain ⟨rhs, hf, hg, _, _, _, shape⟩ := ok
    have upper := (hx.row i (List.mem_range.mp hi)).2 0 rhs
    have sum := total_congr (List.range q.cols) (fun j => q.coeff i j * x j)
      (fun j => term l.flow l.a j * x j + term l.gate (-l.b) j * x j)
      (fun j hj => by rw [shape j hj, Rat.add_mul])
    rw [sum, total_add, one_term _ List.nodup_range _ (List.mem_range.mpr hf),
      one_term _ List.nodup_range _ (List.mem_range.mpr hg), Rat.neg_mul] at upper
    have bound := Rat.add_le_iff_le_sub.mp upper
    simpa only [Rat.sub_eq_add_neg, Rat.neg_neg, Rat.zero_add] using bound
  · contradiction

theorem extract_sound (hx : Solution q x)
    (domain : ∀ j ∈ List.range q.cols, q.lower j = some 0) :
    Feasible (extract q) x := by
  constructor
  · intro j hj
    exact (hx.box j (List.mem_range.mp hj)).1 0 (domain j hj)
  · intro j hj
    exact hx.discrete j (List.mem_range.mp hj)
  · intro i hi
    by_cases h : equalityRow q i = true
    · have pair := of_decide_eq_true (show decide (q.lo i = some (rightSide q i) ∧
          q.hi i = some (rightSide q i)) = true from h)
      have row := hx.row i hi
      simpa only [columns, extract, h, ↓reduceIte] using
        Rat.le_antisymm (row.2 _ pair.2) (row.1 _ pair.1)
    · simp only [extract, h, Bool.false_eq_true, ↓reduceIte, Rat.zero_mul, total_zeros]
  · exact link_sound hx

/-- Replay from a rational matrix without supplying preselected links. -/
def verify (q : Problem) (groups : List (List Nat)) : Option Rat :=
  if (∀ j ∈ List.range q.cols, q.lower j = some 0) ∧
      (∀ group ∈ groups, ∀ i ∈ group, equalityRow q i = true) then
    check (extract q) groups
  else none

theorem verify_sound (q : Problem) (groups : List (List Nat)) (lower : Rat)
    (accepted : verify q groups = some lower) :
    ∀ x, Solution q x → lower ≤ value q x := by
  intro x hx
  unfold verify at accepted
  split at accepted
  · rename_i ok
    exact check_sound _ _ _ accepted x (extract_sound hx ok.1)
  · contradiction


theorem verify_optimal (q : Problem) (groups : List (List Nat)) (x : Nat → Rat)
    (hx : Solution q x) (accepted : verify q groups = some (value q x)) :
    Solution q x ∧ ∀ z, Solution q z → value q x ≤ value q z :=
  ⟨hx, verify_sound q groups (value q x) accepted⟩

end OptimizeProofs.CutPacking

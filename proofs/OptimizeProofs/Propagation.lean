import Std
import Init.Data.Rat.Lemmas

/-!
Exact interval propagation for mixed linear systems. Each row is one upper
inequality. A lower inequality uses negated coefficients and right hand side.
Bounds may be absent. The algorithm works with rational assignments, with
integrality required only on designated coordinates.

The row pass computes minima from one snapshot. Prefixes are subtracted from
the residual budget, and suffix minima are cached. This expresses the same
exclusion of the current term without summing any infinite quantities.
-/

namespace OptimizeProofs.Propagation

set_option autoImplicit false

structure Interval where
  lo : Option Rat
  hi : Option Rat

structure Term (n : Nat) where
  col : Fin n
  a : Rat

structure Row (n : Nat) where
  terms : List (Term n)
  rhs : Rat

abbrev Box (n : Nat) := Fin n → Interval
abbrev Point (n : Nat) := Fin n → Rat
abbrev Flags (n : Nat) := Fin n → Bool

variable {n : Nat}

def value (x : Point n) : List (Term n) → Rat
  | [] => 0
  | t :: ts => t.a * x t.col + value x ts

def Holds (r : Row n) (x : Point n) : Prop := value x r.terms ≤ r.rhs

def Contains (i : Interval) (v : Rat) : Prop :=
  (∀ l, i.lo = some l → l ≤ v) ∧ (∀ u, i.hi = some u → v ≤ u)

def Inside (b : Box n) (x : Point n) : Prop := ∀ j, Contains (b j) (x j)

def Integral (f : Flags n) (x : Point n) : Prop :=
  ∀ j, f j = true → ∃ z : Int, x j = (z : Rat)

def Feasible (f : Flags n) (rows : List (Row n)) (b : Box n) (x : Point n) : Prop :=
  Integral f x ∧ Inside b x ∧ ∀ r ∈ rows, Holds r x

def roundBox (f : Flags n) (b : Box n) : Box n := fun j =>
  if f j then
    ⟨(b j).lo.map fun v => (v.ceil : Rat), (b j).hi.map fun v => (v.floor : Rat)⟩
  else b j

theorem roundBox_preserves {f : Flags n} {b : Box n} {x : Point n}
    (integral : Integral f x) (inside : Inside b x) : Inside (roundBox f b) x := by
  intro j
  unfold roundBox
  split
  · rename_i h
    obtain ⟨z, hz⟩ := integral j h
    constructor
    · intro l hl
      obtain ⟨v, hv, rfl⟩ := Option.map_eq_some_iff.mp hl
      rw [hz]
      exact Rat.intCast_le_intCast.mpr (Rat.ceil_le_iff.mpr (hz ▸ (inside j).1 v hv))
    · intro u hu
      obtain ⟨v, hv, rfl⟩ := Option.map_eq_some_iff.mp hu
      rw [hz]
      exact Rat.intCast_le_intCast.mpr (Rat.le_floor_iff.mpr (hz ▸ (inside j).2 v hv))
  · exact inside j

def raiseLower (i : Interval) (v : Rat) : Interval :=
  match i.lo with
  | none => ⟨some v, i.hi⟩
  | some l => if l < v then ⟨some v, i.hi⟩ else i

def lowerUpper (i : Interval) (v : Rat) : Interval :=
  match i.hi with
  | none => ⟨i.lo, some v⟩
  | some u => if v < u then ⟨i.lo, some v⟩ else i

private theorem raiseLower_preserves {i : Interval} {x v : Rat}
    (h : Contains i x) (hv : v ≤ x) : Contains (raiseLower i v) x := by
  have keep : Contains ⟨some v, i.hi⟩ x :=
    ⟨fun _ e => Option.some.inj e ▸ hv, h.2⟩
  unfold raiseLower
  split
  · exact keep
  · split <;> assumption

private theorem lowerUpper_preserves {i : Interval} {x v : Rat}
    (h : Contains i x) (hv : x ≤ v) : Contains (lowerUpper i v) x := by
  have keep : Contains ⟨i.lo, some v⟩ x :=
    ⟨h.1, fun _ e => Option.some.inj e ▸ hv⟩
  unfold lowerUpper
  split
  · exact keep
  · split <;> assumption

/-- Intersect one coordinate with the consequence of a*x ≤ residual.
For negative a, lower rounding is toward positive infinity. -/
def tighten (f : Flags n) (b : Box n) (t : Term n) (residual : Rat) : Box n :=
  fun j =>
    if j = t.col then
      let bound := residual / t.a
      if 0 < t.a then
        lowerUpper (b j) (if f j then (bound.floor : Rat) else bound)
      else if t.a < 0 then
        raiseLower (b j) (if f j then (bound.ceil : Rat) else bound)
      else b j
    else b j

theorem tighten_preserves {f : Flags n} {b : Box n} {x : Point n}
    (integral : Integral f x) (inside : Inside b x)
    (t : Term n) (residual : Rat) (h : t.a * x t.col ≤ residual) :
    Inside (tighten f b t residual) x := by
  intro j
  by_cases he : j = t.col
  · subst j
    simp only [tighten, ↓reduceIte]
    split
    · rename_i hp
      have hu : x t.col ≤ residual / t.a := by
        apply Rat.le_of_mul_le_mul_right _ hp
        rw [Rat.mul_comm (x t.col), Rat.div_mul_cancel (Rat.ne_of_gt hp)]
        exact h
      apply lowerUpper_preserves (inside t.col)
      split
      · rename_i hd
        obtain ⟨z, hz⟩ := integral t.col hd
        rw [hz] at hu ⊢
        exact Rat.intCast_le_intCast.mpr (Rat.le_floor_iff.mpr hu)
      · exact hu
    · split
      · rename_i hn
        have hp : 0 < -t.a := by simpa using Rat.neg_lt_neg hn
        have hl : residual / t.a ≤ x t.col := by
          apply Rat.le_of_mul_le_mul_right _ hp
          rw [Rat.mul_neg, Rat.mul_neg, Rat.div_mul_cancel (Rat.ne_of_lt hn),
              Rat.mul_comm (x t.col)]
          exact Rat.neg_le_neg h
        apply raiseLower_preserves (inside t.col)
        split
        · rename_i hd
          obtain ⟨z, hz⟩ := integral t.col hd
          rw [hz] at hl ⊢
          exact Rat.intCast_le_intCast.mpr (Rat.ceil_le_iff.mpr hl)
        · exact hl
      · exact inside t.col
  · simpa only [tighten, he, ↓reduceIte] using inside j

def minimumTerm (b : Box n) (t : Term n) : Option Rat :=
  if t.a = 0 then some 0
  else if 0 < t.a then (b t.col).lo.map (t.a * ·)
  else (b t.col).hi.map (t.a * ·)

theorem minimumTerm_le {b : Box n} {x : Point n} (inside : Inside b x)
    {t : Term n} {v : Rat} (h : minimumTerm b t = some v) :
    v ≤ t.a * x t.col := by
  unfold minimumTerm at h
  split at h
  · rename_i hz
    rw [← Option.some.inj h, hz, Rat.zero_mul]
    exact Rat.le_refl
  · split at h
    · rename_i hp
      obtain ⟨l, hl, rfl⟩ := Option.map_eq_some_iff.mp h
      exact Rat.mul_le_mul_of_nonneg_left ((inside t.col).1 l hl) (Rat.le_of_lt hp)
    · rename_i hn
      obtain ⟨u, hu, rfl⟩ := Option.map_eq_some_iff.mp h
      have ha : 0 ≤ -t.a := by simpa using Rat.neg_le_neg (Rat.not_lt.mp hn)
      have le := Rat.mul_le_mul_of_nonneg_left ((inside t.col).2 u hu) ha
      rwa [Rat.neg_mul, Rat.neg_mul, Rat.neg_le_neg_iff] at le

abbrev Cache (n : Nat) := List (Term n × Option Rat)

/-- A missing minimum means no finite estimate from the current box. -/
def addMin : Option Rat → Option Rat → Option Rat
  | some a, some b => some (a + b)
  | _, _ => none

/-- Compute a lower estimate for the entire row and for each strict suffix. -/
def prepare (base : Box n) : List (Term n) → Option Rat × Cache n
  | [] => (some 0, [])
  | t :: ts =>
    let tail := prepare base ts
    (addMin (minimumTerm base t) tail.1, (t, tail.1) :: tail.2)

theorem prepare_le {b : Box n} {x : Point n} (inside : Inside b x)
    (ts : List (Term n)) {v : Rat} (h : (prepare b ts).1 = some v) :
    v ≤ value x ts := by
  induction ts generalizing v with
  | nil =>
    rw [← Option.some.inj h, value]
    exact Rat.le_refl
  | cons t ts ih =>
    simp only [prepare] at h
    cases a : minimumTerm b t <;> cases c : (prepare b ts).1 <;>
      simp [a, c, addMin] at h
    subst v
    exact Rat.le_trans (Rat.add_le_add_right.mpr (minimumTerm_le inside a))
      (Rat.add_le_add_left.mpr (ih c))

def update (f : Flags n) (b : Box n) (t : Term n) (rhs : Rat) : Option Rat → Box n
  | none => b
  | some rest => tighten f b t (rhs - rest)

/-- Use the current row's original bounds throughout. A term without a
minimum can itself be tightened. No later term can then be isolated. -/
def sweep (f : Flags n) (base : Box n) : Cache n → Rat → Box n → Box n
  | [], _, b => b
  | (t, rest) :: ts, rhs, b =>
    let next := update f b t rhs rest
    match minimumTerm base t with
    | none => next
    | some amount => sweep f base ts (rhs - amount) next

theorem sweep_preserves {f : Flags n} {base : Box n} {x : Point n}
    (integral : Integral f x) (initial : Inside base x)
    (ts : List (Term n)) (rhs : Rat) (b : Box n)
    (holds : value x ts ≤ rhs) (inside : Inside b x) :
    Inside (sweep f base (prepare base ts).2 rhs b) x := by
  induction ts generalizing rhs b with
  | nil => exact inside
  | cons t ts ih =>
    change t.a * x t.col + value x ts ≤ rhs at holds
    have next : Inside (update f b t rhs (prepare base ts).1) x := by
      cases tail : (prepare base ts).1 with
      | none => exact inside
      | some v =>
        apply tighten_preserves integral inside
        exact Rat.le_sub_iff.mpr
          (Rat.le_trans (Rat.add_le_add_left.mpr (prepare_le initial ts tail)) holds)
    simp only [prepare, sweep]
    cases a : minimumTerm base t with
    | none => exact next
    | some v =>
      apply ih _ _ _ next
      apply Rat.le_sub_iff.mpr
      rw [Rat.add_comm]
      exact Rat.le_trans (Rat.add_le_add_right.mpr (minimumTerm_le initial a)) holds

def emptyInterval (i : Interval) : Bool :=
  match i.lo, i.hi with
  | some l, some u => decide (u < l)
  | _, _ => false

def checked (b : Box n) : Option (Box n) :=
  if (List.finRange n).any (fun j => emptyInterval (b j)) then none else some b

theorem checked_inside {b : Box n} {x : Point n} (inside : Inside b x) :
    checked b = some b := by
  unfold checked
  split
  · rename_i bad
    obtain ⟨j, _, conflict⟩ := List.any_eq_true.mp bad
    unfold emptyInterval at conflict
    split at conflict
    · rename_i l u hl hu
      have le := Rat.le_trans ((inside j).1 l hl) ((inside j).2 u hu)
      exact False.elim ((Rat.not_lt.mpr le) (of_decide_eq_true conflict))
    · contradiction
  · rfl

/-- Reject a row whose full minimum exceeds the right hand side. Otherwise
propagate its coordinate bounds and test the resulting box for emptiness. -/
def process (f : Flags n) (r : Row n) (b : Box n) : Option (Box n) :=
  let cache := prepare b r.terms
  if cache.1.any (fun a => decide (r.rhs < a)) then none
  else checked (sweep f b cache.2 r.rhs b)

theorem process_preserves {f : Flags n} {b : Box n} {x : Point n} {r : Row n}
    (integral : Integral f x) (inside : Inside b x) (holds : Holds r x) :
    ∃ out, process f r b = some out ∧ Inside out x := by
  have after := sweep_preserves integral inside r.terms r.rhs b holds inside
  refine ⟨_, ?_, after⟩
  unfold process
  dsimp only
  split
  · rename_i bad
    cases h : (prepare b r.terms).1 with
    | none => simp [h] at bad
    | some v =>
      have le := Rat.le_trans (prepare_le inside r.terms h) holds
      simp [h, Rat.not_lt.mpr le] at bad
  · exact checked_inside after

def pass (f : Flags n) : List (Row n) → Box n → Option (Box n)
  | [], b => some b
  | r :: rs, b => (process f r b).bind (pass f rs)

theorem pass_preserves {f : Flags n} {b : Box n} {x : Point n} {rows : List (Row n)}
    (integral : Integral f x) (inside : Inside b x) (holds : ∀ r ∈ rows, Holds r x) :
    ∃ out, pass f rows b = some out ∧ Inside out x := by
  induction rows generalizing b with
  | nil => exact ⟨b, rfl, inside⟩
  | cons r rs ih =>
    obtain ⟨c, eq, ok⟩ := process_preserves integral inside (holds r (by simp))
    rw [pass, eq]
    exact ih ok (fun t ht => holds t (List.mem_cons_of_mem r ht))

def iterate (f : Flags n) (rows : List (Row n)) : Nat → Box n → Option (Box n)
  | 0, b => some b
  | k+1, b => (pass f rows b).bind (iterate f rows k)

theorem iterate_preserves {f : Flags n} {b : Box n} {x : Point n} {rows : List (Row n)}
    (fuel : Nat) (integral : Integral f x) (inside : Inside b x)
    (holds : ∀ r ∈ rows, Holds r x) :
    ∃ out, iterate f rows fuel b = some out ∧ Inside out x := by
  induction fuel generalizing b with
  | zero => exact ⟨b, rfl, inside⟩
  | succ k ih =>
    obtain ⟨c, eq, ok⟩ := pass_preserves integral inside holds
    rw [iterate, eq]
    exact ih ok

/-- Run at most the supplied number of passes. Only an actual detected
contradiction yields none. Exhaustion returns the retained box. -/
def propagate (f : Flags n) (rows : List (Row n)) (fuel : Nat) (b : Box n) :
    Option (Box n) :=
  (checked (roundBox f b)).bind (iterate f rows fuel)

theorem propagation_preserves {f : Flags n} {rows : List (Row n)} {b : Box n}
    {x : Point n} (fuel : Nat) (feasible : Feasible f rows b x) :
    ∃ out, propagate f rows fuel b = some out ∧ Feasible f rows out x := by
  obtain ⟨integral, inside, holds⟩ := feasible
  have rounded := roundBox_preserves integral inside
  obtain ⟨out, eq, ok⟩ := iterate_preserves fuel integral rounded holds
  refine ⟨out, ?_, integral, ok, holds⟩
  rw [propagate, checked_inside rounded]
  exact eq

theorem infeasible_sound {f : Flags n} {rows : List (Row n)} {b : Box n}
    {fuel : Nat} (failed : propagate f rows fuel b = none) :
    ¬ ∃ x, Feasible f rows b x := by
  rintro ⟨x, feasible⟩
  obtain ⟨_, eq, _⟩ := propagation_preserves fuel feasible
  rw [failed] at eq
  contradiction

/-! ## Two-sided rows and integer row spacing -/

/-- A sparse bounded row before splitting it into signed inequalities. -/
structure Band (n : Nat) where
  terms : List (Term n)
  bounds : Interval

def Satisfies (f : Flags n) (rows : List (Band n)) (b : Box n) (x : Point n) : Prop :=
  Integral f x ∧ Inside b x ∧ ∀ r ∈ rows, Contains r.bounds (value x r.terms)

/-- Candidate spacing for an integer row. The explicit divisibility check
below makes the soundness theorem independent of maximality of this spacing. -/
def spacing (ts : List (Term n)) : Rat :=
  let g := ts.foldl (fun g t => Nat.gcd g t.a.num.natAbs) 0
  let d := ts.foldl (fun d t => Nat.lcm d t.a.den) 1
  (g : Rat) / (d : Rat)

def onGrid (f : Flags n) (unit : Rat) (t : Term n) : Bool :=
  f t.col && decide (t.a = unit * ((t.a / unit).floor : Rat))

theorem grid_value {f : Flags n} {x : Point n} (integral : Integral f x) (unit : Rat)
    (ts : List (Term n)) (ok : ts.all (onGrid f unit) = true) :
    ∃ k : Int, value x ts = unit * (k : Rat) := by
  induction ts with
  | nil =>
    exact ⟨0, by simp [value]⟩
  | cons t ts ih =>
    simp only [List.all_cons, onGrid, Bool.and_eq_true, decide_eq_true_eq] at ok
    obtain ⟨⟨discrete, ratio⟩, tail⟩ := ok
    obtain ⟨z, hz⟩ := integral t.col discrete
    obtain ⟨k, hk⟩ := ih tail
    refine ⟨(t.a / unit).floor * z + k, ?_⟩
    rw [value, hz, hk, Rat.intCast_add, Rat.intCast_mul, Rat.mul_add, ← Rat.mul_assoc,
        ← ratio]

def clipGrid (unit : Rat) (i : Interval) : Interval :=
  ⟨i.lo.map fun v => unit * ((v / unit).ceil : Rat),
   i.hi.map fun v => unit * ((v / unit).floor : Rat)⟩

theorem clipGrid_preserves {unit : Rat} {k : Int} {i : Interval}
    (h : 0 < unit) (ok : Contains i (unit * (k : Rat))) :
    Contains (clipGrid unit i) (unit * (k : Rat)) := by
  constructor
  · intro l hl
    obtain ⟨v, hv, rfl⟩ := Option.map_eq_some_iff.mp hl
    apply Rat.mul_le_mul_of_nonneg_left _ (Rat.le_of_lt h)
    apply Rat.intCast_le_intCast.mpr
    apply Rat.ceil_le_iff.mpr
    apply Rat.le_of_mul_le_mul_right _ h
    rw [Rat.div_mul_cancel (Rat.ne_of_gt h), Rat.mul_comm (k : Rat)]
    exact ok.1 v hv
  · intro u hu
    obtain ⟨v, hv, rfl⟩ := Option.map_eq_some_iff.mp hu
    apply Rat.mul_le_mul_of_nonneg_left _ (Rat.le_of_lt h)
    apply Rat.intCast_le_intCast.mpr
    apply Rat.le_floor_iff.mpr
    apply Rat.le_of_mul_le_mul_right _ h
    rw [Rat.div_mul_cancel (Rat.ne_of_gt h), Rat.mul_comm (k : Rat)]
    exact ok.2 v hv

/-- Only round when both sides are present, the step is positive, and
each coefficient is a verified integer multiple on a discrete column. -/
def narrow (f : Flags n) (r : Band n) : Interval :=
  let u := spacing r.terms
  if r.bounds.lo.isSome ∧ r.bounds.hi.isSome ∧ 0 < u ∧ r.terms.all (onGrid f u) then
    clipGrid u r.bounds
  else r.bounds

theorem narrow_preserves {f : Flags n} {x : Point n} {r : Band n}
    (integral : Integral f x) (ok : Contains r.bounds (value x r.terms)) :
    Contains (narrow f r) (value x r.terms) := by
  unfold narrow
  dsimp only
  split
  · rename_i h
    obtain ⟨k, eq⟩ := grid_value integral _ _ h.2.2.2
    rw [eq] at ok ⊢
    exact clipGrid_preserves h.2.2.1 ok
  · exact ok

def reverseSign (ts : List (Term n)) : List (Term n) :=
  ts.map fun t => ⟨t.col, -t.a⟩

theorem reverseSign_value (x : Point n) (ts : List (Term n)) :
    value x (reverseSign ts) = -value x ts := by
  induction ts with
  | nil => simp [reverseSign, value]
  | cons t ts ih =>
    unfold reverseSign at *
    simp only [List.map_cons, value, ih, Rat.neg_mul, Rat.neg_add]

def sides (ts : List (Term n)) (i : Interval) : List (Row n) :=
  (i.hi.map fun h => Row.mk ts h).toList ++
  (i.lo.map fun l => Row.mk (reverseSign ts) (-l)).toList

theorem sides_hold {x : Point n} {ts : List (Term n)} {i : Interval}
    (ok : Contains i (value x ts)) : ∀ r ∈ sides ts i, Holds r x := by
  intro r hr
  obtain h | h := List.mem_append.mp hr
  · obtain ⟨v, hv, rfl⟩ := Option.map_eq_some_iff.mp (Option.mem_toList.mp h)
    exact ok.2 v hv
  · obtain ⟨v, hv, rfl⟩ := Option.map_eq_some_iff.mp (Option.mem_toList.mp h)
    change value x (reverseSign ts) ≤ -v
    rw [reverseSign_value, Rat.neg_le_neg_iff]
    exact ok.1 v hv

def expand (f : Flags n) : List (Band n) → Option (List (Row n))
  | [] => some []
  | r :: rs =>
    let bounds := narrow f r
    if emptyInterval bounds then none
    else (expand f rs).map (sides r.terms bounds ++ ·)

theorem expand_preserves {f : Flags n} {x : Point n} {rows : List (Band n)}
    (integral : Integral f x)
    (holds : ∀ r ∈ rows, Contains r.bounds (value x r.terms)) :
    ∃ inequalities, expand f rows = some inequalities ∧ ∀ r ∈ inequalities, Holds r x := by
  induction rows with
  | nil => exact ⟨[], rfl, by simp⟩
  | cons r rs ih =>
    have inside := narrow_preserves integral (holds r (by simp))
    obtain ⟨rest, eq, tail⟩ := ih (fun t h => holds t (List.mem_cons_of_mem r h))
    have live : emptyInterval (narrow f r) ≠ true := by
      intro bad
      unfold emptyInterval at bad
      split at bad
      · rename_i l u hl hu
        have le := Rat.le_trans (inside.1 l hl) (inside.2 u hu)
        exact (Rat.not_lt.mpr le) (of_decide_eq_true bad)
      · contradiction
    refine ⟨sides r.terms (narrow f r) ++ rest, ?_, ?_⟩
    · simp [expand, live, eq]
    · intro t ht
      exact (List.mem_append.mp ht).elim (sides_hold inside t) (tail t)

/-- Full entry point for two-sided rows with optional bounds. -/
def run (f : Flags n) (rows : List (Band n)) (fuel : Nat) (b : Box n) :
    Option (Box n) :=
  (expand f rows).bind fun sides => propagate f sides fuel b

theorem run_preserves {f : Flags n} {rows : List (Band n)} {b : Box n}
    {x : Point n} (fuel : Nat) (feasible : Satisfies f rows b x) :
    ∃ out, run f rows fuel b = some out ∧ Satisfies f rows out x := by
  obtain ⟨integral, inside, holds⟩ := feasible
  obtain ⟨ineq, eq, valid⟩ := expand_preserves integral holds
  obtain ⟨out, step, _, after, _⟩ :=
    propagation_preserves (f := f) (rows := ineq) (b := b) (x := x) fuel ⟨integral, inside, valid⟩
  refine ⟨out, ?_, integral, after, holds⟩
  rw [run, eq]
  exact step

/-- Every reported contradiction rules out every mixed rational assignment
to the original two-sided system, for any chosen number of passes. -/
theorem contradiction_sound {f : Flags n} {rows : List (Band n)} {b : Box n}
    {fuel : Nat} (failed : run f rows fuel b = none) :
    ¬ ∃ x, Satisfies f rows b x := by
  rintro ⟨x, feasible⟩
  obtain ⟨_, eq, _⟩ := run_preserves fuel feasible
  rw [failed] at eq
  contradiction

/-! ## No widening

The preceding direction guarantees the algorithm cannot remove a solution.
The following direction establishes that a returned domain is actually a
subdomain of the input, even for assignments that do not satisfy the rows.
-/

private theorem round_subset {f : Flags n} {b : Box n} {x : Point n}
    (ok : Inside (roundBox f b) x) : Inside b x := by
  intro j
  have h := ok j
  unfold roundBox at h
  split at h
  · constructor
    · intro l hl
      exact Rat.le_trans Rat.le_ceil (h.1 (l.ceil : Rat) (by simp [hl]))
    · intro u hu
      exact Rat.le_trans (h.2 (u.floor : Rat) (by simp [hu])) (Rat.floor_le u)
  · exact h

private theorem raiseLower_subset {i : Interval} {x v : Rat}
    (h : Contains (raiseLower i v) x) : Contains i x := by
  unfold raiseLower at h
  split at h
  · rename_i e
    exact ⟨by simp [e], h.2⟩
  · rename_i l e
    split at h
    · rename_i lt
      refine ⟨?_, h.2⟩
      intro w hw
      rw [e] at hw
      rw [← Option.some.inj hw]
      exact Rat.le_trans (Rat.le_of_lt lt) (h.1 v rfl)
    · exact h

private theorem lowerUpper_subset {i : Interval} {x v : Rat}
    (h : Contains (lowerUpper i v) x) : Contains i x := by
  unfold lowerUpper at h
  split at h
  · rename_i e
    exact ⟨h.1, by simp [e]⟩
  · rename_i u e
    split at h
    · rename_i lt
      refine ⟨h.1, ?_⟩
      intro w hw
      rw [e] at hw
      rw [← Option.some.inj hw]
      exact Rat.le_trans (h.2 v rfl) (Rat.le_of_lt lt)
    · exact h

private theorem update_subset {f : Flags n} {b : Box n} {x : Point n} {t : Term n}
    {rhs : Rat} {rest : Option Rat} (ok : Inside (update f b t rhs rest) x) : Inside b x := by
  cases rest with
  | none => exact ok
  | some v =>
    intro j
    have h := ok j
    simp only [update, tighten] at h
    split at h
    · split at h
      · exact lowerUpper_subset h
      · split at h
        · exact raiseLower_subset h
        · exact h
    · exact h

private theorem sweep_subset {f : Flags n} {base b : Box n} {x : Point n}
    {ts : Cache n} {rhs : Rat} (ok : Inside (sweep f base ts rhs b) x) : Inside b x := by
  induction ts generalizing rhs b with
  | nil => exact ok
  | cons item rest ih =>
    obtain ⟨t, estimate⟩ := item
    simp only [sweep] at ok
    split at ok
    · exact update_subset ok
    · exact update_subset (ih ok)

private theorem checked_subset {b out : Box n} {x : Point n}
    (eq : checked b = some out) (ok : Inside out x) : Inside b x := by
  unfold checked at eq
  split at eq
  · contradiction
  · rw [Option.some.inj eq]
    exact ok

private theorem process_subset {f : Flags n} {b out : Box n} {x : Point n} {r : Row n}
    (eq : process f r b = some out) (ok : Inside out x) : Inside b x := by
  simp only [process] at eq
  split at eq
  · contradiction
  · exact sweep_subset (checked_subset eq ok)

private theorem pass_subset {f : Flags n} {b out : Box n} {x : Point n} {rs : List (Row n)}
    (eq : pass f rs b = some out) (ok : Inside out x) : Inside b x := by
  induction rs generalizing b with
  | nil =>
    rw [pass] at eq
    rwa [Option.some.inj eq]
  | cons r rs ih =>
    rw [pass] at eq
    obtain ⟨c, next, tail⟩ := Option.bind_eq_some_iff.mp eq
    exact process_subset next (ih tail)

private theorem iterate_subset {f : Flags n} {b out : Box n} {x : Point n}
    {rows : List (Row n)} {fuel : Nat} (eq : iterate f rows fuel b = some out)
    (ok : Inside out x) : Inside b x := by
  induction fuel generalizing b with
  | zero =>
    rw [iterate] at eq
    rwa [Option.some.inj eq]
  | succ k ih =>
    rw [iterate] at eq
    obtain ⟨c, next, tail⟩ := Option.bind_eq_some_iff.mp eq
    exact pass_subset next (ih tail)

theorem run_subset {f : Flags n} {rows : List (Band n)} {b out : Box n}
    {fuel : Nat} (eq : run f rows fuel b = some out) {x : Point n} (ok : Inside out x) :
    Inside b x := by
  unfold run at eq
  obtain ⟨rows, _, eq⟩ := Option.bind_eq_some_iff.mp eq
  unfold propagate at eq
  obtain ⟨c, next, tail⟩ := Option.bind_eq_some_iff.mp eq
  exact round_subset (checked_subset next (iterate_subset tail ok))

/-- With the original constraints retained, the input and output have
exactly the same feasible assignments after any number of passes. -/
theorem same_feasible_set {f : Flags n} {rows : List (Band n)} {b out : Box n}
    {fuel : Nat} (eq : run f rows fuel b = some out) (x : Point n) :
    Satisfies f rows out x ↔ Satisfies f rows b x := by
  constructor
  · exact fun h => ⟨h.1, run_subset eq h.2.1, h.2.2⟩
  · intro h
    obtain ⟨other, ret, keep⟩ := run_preserves fuel h
    rw [eq] at ret
    rw [Option.some.inj ret]
    exact keep

end OptimizeProofs.Propagation

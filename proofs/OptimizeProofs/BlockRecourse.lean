import Std
import Init.Data.Rat.Lemmas

/-!
Conditional optimization for a mixed integer block. Fix the exterior and
choose the core decisions. Each residual inequality must then involve at
most one response column. A two-sided row is a pair of inequalities.

The finite core search retains one cheapest prefix per exact activity key.
All possible next choices, their incremental costs and the remaining rows
must be determined by this key and the stage. Theorems for the full search
establish a block optimum. A state cap only preserves the origin of a plan.
-/

namespace OptimizeProofs.BlockRecourse

set_option autoImplicit false

structure Window where
  lo : Rat
  hi : Rat

/-- Signed inequality a*y ≤ rhs with the contributions of fixed terms removed. -/
structure Row where
  a : Rat
  rhs : Rat

structure Column where
  domain : Window
  integer : Bool
  price : Rat
  rows : List Row

def Inside (d : Window) (y : Rat) : Prop := d.lo ≤ y ∧ y ≤ d.hi

def Legal (c : Column) (y : Rat) : Prop :=
  Inside c.domain y ∧ (∀ r ∈ c.rows, r.a * y ≤ r.rhs) ∧
    (c.integer = true → ∃ z : Int, y = (z : Rat))

def intersect (d : Window) (r : Row) : Window :=
  if 0 < r.a then ⟨d.lo, min d.hi (r.rhs / r.a)⟩
  else if r.a < 0 then ⟨max d.lo (r.rhs / r.a), d.hi⟩
  else if 0 ≤ r.rhs then d else ⟨1, 0⟩

private theorem positive {a y b : Rat} (ha : 0 < a) :
    y ≤ b / a ↔ a * y ≤ b := by
  constructor
  · intro h
    have := Rat.mul_le_mul_of_nonneg_right h (Rat.le_of_lt ha)
    rwa [Rat.div_mul_cancel (Rat.ne_of_gt ha), Rat.mul_comm y] at this
  · intro h
    apply Rat.le_of_mul_le_mul_right _ ha
    rwa [Rat.div_mul_cancel (Rat.ne_of_gt ha), Rat.mul_comm y]

private theorem negative {a y b : Rat} (ha : a < 0) :
    b / a ≤ y ↔ a * y ≤ b := by
  have hp : 0 < -a := by simpa using Rat.neg_lt_neg ha
  constructor
  · intro h
    have := Rat.mul_le_mul_of_nonneg_right h (Rat.le_of_lt hp)
    rwa [Rat.mul_neg, Rat.mul_neg, Rat.div_mul_cancel (Rat.ne_of_lt ha),
         Rat.mul_comm y, Rat.neg_le_neg_iff] at this
  · intro h
    apply Rat.le_of_mul_le_mul_right _ hp
    rwa [Rat.mul_neg, Rat.mul_neg, Rat.div_mul_cancel (Rat.ne_of_lt ha),
         Rat.mul_comm y, Rat.neg_le_neg_iff]

theorem intersect_iff (d : Window) (r : Row) (y : Rat) :
    Inside (intersect d r) y ↔ Inside d y ∧ r.a * y ≤ r.rhs := by
  unfold intersect
  split
  · rename_i hp
    rw [← positive hp]
    simp only [Inside]
    grind
  · split
    · rename_i hn
      rw [← negative hn]
      simp only [Inside]
      grind
    · have ha : r.a = 0 := by grind
      rw [ha, Rat.zero_mul]
      split <;> simp only [Inside] <;> grind

theorem rows_iff (d : Window) (rs : List Row) (y : Rat) :
    Inside (rs.foldl intersect d) y ↔ Inside d y ∧ ∀ r ∈ rs, r.a * y ≤ r.rhs := by
  induction rs generalizing d with
  | nil => simp
  | cons r rs ih =>
    rw [List.foldl_cons, ih, intersect_iff]
    simp only [List.forall_mem_cons, and_assoc]

/-- Intersect before rounding, including the original column bounds. -/
def bounds (c : Column) : Window :=
  let d := c.rows.foldl intersect c.domain
  if c.integer then ⟨(d.lo.ceil : Rat), (d.hi.floor : Rat)⟩ else d

theorem bounds_iff (c : Column) (y : Rat) :
    Legal c y ↔ Inside (bounds c) y ∧ (c.integer = true → ∃ z : Int, y = (z : Rat)) := by
  unfold Legal
  rw [← and_assoc, ← rows_iff]
  unfold bounds
  dsimp only
  split
  · rename_i h
    simp only [h, true_implies]
    have iff : ∀ z : Int, Inside (c.rows.foldl intersect c.domain) (z : Rat) ↔
        Inside ⟨((c.rows.foldl intersect c.domain).lo.ceil : Rat),
                ((c.rows.foldl intersect c.domain).hi.floor : Rat)⟩ (z : Rat) := by
      intro z
      simp only [Inside, Rat.intCast_le_intCast, Rat.ceil_le_iff, Rat.le_floor_iff]
    constructor
    · rintro ⟨hy, z, rfl⟩
      exact ⟨(iff z).mp hy, z, rfl⟩
    · rintro ⟨hy, z, rfl⟩
      exact ⟨(iff z).mpr hy, z, rfl⟩
  · exact Iff.rfl

def choose (c : Column) : Option Rat :=
  let d := bounds c
  if d.lo ≤ d.hi then some (if 0 ≤ c.price then d.lo else d.hi) else none

theorem choose_optimal {c : Column} {x : Rat} (ok : choose c = some x) :
    Legal c x ∧ ∀ y, Legal c y → c.price * x ≤ c.price * y := by
  unfold choose at ok
  dsimp only at ok
  split at ok
  · rename_i nonempty
    cases Option.some.inj ok
    split
    · rename_i hp
      refine ⟨(bounds_iff ..).mpr ⟨⟨Rat.le_refl, nonempty⟩, ?_⟩, ?_⟩
      · intro h
        exact ⟨(c.rows.foldl intersect c.domain).lo.ceil, by simp [bounds, h]⟩
      · intro y hy
        exact Rat.mul_le_mul_of_nonneg_left ((bounds_iff ..).mp hy).1.1 hp
    · rename_i hn
      refine ⟨(bounds_iff ..).mpr ⟨⟨nonempty, Rat.le_refl⟩, ?_⟩, ?_⟩
      · intro h
        exact ⟨(c.rows.foldl intersect c.domain).hi.floor, by simp [bounds, h]⟩
      · intro y hy
        have hp : 0 ≤ -c.price := by grind
        have := Rat.mul_le_mul_of_nonneg_left ((bounds_iff ..).mp hy).1.2 hp
        rwa [Rat.neg_mul, Rat.neg_mul, Rat.neg_le_neg_iff] at this
  · contradiction

theorem choose_none_iff (c : Column) :
    choose c = none ↔ ¬ ∃ x, Legal c x := by
  constructor
  · rintro h ⟨x, hx⟩
    have d := ((bounds_iff ..).mp hx).1
    simp [choose, Rat.le_trans d.1 d.2] at h
  · intro h
    cases he : choose c with
    | none => rfl
    | some x => exact False.elim (h ⟨x, (choose_optimal he).1⟩)

/-- All rows of each independent response have already been grouped. -/
inductive Attains : List Column → List Rat → Rat → Prop where
  | nil : Attains [] [] 0
  | cons {c : Column} {cs : List Column} {x v : Rat} {xs : List Rat}
      (head : Legal c x) (tail : Attains cs xs v) :
      Attains (c :: cs) (x :: xs) (c.price * x + v)

def fill : List Column → Option (List Rat × Rat)
  | [] => some ([], 0)
  | c :: cs => do
    let x ← choose c
    let (xs, v) ← fill cs
    return (x :: xs, c.price * x + v)

theorem fill_sound {cs : List Column} {xs : List Rat} {v : Rat}
    (ok : fill cs = some (xs, v)) : Attains cs xs v := by
  induction cs generalizing xs v with
  | nil =>
    simp [fill] at ok
    obtain ⟨rfl, rfl⟩ := ok
    exact .nil
  | cons c cs ih =>
    cases hx : choose c with
    | none => simp [fill, hx] at ok
    | some x =>
      cases ht : fill cs with
      | none => simp [fill, hx, ht] at ok
      | some pair =>
        obtain ⟨ys, w⟩ := pair
        simp [fill, hx, ht] at ok
        obtain ⟨rfl, rfl⟩ := ok
        exact .cons (choose_optimal hx).1 (ih ht)

theorem fill_optimal {cs : List Column} {ys : List Rat} {w : Rat}
    (h : Attains cs ys w) : ∃ xs v, fill cs = some (xs, v) ∧ v ≤ w := by
  induction h with
  | nil => exact ⟨[], 0, rfl, Rat.le_refl⟩
  | @cons c cs y w ys hy _ ih =>
    obtain ⟨xs, v, ht, hv⟩ := ih
    cases hx : choose c with
    | none => exact False.elim ((choose_none_iff c).mp hx ⟨y, hy⟩)
    | some x =>
      have hxy := (choose_optimal hx).2 y hy
      exact ⟨x :: xs, c.price * x + v, by simp [fill, hx, ht], by grind⟩

theorem fill_none_iff (cs : List Column) :
    fill cs = none ↔ ¬ ∃ xs v, Attains cs xs v := by
  constructor
  · rintro h ⟨xs, v, ha⟩
    obtain ⟨_, _, he, _⟩ := fill_optimal ha
    rw [he] at h
    contradiction
  · intro h
    cases he : fill cs with
    | none => rfl
    | some pair =>
      obtain ⟨xs, v⟩ := pair
      exact False.elim (h ⟨xs, v, fill_sound he⟩)

/-! Finite core choices. The signature may, for instance, be a vector of
exact activities in all still-open rows. A transition may charge private
responses that have already been optimized and store them in its trace. -/

structure Prefix (σ : Type) where
  key : σ
  cost : Rat
  trace : List (List Rat)

structure Choice (σ : Type) where
  next : σ
  delta : Rat
  values : List Rat

abbrev Layer (σ : Type) := σ → List (Choice σ)

variable {σ : Type}

def extend (x : Prefix σ) (d : Choice σ) : Prefix σ :=
  ⟨d.next, x.cost + d.delta, d.values :: x.trace⟩

def expand (xs : List (Prefix σ)) (step : Layer σ) : List (Prefix σ) :=
  xs.flatMap fun x => (step x.key).map (extend x)

/-- The retained states must come from real prefixes. Every discarded prefix
must have an attainable replacement with the same key and no extra cost. -/
structure Covers (xs ys : List (Prefix σ)) : Prop where
  subset : xs ⊆ ys
  replace : ∀ y ∈ ys, ∃ x ∈ xs, x.key = y.key ∧ x.cost ≤ y.cost

theorem covers_refl (xs : List (Prefix σ)) : Covers xs xs :=
  ⟨List.Subset.refl xs, fun y h => ⟨y, h, rfl, Rat.le_refl⟩⟩

theorem covers_trans {xs ys zs : List (Prefix σ)}
    (h : Covers xs ys) (k : Covers ys zs) : Covers xs zs := by
  refine ⟨h.subset.trans k.subset, ?_⟩
  intro z hz
  obtain ⟨y, hy, ey, cy⟩ := k.replace _ hz
  obtain ⟨x, hx, ex, cx⟩ := h.replace _ hy
  exact ⟨x, hx, ex.trans ey, Rat.le_trans cx cy⟩

theorem expand_subset {xs ys : List (Prefix σ)} (h : xs ⊆ ys) (step : Layer σ) :
    expand xs step ⊆ expand ys step := by
  intro z hz
  obtain ⟨x, hx, hxz⟩ := List.mem_flatMap.mp hz
  exact List.mem_flatMap.mpr ⟨x, h hx, hxz⟩

theorem expand_covers {xs ys : List (Prefix σ)} (h : Covers xs ys) (step : Layer σ) :
    Covers (expand xs step) (expand ys step) := by
  refine ⟨expand_subset h.subset step, ?_⟩
  intro z hz
  obtain ⟨y, hy, hyz⟩ := List.mem_flatMap.mp hz
  obtain ⟨d, hd, rfl⟩ := List.mem_map.mp hyz
  obtain ⟨x, hx, ek, hc⟩ := h.replace y hy
  refine ⟨extend x d, List.mem_flatMap.mpr ⟨x, hx, ?_⟩, rfl, Rat.add_le_add_right.mpr hc⟩
  exact List.mem_map.mpr ⟨d, by rw [ek]; exact hd, rfl⟩

/-- Exact merging with deterministic tie breaking. -/
def merge [DecidableEq σ] (xs : List (Prefix σ)) : List (Prefix σ) :=
  (xs.map Prefix.key).eraseDups.filterMap fun k =>
    (xs.filter (fun x => decide (x.key = k))).minOn? Prefix.cost

private theorem minimum {α : Type} (cost : α → Rat) {xs : List α} {x : α}
    (h : x ∈ xs) : ∃ y, xs.minOn? cost = some y ∧ cost y ≤ cost x := by
  have ne : xs ≠ [] := by rintro rfl; contradiction
  exact ⟨xs.minOn cost ne, List.minOn?_eq_some_minOn ne, List.apply_minOn_le_of_mem h⟩

theorem merge_covers [DecidableEq σ] (xs : List (Prefix σ)) : Covers (merge xs) xs := by
  constructor
  · intro x hx
    obtain ⟨k, _, hk⟩ := List.mem_filterMap.mp hx
    exact (List.mem_filter.mp (List.minOn?_mem hk)).1
  · intro x hx
    have hx' : x ∈ xs.filter (fun y => decide (y.key = x.key)) :=
      List.mem_filter.mpr ⟨hx, by simp⟩
    obtain ⟨y, he, hc⟩ := minimum Prefix.cost hx'
    have hm := List.mem_filter.mp (List.minOn?_mem he)
    exact ⟨y, List.mem_filterMap.mpr ⟨x.key, List.mem_eraseDups.mpr
      (List.mem_map.mpr ⟨x, hx, rfl⟩), he⟩, of_decide_eq_true hm.2, hc⟩

/-- Every threshold query on the total cost survives compression, even if
a signature has infinitely many possible feasible continuation charges. -/
theorem continuation_iff {xs ys : List (Prefix σ)} (h : Covers xs ys)
    (rest : σ → Rat → Prop) (cap : Rat) :
    (∃ x ∈ xs, ∃ v, rest x.key v ∧ x.cost + v ≤ cap) ↔
    (∃ y ∈ ys, ∃ v, rest y.key v ∧ y.cost + v ≤ cap) := by
  constructor
  · rintro ⟨x, hx, v, hv, hc⟩
    exact ⟨x, h.subset hx, v, hv, hc⟩
  · rintro ⟨y, hy, v, hv, hc⟩
    obtain ⟨x, hx, ek, le⟩ := h.replace y hy
    exact ⟨x, hx, v, by rw [ek]; exact hv, Rat.le_trans (Rat.add_le_add_right.mpr le) hc⟩

def run (retain : List (Prefix σ) → List (Prefix σ)) (steps : List (Layer σ))
    (xs : List (Prefix σ)) : List (Prefix σ) :=
  steps.foldl (fun prev step => retain (expand prev step)) xs

theorem run_covers [DecidableEq σ] (steps : List (Layer σ)) {xs ys : List (Prefix σ)}
    (h : Covers xs ys) : Covers (run merge steps xs) (run id steps ys) := by
  induction steps generalizing xs ys with
  | nil => exact h
  | cons step steps ih =>
    exact ih (covers_trans (merge_covers _) (expand_covers h step))

theorem run_subset (steps : List (Layer σ)) {retain : List (Prefix σ) → List (Prefix σ)}
    (sub : ∀ zs, retain zs ⊆ zs) {xs ys : List (Prefix σ)} (h : xs ⊆ ys) :
    run retain steps xs ⊆ run id steps ys := by
  induction steps generalizing xs ys with
  | nil => exact h
  | cons step steps ih => exact ih ((sub _).trans (expand_subset h step))

/-- A rejected key has no allowed continuation in the chosen block.
A permitted key gives the full lists of independent response columns. -/
abbrev Finish (σ : Type) := σ → Option (List Column)

structure Plan (σ : Type) where
  core : Prefix σ
  responses : List Rat
  cost : Rat

def Feasible (states : List (Prefix σ)) (finish : Finish σ) (p : Plan σ) : Prop :=
  p.core ∈ states ∧ ∃ cs v, finish p.core.key = some cs ∧
    Attains cs p.responses v ∧ p.cost = p.core.cost + v

def complete (finish : Finish σ) (x : Prefix σ) : Option (Plan σ) := do
  let cs ← finish x.key
  let (ys, v) ← fill cs
  return ⟨x, ys, x.cost + v⟩

def solve (states : List (Prefix σ)) (finish : Finish σ) : Option (Plan σ) :=
  (states.filterMap (complete finish)).minOn? Plan.cost

theorem solve_sound {states : List (Prefix σ)} {finish : Finish σ} {p : Plan σ}
    (ok : solve states finish = some p) : Feasible states finish p := by
  obtain ⟨x, hx, he⟩ := List.mem_filterMap.mp (List.minOn?_mem ok)
  cases hc : finish x.key with
  | none => simp [complete, hc] at he
  | some cs =>
    cases hf : fill cs with
    | none => simp [complete, hc, hf] at he
    | some pair =>
      obtain ⟨ys, v⟩ := pair
      simp [complete, hc, hf] at he
      subst p
      exact ⟨hx, cs, v, hc, fill_sound hf, rfl⟩

theorem solve_complete {xs ys : List (Prefix σ)} (h : Covers xs ys)
    {finish : Finish σ} {p : Plan σ} (hp : Feasible ys finish p) :
    ∃ q, solve xs finish = some q ∧ q.cost ≤ p.cost := by
  obtain ⟨hx, cs, v, hc, ha, he⟩ := hp
  obtain ⟨x, hm, ek, le⟩ := h.replace _ hx
  obtain ⟨zs, w, hf, hw⟩ := fill_optimal ha
  let z : Plan σ := ⟨x, zs, x.cost + w⟩
  have hz : z ∈ xs.filterMap (complete finish) :=
    List.mem_filterMap.mpr ⟨x, hm, by simp [complete, ek, hc, hf, z]⟩
  obtain ⟨q, eq, hq⟩ := minimum Plan.cost hz
  refine ⟨q, eq, Rat.le_trans hq ?_⟩
  change x.cost + w ≤ p.cost
  grind

theorem block_optimal [DecidableEq σ] (steps : List (Layer σ)) (start : List (Prefix σ))
    (finish : Finish σ) {p : Plan σ} (ok : solve (run merge steps start) finish = some p) :
    Feasible (run id steps start) finish p ∧
      ∀ q, Feasible (run id steps start) finish q → p.cost ≤ q.cost := by
  have h := run_covers steps (covers_refl start)
  have hs := solve_sound ok
  refine ⟨⟨h.subset hs.1, hs.2⟩, ?_⟩
  intro q hq
  obtain ⟨r, hr, le⟩ := solve_complete h hq
  rw [ok] at hr
  exact Option.some.inj hr ▸ le

theorem block_none_iff [DecidableEq σ] (steps : List (Layer σ)) (start : List (Prefix σ))
    (finish : Finish σ) :
    solve (run merge steps start) finish = none ↔
      ¬∃ p, Feasible (run id steps start) finish p := by
  constructor
  · rintro h ⟨p, hp⟩
    obtain ⟨_, he, _⟩ := solve_complete (run_covers steps (covers_refl start)) hp
    rw [h] at he
    contradiction
  · intro h
    cases he : solve (run merge steps start) finish with
    | none => rfl
    | some p => exact False.elim (h ⟨p, (block_optimal steps start finish he).1⟩)

/-- Any additional pruning may lose solutions. It still cannot introduce
a plan outside the enumerated search if it selects a subset after each step. -/
theorem truncated_sound [DecidableEq σ] (steps : List (Layer σ)) (start : List (Prefix σ))
    (finish : Finish σ) (limit : Nat) {p : Plan σ}
    (ok : solve (run (fun xs => (merge xs).take limit) steps start) finish = some p) :
    Feasible (run id steps start) finish p := by
  have hs := solve_sound ok
  refine ⟨?_, hs.2⟩
  exact run_subset steps (fun xs => (List.take_subset limit (merge xs)).trans
    (merge_covers xs).subset) (List.Subset.refl start) hs.1

/-- Decompose an optional lower/upper pair without dividing by its coefficient.
This includes degenerate and empty intervals, and inequalities with a = 0. -/
def splitRow (a : Rat) (lo hi : Option Rat) : List Row :=
  lo.toList.map (fun l => ⟨-a, -l⟩) ++ hi.toList.map (fun u => ⟨a, u⟩)

theorem splitRow_iff (a y : Rat) (lo hi : Option Rat) :
    (∀ r ∈ splitRow a lo hi, r.a * y ≤ r.rhs) ↔
      (∀ l, lo = some l → l ≤ a * y) ∧ (∀ u, hi = some u → a * y ≤ u) := by
  cases lo <;> cases hi <;> simp [splitRow, Rat.neg_mul, Rat.neg_le_neg_iff]

/-- One axis of an exact activity key. After subtracting per-layer minima,
the numerator of the step size is the common divisor of the cleared shifts.
Positive step sizes allow comparison of keys using only integer arithmetic. -/
def decode (base stride : Rat) (n : Nat) : Rat := base + stride * (n : Rat)

theorem decode_add (a b stride : Rat) (m n : Nat) :
    decode (a + b) stride (m + n) = decode a stride m + decode b stride n := by
  unfold decode
  rw [Rat.natCast_add, Rat.mul_add]
  grind

theorem decode_le_iff {stride : Rat} (hs : 0 < stride) (base : Rat) (m n : Nat) :
    decode base stride m ≤ decode base stride n ↔ m ≤ n := by
  unfold decode
  rw [Rat.add_le_add_left]
  constructor
  · intro h
    apply Rat.natCast_le_natCast.mp
    apply Rat.le_of_mul_le_mul_right _ hs
    rwa [Rat.mul_comm _ stride, Rat.mul_comm _ stride]
  · intro h
    exact Rat.mul_le_mul_of_nonneg_left (Rat.natCast_le_natCast.mpr h) (Rat.le_of_lt hs)

theorem decode_injective {stride : Rat} (hs : 0 < stride) (base : Rat) :
    Function.Injective (decode base stride) := by
  intro m n e
  apply Nat.le_antisymm
  · exact (decode_le_iff hs base m n).mp (by rw [e]; exact Rat.le_refl)
  · exact (decode_le_iff hs base n m).mp (by rw [e]; exact Rat.le_refl)

/-- Prefixes with nonnegative shifts that have passed the upper bound
cannot be repaired by any future choice. -/
theorem upper_prune {stride : Rat} (hs : 0 < stride) {base hi : Rat} {m : Nat}
    (tooLarge : hi < decode base stride m) (remaining : Nat) :
    ¬decode base stride (m + remaining) ≤ hi := by
  intro h
  have le := (decode_le_iff hs base m (m + remaining)).mpr (by omega)
  exact Rat.not_le.mpr tooLarge (Rat.le_trans le h)

/-- Two binary controls and one continuous response. The cheap route needs
flow q and the expensive route needs none. The two feasible assignments differ
on all three coordinates, so even reoptimizing flow after a single flip fails. -/
def Routes (q x z y : Rat) : Prop :=
  (x = 0 ∨ x = 1) ∧ (z = 0 ∨ z = 1) ∧ x + z = 1 ∧ y = q * x ∧ 0 ≤ y ∧ y ≤ q

theorem separation_family {q charge : Rat} (hq : 0 < q) (hc : q < charge) :
    Routes q 0 1 0 ∧ Routes q 1 0 q ∧
    charge * 0 + q < charge * 1 + 0 ∧
    ∀ x z y, Routes q x z y → x = 0 ∨ z = 1 ∨ y = 0 → x = 0 ∧ z = 1 ∧ y = 0 := by
  have hn := Rat.le_of_lt hq
  refine ⟨by simp [Routes, hn, Rat.zero_add], by simp [Routes, hn, Rat.add_zero],
    by simpa [Rat.zero_add, Rat.add_zero] using hc, ?_⟩
  rintro x z y ⟨hx, hz, hsum, rfl, _⟩ same
  rcases hx with rfl | rfl <;> simp at same ⊢ <;> grind

end OptimizeProofs.BlockRecourse

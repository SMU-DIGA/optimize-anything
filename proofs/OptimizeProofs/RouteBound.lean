/-!
Why prices bound every plan of a capacitated vehicle routing problem.

A plan is a list of routes that visits every customer once. The prices of the
customers, of capacity cuts, of subset-row cuts with limited memory and of
branches on crossings form a lower bound, provided that no single route costs
less than what it collects. This is the rule behind `route_bound` and
`branch_bound` in `tools/tracks/check/cvrp.py`. The costs of routes are
arbitrary here. That no route is too cheap is a hypothesis here. `RoutePricing.lean`
proves it from the dynamic program. The listing of routes and the decoding are not covered.
`rank_one`, `enough_routes`, `pair_split` and `within_gap` are the rules behind
`pool_bound` in `listing.py`. How its steps combine them is not covered either.
-/

namespace OptimizeProofs.RouteBound

set_option autoImplicit false

abbrev Route := List Nat
abbrev Members := Nat → Bool

def total {α : Type} (f : α → Int) : List α → Int
  | [] => 0
  | a :: l => f a + total f l

theorem total_append {α : Type} (f : α → Int) (a b : List α) :
    total f (a ++ b) = total f a + total f b := by
  induction a with
  | nil => simp [total]
  | cons x l ih => simp only [List.cons_append, total, ih]; omega

theorem total_perm {α : Type} (f : α → Int) {a b : List α} (h : a.Perm b) : total f a = total f b := by
  induction h with
  | nil => rfl
  | cons x _ ih => simp only [total, ih]
  | swap x y l => simp only [total]; omega
  | trans _ _ h₁ h₂ => exact h₁.trans h₂

theorem total_flatten {α : Type} (f : α → Int) (p : List (List α)) :
    total f p.flatten = total (total f) p := by
  induction p with
  | nil => rfl
  | cons r p ih => simp only [List.flatten_cons, total_append, total, ih]

theorem total_mono {α : Type} (f g : α → Int) (l : List α) (h : ∀ a ∈ l, f a ≤ g a) : total f l ≤ total g l := by
  induction l with
  | nil => simp [total]
  | cons a l ih =>
    have := h a (by simp)
    have := ih fun b hb => h b (by simp [hb])
    simp only [total]; omega

theorem total_add {α : Type} (f g : α → Int) (l : List α) : total (fun a => f a + g a) l = total f l + total g l := by
  induction l with
  | nil => rfl
  | cons a l ih => simp only [total, ih]; omega

theorem total_mul {α : Type} (c : Int) (f : α → Int) (l : List α) : total (fun a => c * f a) l = c * total f l := by
  induction l with
  | nil => simp [total]
  | cons a l ih => simp only [total, ih, Int.mul_add]

theorem total_nonneg {α : Type} (f : α → Int) (l : List α) (h : ∀ a ∈ l, 0 ≤ f a) : 0 ≤ total f l := by
  induction l with
  | nil => simp [total]
  | cons a l ih =>
    have := h a (by simp)
    have := ih fun b hb => h b (by simp [hb])
    simp only [total]; omega

/-- One when the customer belongs to the set. -/
def one (s : Members) (v : Nat) : Int := if s v then 1 else 0

/-- Every customer on exactly one route, and every load within the capacity. -/
structure Plan (customers : List Nat) (demand : Nat → Nat) (capacity : Nat) where
  routes : List Route
  covers : routes.flatten.Perm customers
  fits : ∀ r ∈ routes, total (fun v => (demand v : Int)) r ≤ capacity

section Rules

variable {customers : List Nat} {demand : Nat → Nat} {capacity : Nat}

/-- What the routes collect from the customers is what the customers have. -/
theorem visits (p : Plan customers demand capacity) (f : Nat → Int) :
    total (total f) p.routes = total f customers := by
  rw [← total_flatten, total_perm f p.covers]

/-! ### Crossings of a customer set -/

/-- Steps over the border of a set, from a place inside or outside to the depot, which is outside. -/
def crossFrom (s : Members) : Bool → Route → Int
  | b, [] => if b then 1 else 0
  | b, v :: r => (if b = s v then 0 else 1) + crossFrom s (s v) r

def cross (s : Members) (r : Route) : Int := crossFrom s false r

/-- One when the route visits the set. -/
def touch (s : Members) (r : Route) : Int := if r.any s then 1 else 0

theorem crossFrom_even (s : Members) (b : Bool) (r : Route) :
    ∃ k : Int, crossFrom s b r + (if b then 1 else 0) = 2 * k := by
  induction r generalizing b with
  | nil => cases b <;> simp [crossFrom] <;> first | exact ⟨0, rfl⟩ | exact ⟨1, rfl⟩
  | cons v r ih =>
    obtain ⟨k, hk⟩ := ih (s v)
    cases b <;> cases h : s v <;> simp only [crossFrom, h] at hk ⊢ <;> simp at hk ⊢
    · exact ⟨k, by omega⟩
    · exact ⟨k, by omega⟩
    · exact ⟨k + 1, by omega⟩
    · exact ⟨k, by omega⟩

theorem crossFrom_nonneg (s : Members) (b : Bool) (r : Route) : 0 ≤ crossFrom s b r := by
  induction r generalizing b with
  | nil => cases b <;> simp [crossFrom]
  | cons v r ih => have := ih (s v); simp only [crossFrom]; split <;> omega

theorem crossFrom_inside (s : Members) (r : Route) : 1 ≤ crossFrom s true r := by
  obtain ⟨k, hk⟩ := crossFrom_even s true r
  have := crossFrom_nonneg s true r
  simp at hk; omega

/-- A route that visits the set enters it and leaves it. -/
theorem touch_cross (s : Members) (r : Route) : 2 * touch s r ≤ cross s r := by
  unfold touch cross
  induction r with
  | nil => simp [crossFrom]
  | cons v r ih =>
    cases h : s v
    · simp only [List.any_cons, h, Bool.false_or, crossFrom, ite_true]; simpa using ih
    · have := crossFrom_inside s r
      simp [crossFrom, h]; omega

theorem cross_even (p : List Route) (s : Members) : ∃ k : Int, total (cross s) p = 2 * k := by
  induction p with
  | nil => exact ⟨0, rfl⟩
  | cons r p ih =>
    obtain ⟨a, ha⟩ := ih
    obtain ⟨b, hb⟩ := crossFrom_even s false r
    exact ⟨a + b, by simp only [total, cross, ha]; simp at hb; omega⟩

/-- Demand of a set. -/
def load (demand : Nat → Nat) (s : Members) (v : Nat) : Int := if s v then demand v else 0

theorem load_touch (s : Members) (r : Route) (h : total (fun v => (demand v : Int)) r ≤ capacity) :
    total (load demand s) r ≤ capacity * touch s r := by
  unfold touch
  split
  · have := total_mono (load demand s) (fun v => (demand v : Int)) r (by intro v _; unfold load; split <;> omega)
    omega
  · rename_i none
    have : total (load demand s) r ≤ total (fun _ => 0) r := by
      apply total_mono
      intro v hv
      have : s v = false := by
        cases hs : s v
        · rfl
        · exact absurd (List.any_eq_true.mpr ⟨v, hv, hs⟩) none
      simp [load, this]
    have zero : ∀ l : List Nat, total (fun _ => 0) l = 0 := by
      intro l; induction l with
      | nil => rfl
      | cons _ _ ih => simp [total, ih]
    rw [zero] at this; simpa using this

/-- A set needs enough routes for its demand. -/
theorem enough_routes (p : Plan customers demand capacity) (s : Members) (k : Int)
    (short : capacity * (k - 1) < total (load demand s) customers) : k ≤ total (touch s) p.routes := by
  have h := total_mono (total (load demand s)) (fun r => (capacity : Int) * touch s r) p.routes
    fun r hr => load_touch s r (p.fits r hr)
  rw [visits, total_mul] at h
  have : (capacity : Int) * (k - 1) < capacity * total (touch s) p.routes := by omega
  have := Int.lt_of_mul_lt_mul_left this (by omega)
  omega

theorem capacity_cut (p : Plan customers demand capacity) (s : Members) (k : Int)
    (short : capacity * (k - 1) < total (load demand s) customers) : 2 * k ≤ total (cross s) p.routes := by
  have a := enough_routes p s k short
  have b := total_mono (fun r => 2 * touch s r) (cross s) p.routes fun r _ => touch_cross s r
  rw [total_mul] at b
  omega

/-- The number of crossings of a plan is even, so nothing lies between both halves of a split. -/
theorem split_covers (p : Plan customers demand capacity) (s : Members) (k : Int) :
    total (cross s) p.routes ≤ 2 * k ∨ 2 * k + 2 ≤ total (cross s) p.routes := by
  obtain ⟨a, ha⟩ := cross_even p.routes s
  omega

/-! ### Subset-row cuts with limited memory -/

/-- Second visits to `s`. The count is open after an odd visit and starts again outside the memory. -/
def seconds (s memory : Members) : Bool → Route → Int
  | _, [] => 0
  | o, v :: r =>
    if s v then (if o && memory v then 1 else 0) + seconds s memory (!(o && memory v)) r
    else seconds s memory (o && memory v) r

theorem seconds_half (s memory : Members) (o : Bool) (r : Route) :
    2 * seconds s memory o r ≤ total (one s) r + (if o then 1 else 0) := by
  induction r generalizing o with
  | nil => cases o <;> simp [seconds, total]
  | cons v r ih =>
    cases hs : s v <;> cases o <;> cases hm : memory v <;>
      simp only [seconds, hs, hm, total, one, Bool.and_true, Bool.and_false, Bool.not_true, Bool.not_false] <;>
      simp <;> (first | (have := ih true; simp at this; omega) | (have := ih false; simp at this; omega))

/-- A plan pays for second visits to `m` customers at most `m / 2` times, so once for a triple. -/
theorem subset_row (p : Plan customers demand capacity) (s memory : Members) (m : Int)
    (size : total (one s) customers ≤ m) : total (seconds s memory false) p.routes ≤ m / 2 := by
  have h := total_mono (fun r => 2 * seconds s memory false r) (total (one s)) p.routes
    fun r _ => by simpa using seconds_half s memory false r
  rw [total_mul, visits] at h
  omega

/-! ### Rules for a list of routes -/

/-- Rounding down for each route gives no more than rounding down once. -/
theorem rank_one (p : Plan customers demand capacity) (w : Nat → Int) (d : Int) (pos : 0 < d) :
    total (fun r => total w r / d) p.routes ≤ total w customers / d := by
  have h := total_mono (fun r => d * (total w r / d)) (total w) p.routes
    fun r _ => Int.mul_ediv_self_le (by omega)
  rw [total_mul, visits] at h
  exact Int.le_ediv_of_mul_le pos (by rw [Int.mul_comm]; exact h)

theorem same_route (p : List Route) (h : p.flatten.Nodup) :
    ∀ v, ∀ r ∈ p, ∀ q ∈ p, v ∈ r → v ∈ q → r = q := by
  induction p with
  | nil => intro v r hr; simp at hr
  | cons a p ih =>
    rw [List.flatten_cons, List.nodup_append] at h
    obtain ⟨_, rest, apart⟩ := h
    have elsewhere : ∀ v ∈ a, ∀ r ∈ p, v ∉ r := fun v hv r hr hw =>
      apart v hv v (List.mem_flatten.mpr ⟨r, hr, hw⟩) rfl
    intro v r hr q hq hv hw
    rcases List.mem_cons.mp hr with er | hr' <;> rcases List.mem_cons.mp hq with eq | hq'
    · rw [er, eq]
    · exact absurd hw (elsewhere v (er ▸ hv) q hq')
    · exact absurd hv (elsewhere v (eq ▸ hw) r hr')
    · exact ih rest v r hr' q hq' hv hw

/-- Two customers share a route, or no route has both. -/
theorem pair_split (p : Plan customers demand capacity) (unique : customers.Nodup) (a b : Nat) :
    (∀ r ∈ p.routes, a ∈ r ↔ b ∈ r) ∨ (∀ r ∈ p.routes, ¬ (a ∈ r ∧ b ∈ r)) := by
  have once := same_route p.routes (p.covers.nodup_iff.mpr unique)
  by_cases h : ∃ r ∈ p.routes, a ∈ r ∧ b ∈ r
  · obtain ⟨r, hr, ha, hb⟩ := h
    left
    intro q hq
    exact ⟨fun h => once a r hr q hq ha h ▸ hb, fun h => once b r hr q hq hb h ▸ ha⟩
  · right
    intro r hr both
    exact h ⟨r, hr, both⟩

/-! ### Evidence -/

/-- A customer set, a number of routes that it needs, and a price for each. -/
structure Cut where
  set : Members
  need : Int
  price : Nat

/-- Three customers, or `size` of them, and where a route remembers a visit. -/
structure Subset where
  set : Members
  memory : Members
  size : Int
  price : Nat

/-- One side of a split: at most `2 k` crossings, or at least `2 k + 2`. -/
structure Side where
  set : Members
  k : Int
  most : Bool

structure Evidence where
  scale : Nat
  price : Nat → Int
  cuts : List Cut
  subsets : List Subset
  /-- Prices for the sides on the path, in their order. -/
  sides : List Nat

def cutsPay (l : List Cut) (r : Route) : Int := total (fun c => c.price * cross c.set r) l
def cutsWorth (l : List Cut) : Int := total (fun c => c.price * (2 * c.need)) l
def subsetsPay (l : List Subset) (r : Route) : Int := total (fun c => c.price * seconds c.set c.memory false r) l
def subsetsWorth (l : List Subset) : Int := total (fun c => c.price * (c.size / 2)) l

def sidesPay (l : List (Side × Nat)) (r : Route) : Int :=
  total (fun e => if e.1.most then -(e.2 * cross e.1.set r) else e.2 * cross e.1.set r) l
def sidesWorth (l : List (Side × Nat)) : Int :=
  total (fun e => if e.1.most then -(e.2 * (2 * e.1.k)) else e.2 * (2 * e.1.k + 2)) l

/-- What a route collects. -/
def Evidence.pay (e : Evidence) (path : List Side) (r : Route) : Int :=
  total e.price r + cutsPay e.cuts r - subsetsPay e.subsets r + sidesPay (path.zip e.sides) r

/-- What the evidence claims, times the scale. -/
def Evidence.worth (e : Evidence) (customers : List Nat) (path : List Side) : Int :=
  total e.price customers + cutsWorth e.cuts - subsetsWorth e.subsets + sidesWorth (path.zip e.sides)

/-- The conditions that the checker tests. `cheap` is what its dynamic program shows, see `RoutePricing.lean`. -/
structure Evidence.Valid (e : Evidence) (customers : List Nat) (demand : Nat → Nat) (capacity : Nat)
    (cost : Route → Int) (path : List Side) : Prop where
  needs : ∀ c ∈ e.cuts, capacity * (c.need - 1) < total (load demand c.set) customers
  sizes : ∀ c ∈ e.subsets, total (one c.set) customers ≤ c.size
  cheap : ∀ r : Route, total (fun v => (demand v : Int)) r ≤ capacity → r.Nodup → (∀ v ∈ r, v ∈ customers) →
    e.pay path r ≤ e.scale * cost r

/-- The plan lies on every side of a path of splits. -/
def Inside (path : List Side) (routes : List Route) : Prop :=
  ∀ s ∈ path, if s.most then total (cross s.set) routes ≤ 2 * s.k else 2 * s.k + 2 ≤ total (cross s.set) routes

theorem total_swap {α β : Type} (f : α → β → Int) (l : List α) (p : List β) :
    total (fun r => total (fun c => f c r) l) p = total (fun c => total (f c) p) l := by
  induction l with
  | nil => simp only [total]; induction p with
    | nil => rfl
    | cons _ _ ih => simp only [total, ih]; rfl
  | cons c l ih => simp only [total]; rw [total_add, ih]

theorem total_neg {α : Type} (f : α → Int) (l : List α) : total (fun a => - f a) l = - total f l := by
  induction l with
  | nil => rfl
  | cons a l ih => simp only [total, ih]; omega

theorem cuts_collect (p : Plan customers demand capacity) (l : List Cut)
    (ok : ∀ c ∈ l, capacity * (c.need - 1) < total (load demand c.set) customers) :
    cutsWorth l ≤ total (cutsPay l) p.routes := by
  unfold cutsWorth cutsPay
  rw [total_swap]
  apply total_mono
  intro c hc
  rw [total_mul]
  exact Int.mul_le_mul_of_nonneg_left (capacity_cut p c.set c.need (ok c hc)) (by omega)

theorem subsets_collect (p : Plan customers demand capacity) (l : List Subset)
    (ok : ∀ c ∈ l, total (one c.set) customers ≤ c.size) :
    total (subsetsPay l) p.routes ≤ subsetsWorth l := by
  unfold subsetsWorth subsetsPay
  rw [total_swap]
  apply total_mono
  intro c hc
  rw [total_mul]
  exact Int.mul_le_mul_of_nonneg_left (subset_row p c.set c.memory c.size (ok c hc)) (by omega)

theorem sides_collect (p : Plan customers demand capacity) (l : List (Side × Nat))
    (ok : ∀ e ∈ l, if e.1.most then total (cross e.1.set) p.routes ≤ 2 * e.1.k
      else 2 * e.1.k + 2 ≤ total (cross e.1.set) p.routes) :
    sidesWorth l ≤ total (sidesPay l) p.routes := by
  unfold sidesWorth sidesPay
  rw [total_swap]
  apply total_mono
  intro e he
  have := ok e he
  cases h : e.1.most <;> simp only [h, ite_true, ite_false, Bool.false_eq_true] at this ⊢
  · rw [total_mul]
    exact Int.mul_le_mul_of_nonneg_left this (by omega)
  · rw [total_neg, total_mul]
    exact Int.neg_le_neg (Int.mul_le_mul_of_nonneg_left this (by omega))

/-- What a plan collects is at least what the evidence claims. -/
theorem collects (p : Plan customers demand capacity) (e : Evidence) (path : List Side) (cost : Route → Int)
    (ok : e.Valid customers demand capacity cost path) (inside : Inside path p.routes) :
    e.worth customers path ≤ total (e.pay path) p.routes := by
  have a := cuts_collect p e.cuts ok.needs
  have b := subsets_collect p e.subsets ok.sizes
  have c := sides_collect p (path.zip e.sides) fun x hx => inside x.1 (List.of_mem_zip hx).1
  have d := visits p e.price
  have split : total (e.pay path) p.routes = total (total e.price) p.routes + total (cutsPay e.cuts) p.routes
      + -total (subsetsPay e.subsets) p.routes + total (sidesPay (path.zip e.sides)) p.routes := by
    rw [← total_neg, ← total_add, ← total_add, ← total_add]
    congr 1
  unfold Evidence.worth
  omega

theorem route_nodup (p : List Route) (h : p.flatten.Nodup) : ∀ r ∈ p, r.Nodup := by
  induction p with
  | nil => intro r hr; simp at hr
  | cons a p ih =>
    rw [List.flatten_cons, List.nodup_append] at h
    intro r hr
    rcases List.mem_cons.mp hr with rfl | hr
    · exact h.1
    · exact ih h.2.1 r hr

theorem on_route (p : Plan customers demand capacity) : ∀ r ∈ p.routes, ∀ v ∈ r, v ∈ customers :=
  fun r hr _ hv => p.covers.mem_iff.mp (List.mem_flatten.mpr ⟨r, hr, hv⟩)

/-- **Prices bound every plan** on their side of all splits. -/
theorem price_bound (p : Plan customers demand capacity) (unique : customers.Nodup) (e : Evidence)
    (path : List Side) (cost : Route → Int) (ok : e.Valid customers demand capacity cost path)
    (inside : Inside path p.routes) : e.worth customers path ≤ e.scale * total cost p.routes := by
  have a := collects p e path cost ok inside
  have b := total_mono (e.pay path) (fun r => (e.scale : Int) * cost r) p.routes fun r hr =>
    ok.cheap r (p.fits r hr) (route_nodup _ (p.covers.nodup_iff.mpr unique) r hr) (on_route p r hr)
  rw [total_mul] at b
  omega

/-- **No route of a plan below `upper` is beyond the gap**, so a list of the others misses nothing. -/
theorem within_gap (p : Plan customers demand capacity) (unique : customers.Nodup) (e : Evidence)
    (path : List Side) (cost : Route → Int) (ok : e.Valid customers demand capacity cost path)
    (inside : Inside path p.routes) (upper : Int) (better : total cost p.routes ≤ upper - 1) :
    ∀ r ∈ p.routes, e.scale * cost r - e.pay path r ≤ e.scale * (upper - 1) - e.worth customers path := by
  have a := collects p e path cost ok inside
  have nodup := route_nodup _ (p.covers.nodup_iff.mpr unique)
  have top := Int.mul_le_mul_of_nonneg_left better (show (0 : Int) ≤ e.scale by omega)
  have single : ∀ l : List Route, (∀ r ∈ l, 0 ≤ (e.scale : Int) * cost r - e.pay path r) → ∀ r ∈ l,
      e.scale * cost r - e.pay path r ≤ e.scale * total cost l - total (e.pay path) l := by
    intro l
    induction l with
    | nil => intro _ r hr; simp at hr
    | cons q l ih =>
      intro h r hr
      have here := h q (by simp)
      have rest : ∀ r ∈ l, 0 ≤ (e.scale : Int) * cost r - e.pay path r := fun r hr => h r (by simp [hr])
      have sum := total_nonneg (fun r => (e.scale : Int) * cost r + -e.pay path r) l
        (by intro r hr; have := rest r hr; omega)
      rw [total_add, total_mul, total_neg] at sum
      simp only [total, Int.mul_add]
      rcases List.mem_cons.mp hr with rfl | hr
      · omega
      · have := ih rest r hr; omega
  intro r hr
  have := single p.routes (fun q hq => by have := ok.cheap q (p.fits q hq) (nodup q hq) (on_route p q hq); omega) r hr
  omega

/-! ### Trees of splits -/

inductive Tree where
  | leaf (e : Evidence)
  | split (set : Members) (k : Int) (low high : Tree)

/-- All leaves are valid on their paths. -/
def Tree.Valid (customers : List Nat) (demand : Nat → Nat) (capacity : Nat) (cost : Route → Int) :
    Tree → List Side → Prop
  | .leaf e, path => 0 < e.scale ∧ e.Valid customers demand capacity cost path
  | .split s k low high, path => low.Valid customers demand capacity cost (path ++ [⟨s, k, true⟩])
      ∧ high.Valid customers demand capacity cost (path ++ [⟨s, k, false⟩])

/-- The least claim of the leaves, rounded up. -/
def Tree.bound (customers : List Nat) : Tree → List Side → Int
  | .leaf e, path => -(-(e.worth customers path) / e.scale)
  | .split s k low high, path => min (low.bound customers (path ++ [⟨s, k, true⟩])) (high.bound customers (path ++ [⟨s, k, false⟩]))

theorem inside_snoc {path : List Side} {routes : List Route} {s : Side} (h : Inside path routes)
    (hs : if s.most then total (cross s.set) routes ≤ 2 * s.k else 2 * s.k + 2 ≤ total (cross s.set) routes) :
    Inside (path ++ [s]) routes := by
  intro t ht
  rcases List.mem_append.mp ht with ht | ht
  · exact h t ht
  · rw [List.mem_singleton.mp ht]; exact hs

theorem tree_bound_at (p : Plan customers demand capacity) (unique : customers.Nodup) (cost : Route → Int)
    (t : Tree) (path : List Side) (ok : t.Valid customers demand capacity cost path)
    (inside : Inside path p.routes) : t.bound customers path ≤ total cost p.routes := by
  induction t generalizing path with
  | leaf e =>
    have h := price_bound p unique e path cost ok.2 inside
    have pos : (0 : Int) < e.scale := by have := ok.1; omega
    have : -(total cost p.routes) ≤ -(e.worth customers path) / e.scale :=
      Int.le_ediv_of_mul_le pos (by rw [Int.neg_mul, Int.mul_comm]; omega)
    simp only [Tree.bound]; omega
  | split s k low high il ih =>
    simp only [Tree.bound]
    rcases split_covers p s k with h | h
    · have := il _ ok.1 (inside_snoc (s := ⟨s, k, true⟩) inside (by simpa using h)); omega
    · have := ih _ ok.2 (inside_snoc (s := ⟨s, k, false⟩) inside (by simpa using h)); omega

/-- **The least claim of the leaves bounds the cost of every plan.** -/
theorem tree_bound (p : Plan customers demand capacity) (unique : customers.Nodup) (cost : Route → Int)
    (t : Tree) (ok : t.Valid customers demand capacity cost []) : t.bound customers [] ≤ total cost p.routes :=
  tree_bound_at p unique cost t [] ok (by intro s hs; simp at hs)

/-- A plan that costs as much as the bound is optimal. -/
theorem tree_optimal (p : Plan customers demand capacity) (unique : customers.Nodup) (cost : Route → Int)
    (t : Tree) (ok : t.Valid customers demand capacity cost []) (tight : total cost p.routes = t.bound customers []) :
    ∀ q : Plan customers demand capacity, total cost p.routes ≤ total cost q.routes := by
  intro q
  have := tree_bound q unique cost t ok
  omega

end Rules

end OptimizeProofs.RouteBound

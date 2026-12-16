import Std
import Init.Data.Rat.Lemmas

set_option autoImplicit false

namespace OptimizeProofs.PackingCells

/-!
Rational packing contradiction in v36. The inputs are already grouped by
object and axis, with finite coordinate boxes and selected lower-bound rows.
A clause gives a pair of objects and a list of switches. Its switch sum is
strictly below the list length. Every associated row contains a difference
of the two coordinates on one axis, a switch term and boxed residual terms.
No separation or cell assignment is required of a feasible point by definition.
-/

structure Interval where
  lo : Rat
  hi : Rat

structure Term where
  col : Nat
  coeff : Rat

structure Row where
  axis : Nat
  reverse : Bool
  gate : Nat
  coeff : Rat
  terms : List Term
  rhs : Rat

structure Clause where
  first : Nat
  second : Nat
  rows : List Row

structure Problem where
  n : Nat
  col : Nat → Nat → Nat
  box : Nat → Interval
  clauses : List Clause

def Problem.lo (p : Problem) (i a : Nat) : Rat := (p.box (p.col i a)).lo

def Problem.hi (p : Problem) (i a : Nat) : Rat := (p.box (p.col i a)).hi

structure Point where
  coord : Nat → Nat → Rat
  bit : Nat → Bool
  extra : Nat → Rat

def residual (x : Point) : List Term → Rat
  | [] => 0
  | t :: ts => t.coeff * x.extra t.col + residual x ts

def residualMax (p : Problem) : List Term → Rat
  | [] => 0
  | t :: ts => max (t.coeff * (p.box t.col).lo) (t.coeff * (p.box t.col).hi) + residualMax p ts

def gap (p : Problem) (r : Row) : Rat := r.rhs - residualMax p r.terms

def delta (x : Point) (c : Clause) (r : Row) : Rat :=
  let u := x.coord c.first r.axis
  let v := x.coord c.second r.axis
  if r.reverse then v - u else u - v

def ones (x : Point) : List Row → Nat
  | [] => 0
  | r :: rs => (if x.bit r.gate then 1 else 0) + ones x rs

def Boxes (p : Problem) (x : Point) (ts : List Term) : Prop :=
  ∀ t ∈ ts, (p.box t.col).lo ≤ x.extra t.col ∧ x.extra t.col ≤ (p.box t.col).hi

structure Feasible (p : Problem) (x : Point) : Prop where
  bounds : ∀ i, i < p.n → ∀ a, p.lo i a ≤ x.coord i a ∧ x.coord i a ≤ p.hi i a
  switches : ∀ c ∈ p.clauses, ones x c.rows < c.rows.length
  boxes : ∀ c ∈ p.clauses, ∀ r ∈ c.rows, Boxes p x r.terms
  rows : ∀ c ∈ p.clauses, ∀ r ∈ c.rows,
    r.rhs ≤ delta x c r + (if x.bit r.gate then r.coeff else 0) + residual x r.terms

variable {p : Problem} {x : Point} {c : Clause} {i j a : Nat}

private theorem term_bound {l u z : Rat} (k : Rat) (hl : l ≤ z) (hu : z ≤ u) :
    k * z ≤ max (k * l) (k * u) := by
  rcases Rat.le_total (a := 0) (b := k) with pos | neg
  · have h := Rat.mul_le_mul_of_nonneg_left hu pos
    grind
  · have hn : 0 ≤ -k := by grind
    have h := Rat.mul_le_mul_of_nonneg_left hl hn
    rw [Rat.mul_comm, Rat.mul_comm (-k), Rat.mul_neg, Rat.mul_neg] at h
    rw [Rat.mul_comm l, Rat.mul_comm z] at h
    grind

theorem residual_bound {ts : List Term} (h : Boxes p x ts) :
    residual x ts ≤ residualMax p ts := by
  induction ts with
  | nil => exact Rat.le_refl
  | cons t ts ih =>
    obtain ⟨hl, hu⟩ := h t (by simp)
    exact Rat.le_trans (Rat.add_le_add_right.mpr (term_bound t.coeff hl hu))
      (Rat.add_le_add_left.mpr (ih fun z hz => h z (List.mem_cons_of_mem _ hz)))

theorem zero_switch {rs : List Row} (h : ones x rs < rs.length) :
    ∃ r ∈ rs, x.bit r.gate = false := by
  induction rs with
  | nil => cases h
  | cons r rs ih =>
    cases hb : x.bit r.gate with
    | false => exact ⟨r, by simp, hb⟩
    | true =>
      simp [ones, hb] at h
      obtain ⟨s, hs, he⟩ := ih (by omega)
      exact ⟨s, List.mem_cons_of_mem _ hs, he⟩

/-- A zero switch leaves a coordinate difference after the residual is bounded. -/
theorem clause_gap (f : Feasible p x) (hc : c ∈ p.clauses) :
    ∃ r ∈ c.rows, gap p r ≤ delta x c r := by
  obtain ⟨r, hr, off⟩ := zero_switch (f.switches c hc)
  have row := f.rows c hc r hr
  simp only [off, Bool.false_eq_true, ↓reduceIte, Rat.add_zero] at row
  exact ⟨r, hr, Rat.sub_right_le_iff_le_add.mpr (Rat.le_trans row
    (Rat.add_le_add_left.mpr (residual_bound (f.boxes c hc r hr))))⟩

/-! ## Compute the grid from the selected clauses and boxes -/

/-- A default for an empty list is harmless. Only lists with a witnessed
    member are used to bound a coordinate or a separation. -/
def bottom : List Rat → Rat
  | [] => 0
  | y :: ys => ys.foldr min y

private theorem fold_min_le (ys : List Rat) (z y : Rat) (h : z = y ∨ z ∈ ys) :
    ys.foldr min y ≤ z := by
  induction ys with
  | nil => simp at h; exact h ▸ Rat.le_refl
  | cons x xs ih =>
    rw [List.foldr_cons, Rat.min_def]
    by_cases eq : z = x
    · grind
    · have h' := ih (by simp [eq] at h; exact h)
      grind

private theorem bottom_le {z : Rat} {ys : List Rat} (h : z ∈ ys) : bottom ys ≤ z := by
  cases ys with
  | nil => cases h
  | cons y ys => exact fold_min_le ys z y (List.mem_cons.mp h)

def lower (p : Problem) (a : Nat) : Rat :=
  bottom ((List.range p.n).map (fun i => p.lo i a))

def upper (p : Problem) (a : Nat) : Rat :=
  -bottom ((List.range p.n).map (fun i => -p.hi i a))

def rows (p : Problem) : List Row := p.clauses.flatMap Clause.rows

def axes (p : Problem) : List Nat := ((rows p).map Row.axis).eraseDups

def step (p : Problem) (a : Nat) : Rat :=
  bottom (((rows p).filter fun r => r.axis == a).map (gap p))

private theorem coordinate_box (f : Feasible p x) (hi : i < p.n) (a : Nat) :
    lower p a ≤ x.coord i a ∧ x.coord i a ≤ upper p a := by
  have hl : lower p a ≤ p.lo i a :=
    bottom_le (List.mem_map.mpr ⟨i, List.mem_range.mpr hi, rfl⟩)
  have hu : bottom ((List.range p.n).map (fun k => -p.hi k a)) ≤ -p.hi i a :=
    bottom_le (List.mem_map.mpr ⟨i, List.mem_range.mpr hi, rfl⟩)
  obtain ⟨l, u⟩ := f.bounds i hi a
  refine ⟨Rat.le_trans hl l, Rat.le_trans u ?_⟩
  unfold upper
  grind

/-- Every actual clause supplies one step of separation on a computed axis. -/
theorem clause_separates (f : Feasible p x) (hc : c ∈ p.clauses) :
    ∃ d ∈ axes p, step p d ≤ x.coord c.first d - x.coord c.second d ∨
                    step p d ≤ x.coord c.second d - x.coord c.first d := by
  obtain ⟨r, hr, h⟩ := clause_gap f hc
  have mem : r ∈ rows p := List.mem_flatMap.mpr ⟨c, hc, hr⟩
  have axis : r.axis ∈ axes p :=
    List.mem_eraseDups.mpr (List.mem_map.mpr ⟨r, mem, rfl⟩)
  have bound : step p r.axis ≤ gap p r :=
    bottom_le (List.mem_map.mpr ⟨r, List.mem_filter.mpr ⟨mem, by simp⟩, rfl⟩)
  refine ⟨r.axis, axis, ?_⟩
  have hsep := Rat.le_trans bound h
  unfold delta at hsep
  split at hsep
  · exact Or.inr hsep
  · exact Or.inl hsep

/-! ## One-dimensional cells, including both interval endpoints -/

def slot (origin stride z : Rat) : Nat := ((z - origin) / stride).floor.toNat

private theorem div_mono {u v d : Rat} (h : u ≤ v) (pos : 0 < d) : u / d ≤ v / d := by
  apply Rat.le_of_mul_le_mul_right _ pos
  rwa [Rat.div_mul_cancel (Rat.ne_of_gt pos), Rat.div_mul_cancel (Rat.ne_of_gt pos)]

/-- Using one plus the floor includes the final endpoint on an exact multiple. -/
theorem slot_bound {l u z d : Rat} (pos : 0 < d) (h : z ≤ u) :
    slot l d z < slot l d u + 1 := by
  have diff : z - l ≤ u - l := by grind
  have mono := Rat.floor_monotone (div_mono diff pos)
  unfold slot
  omega

/-- A separation of exactly one stride already forces different slots. -/
theorem slot_separated {l y z d : Rat} (pos : 0 < d) (lo : l ≤ y) (sep : d ≤ z - y) :
    slot l d y < slot l d z := by
  have nonneg : (0 : Rat) ≤ (y - l) / d := by
    apply Rat.le_of_mul_le_mul_right _ pos
    rw [Rat.zero_mul, Rat.div_mul_cancel (Rat.ne_of_gt pos)]
    exact (Rat.le_iff_sub_nonneg _ _).mp lo
  have hn : 0 ≤ ((y - l) / d).floor :=
    Rat.le_floor_iff.mpr (by rw [Rat.intCast_zero]; exact nonneg)
  have shifted : (y - l) / d + 1 ≤ (z - l) / d := by
    apply Rat.le_of_mul_le_mul_right _ pos
    rw [Rat.add_mul, Rat.one_mul, Rat.div_mul_cancel (Rat.ne_of_gt pos),
      Rat.div_mul_cancel (Rat.ne_of_gt pos)]
    grind
  have hs := Rat.floor_monotone shifted
  rw [Rat.floor_add_one] at hs
  unfold slot
  omega

def width (p : Problem) (a : Nat) : Nat :=
  slot (lower p a) (step p a) (upper p a) + 1

def digit (p : Problem) (x : Point) (i a : Nat) : Nat :=
  slot (lower p a) (step p a) (x.coord i a)

def Positive (p : Problem) : Prop := ∀ a ∈ axes p, 0 < step p a

theorem different_digits (f : Feasible p x) (pos : Positive p)
    (hc : c ∈ p.clauses) (hi : c.first < p.n) (hj : c.second < p.n) :
    ∃ d ∈ axes p, digit p x c.first d ≠ digit p x c.second d := by
  obtain ⟨d, hd, sep⟩ := clause_separates f hc
  refine ⟨d, hd, ?_⟩
  rcases sep with h | h
  · exact Nat.ne_of_gt (slot_separated (pos d hd) (coordinate_box f hj d).1 h)
  · exact Nat.ne_of_lt (slot_separated (pos d hd) (coordinate_box f hi d).1 h)

/-! ## Mixed-radix encoding of tuples of slots -/

def capacity (w : Nat → Nat) : List Nat → Nat
  | [] => 1
  | d :: ds => w d * capacity w ds

def encode (w v : Nat → Nat) : List Nat → Nat
  | [] => 0
  | d :: ds => v d + w d * encode w v ds

variable {w u v : Nat → Nat} {ds : List Nat}

theorem encode_lt (h : ∀ d ∈ ds, v d < w d) :
    encode w v ds < capacity w ds := by
  induction ds with
  | nil => exact Nat.zero_lt_one
  | cons d ds ih =>
    have head := h d (by simp)
    have tail := ih (fun e he => h e (List.mem_cons_of_mem _ he))
    have hmul := Nat.mul_le_mul_left (w d) (Nat.succ_le_of_lt tail)
    rw [Nat.mul_succ] at hmul
    rw [capacity, encode]
    omega

/-- Equality of two codes forces equality on each axis. -/
theorem same_cell (hu : ∀ d ∈ ds, u d < w d) (hv : ∀ d ∈ ds, v d < w d)
    (eq : encode w u ds = encode w v ds) : ∀ d ∈ ds, u d = v d := by
  induction ds with
  | nil => simp
  | cons d ds ih =>
    rw [encode, encode] at eq
    have hul := hu d (by simp)
    have hvl := hv d (by simp)
    have he := congrArg (fun n => n % w d) eq
    simp only [Nat.add_mul_mod_self_left, Nat.mod_eq_of_lt hul, Nat.mod_eq_of_lt hvl] at he
    rw [he] at eq
    have tail := Nat.mul_left_cancel (Nat.zero_lt_of_lt hul) (Nat.add_left_cancel eq)
    intro k hk
    rcases List.mem_cons.mp hk with h | h
    · subst k; exact he
    · exact ih (fun e hm => hu e (List.mem_cons_of_mem _ hm))
        (fun e hm => hv e (List.mem_cons_of_mem _ hm)) tail k h

def cells (p : Problem) : Nat := capacity (width p) (axes p)

def cell (p : Problem) (x : Point) (i : Nat) : Nat :=
  encode (width p) (digit p x i) (axes p)

private theorem digits_fit (f : Feasible p x) (pos : Positive p) (hi : i < p.n) :
    ∀ d ∈ axes p, digit p x i d < width p d := by
  intro d hd
  exact slot_bound (pos d hd) (coordinate_box f hi d).2

theorem cell_bound (f : Feasible p x) (pos : Positive p) (hi : i < p.n) :
    cell p x i < cells p := encode_lt (digits_fit f pos hi)

theorem clause_excludes_same_cell (f : Feasible p x) (pos : Positive p)
    (hc : c ∈ p.clauses) (hi : c.first < p.n) (hj : c.second < p.n) :
    cell p x c.first ≠ cell p x c.second := by
  obtain ⟨d, hd, diff⟩ := different_digits f pos hc hi hj
  intro eq
  exact diff (same_cell (digits_fit f pos hi) (digits_fit f pos hj) eq d hd)

/-! ## Pair coverage and the pigeonhole test -/

/-- Directly check each unordered pair. The order of a row inside a pair
    is immaterial, as is the presence of duplicate clauses. -/
def covers (p : Problem) (i j : Nat) : Bool :=
  p.clauses.any fun c => decide
    ((c.first = i ∧ c.second = j) ∨ (c.first = j ∧ c.second = i))

def allPairs (p : Problem) : Bool :=
  (List.range p.n).all fun i =>
    (List.range p.n).all fun j => decide (j ≤ i) || covers p i j

def check (p : Problem) : Bool :=
  allPairs p && (axes p).all (fun d => decide (0 < step p d)) && decide (cells p < p.n)

theorem pairwise_distinct (f : Feasible p x) (pos : Positive p)
    (pairs : allPairs p = true) (ij : i < j) (hj : j < p.n) : cell p x i ≠ cell p x j := by
  have hi := Nat.lt_trans ij hj
  have at_i := List.all_eq_true.mp pairs i (List.mem_range.mpr hi)
  have at_ij := List.all_eq_true.mp at_i j (List.mem_range.mpr hj)
  simp only [decide_eq_false (Nat.not_le_of_gt ij), Bool.false_or, covers,
    List.any_eq_true, decide_eq_true_eq] at at_ij
  obtain ⟨c, hc, ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩⟩ := at_ij
  · exact clause_excludes_same_cell f pos hc hi hj
  · exact Ne.symm (clause_excludes_same_cell f pos hc hj hi)

/-- Distinct codes in the initial segment of size m require at most m objects. -/
theorem pigeonhole {n m : Nat} (code : Nat → Nat)
    (bound : ∀ k, k < n → code k < m)
    (distinct : ∀ i j, i < j → j < n → code i ≠ code j) : n ≤ m := by
  have nd : ((List.range n).map code).Nodup := by
    apply List.pairwise_map.mpr
    exact List.Pairwise.imp_of_mem (fun _ hj lt =>
      distinct _ _ lt (List.mem_range.mp hj)) List.pairwise_lt_range
  have sub : (List.range n).map code ⊆ List.range m := by
    intro k hk
    obtain ⟨j, hj, rfl⟩ := List.mem_map.mp hk
    exact List.mem_range.mpr (bound j (List.mem_range.mp hj))
  simpa using nd.length_le_of_subset sub

theorem packing_bound (f : Feasible p x) (pos : Positive p)
    (pairs : allPairs p = true) : p.n ≤ cells p :=
  pigeonhole (cell p x) (fun _ hi => cell_bound f pos hi)
    (fun _ _ ij hj => pairwise_distinct f pos pairs ij hj)

/-- Acceptance rules out every rational assignment to the normalized rows.
    This is a sufficient condition for infeasibility. -/
theorem check_sound (accepted : check p = true) : ¬∃ y, Feasible p y := by
  simp only [check, Bool.and_eq_true, List.all_eq_true, decide_eq_true_eq] at accepted
  obtain ⟨⟨pairs, pos⟩, few⟩ := accepted
  rintro ⟨y, f⟩
  exact Nat.not_le_of_gt few (packing_bound f pos pairs)

/-! ## Two-term upper rows and integer rounding

Each directed update tightens column i using column j. A scan in both
directions uses two updates per row. Any finite sequence is permitted,
including two complete scans as in the geometry preprocessor.
-/

structure Update where
  i : Nat
  j : Nat
  a : Rat
  b : Rat
  rhs : Rat
  integral : Bool

def Valid (y : Nat → Rat) (u : Update) : Prop :=
  u.a * y u.i + u.b * y u.j ≤ u.rhs ∧
    (u.integral = true → ∃ z : Int, y u.i = (z : Rat))

def Within (box : Nat → Interval) (y : Nat → Rat) : Prop :=
  ∀ k, (box k).lo ≤ y k ∧ y k ≤ (box k).hi

def tighten (box : Nat → Interval) (u : Update) : Nat → Interval :=
  let costMin := min (u.b * (box u.j).lo) (u.b * (box u.j).hi)
  let lim := (u.rhs - costMin) / u.a
  let old := box u.i
  let updated : Interval :=
    if 0 < u.a then
      ⟨old.lo, min old.hi (if u.integral then (lim.floor : Rat) else lim)⟩
    else if u.a < 0 then
      ⟨max old.lo (if u.integral then (lim.ceil : Rat) else lim), old.hi⟩
    else old
  fun k => if k ≠ u.i then box k else updated

private theorem term_min {l z h : Rat} (b : Rat) (lb : l ≤ z) (ub : z ≤ h) :
    min (b * l) (b * h) ≤ b * z := by
  have neg := term_bound (-b) lb ub
  rw [Rat.mul_comm, Rat.mul_comm (-b), Rat.mul_comm (-b)] at neg
  simp only [Rat.mul_neg] at neg
  rw [Rat.mul_comm b, Rat.mul_comm b, Rat.mul_comm b]
  grind

private theorem upper_round {z v : Rat} {i : Bool} (le : z ≤ v)
    (integer : i = true → ∃ k : Int, z = (k : Rat)) :
    z ≤ if i then (v.floor : Rat) else v := by
  split
  · next h =>
    obtain ⟨k, rfl⟩ := integer h
    exact Rat.intCast_le_intCast.mpr (Rat.le_floor_iff.mpr le)
  · exact le

private theorem lower_round {z v : Rat} {i : Bool} (le : v ≤ z)
    (integer : i = true → ∃ k : Int, z = (k : Rat)) :
    (if i then (v.ceil : Rat) else v) ≤ z := by
  split
  · next h =>
    obtain ⟨k, rfl⟩ := integer h
    exact Rat.intCast_le_intCast.mpr (Rat.ceil_le_iff.mpr le)
  · exact le

private theorem solve_negative {a y v : Rat} (neg : a < 0) (h : a * y ≤ v) :
    v / a ≤ y := by
  have pos : 0 < -a := by grind
  have nz : a ≠ 0 := by grind
  apply Rat.le_of_mul_le_mul_right _ pos
  rw [Rat.mul_neg, Rat.mul_neg, Rat.div_mul_cancel nz, Rat.mul_comm y]
  exact Rat.neg_le_neg h

variable {y : Nat → Rat} {box : Nat → Interval} {u : Update}

private theorem min_bound {a b c : Rat} (h : a ≤ b) (g : a ≤ c) : a ≤ min b c := by grind

private theorem max_bound {a b c : Rat} (h : b ≤ a) (g : c ≤ a) : max b c ≤ a := by grind

theorem tighten_safe (bound : Within box y) (valid : Valid y u) :
    Within (tighten box u) y := by
  intro k
  by_cases same : k = u.i
  · subst k
    have hj := bound u.j
    have h := term_min u.b hj.1 hj.2
    have le := Rat.add_le_iff_le_sub.mp (Rat.le_trans (Rat.add_le_add_left.mpr h) valid.1)
    obtain ⟨lo, hi⟩ := bound u.i
    simp only [tighten, ne_eq, not_true_eq_false, ↓reduceIte]
    split
    · next pos =>
      have lim := Rat.le_of_mul_le_mul_right (c := u.a)
        (by rw [Rat.div_mul_cancel (Rat.ne_of_gt pos), Rat.mul_comm]; exact le :
           y u.i * u.a ≤ ((u.rhs - _) / u.a) * u.a) pos
      have limit := upper_round lim valid.2
      exact ⟨lo, min_bound hi limit⟩
    · split
      · next neg =>
        have limit := lower_round (solve_negative neg le) valid.2
        exact ⟨max_bound lo limit, hi⟩
      · exact ⟨lo, hi⟩
  · simpa only [tighten, ne_eq, same, not_false_eq_true, ↓reduceIte] using bound k

def preprocess (p : Problem) (updates : List Update) : Problem :=
  { p with box := updates.foldl tighten p.box }

theorem scan_safe {updates : List Update} (bound : Within box y)
    (valid : ∀ r ∈ updates, Valid y r) :
    Within (updates.foldl tighten box) y := by
  induction updates generalizing box with
  | nil => exact bound
  | cons r rs ih =>
    apply ih (tighten_safe bound (valid r (by simp)))
    exact fun s hs => valid s (List.mem_cons_of_mem _ hs)

/-- All column references, including switch and residual references, use
    the same assignment. A switch may take only zero or one. -/
def project (p : Problem) (y : Nat → Rat) : Point where
  coord i d := y (p.col i d)
  bit k := decide (y k = 1)
  extra := y

def switchSum (y : Nat → Rat) : List Row → Rat
  | [] => 0
  | r :: rs => y r.gate + switchSum y rs

private theorem count_cast (p : Problem) {rs : List Row}
    (bits : ∀ r ∈ rs, y r.gate = 0 ∨ y r.gate = 1) :
    (ones (project p y) rs : Rat) = switchSum y rs := by
  induction rs with
  | nil => simp [ones, switchSum]
  | cons r rs ih =>
    have tail := ih (fun s hs => bits s (List.mem_cons_of_mem _ hs))
    rw [ones, switchSum, Rat.natCast_add, tail]
    rcases bits r (by simp) with h | h <;> simp [project, h]

structure Admissible (p : Problem) (updates : List Update) (y : Nat → Rat) : Prop where
  bound : Within p.box y
  valid : ∀ r ∈ updates, Valid y r
  binary : ∀ c ∈ p.clauses, ∀ r ∈ c.rows, y r.gate = 0 ∨ y r.gate = 1
  switches : ∀ c ∈ p.clauses, switchSum y c.rows ≤ (c.rows.length : Rat) - 1
  rows : ∀ c ∈ p.clauses, ∀ r ∈ c.rows,
    r.rhs ≤ delta (project p y) c r + r.coeff * y r.gate + residual (project p y) r.terms

theorem preprocess_safe {updates : List Update} (f : Admissible p updates y) :
    Feasible (preprocess p updates) (project p y) := by
  have bound := scan_safe f.bound f.valid
  refine ⟨fun i _ d => bound (p.col i d), ?_, fun _ _ _ _ t _ => bound t.col, ?_⟩
  · intro c hc
    apply Rat.natCast_lt_natCast.mp
    rw [count_cast p (f.binary c hc)]
    have h := f.switches c hc
    grind
  · intro c hc r hr
    have h := f.rows c hc r hr
    rcases f.binary c hc r hr with bit | bit <;> simpa [project, bit, Rat.add_zero] using h

/-- The complete test on grouped rows, before any directed box updates. -/
def decideInfeasible (p : Problem) (updates : List Update) : Bool :=
  check (preprocess p updates)

theorem decideInfeasible_sound {updates : List Update}
    (h : decideInfeasible p updates = true) : ¬∃ z, Admissible p updates z := by
  rintro ⟨z, f⟩
  exact check_sound h ⟨project p z, preprocess_safe f⟩

/-!
Scope: the model uses exact rationals. Grouping an MPS matrix into the
selected clauses, orienting rows, and matching the Python implementation
to these definitions are separate obligations. The independent modular
kernel rule is outside this result.
-/

end OptimizeProofs.PackingCells

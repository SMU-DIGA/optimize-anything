import OptimizeProofs.Cover56
import OptimizeProofs.PythonSparse

/-!
A local projection of a sparse rational MIP. The weight of an edge may be a
heuristic score. Optimality for those weights concerns only the projection.
-/
namespace OptimizeProofs.Project57

set_option autoImplicit false
open Cover56

/-- At-most-one rows share column indices with the exactly-one rows. -/
structure Conflicts where
  rows : Nat
  a : Nat → Nat → Bool

def caps (p : Problem) (c : Conflicts) : Problem :=
  { p with rows := c.rows, a := c.a }

def Local (p : Problem) (c : Conflicts) (x : Bits) : Prop :=
  Cover p x ∧ Disjoint (caps p c) x

def agrees (p : Problem) (s x : Bits) : Prop :=
  ∀ j, j < p.cols → s j = x j

variable {p : Problem} {c : Conflicts} {s x : Bits} {i j : Nat}

def branches (p : Problem) (c : Conflicts) (s : Bits) (i : Nat) : List Nat :=
  (candidates p s i).filter fun j =>
    (List.range c.rows).all (fun r => !(c.a r j && covered (caps p c) s r))

theorem branches_iff : j ∈ branches p c s i ↔ j ∈ candidates p s i ∧
    ∀ r, r < c.rows → c.a r j = true → covered (caps p c) s r = false := by
  simp [branches]
  grind

theorem pick_compatible (h : Disjoint (caps p c) s) (hj : j ∈ branches p c s i) :
    Disjoint (caps p c) (pick s j) := by
  obtain ⟨can, free⟩ := branches_iff.mp hj
  have lt := (candidates_iff.mp can).1
  by_cases hit : ∃ r, r < c.rows ∧ c.a r j = true
  · obtain ⟨r, _, a⟩ := hit
    exact pick_disjoint (i := r) h (candidates_iff.mpr ⟨lt, a, free⟩)
  · intro r hr k l hk hl
    have no : (caps p c).a r j ≠ true := fun a => hit ⟨r, hr, a⟩
    apply h r hr k l
    · simp only [Hits, pick, Bool.or_eq_true, decide_eq_true_eq] at hk
      exact ⟨hk.1, hk.2.1, hk.2.2.resolve_right (by intro eq; exact no (eq ▸ hk.2.1))⟩
    · simp only [Hits, pick, Bool.or_eq_true, decide_eq_true_eq] at hl
      exact ⟨hl.1, hl.2.1, hl.2.2.resolve_right (by intro eq; exact no (eq ▸ hl.2.1))⟩

/-- For every pivot, the conflict filter preserves the unique child of any
legal extension. In particular a column may be in no conflict row. -/
theorem branch_unique (hi : i ∈ remaining p s) (hx : Local p c x) (hs : Extends p s x) :
    ∃ j, j ∈ branches p c s i ∧ Extends p (pick s j) x ∧
      ∀ k, k ∈ branches p c s i → Extends p (pick s k) x → k = j := by
  obtain ⟨j, hj, he, uniq⟩ := split_unique hi hx.1 hs
  refine ⟨j, branches_iff.mpr ⟨hj, ?_⟩, he,
    fun k hk => uniq k (branches_iff.mp hk).1⟩
  obtain ⟨lt, a, _⟩ := candidates_iff.mp hj
  intro r hr ar
  cases hit : covered (caps p c) s r
  · rfl
  exfalso
  obtain ⟨k, hk, ak, sk⟩ := covered_iff.mp hit
  have eq := hx.2 r hr j k ⟨lt, ar, (extends_pick.mp he).2 lt⟩ ⟨hk, ak, hs k hk sk⟩
  subst k
  have yes : covered p s i = true := covered_iff.mpr ⟨j, lt, a, sk⟩
  exact Bool.false_ne_true ((remaining_iff.mp hi).2.symm.trans yes)

/-- Reference traversal including all leaves. A production proposer may
stop early, in which case it cannot use absence of a point as a proof. -/
def visit (p : Problem) (c : Conflicts) (policy : Policy p) : Nat → Bits → List Bits
  | 0, _ => []
  | d+1, t =>
    if remaining p t = [] then [t]
    else (branches p c t (policy.choose t)).flatMap (fun k => visit p c policy d (pick t k))

variable {policy : Policy p} {d : Nat}

theorem visit_sound (hp : Disjoint p s) (hc : Disjoint (caps p c) s)
    (mem : x ∈ visit p c policy d s) : Local p c x := by
  induction d generalizing s with
  | zero => simp [visit] at mem
  | succ d ih =>
    rw [visit] at mem
    split at mem
    · rename_i done
      obtain rfl := List.mem_singleton.mp mem
      exact ⟨leaf_cover hp done, hc⟩
    · obtain ⟨j, hj, step⟩ := List.mem_flatMap.mp mem
      exact ih (pick_disjoint hp (branches_iff.mp hj).1) (pick_compatible hc hj) step

theorem visit_complete (supp : Supported p) (hx : Local p c x)
    (hs : Extends p s x) (depth : (remaining p s).length < d) :
    ∃ t ∈ visit p c policy d s, agrees p t x := by
  induction d generalizing s with
  | zero => omega
  | succ d ih =>
    rw [visit]
    split
    · rename_i done
      exact ⟨s, List.mem_singleton.mpr rfl, leaf_unique supp done hx.1 hs⟩
    · rename_i more
      have hi := policy.valid s more
      obtain ⟨j, hj, he, _⟩ := branch_unique hi hx hs
      have lt := pick_progress hi (branches_iff.mp hj).1
      obtain ⟨t, ht, agrees⟩ := ih he (by omega)
      exact ⟨t, List.mem_flatMap.mpr ⟨j, hj, ht⟩, agrees⟩

def enumerate (p : Problem) (c : Conflicts) (policy : Policy p) : List Bits :=
  visit p c policy (p.rows+1) (fun _ => false)

theorem local_iff (supp : Supported p) (policy : Policy p) :
    Local p c x ↔ ∃ t ∈ enumerate p c policy, agrees p t x := by
  constructor
  · intro hx
    apply visit_complete supp hx (by simp [Extends])
    unfold remaining
    apply Nat.lt_succ_of_le
    simpa using List.length_filter_le (fun i => !covered p (fun _ => false) i) (List.range p.rows)
  · rintro ⟨t, ht, eq⟩
    have loc := visit_sound (by simp [Disjoint, Hits]) (by simp [Disjoint, Hits]) ht
    have hit (i j : Nat) : Hits p x i j ↔ Hits p t i j := by
      unfold Hits
      by_cases h : j < p.cols
      · rw [eq j h]
      · simp [h]
    constructor
    · simpa only [Cover, hit] using loc.1
    · intro i hi j k hj hk
      exact loc.2 i hi j k ⟨hj.1, hj.2.1, (eq j hj.1).trans hj.2.2⟩
        ⟨hk.1, hk.2.1, (eq k hk.1).trans hk.2.2⟩

/-! ## Matching on a bipartite multigraph -/

/-- Different column identifiers may have the same pair of endpoints. -/
structure Bipartite (p : Problem) where
  side : Nat → Bool
  left : Nat → Nat
  right : Nat → Nat
  ends : ∀ j, j < p.cols → left j < p.rows ∧ right j < p.rows ∧
    side (left j) = true ∧ side (right j) = false
  incidence : ∀ i, i < p.rows → ∀ j, j < p.cols →
    (p.a i j = true ↔ left j = i ∨ right j = i)

abbrev Edges := Nat → Nat

/-- Every vertex names a valid edge on its side. Both endpoints name
exactly that edge, which rules out mismatches between parallel columns. -/
def Perfect (g : Bipartite p) (e : Edges) : Prop :=
  ∀ i, i < p.rows → e i < p.cols ∧
    (if g.side i then g.left (e i) = i else g.right (e i) = i) ∧
    e (g.left (e i)) = e i ∧ e (g.right (e i)) = e i

def chosen (g : Bipartite p) (e : Edges) : Bits := fun j => decide (e (g.left j) = j)

def mate (g : Bipartite p) (e : Edges) (i : Nat) : Nat :=
  if g.side i then g.right (e i) else g.left (e i)

variable {g : Bipartite p} {e : Edges}

theorem mate_involution (h : Perfect g e) (hi : i < p.rows) :
    mate g e i < p.rows ∧ g.side (mate g e i) = !g.side i ∧
    mate g e (mate g e i) = i := by
  obtain ⟨bound, incident, l, r⟩ := h i hi
  obtain ⟨il, ir, sl, sr⟩ := g.ends (e i) bound
  cases side : g.side i <;> simp [mate, side, sl, sr, l, r] at incident ⊢ <;> simp [incident, il, ir]

theorem perfect_cover (h : Perfect g e) : Cover p (chosen g e) := by
  intro i hi
  obtain ⟨bound, incident, l, _⟩ := h i hi
  refine ⟨e i, ⟨bound, (g.incidence i hi _ bound).mpr ?_, decide_eq_true l⟩, ?_⟩
  · split at incident
    · exact Or.inl incident
    · exact Or.inr incident
  · rintro k ⟨hk, ak, sel⟩
    have a : e (g.left k) = k := of_decide_eq_true sel
    have b := (h (g.left k) (g.ends k hk).1).2.2.2
    rw [a] at b
    rcases (g.incidence i hi k hk).mp ak with eq | eq
    · exact eq ▸ a.symm
    · exact eq ▸ b.symm

theorem matching_iff (g : Bipartite p) :
    Cover p x ↔ ∃ e, Perfect g e ∧ agrees p (chosen g e) x := by
  constructor
  · intro hx
    let e := fun i => if hi : i < p.rows then Classical.choose (hx i hi) else 0
    have spec (i) (hi : i < p.rows) : Hits p x i (e i) ∧ ∀ k, Hits p x i k → k = e i := by
      simpa [e, hi] using Classical.choose_spec (hx i hi)
    have both (j) (hj : j < p.cols) (sel : x j = true) :
        e (g.left j) = j ∧ e (g.right j) = j := by
      obtain ⟨hl, hr, _⟩ := g.ends j hj
      exact ⟨((spec _ hl).2 j ⟨hj, (g.incidence _ hl j hj).mpr (Or.inl rfl), sel⟩).symm,
             ((spec _ hr).2 j ⟨hj, (g.incidence _ hr j hj).mpr (Or.inr rfl), sel⟩).symm⟩
    refine ⟨e, ?_, ?_⟩
    · intro i hi
      obtain ⟨bound, a, sel⟩ := (spec i hi).1
      refine ⟨bound, ?_, both (e i) bound sel⟩
      obtain ⟨_, _, sl, sr⟩ := g.ends (e i) bound
      have inc := (g.incidence i hi _ bound).mp a
      split <;> grind
    · intro j hj
      have l := (spec _ (g.ends j hj).1).1.2.2
      have r := fun sel => (both j hj sel).1
      by_cases sel : x j = true
      · simp [chosen, sel, r sel]
      · have no : e (g.left j) ≠ j := fun eq => sel (eq ▸ l)
        simp [chosen, no, Bool.eq_false_iff.mpr sel]
  · rintro ⟨e, h, eq⟩ i hi
    obtain ⟨j, hj, uniq⟩ := perfect_cover h i hi
    exact ⟨j, ⟨hj.1, hj.2.1, (eq j hj.1).symm.trans hj.2.2⟩,
      fun k hk => uniq k ⟨hk.1, hk.2.1, (eq k hk.1).trans hk.2.2⟩⟩

private theorem oneTerm (v : Rat) {n j : Nat} (hj : j < n) :
    qsum n (fun i => if i = j then v else 0) = v := by
  induction n with
  | zero => omega
  | succ n ih =>
    rw [qsum]
    by_cases eq : n = j
    · have z : qsum n (fun i => if i = j then v else 0) = 0 :=
        (qsum_congr n _ (fun _ => 0) (fun i hi => ite_eq_right (by omega))).trans (qsum_zero n)
      rw [z, ite_eq_left eq, Rat.zero_add]
    · rw [ih (by omega), ite_eq_right eq, Rat.add_zero]

theorem edge_charge (g : Bipartite p) (y : Prices) (hj : j < p.cols) :
    charge p y j = y (g.left j) + y (g.right j) := by
  obtain ⟨hl, hr, sl, sr⟩ := g.ends j hj
  have ne : g.left j ≠ g.right j := by grind
  rw [← oneTerm (y (g.left j)) hl, ← oneTerm (y (g.right j)) hr, ← qsum_add]
  apply qsum_congr
  intro i hi
  have inc := g.incidence i hi j hj
  split <;> split <;> split <;> grind

/-- Feasible vertex potentials with equality on the returned edges certify
a minimum of the projected weights, with no implication for the full MIP. -/
theorem min_matching (h : Perfect g e) (y : Prices)
    (dual : ∀ j, j < p.cols → y (g.left j) + y (g.right j) ≤ p.c j)
    (tight : ∀ i, i < p.rows → y (g.left (e i)) + y (g.right (e i)) = p.c (e i))
    (hx : Cover p x) : objective p (chosen g e) ≤ objective p x := by
  rw [price_identity (perfect_cover h) y, price_identity hx y, Rat.add_le_add_left]
  apply qsum_le
  intro j hj
  have le := dual j hj
  have eq (hj' : chosen g e j = true) : y (g.left j) + y (g.right j) = p.c j := by
    have a : e (g.left j) = j := of_decide_eq_true hj'
    simpa only [a] using tight (g.left j) (g.ends j hj).1
  simp only [reduced, edge_charge g y hj]
  split <;> split <;> grind

/-! ## Projection from sparse rows and exact checks on completed points -/

abbrev Sparse := PythonSparse.Problem

/-- A mask on local columns constructs the coefficients of the extracted row
in original column order. A repeated original index would contribute twice. -/
def scatter (p : Problem) (column : Nat → Nat) (mask : Bits) (k : Nat) : Rat :=
  qsum p.cols (fun j => if mask j && decide (column j = k) then 1 else 0)

theorem scatter_dot {n : Nat} {column : Nat → Nat} (range : ∀ j, j < p.cols → column j < n)
    (mask : Bits) (v : Nat → Rat) :
    dot n (scatter p column mask) v =
      qsum p.cols (fun j => if mask j then v (column j) else 0) := by
  unfold dot scatter
  simp only [← qsum_mul_right]
  rw [qsum_swap]
  apply qsum_congr
  intro j hj
  cases a : mask j
  · simp [qsum_zero]
  · refine Eq.trans (qsum_congr _ _ _ ?_) (oneTerm (v (column j)) (range j hj))
    intro k _
    by_cases eq : k = column j
    · simp [eq]
    · simp [eq, Ne.symm eq]

/-- A singleton excludes the value 1 on an originally binary column. -/
def ForcedZero (a : Sparse) (k : Nat) : Prop :=
  let v := PythonSparse.col a k
  v.lo = some 0 ∧ v.hi = some 1 ∧ v.discrete = true ∧
    ∃ r ∈ a.rows, ∃ d, r.terms = [(k,d)] ∧ ¬PythonSparse.contains r.lo r.hi d

structure Projection (a : Sparse) (p : Problem) (c : Conflicts) where
  column : Nat → Nat
  range : ∀ j, j < p.cols → column j < a.cols.length
  binary : ∀ j, j < p.cols →
    let v := PythonSparse.col a (column j)
    v.lo = some 0 ∧ v.hi = some 1 ∧ v.discrete = true
  rows : ∀ i, i < p.rows → ∃ r ∈ a.rows, r.lo = some 1 ∧ r.hi = some 1 ∧
    ∀ k, k < a.cols.length → PythonSparse.coeff r.terms k = scatter p column (p.a i) k ∨ ForcedZero a k
  conflicts : ∀ i, i < c.rows → ∃ r ∈ a.rows, r.hi = some 1 ∧
    ∀ k, k < a.cols.length →
      PythonSparse.coeff r.terms k = scatter p column (c.a i) k ∨
      ((PythonSparse.col a k).lo = some 0 ∧ scatter p column (c.a i) k ≤ PythonSparse.coeff r.terms k)

variable {a : Sparse} {v : List Rat} {t : Projection a p c}

def project (t : Projection a p c) (v : List Rat) : Bits :=
  fun j => decide (PythonSparse.val v (t.column j) = 1)

private theorem binary {k : Nat} (hv : PythonSparse.Feasible a v) (hk : k < a.cols.length)
    (lo : (PythonSparse.col a k).lo = some 0) (hi : (PythonSparse.col a k).hi = some 1)
    (disc : (PythonSparse.col a k).discrete = true) :
    PythonSparse.val v k = 0 ∨ PythonSparse.val v k = 1 := by
  obtain ⟨⟨l, u⟩, z⟩ := hv.2.1 k hk
  obtain ⟨m, eq⟩ := z disc
  have zero : (0 : Int) ≤ m := Rat.intCast_le_intCast.mp (by rw [← eq]; exact l _ lo)
  have one : m ≤ (1 : Int) := Rat.intCast_le_intCast.mp (by rw [← eq]; exact u _ hi)
  have : m = 0 ∨ m = 1 := by omega
  rcases this with rfl | rfl
  · exact Or.inl eq
  · exact Or.inr eq

theorem forced_zero {k : Nat} (hv : PythonSparse.Feasible a v) (hk : k < a.cols.length)
    (force : ForcedZero a k) : PythonSparse.val v k = 0 := by
  obtain ⟨lo, hi, disc, r, hr, d, unit, fail⟩ := force
  apply (binary hv hk lo hi disc).resolve_right
  intro one
  have row := hv.2.2 r hr
  rw [unit, ← PythonSparse.rowSum_eq _ _ _ (by simp [hk])] at row
  apply fail
  simpa only [PythonSparse.rowSum, List.foldl_cons, List.foldl_nil, one, Rat.mul_one, Rat.zero_add] using row

theorem binary_value (t : Projection a p c) (hv : PythonSparse.Feasible a v) (hj : j < p.cols) :
    PythonSparse.val v (t.column j) = if project t v j then 1 else 0 := by
  obtain ⟨lo, hi, disc⟩ := t.binary j hj
  unfold project
  rcases binary hv (t.range j hj) lo hi disc with e | e <;> rw [e] <;> decide

def count (p : Problem) (x : Bits) (i : Nat) : Rat :=
  qsum p.cols (fun j => if p.a i j && x j then 1 else 0)

private theorem row_value (t : Projection a p c) (hv : PythonSparse.Feasible a v) (mask : Bits) :
    dot a.cols.length (scatter p t.column mask) (PythonSparse.val v) =
    qsum p.cols (fun j => if mask j && project t v j then 1 else 0) := by
  rw [scatter_dot t.range]
  apply qsum_congr
  intro j hj
  rw [binary_value t hv hj]
  cases mask j <;> simp

theorem count_exact (t : Projection a p c) (hv : PythonSparse.Feasible a v) (hi : i < p.rows) :
    count p (project t v) i = 1 := by
  obtain ⟨r, hr, lo, up, coeff⟩ := t.rows i hi
  have same : dot a.cols.length (PythonSparse.coeff r.terms) (PythonSparse.val v) =
      dot a.cols.length (scatter p t.column (p.a i)) (PythonSparse.val v) := by
    apply qsum_congr
    intro k hk
    rcases coeff k hk with eq | force
    · rw [eq]
    · rw [forced_zero hv hk force, Rat.mul_zero, Rat.mul_zero]
  have checked := hv.2.2 r hr
  rw [same, row_value t hv] at checked
  exact Rat.le_antisymm (checked.2 1 up) (checked.1 1 lo)

theorem count_conflict (t : Projection a p c) (hv : PythonSparse.Feasible a v) (hi : i < c.rows) :
    count (caps p c) (project t v) i ≤ 1 := by
  obtain ⟨r, hr, up, coeff⟩ := t.conflicts i hi
  have same : dot a.cols.length (scatter p t.column (c.a i)) (PythonSparse.val v) ≤
      dot a.cols.length (PythonSparse.coeff r.terms) (PythonSparse.val v) := by
    apply qsum_le
    intro k hk
    rcases coeff k hk with eq | ⟨zero, le⟩
    · rw [eq]; exact Rat.le_refl
    · exact Rat.mul_le_mul_of_nonneg_right le ((hv.2.1 k hk).1.1 _ zero)
  rw [row_value t hv] at same
  exact Rat.le_trans same ((hv.2.2 r hr).2 _ up)

theorem no_pair (h : count p x i ≤ 1) {k : Nat} (hj : Hits p x i j) (hk : Hits p x i k) :
    k = j := by
  apply Classical.byContradiction
  intro ne
  have le : (1 : Rat) + 1 ≤ count p x i := by
    suffices qsum p.cols (fun r => if r = j then (1 : Rat) else 0) +
        qsum p.cols (fun r => if r = k then (1 : Rat) else 0) ≤ count p x i by
      rwa [oneTerm 1 hj.1, oneTerm 1 hk.1] at this
    rw [← qsum_add]
    apply qsum_le
    intro r _
    by_cases aj : r = j
    · simp [aj, Ne.symm ne, hj.2.1, hj.2.2, Rat.add_zero]
    by_cases ak : r = k
    · simp [ak, ne, hk.2.1, hk.2.2, Rat.zero_add]
    simp only [ite_eq_right aj, ite_eq_right ak, Rat.zero_add]
    split <;> decide
  exact (by decide +kernel : ¬ ((1 : Rat) + 1 ≤ 1)) (Rat.le_trans le h)

theorem projection_sound (t : Projection a p c) (hv : PythonSparse.Feasible a v) :
    Local p c (project t v) := by
  constructor
  · intro i hi
    have h := count_exact t hv hi
    have hit : ∃ j, Hits p (project t v) i j := by
      apply Classical.byContradiction
      intro none
      have z : count p (project t v) i = 0 := by
        refine Eq.trans (qsum_congr _ _ _ ?_) (qsum_zero _)
        intro k hk
        exact ite_eq_right (fun eq => none ⟨k, hk, (Bool.and_eq_true _ _).mp eq⟩)
      rw [z] at h
      exact (by decide : (0 : Rat) ≠ 1) h
    obtain ⟨j, hj⟩ := hit
    exact ⟨j, hj, fun _ => no_pair (by rw [h]; exact Rat.le_refl) hj⟩
  · intro i hi _ _
    exact no_pair (count_conflict t hv hi)

/-- Recheck all original columns, rows, integrality and the original objective,
including columns left unfixed by the local search. -/
def accept (a : Sparse) (t : Projection a p c) (s : Bits) (v : List Rat) : Option Rat :=
  if (List.range p.cols).all (fun j => s j == project t v j)
  then PythonSparse.objective a v else none

theorem accept_iff (form : PythonSparse.WellFormed a) (t : Projection a p c) (u : Rat) :
    accept a t s v = some u ↔
      agrees p s (project t v) ∧ PythonSparse.Feasible a v ∧ PythonSparse.cost a v = u := by
  simp only [accept, List.all_eq_true, List.mem_range, beq_iff_eq,
    ← PythonSparse.objective_iff form, agrees]
  split <;> grind

/-- Pointwise completeness of the full reference traversal with exact checks.
This does not require a numerical LP to find a particular completion. -/
theorem completion_iff (form : PythonSparse.WellFormed a) (t : Projection a p c)
    (supp : Supported p) (policy : Policy p) (u : Rat) :
    (∃ s ∈ enumerate p c policy, accept a t s v = some u) ↔
      PythonSparse.Feasible a v ∧ PythonSparse.cost a v = u := by
  constructor
  · rintro ⟨s, _, checked⟩
    exact ((accept_iff form t u).mp checked).2
  · rintro ⟨hv, cost⟩
    obtain ⟨s, mem, eq⟩ := (local_iff supp policy).mp (projection_sound t hv)
    exact ⟨s, mem, (accept_iff form t u).mpr ⟨eq, hv, cost⟩⟩

/-! ## Exact marginal scores on side rows with exclusive supports -/

abbrev Weights := Nat → Rat

def activity (p : Problem) (x : Bits) (w : Weights) : Rat :=
  qsum p.cols (fun j => if x j then w j else 0)

/-- Among the selected columns at most one touches the side row. -/
def Exclusive (p : Problem) (x : Bits) (w : Weights) : Prop :=
  ∀ j, j < p.cols → x j = true → w j ≠ 0 →
    ∀ k, k < p.cols → x k = true → w k ≠ 0 → k = j

/-- A side row contained in one exactly-one group has exclusive support. -/
theorem exclusive_group (hx : Cover p x) {w : Weights} (hi : i < p.rows)
    (subset : ∀ j, j < p.cols → w j ≠ 0 → p.a i j = true) : Exclusive p x w := by
  intro j hj xj wj k hk xk wk
  obtain ⟨_, _, unique⟩ := hx i hi
  exact (unique k ⟨hk, subset k hk wk, xk⟩).trans (unique j ⟨hj, subset j hj wj, xj⟩).symm

theorem exclusive_conflict (hx : Local p c x) {w : Weights} (hi : i < c.rows)
    (subset : ∀ j, j < p.cols → w j ≠ 0 → c.a i j = true) : Exclusive p x w :=
  fun j hj xj wj k hk xk wk => hx.2 i hi j k ⟨hj, subset j hj wj, xj⟩ ⟨hk, subset k hk wk, xk⟩

/-- For arbitrary losses and signed coefficients, selection changes the loss
by the sum of the single-column changes. No convexity is needed. -/
theorem marginal_identity {w : Weights} (h : Exclusive p x w) (f : Rat → Rat) (z : Rat) :
    f (z + activity p x w) =
      f z + activity p x (fun j => f (z + w j) - f z) := by
  by_cases hit : ∃ j, j < p.cols ∧ x j = true ∧ w j ≠ 0
  · obtain ⟨j, hj, xj, wj⟩ := hit
    have collapse (g : Rat → Rat) (zero : g 0 = 0) :
        activity p x (fun k => g (w k)) = g (w j) := by
      refine Eq.trans (qsum_congr _ _ _ ?_) (oneTerm _ hj)
      intro k hk
      by_cases eq : k = j
      · simp [eq, xj]
      · rw [ite_eq_right eq]
        split
        · rename_i xk
          have none : w k = 0 := by
            apply Classical.byContradiction
            exact fun wk => eq (h j hj xj wj k hk xk wk)
          exact (congrArg g none).trans zero
        · rfl
    have act : activity p x w = w j := collapse id rfl
    rw [act, collapse (fun a => f (z+a) - f z) (by rw [Rat.add_zero]; grind)]
    grind
  · have zero (g : Rat → Rat) (zero : g 0 = 0) : activity p x (fun k => g (w k)) = 0 := by
      refine Eq.trans (qsum_congr _ _ _ ?_) (qsum_zero _)
      intro k hk
      split
      · rename_i xk
        have none : w k = 0 := by
          apply Classical.byContradiction
          exact fun wk => hit ⟨k, hk, xk, wk⟩
        exact (congrArg g none).trans zero
      · rfl
    have act : activity p x w = 0 := zero id rfl
    rw [act, zero (fun a => f (z+a) - f z) (by rw [Rat.add_zero]; grind), Rat.add_zero, Rat.add_zero]

structure Side where
  rows : Nat
  base : Nat → Rat
  terms : Nat → Weights
  loss : Nat → Rat → Rat

def baseline (b : Side) : Rat := qsum b.rows (fun i => b.loss i (b.base i))

def penalty (p : Problem) (b : Side) (x : Bits) : Rat :=
  qsum b.rows (fun i => b.loss i (b.base i + activity p x (b.terms i)))

def delta (b : Side) (j : Nat) : Rat :=
  qsum b.rows (fun i => b.loss i (b.base i + b.terms i j) - b.loss i (b.base i))

theorem penalty_identity {b : Side} (h : ∀ i, i < b.rows → Exclusive p x (b.terms i)) :
    penalty p b x = baseline b + activity p x (delta b) := by
  let f := fun i j => b.loss i (b.base i + b.terms i j) - b.loss i (b.base i)
  have eq : penalty p b x = baseline b + qsum b.rows (fun i => activity p x (f i)) := by
    rw [baseline, ← qsum_add]
    apply qsum_congr
    intro i hi
    exact marginal_identity (h i hi) _ _
  rw [eq]
  congr 1
  unfold activity
  rw [qsum_swap]
  apply qsum_congr
  intro j _
  cases sel : x j <;> simp [qsum_zero, delta, f]

/-- A secondary score bounded by B in magnitude on each column contributes
at most B per equality, even for covers of different cardinalities. -/
theorem tie_bound {b : Rat} {tie : Weights} (supp : Supported p) (hx : Cover p x)
    (nonneg : 0 ≤ b) (range : ∀ j, j < p.cols → -b ≤ tie j ∧ tie j ≤ b) :
    -qsum p.rows (fun _ => b) ≤ activity p x tie ∧
      activity p x tie ≤ qsum p.rows (fun _ => b) := by
  let y := fun _ : Nat => b
  have enough (j) (hj : j < p.cols) : b ≤ charge p y j := by
    obtain ⟨i, hi, a⟩ := supp j hj
    rw [← oneTerm b hi]
    apply qsum_le
    intro r _
    by_cases eq : r = i
    · subst r
      simp [y, a]
    · rw [ite_eq_right eq]
      split
      · exact nonneg
      · exact Rat.le_refl
  have credit := charge_identity hx y
  change -qsum p.rows y ≤ _ ∧ _ ≤ qsum p.rows y
  rw [← credit]
  constructor
  · have combined : 0 ≤ activity p x tie + qsum p.cols (fun j => if x j then charge p y j else 0) := by
      rw [activity, ← qsum_add]
      refine Rat.le_trans (b := qsum p.cols (fun _ => 0)) ?_ ?_
      · rw [qsum_zero]; exact Rat.le_refl
      apply qsum_le
      intro j hj
      have lo := (range j hj).1
      have up := enough j hj
      split <;> grind
    grind
  · apply qsum_le
    intro j hj
    split
    · exact Rat.le_trans (range j hj).2 (enough j hj)
    · exact Rat.le_refl

theorem score_identity {b : Side} {weight : Rat} {tie : Weights}
    (exclusive : ∀ i, i < b.rows → Exclusive p x (b.terms i))
    (price : ∀ j, j < p.cols → p.c j = weight * delta b j + tie j) :
    objective p x = p.offset + (weight * (penalty p b x - baseline b) + activity p x tie) := by
  rw [penalty_identity exclusive, show baseline b + activity p x (delta b) - baseline b = activity p x (delta b) by grind]
  unfold objective activity
  rw [← qsum_mul_left, ← qsum_add]
  congr 1
  apply qsum_congr
  intro j hj
  cases sel : x j <;> simp [price j hj, Rat.add_zero]

/-- A unit improvement of the side penalty dominates the full range of
the tie score. The hypothesis allows rational-valued penalties as well. -/
theorem strict_improvement {b : Side} {weight limit : Rat} {tie : Weights}
    (supp : Supported p) (hx : Cover p x) (hs : Cover p s)
    (ex : ∀ i, i < b.rows → Exclusive p x (b.terms i))
    (es : ∀ i, i < b.rows → Exclusive p s (b.terms i))
    (price : ∀ j, j < p.cols → p.c j = weight * delta b j + tie j)
    (nonneg : 0 ≤ limit) (range : ∀ j, j < p.cols → -limit ≤ tie j ∧ tie j ≤ limit)
    (positive : 0 ≤ weight)
    (dominates : qsum p.rows (fun _ => limit) + qsum p.rows (fun _ => limit) < weight)
    (gap : penalty p b x + 1 ≤ penalty p b s) : objective p x < objective p s := by
  rw [score_identity ex price, score_identity es price]
  have tx := (tie_bound supp hx nonneg range).2
  have ts := (tie_bound supp hs nonneg range).1
  have step : penalty p b x - baseline b + 1 ≤ penalty p b s - baseline b := by grind
  have priced := Rat.mul_le_mul_of_nonneg_left step positive
  rw [Rat.mul_add, Rat.mul_one] at priced
  grind

private theorem integralSum {n : Nat} {v : Nat → Rat}
    (terms : ∀ i, i < n → ∃ z : Int, v i = (z : Rat)) :
    ∃ z : Int, qsum n v = (z : Rat) := by
  induction n with
  | zero => exact ⟨0, rfl⟩
  | succ n ih =>
    obtain ⟨q, hq⟩ := ih (fun i hi => terms i (by omega))
    obtain ⟨r, hr⟩ := terms n (by omega)
    exact ⟨q+r, by rw [qsum, hq, hr, Rat.intCast_add]⟩

def priority (p : Problem) (limit : Rat) : Rat :=
  2 * qsum p.rows (fun _ => limit) + 1

/-- With fixed background coordinates, exclusive row supports and integer
losses (e.g. violation indicators), the tie-breaking cost cannot sacrifice
even one violation. This is conditional on a minimum-weight matching. -/
theorem min_penalty {b : Side} {limit : Rat} {tie : Weights}
    (h : Perfect g e) (y : Prices)
    (dual : ∀ j, j < p.cols → y (g.left j) + y (g.right j) ≤ p.c j)
    (tight : ∀ i, i < p.rows → y (g.left (e i)) + y (g.right (e i)) = p.c (e i))
    (integer : ∀ i, i < b.rows → ∀ z, ∃ k : Int, b.loss i z = (k : Rat))
    (exclusive : ∀ s, Cover p s → ∀ i, i < b.rows → Exclusive p s (b.terms i))
    (price : ∀ j, j < p.cols → p.c j = priority p limit * delta b j + tie j)
    (nonneg : 0 ≤ limit) (range : ∀ j, j < p.cols → -limit ≤ tie j ∧ tie j ≤ limit)
    (hx : Cover p x) : penalty p b (chosen g e) ≤ penalty p b x := by
  have supp : Supported p := by
    intro j hj
    have row := (g.ends j hj).1
    exact ⟨g.left j, row, (g.incidence _ row j hj).mpr (Or.inl rfl)⟩
  have total : 0 ≤ qsum p.rows (fun _ => limit) := by
    rw [← qsum_zero p.rows]
    exact qsum_le _ _ _ (fun _ _ => nonneg)
  have countInt (t : Bits) : ∃ k : Int, penalty p b t = (k : Rat) :=
    integralSum (fun i hi => integer i hi _)
  apply Rat.not_lt.mp
  intro better
  have gap : penalty p b x + 1 ≤ penalty p b (chosen g e) := by
    obtain ⟨l, leq⟩ := countInt x
    obtain ⟨r, req⟩ := countInt (chosen g e)
    rw [leq, req, Rat.intCast_lt_intCast] at better
    rw [leq, req, ← Rat.intCast_one, ← Rat.intCast_add, Rat.intCast_le_intCast]
    omega
  have hs := perfect_cover h
  exact Rat.not_lt.mpr (min_matching h y dual tight hx)
    (strict_improvement supp hx hs (exclusive _ hx) (exclusive _ hs) price nonneg range
      (by unfold priority; grind) (by unfold priority; grind) gap)

-- If two selected columns touch the same side row, separate changes can
-- miss a violation that only occurs when both columns are selected.
example : let f := fun z : Rat => if z > 1 then (1 : Rat) else 0
    f (0 + (1 + 1)) ≠ f 0 + ((f (0+1) - f 0) + (f (0+1) - f 0)) := by
  decide +kernel

/-! ## Flow on a rooted support in reverse tree order -/

namespace Flow

/-- A pair lists a child followed by its parent. Flow travels to the child. -/
abbrev Arc := Nat × Nat

def balance (a : Arc) (v : Rat) (i : Nat) : Rat :=
  (if i = a.1 then v else 0) + (if i = a.2 then -v else 0)

def push (a : Arc) (d : Weights) (i : Nat) : Rat :=
  if i = a.1 then 0 else if i = a.2 then d i + d a.1 else d i

def amounts : List Arc → Weights → List (Arc × Rat)
  | [], _ => []
  | a::arcs, d => (a, d a.1) :: amounts arcs (push a d)

def net : List (Arc × Rat) → Weights
  | [] => fun _ => 0
  | (a,v)::rest => fun i => balance a v i + net rest i

def residual : List Arc → Weights → Weights
  | [], d => d
  | a::arcs, d => residual arcs (push a d)

/-- No later arc feeds back into a child that has already been processed. -/
def Ordered : List Arc → Prop
  | [] => True
  | a::arcs => (∀ b ∈ arcs, b.2 ≠ a.1) ∧ Ordered arcs

structure Tree (n root : Nat) (arcs : List Arc) (d : Weights) : Prop where
  source : root < n
  valid : ∀ a ∈ arcs, a.1 < n ∧ a.2 < n ∧ a.1 ≠ a.2 ∧ a.1 ≠ root
  order : Ordered arcs
  reached : ∀ i, i < n → i ≠ root →
    (∃ a ∈ arcs, a.1 = i) ∨ (d i = 0 ∧ ∀ a ∈ arcs, a.2 ≠ i)
  demand : ∀ i, i < n → i ≠ root → 0 ≤ d i
  balanced : qsum n d = 0

variable {n root : Nat} {arcs : List Arc} {d : Weights}

private theorem push_eq {a : Arc} (distinct : a.1 ≠ a.2) (d : Weights) (i : Nat) :
    balance a (d a.1) i + push a d i = d i := by
  unfold balance push
  split <;> split <;> grind

theorem accounting (ok : ∀ a ∈ arcs, a.1 ≠ a.2) (d : Weights) (i : Nat) :
    net (amounts arcs d) i + residual arcs d i = d i := by
  induction arcs generalizing d with
  | nil => exact Rat.zero_add _
  | cons a arcs ih =>
    rw [amounts, net, residual, Rat.add_assoc,
      ih (fun b hb => ok b (by simp [hb])), push_eq (ok a (by simp))]

theorem mass (valid : ∀ a ∈ arcs, a.1 < n ∧ a.2 < n ∧ a.1 ≠ a.2) (d : Weights) :
    qsum n (residual arcs d) = qsum n d := by
  induction arcs generalizing d with
  | nil => rfl
  | cons a arcs ih =>
    obtain ⟨hv, hp, ne⟩ := valid a (by simp)
    rw [residual, ih (fun b hb => valid b (by simp [hb]))]
    have z : qsum n (balance a (d a.1)) = 0 := by
      unfold balance
      rw [qsum_add, oneTerm _ hv, oneTerm _ hp]
      grind
    exact Eq.trans (by rw [z, Rat.zero_add] :
      qsum n (push a d) = qsum n (balance a (d a.1)) + qsum n (push a d))
      ((qsum_add _ _ _).symm.trans (qsum_congr _ _ d (fun i _ => push_eq ne d i)))

private theorem stays_zero (none : ∀ a ∈ arcs, a.2 ≠ i) (z : d i = 0) :
    residual arcs d i = 0 := by
  induction arcs generalizing d with
  | nil => exact z
  | cons a arcs ih =>
    apply ih (fun b hb => none b (by simp [hb]))
    simp [push, z, Ne.symm (none a (by simp))]

private theorem settled (sorted : Ordered arcs) (mem : ∃ a ∈ arcs, a.1 = i) (d : Weights) :
    residual arcs d i = 0 := by
  induction arcs generalizing d with
  | nil => simp at mem
  | cons a arcs ih =>
    obtain ⟨b, hb, eq⟩ := mem
    rcases List.mem_cons.mp hb with rfl | tail
    · subst i
      exact stays_zero sorted.1 (d := push b d) (by simp [push])
    · exact ih sorted.2 ⟨b, tail, eq⟩ (push a d)

/-- Reverse accumulation conserves every demand on the selected tree.
Reaching positive demand nodes suffices if omitted nodes are isolated. -/
theorem conservation (h : Tree n root arcs d) (hi : i < n) :
    net (amounts arcs d) i = d i := by
  have other (k : Nat) (hk : k < n) (ne : k ≠ root) : residual arcs d k = 0 := by
    rcases h.reached k hk ne with mem | ⟨z, none⟩
    · exact settled h.order mem d
    · exact stays_zero none z
  have total := mass (n := n) (arcs := arcs) (fun a ha =>
    ⟨(h.valid a ha).1, (h.valid a ha).2.1, (h.valid a ha).2.2.1⟩) d
  have single : qsum n (residual arcs d) = residual arcs d root := by
    refine Eq.trans (qsum_congr _ _ _ ?_) (oneTerm _ h.source)
    intro k hk
    by_cases eq : k = root
    · simp [eq]
    · rw [ite_eq_right eq, other k hk eq]
  have zero : residual arcs d i = 0 := by
    by_cases eq : i = root
    · rw [eq, ← single, total, h.balanced]
    · exact other i hi eq
  have sum := accounting (arcs := arcs) (fun a ha => (h.valid a ha).2.2.1) d i
  rwa [zero, Rat.add_zero] at sum

theorem nonnegative (valid : ∀ a ∈ arcs, a.1 < n ∧ a.1 ≠ root)
    (demand : ∀ i, i < n → i ≠ root → 0 ≤ d i) :
    ∀ pair ∈ amounts arcs d, 0 ≤ pair.2 := by
  induction arcs generalizing d with
  | nil => simp [amounts]
  | cons a arcs ih =>
    obtain ⟨lt, ne⟩ := valid a (by simp)
    have pos := demand _ lt ne
    intro pair mem
    rcases List.mem_cons.mp mem with rfl | tail
    · exact pos
    · refine ih (fun b hb => valid b (by simp [hb])) ?_ pair tail
      intro k hk nk
      have := demand k hk nk
      unfold push
      split
      · exact Rat.le_refl
      · split <;> grind

end Flow

/-! ## Conditional supports between matching positions -/

namespace Support

/-- Two selected edges sharing a vertex have the same column identifier. -/
theorem same_edge (g : Bipartite p) (hx : Cover p x)
    {k : Nat} (hj : j < p.cols) (hk : k < p.cols)
    (xj : x j = true) (xk : x k = true)
    (shared : g.left k = g.left j ∨ g.right k = g.right j) : k = j := by
  rcases shared with l | r
  · have hl := (g.ends j hj).1
    obtain ⟨_, _, uniq⟩ := hx _ hl
    exact (uniq k ⟨hk, (g.incidence _ hl k hk).mpr (Or.inl l), xk⟩).trans
      (uniq j ⟨hj, (g.incidence _ hl j hj).mpr (Or.inl rfl), xj⟩).symm
  · have hr := (g.ends j hj).2.1
    obtain ⟨_, _, uniq⟩ := hx _ hr
    exact (uniq k ⟨hk, (g.incidence _ hr k hk).mpr (Or.inr r), xk⟩).trans
      (uniq j ⟨hj, (g.incidence _ hr j hj).mpr (Or.inr rfl), xj⟩).symm

/-- If j implies the choice of a support in rhs, only currently live
supports that share neither endpoint with j need be considered. -/
theorem surviving_support (g : Bipartite p) (hx : Cover p x)
    {rhs domain : Bits} (live : Extends p x domain) (hj : j < p.cols)
    (absent : rhs j = false)
    (rule : (if x j then (1 : Rat) else 0) ≤
      qsum p.cols (fun k => if rhs k && x k then 1 else 0)) (sel : x j = true) :
    ∃ k, k < p.cols ∧ rhs k = true ∧ domain k = true ∧
      g.left k ≠ g.left j ∧ g.right k ≠ g.right j := by
  have hit : ∃ k, k < p.cols ∧ rhs k = true ∧ x k = true := by
    apply Classical.byContradiction
    intro none
    have z : qsum p.cols (fun k => if rhs k && x k then 1 else 0) = 0 := by
      refine Eq.trans (qsum_congr _ _ _ ?_) (qsum_zero _)
      intro k hk
      exact ite_eq_right (fun both => none ⟨k, hk, (Bool.and_eq_true _ _).mp both⟩)
    rw [z, ite_eq_left sel] at rule
    exact (by decide : ¬ (1 : Rat) ≤ 0) rule
  obtain ⟨k, hk, inRhs, xk⟩ := hit
  have ne : k ≠ j := by intro eq; subst k; exact Bool.false_ne_true (absent.symm.trans inRhs)
  exact ⟨k, hk, inRhs, live k hk xk,
    fun l => ne (same_edge g hx hj hk sel xk (Or.inl l)),
    fun r => ne (same_edge g hx hj hk sel xk (Or.inr r))⟩

/-- If all remaining edges at a left vertex use one right vertex, any
edge at a different position using that item is impossible. -/
theorem forced_item (g : Bipartite p) (hx : Cover p x)
    {domain : Bits} (live : Extends p x domain)
    (hi : i < p.rows) (left : g.side i = true) (hj : j < p.cols)
    (other : g.left j ≠ i)
    (force : ∀ k, k < p.cols → domain k = true → g.left k = i → g.right k = g.right j) :
    x j = false := by
  obtain ⟨k, ⟨hk, hit, xk⟩, _⟩ := hx i hi
  have inc := (g.incidence i hi k hk).mp hit
  have opposite := (g.ends k hk).2.2.2
  have here : g.left k = i := by grind
  have right := force k hk (live k hk xk) here
  cases sel : x j
  · rfl
  · have eq := same_edge g hx hj hk sel xk (Or.inr right)
    exact (other (eq ▸ here)).elim

/-- Each endpoint can take half of its cheapest incident edge. This lower
bound uses the actual objective coefficients on the two-cover columns. -/
theorem half_price (g : Bipartite p) (hx : Cover p x) (y : Prices)
    (cheap : ∀ i, i < p.rows → ∀ j, j < p.cols → p.a i j = true → y i + y i ≤ p.c j) :
    p.offset + qsum p.rows y ≤ objective p x := by
  rw [price_identity hx y]
  have nonneg : 0 ≤ qsum p.cols (fun j => if x j then reduced p y j else 0) := by
    refine Rat.le_trans (b := qsum p.cols (fun _ => 0)) ?_ ?_
    · rw [qsum_zero]; exact Rat.le_refl
    apply qsum_le
    intro j hj
    obtain ⟨hl, hr, _⟩ := g.ends j hj
    have l := cheap _ hl j hj ((g.incidence _ hl j hj).mpr (Or.inl rfl))
    have r := cheap _ hr j hj ((g.incidence _ hr j hj).mpr (Or.inr rfl))
    rw [reduced, edge_charge g _ hj]
    split <;> grind
  grind

end Support

end OptimizeProofs.Project57

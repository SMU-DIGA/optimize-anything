import OptimizeProofs.ResidualCover

/-!
Replay a finite branch-and-cut certificate after decoding. All cuts are
global. Every split must supply both subtrees and stay inside the current
integer box. Missing evidence and a proof of impossibility have distinct
representations. The numerical search policy is immaterial to replay.
-/

namespace OptimizeProofs.TreeBound

set_option autoImplicit false

open PythonSparse (Problem Row Column col val cost costs)
open ResidualCover (added child Satisfied)

abbrev Prices := List Rat

/-- A halted node still needs a price witness on its path. -/
inductive Tree where
  | stop (price : Option Prices)
  | ray (prices : Prices)
  | split (price : Option Prices) (j : Nat) (k : Int) (left right : Tree)

/-- An excluded region behaves like positive infinity for minimization. -/
inductive Result where
  | finite (value : Rat)
  | empty
  deriving DecidableEq, Repr

def Holds : Result → Rat → Prop
  | .finite l, u => l ≤ u
  | .empty, _ => False

def Covered (inherited : Option Rat) (u : Rat) : Prop :=
  ∀ v, inherited = some v → v ≤ u

def join : Result → Result → Result
  | .empty, b => b
  | .finite a, .empty => .finite a
  | .finite a, .finite b => .finite (min a b)

theorem join_iff (a b : Result) (u : Rat) :
    Holds (join a b) u ↔ Holds a u ∨ Holds b u := by
  cases a <;> cases b <;> simp [join, Holds, Rat.min_def] <;> grind

/-- Erase just the objective and offset to check a strict contradiction. -/
def zeroCost (p : Problem) : Problem :=
  {p with cols := p.cols.map fun c => {c with cost := 0}, offset := 0}

theorem zeroCost_spec {p : Problem} {x : List Rat} (hx : PythonSparse.Feasible p x) :
    PythonSparse.Feasible (zeroCost p) x ∧ cost (zeroCost p) x = 0 := by
  have same (j : Nat) (hj : j < p.cols.length) :
      col (zeroCost p) j = {col p j with cost := 0} := by
    simp [zeroCost, col, List.getD_eq_getElem?_getD, List.getElem?_eq_getElem hj]
  constructor
  · simp only [PythonSparse.Feasible, zeroCost, List.length_map]
    refine ⟨hx.1, ?_, hx.2.2⟩
    intro j hj
    have h := same j hj
    unfold zeroCost at h
    rw [h]
    exact hx.2.1 j hj
  · have size : (zeroCost p).cols.length = p.cols.length := List.length_map _
    unfold cost dot
    rw [size, show (zeroCost p).offset = 0 by rfl, Rat.zero_add]
    apply Eq.trans _ (qsum_zero p.cols.length)
    apply qsum_congr
    intro j hj
    simp only [costs, same j hj, Rat.zero_mul]

theorem ray_sound {p : Problem} {y : Prices} {v : Rat}
    (ok : FromPython.bound (zeroCost p) y = some v) (positive : 0 < v) :
    ¬ ∃ x, PythonSparse.Feasible p x := by
  rintro ⟨x, hx⟩
  obtain ⟨h, eq⟩ := zeroCost_spec hx
  rw [PythonEquivalence.bound_eq] at ok
  have := PythonSparse.bound_sound ok x h
  grind

/-- Outer none rejects a bad price. Inner none means there was no price
anywhere on the current path, in which case a split can still succeed. -/
def update (p : Problem) (old : Option Rat) : Option Prices → Option (Option Rat)
  | none => some old
  | some y => (FromPython.bound p y).map fun v => some (max (old.getD v) v)

theorem update_sound {p : Problem} {x : List Rat} {old out : Option Rat} {y : Option Prices}
    (ok : update p old y = some out) (hx : PythonSparse.Feasible p x)
    (prev : Covered old (cost p x)) : Covered out (cost p x) := by
  cases y with
  | none =>
    simp only [update, Option.some.injEq] at ok
    exact ok ▸ prev
  | some y =>
    cases h : FromPython.bound p y with
    | none => simp [update, h] at ok
    | some v =>
      simp [update, h] at ok
      rw [PythonEquivalence.bound_eq] at h
      have hv := PythonSparse.bound_sound h x hx
      have hb : old.getD v ≤ cost p x := by
        cases old with
        | none => exact hv
        | some b => exact prev b rfl
      intro l hl
      rw [← ok] at hl
      simp only [Option.some.injEq, Rat.max_def] at hl
      grind

def allowed (p : Problem) (j : Nat) (k : Int) : Bool :=
  decide (j < p.cols.length) && (col p j).discrete &&
    (col p j).lo.all (fun a => decide (a ≤ (k : Rat))) &&
    (col p j).hi.all (fun b => decide (((k + 1 : Int) : Rat) ≤ b))

/-- Both boxes keep the original cost. The integer point chooses its side. -/
theorem split_covers {p : Problem} {j : Nat} {k : Int} {x : List Rat}
    (ok : allowed p j k) (hx : PythonSparse.Feasible p x) :
    ∃ side, PythonSparse.Feasible (child p j k side) x ∧ cost (child p j k side) x = cost p x := by
  simp only [allowed, Bool.and_eq_true, decide_eq_true_eq] at ok
  obtain ⟨⟨⟨idx, discrete⟩, _⟩, _⟩ := ok
  obtain ⟨z, hz⟩ := (hx.2.1 j idx).2 discrete
  rcases integer_split_covers z k with lo | hi
  · exact ⟨true, ResidualCover.restrict (k := k) true idx hx (by
      simp only [↓reduceIte, hz, Rat.intCast_le_intCast, lo])⟩
  · exact ⟨false, ResidualCover.restrict (k := k) false idx hx (by
      simp only [Bool.false_eq_true, ↓reduceIte, hz, Rat.intCast_le_intCast, hi])⟩

def replay (p : Problem) (old : Option Rat) : Tree → Option Result
  | .stop y => (update p old y).bind fun now => now.map Result.finite
  | .ray y => (FromPython.bound (zeroCost p) y).bind fun v =>
      if 0 < v then some .empty else none
  | .split y j k left right =>
    if allowed p j k then
      (update p old y).bind fun now =>
        (replay (child p j k true) now left).bind fun a =>
          (replay (child p j k false) now right).map (join a)
    else none

theorem replay_sound {t : Tree} {p : Problem} {x : List Rat} {old : Option Rat} {r : Result}
    (ok : replay p old t = some r) (hx : PythonSparse.Feasible p x)
    (prev : Covered old (cost p x)) : Holds r (cost p x) := by
  induction t generalizing p old r with
  | stop y =>
    simp only [replay, Option.bind_eq_some_iff, Option.map_eq_some_iff] at ok
    obtain ⟨now, h, l, hl, rfl⟩ := ok
    exact update_sound h hx prev l hl
  | ray y =>
    simp only [replay, Option.bind_eq_some_iff] at ok
    obtain ⟨v, h, hv⟩ := ok
    split at hv
    · rename_i pos
      exact False.elim (ray_sound h pos ⟨x, hx⟩)
    contradiction
  | split y j k left right il ir =>
    rw [replay] at ok
    split at ok
    · rename_i flag
      simp only [Option.bind_eq_some_iff, Option.map_eq_some_iff] at ok
      obtain ⟨now, h, a, ha, b, hb, rfl⟩ := ok
      have prior := update_sound h hx prev
      obtain ⟨side, feasible, same⟩ := split_covers flag hx
      rw [← same] at prior ⊢
      apply (join_iff ..).mpr
      cases side with
      | true => exact Or.inl (il ha feasible prior)
      | false => exact Or.inr (ir hb feasible prior)
    contradiction

def verify (p : Problem) (cuts : List Row) (t : Tree) := replay (added p cuts) none t

theorem verify_sound {t : Tree} {p : Problem} {cuts : List Row} {x : List Rat} {r : Result}
    (ok : verify p cuts t = some r) (hx : PythonSparse.Feasible p x)
    (valid : Satisfied p.cols.length cuts x) : Holds r (cost p x) := by
  have full : PythonSparse.Feasible (added p cuts) x := by
    refine ⟨hx.1, hx.2.1, ?_⟩
    intro row h
    rcases List.mem_append.mp h with before | after
    · exact hx.2.2 row before
    · exact valid row after
  unfold verify at ok
  exact replay_sound (p := added p cuts) ok full (by simp [Covered])

theorem infeasible {t : Tree} {p : Problem} {cuts : List Row}
    (ok : verify p cuts t = some .empty)
    (valid : ∀ x, PythonSparse.Feasible p x → Satisfied p.cols.length cuts x) :
    ¬ ∃ x, PythonSparse.Feasible p x := by
  rintro ⟨x, hx⟩
  exact verify_sound ok hx (valid x hx)

theorem optimal {t : Tree} {p : Problem} {cuts : List Row} {x : List Rat} {u : Rat}
    (well : PythonSparse.WellFormed p) (sol : FromPython.objective p x = some u)
    (ok : verify p cuts t = some (.finite u))
    (valid : ∀ z, PythonSparse.Feasible p z → Satisfied p.cols.length cuts z) :
    PythonSparse.Feasible p x ∧ ∀ z, PythonSparse.Feasible p z → cost p x ≤ cost p z := by
  rw [PythonEquivalence.objective_eq] at sol
  obtain ⟨hx, eq⟩ := (PythonSparse.objective_iff well x u).mp sol
  refine ⟨hx, ?_⟩
  intro z hz
  rw [eq]
  exact verify_sound ok hz (valid z hz)

/-! Successful partial trees retain the evidence of every active path,
even when the full problem is infeasible and there is no test point. -/

theorem update_retains {p : Problem} {old out : Option Rat} {y : Option Prices}
    (ok : update p old y = some out) (u : Rat) (h : Covered out u) : Covered old u := by
  cases y with
  | none =>
    simp only [update, Option.some.injEq] at ok
    exact ok.symm ▸ h
  | some y =>
    cases hv : FromPython.bound p y with
    | none => simp [update, hv] at ok
    | some v =>
      simp [update, hv] at ok
      intro l hl
      subst old
      have le := h _ ok.symm
      simp only [Option.getD_some, Rat.max_def] at le
      grind

theorem replay_retains {t : Tree} {p : Problem} {old : Option Rat} {r : Result}
    (ok : replay p old t = some r) (u : Rat) (h : Holds r u) : Covered old u := by
  induction t generalizing p old r with
  | stop y =>
    simp only [replay, Option.bind_eq_some_iff, Option.map_eq_some_iff] at ok
    obtain ⟨now, hy, l, hl, rfl⟩ := ok
    apply update_retains hy u
    simpa [Covered, hl] using (show l ≤ u from h)
  | ray y =>
    simp only [replay, Option.bind_eq_some_iff] at ok
    obtain ⟨v, _, hv⟩ := ok
    split at hv
    · cases hv
      exact False.elim h
    contradiction
  | split y j k left right il ir =>
    rw [replay] at ok
    split at ok
    · simp only [Option.bind_eq_some_iff, Option.map_eq_some_iff] at ok
      obtain ⟨now, hy, a, ha, b, hb, rfl⟩ := ok
      apply update_retains hy u
      rcases (join_iff ..).mp h with a | b
      · exact il ha a
      · exact ir hb b
    contradiction

/-- A partial tree may stop before arbitrary splits. The sibling is
still present, possibly also as a halted leaf. -/
inductive Earlier : Tree → Tree → Prop where
  | same (t : Tree) : Earlier t t
  | halt (y : Option Prices) (j : Nat) (k : Int) (a b : Tree) :
      Earlier (.stop y) (.split y j k a b)
  | branch (y : Option Prices) (j : Nat) (k : Int) {a a' b b' : Tree}
      (left : Earlier a a') (right : Earlier b b') :
      Earlier (.split y j k a b) (.split y j k a' b')

/-- Every statement from a successful truncation follows from the result
of its completed tree. This is an order comparison even for empty boxes. -/
theorem completion {s t : Tree} {p : Problem} {old : Option Rat} {a b : Result}
    (early : Earlier s t) (short : replay p old s = some a) (full : replay p old t = some b)
    (u : Rat) (h : Holds b u) : Holds a u := by
  induction early generalizing p old a b with
  | same =>
    rw [short] at full
    exact (Option.some.inj full).symm ▸ h
  | halt y j k left right =>
    simp only [replay, Option.bind_eq_some_iff, Option.map_eq_some_iff] at short
    obtain ⟨now, hy, l, hl, rfl⟩ := short
    rw [replay] at full
    split at full
    · simp only [hy, Option.bind_some, Option.bind_eq_some_iff, Option.map_eq_some_iff] at full
      obtain ⟨r, hr, s, hs, rfl⟩ := full
      rcases (join_iff ..).mp h with a | b
      · exact replay_retains hr u a l hl
      · exact replay_retains hs u b l hl
    contradiction
  | branch y j k left right il ir =>
    rw [replay] at short full
    split at short
    · rename_i ok
      simp only [ok, ↓reduceIte, Option.bind_eq_some_iff, Option.map_eq_some_iff] at short full
      obtain ⟨now, hy, r, hr, s, hs, rfl⟩ := short
      obtain ⟨now', hy', r', hr', s', hs', rfl⟩ := full
      have eq := Option.some.inj (hy.symm.trans hy')
      subst now'
      apply (join_iff ..).mpr
      rcases (join_iff ..).mp h with a | b
      · exact Or.inl (il hr hr' a)
      · exact Or.inr (ir hs hs' b)
    contradiction

theorem completion_le {s t : Tree} {p : Problem} {cuts : List Row} {a b : Rat}
    (early : Earlier s t) (short : verify p cuts s = some (.finite a))
    (full : verify p cuts t = some (.finite b)) : a ≤ b := by
  exact completion early short full b Rat.le_refl

/-- Freeze at any split depth. Missing evidence still results in rejection. -/
def trim (depth : Nat) : Tree → Tree
  | .stop y => .stop y
  | .ray y => .ray y
  | .split y j k a b =>
    match depth with
    | 0 => .stop y
    | d+1 => .split y j k (trim d a) (trim d b)

theorem trim_earlier (depth : Nat) (t : Tree) : Earlier (trim depth t) t := by
  induction t generalizing depth with
  | stop | ray => rw [trim]; exact .same _
  | split y j k l r il ir =>
    cases depth with
    | zero => exact .halt _ _ _ _ _
    | succ d => exact .branch _ _ _ (il d) (ir d)

/-! Exact compressed prices. Missing entries decode to zero. Restricting
the rows to the indexed nonzero entries gives the same accepted or
rejected bound as retaining all the rows and all the zero prices. -/

def active (rs : PythonSparse.Priced) := rs.filter fun t => decide (t.1 ≠ 0)

theorem active_rows (rs : PythonSparse.Priced) (l : Rat) (c : PythonSparse.Vec) :
    FromPython.rowsLoop (active rs) l c = FromPython.rowsLoop rs l c := by
  induction rs generalizing l c with
  | nil => rfl
  | cons pair rs ih =>
    obtain ⟨y, r⟩ := pair
    by_cases h : y = 0
    · simp [active, h, FromPython.rowsLoop, ← ih]
    · have step : active ((y, r)::rs) = (y,r)::active rs := by simp [active, h]
      rw [step, FromPython.rowsLoop, FromPython.rowsLoop]
      simp only [h, ↓reduceIte, ih]

private theorem same_columns (p : Problem) (rows : List Row) (c : PythonSparse.Vec)
    (js : List Nat) (l : Rat) :
    FromPython.colsLoop {p with rows := rows} c js l = FromPython.colsLoop p c js l := by
  induction js generalizing l with
  | nil => rfl
  | cons j js ih => simp only [FromPython.colsLoop, ih]

def sparseBound (p : Problem) (rs : PythonSparse.Priced) :=
  FromPython.bound {p with rows := rs.map Prod.snd} (rs.map Prod.fst)

theorem sparse_eq {p : Problem} {y : Prices} (dim : y.length = p.rows.length) :
    sparseBound p (active (y.zip p.rows)) = FromPython.bound p y := by
  have pair (rs : PythonSparse.Priced) : (rs.map Prod.fst).zip (rs.map Prod.snd) = rs := by
    induction rs with
    | nil => rfl
    | cons t ts ih => simp [ih]
  unfold sparseBound FromPython.bound
  simp only [List.length_map, dim, ne_eq, not_true_eq_false, ↓reduceIte, pair, active_rows,
    same_columns]
  rfl

/-! A family where a second level closes an actual relaxation gap.
For a positive rational d, each switch pays at least
max(d·x, d·(1−x)). The two continuous payments are added. -/

def Paid (d x u : Rat) : Prop :=
  0 ≤ x ∧ x ≤ 1 ∧ d*x ≤ u ∧ d*(1-x) ≤ u

def FloorAt (d a : Rat) (fixed : Bool) : Prop :=
  (∃ x u, Paid d x u ∧ (fixed → x = 0 ∨ x = 1) ∧ u = a) ∧
    ∀ x u, Paid d x u → (fixed → x = 0 ∨ x = 1) → a ≤ u

theorem switch_min {d : Rat} (hd : 0 < d) :
    FloorAt d (d/2) false ∧ FloorAt d d true := by
  constructor
  · refine ⟨⟨1/2, d/2, ?_, by simp, rfl⟩, ?_⟩
    · unfold Paid
      grind
    · intro x u h _
      unfold Paid at h
      grind
  · refine ⟨⟨0, d, ?_, fun _ => Or.inl rfl, rfl⟩, ?_⟩
    · unfold Paid
      grind
    · intro x u h fixed
      unfold Paid at h
      rcases fixed rfl with rfl | rfl <;> grind

def PairAt (d e a : Rat) (first second : Bool) : Prop :=
  (∃ x y u v, Paid d x u ∧ Paid e y v ∧ (first → x = 0 ∨ x = 1) ∧
    (second → y = 0 ∨ y = 1) ∧ u+v = a) ∧
  ∀ x y u v, Paid d x u → Paid e y v → (first → x = 0 ∨ x = 1) →
    (second → y = 0 ∨ y = 1) → a ≤ u+v

theorem pair_min {d e a b : Rat} {first second : Bool}
    (h : FloorAt d a first) (g : FloorAt e b second) : PairAt d e (a+b) first second := by
  obtain ⟨⟨x, u, hx, ix, rfl⟩, l⟩ := h
  obtain ⟨⟨y, v, hy, iy, rfl⟩, r⟩ := g
  refine ⟨⟨x, y, u, v, hx, hy, ix, iy, rfl⟩, ?_⟩
  intro s t z w hs ht is it
  have left := l s z hs is
  have right := r t w ht it
  grind

/-- Exact minima without extra cuts, for the root, either possible first
binary split, and the complete two-level tree. -/
theorem separation_family {d e : Rat} (hd : 0 < d) (he : 0 < e) :
    PairAt d e (d/2 + e/2) false false ∧
    PairAt d e (d + e/2) true false ∧
    PairAt d e (d/2 + e) false true ∧
    PairAt d e (d + e) true true ∧
    d/2 + e/2 < min (d + e/2) (d/2 + e) ∧ max (d + e/2) (d/2 + e) < d + e := by
  obtain ⟨a,b⟩ := switch_min hd
  obtain ⟨c,f⟩ := switch_min he
  refine ⟨pair_min a c, pair_min b c, pair_min a f, pair_min b f, ?_⟩
  rw [Rat.min_def, Rat.max_def]
  grind

end OptimizeProofs.TreeBound

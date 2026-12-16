import Std

set_option autoImplicit false

namespace OptimizeProofs.Inventory

/-!
The interval subproblem in v35: one inventory trajectory after cost scaling
and removal of blocked sources. A source may start a fresh interval even
after another interval of the same source. Each start pays its fixed charge.
The delivery cost already includes quantity, transport and holding costs.

The implementation keeps one best prefix per possible last source, as in
`stockbound._paths`. It carries a reverse schedule in place of a source mask.
The choice among tied optima can change the schedule but not the minimum.
-/

/-- Both costs are in the same integer unit. The first period has index zero. -/
structure Costs where
  setup : Nat → Int
  delivery : Nat → Nat → Int

inductive Action where
  | start (source : Nat)
  | extend (source : Nat)
  deriving Repr, DecidableEq

abbrev Plan := List Action

/-- The last period comes first so that a transition adds one list cell. -/
def ending : Plan → Option Nat
  | [] => none
  | .start j :: _ | .extend j :: _ => some j

/-- All possible interval partitions. Extending an empty schedule or changing
    source in the middle of an interval is forbidden. -/
inductive Feasible (sources : List Nat) : Nat → Plan → Prop where
  | empty : Feasible sources 0 []
  | start {t : Nat} {xs : Plan} {j : Nat} (prev : Feasible sources t xs)
      (available : j ∈ sources) : Feasible sources (t+1) (.start j :: xs)
  | extend {t : Nat} {xs : Plan} {j : Nat} (prev : Feasible sources t xs)
      (same : ending xs = some j) : Feasible sources (t+1) (.extend j :: xs)

/-- Evaluate a complete segmentation independently of the dynamic program. -/
def cost (c : Costs) : Plan → Int
  | [] => 0
  | .start j :: xs => cost c xs + c.setup j + c.delivery j xs.length
  | .extend j :: xs => cost c xs + c.delivery j xs.length

structure Result where
  value : Int
  plan : Plan
  deriving Repr

structure Row where
  source : Nat
  result : Result
  deriving Repr

def zero : Result := ⟨0, []⟩

def cheaper (a b : Result) : Result :=
  if a.value ≤ b.value then a else b

def best : List Row → Option Result
  | [] => none
  | r :: rs => match best rs with
    | none => some r.result
    | some b => some (cheaper r.result b)

/-- All rows share the same global minimum for the start alternative.
    At period zero there is no previous interval to continue. -/
def advance (c : Costs) (t : Nat) (global : Result) (r : Row) : Row :=
  let j := r.source
  let fresh := Result.mk (global.value + c.setup j + c.delivery j t) (.start j :: global.plan)
  let cont := Result.mk (r.result.value + c.delivery j t) (.extend j :: r.result.plan)
  ⟨j, if t = 0 then fresh else cheaper fresh cont⟩

/-- At zero periods a dummy empty prefix reserves a slot for each source.
    Every subsequent step scans the previous table twice. -/
def table (c : Costs) (sources : List Nat) : Nat → List Row
  | 0 => sources.map (fun j => ⟨j, zero⟩)
  | t+1 =>
    let prev := table c sources t
    match best prev with
    | none => []
    | some b => prev.map (advance c t b)

def solve (c : Costs) (sources : List Nat) (t : Nat) : Option Result :=
  if t = 0 then some zero else best (table c sources t)

variable {c : Costs} {sources : List Nat} {t j : Nat} {xs : Plan}

private theorem plan_length (h : Feasible sources t xs) : xs.length = t := by
  induction h with
  | empty => rfl
  | start _ _ ih | extend _ _ ih => simp [ih]

private theorem available_last (h : Feasible sources t xs) (he : ending xs = some j) :
    j ∈ sources := by
  induction h with
  | empty => cases he
  | start _ hj _ => simp [ending] at he; exact he ▸ hj
  | extend _ same ih => simp [ending] at he; exact ih (he ▸ same)

private theorem best_none {rs : List Row} (h : best rs = none) : rs = [] := by
  cases rs with
  | nil => rfl
  | cons r rs => cases hb : best rs <;> simp [best, hb] at h

private theorem best_spec {rs : List Row} {b : Result} (h : best rs = some b) :
    (∃ r ∈ rs, r.result = b) ∧ (∀ r ∈ rs, b.value ≤ r.result.value) := by
  induction rs generalizing b with
  | nil => cases h
  | cons r rs ih =>
    cases hb : best rs with
    | none =>
      have he := best_none hb
      subst rs
      simp [best] at h
      subst b
      simp
    | some g =>
      obtain ⟨⟨q, hq, eq⟩, least⟩ := ih hb
      simp [best, hb] at h
      subst b
      unfold cheaper
      split
      · next hle =>
        refine ⟨⟨r, by simp, rfl⟩, ?_⟩
        intro p hp
        rcases List.mem_cons.mp hp with hp | hp
        · subst p; exact Int.le_refl _
        · exact Int.le_trans hle (least p hp)
      · next hgt =>
        refine ⟨⟨q, List.mem_cons_of_mem _ hq, eq⟩, ?_⟩
        intro p hp
        rcases List.mem_cons.mp hp with hp | hp
        · subst p; omega
        · exact least p hp

/-- A row at time t represents the exact optimum among all segmentations
    with its given final source. At time zero the last source is immaterial. -/
structure RowOptimal (c : Costs) (sources : List Nat) (t : Nat) (r : Row) : Prop where
  available : r.source ∈ sources
  feasible : Feasible sources t r.result.plan
  last : t = 0 ∨ ending r.result.plan = some r.source
  value : r.result.value = cost c r.result.plan
  minimal : ∀ ys, Feasible sources t ys → (t = 0 ∨ ending ys = some r.source) →
    r.result.value ≤ cost c ys

structure Optimal (c : Costs) (sources : List Nat) (t : Nat) (b : Result) : Prop where
  feasible : Feasible sources t b.plan
  value : b.value = cost c b.plan
  minimal : ∀ ys, Feasible sources t ys → b.value ≤ cost c ys

structure TableCorrect (c : Costs) (sources : List Nat) (t : Nat) (rs : List Row) : Prop where
  sound : ∀ r ∈ rs, RowOptimal c sources t r
  complete : ∀ i ∈ sources, ∃ r ∈ rs, r.source = i

private theorem global_optimal {rs : List Row} {b : Result}
    (ht : TableCorrect c sources t rs) (hb : best rs = some b) :
    Optimal c sources t b := by
  obtain ⟨⟨r, hr, rfl⟩, least⟩ := best_spec hb
  have row := ht.sound r hr
  refine ⟨row.feasible, row.value, ?_⟩
  intro ys hy
  cases hy with
  | empty => exact row.minimal _ .empty (.inl rfl)
  | @start n zs i prev hi =>
    obtain ⟨p, hp, he⟩ := ht.complete i hi
    exact Int.le_trans (least p hp)
      ((ht.sound p hp).minimal _ (.start prev hi) (.inr (by rw [he]; rfl)))
  | @extend n zs i prev same =>
    obtain ⟨p, hp, he⟩ := ht.complete i (available_last prev same)
    exact Int.le_trans (least p hp)
      ((ht.sound p hp).minimal _ (.extend prev same) (.inr (by rw [he]; rfl)))

private theorem zero_optimal (c : Costs) (sources : List Nat) : Optimal c sources 0 zero := by
  refine ⟨.empty, rfl, ?_⟩
  intro ys hy
  cases hy
  exact Int.le_refl _

private theorem advance_fresh (c : Costs) (t : Nat) (b : Result) (r : Row) :
    (advance c t b r).result.value ≤
      b.value + c.setup r.source + c.delivery r.source t := by
  simp only [advance, cheaper]
  split
  · exact Int.le_refl _
  · split
    · exact Int.le_refl _
    · next h => exact Int.le_of_lt (Int.lt_of_not_ge h)

private theorem advance_cont (c : Costs) (b : Result) (r : Row) (ht : t ≠ 0) :
    (advance c t b r).result.value ≤ r.result.value + c.delivery r.source t := by
  simp only [advance, ht, ↓reduceIte, cheaper]
  split
  · next h => exact h
  · exact Int.le_refl _

private theorem advance_minimal {b : Result} {r : Row} (opt : Optimal c sources t b)
    (row : RowOptimal c sources t r) (h : Feasible sources (t+1) xs)
    (last : ending xs = some r.source) :
    (advance c t b r).result.value ≤ cost c xs := by
  cases h with
  | start prev _ =>
    simp only [ending, Option.some.injEq] at last
    rw [cost, plan_length prev, last]
    exact Int.le_trans (advance_fresh _ _ _ _)
      (Int.add_le_add_right (Int.add_le_add_right (opt.minimal _ prev) _) _)
  | extend prev same =>
    have hpos : t ≠ 0 := by
      intro hz
      subst t
      cases prev
      cases same
    simp only [ending, Option.some.injEq] at last
    rw [cost, plan_length prev, last]
    exact Int.le_trans (advance_cont _ _ _ hpos)
      (Int.add_le_add_right (row.minimal _ prev (.inr (same.trans (congrArg some last)))) _)

private theorem advance_correct {b : Result} {r : Row} (opt : Optimal c sources t b)
    (row : RowOptimal c sources t r) :
    RowOptimal c sources (t+1) (advance c t b r) := by
  have fresh := Feasible.start opt.feasible row.available
  have witness :
      Feasible sources (t+1) (advance c t b r).result.plan ∧
      ending (advance c t b r).result.plan = some r.source ∧
      (advance c t b r).result.value = cost c (advance c t b r).result.plan := by
    simp only [advance, cheaper]
    split
    · exact ⟨fresh, rfl, by rw [cost, plan_length opt.feasible, opt.value]⟩
    · next ht =>
      split
      · exact ⟨fresh, rfl, by rw [cost, plan_length opt.feasible, opt.value]⟩
      · exact ⟨.extend row.feasible (row.last.resolve_left ht), rfl,
                by rw [cost, plan_length row.feasible, row.value]⟩
  refine ⟨row.available, witness.1, .inr witness.2.1, witness.2.2, ?_⟩
  intro ys hy last
  exact advance_minimal opt row hy (last.resolve_left (Nat.succ_ne_zero _))

/-- Each table contains a minimizing witness for every available final source.
    No ordering, distinctness, sign or nonemptiness restriction is imposed. -/
theorem table_correct (c : Costs) (sources : List Nat) (t : Nat) :
    TableCorrect c sources t (table c sources t) := by
  induction t with
  | zero =>
    constructor
    · intro r hr
      obtain ⟨i, hi, rfl⟩ := List.mem_map.mp hr
      exact ⟨hi, .empty, .inl rfl, rfl, fun ys hy _ => (zero_optimal c sources).minimal ys hy⟩
    · intro i hi
      exact ⟨⟨i, zero⟩, List.mem_map.mpr ⟨i, hi, rfl⟩, rfl⟩
  | succ t ih =>
    rw [table]
    cases h : best (table c sources t) with
    | none =>
      have empty := best_none h
      constructor
      · intro r hr
        cases hr
      · intro i hi
        obtain ⟨r, hr, _⟩ := ih.complete i hi
        rw [empty] at hr
        cases hr
    | some b =>
      have opt := global_optimal ih h
      constructor
      · intro r hr
        obtain ⟨q, hq, rfl⟩ := List.mem_map.mp hr
        exact advance_correct opt (ih.sound q hq)
      · intro i hi
        obtain ⟨r, hr, he⟩ := ih.complete i hi
        exact ⟨advance c t b r, List.mem_map.mpr ⟨r, hr, rfl⟩, he⟩

/-- A successful run returns a feasible schedule, its exact evaluated
    cost, and a value no greater than the cost of any legal partition. -/
theorem solve_optimal {b : Result} (h : solve c sources t = some b) :
    Optimal c sources t b := by
  by_cases ht : t = 0
  · subst t
    simp [solve] at h
    subst b
    exact zero_optimal c sources
  · simp only [solve, ht, ↓reduceIte] at h
    exact global_optimal (table_correct c sources t) h

/-- Every feasible segmentation yields a successful run, including an
    empty horizon with no available sources. -/
theorem solve_complete (c : Costs) (h : Feasible sources t xs) :
    ∃ b, solve c sources t = some b ∧ Optimal c sources t b := by
  cases hs : solve c sources t with
  | some b => exact ⟨b, rfl, solve_optimal hs⟩
  | none =>
    by_cases ht : t = 0
    · simp [solve, ht] at hs
    simp only [solve, ht, ↓reduceIte] at hs
    have empty := best_none hs
    have no_source (j : Nat) (hj : j ∈ sources) : False := by
      obtain ⟨r, hr, _⟩ := (table_correct c sources t).complete j hj
      rw [empty] at hr
      cases hr
    cases h with
    | empty => exact False.elim (ht rfl)
    | start _ present => exact False.elim (no_source _ present)
    | extend prev same => exact False.elim (no_source _ (available_last prev same))

theorem solve_none_iff :
    solve c sources t = none ↔ ¬ ∃ ys, Feasible sources t ys := by
  constructor
  · rintro hn ⟨ys, hy⟩
    obtain ⟨b, hb, _⟩ := solve_complete c hy
    rw [hn] at hb
    cases hb
  · intro no
    cases hs : solve c sources t with
    | none => rfl
    | some b => exact False.elim (no ⟨b.plan, (solve_optimal hs).feasible⟩)

/-- The numerical answer equals a given value exactly when that value is
    attained and is a lower bound on every feasible plan. -/
theorem solve_value_iff (v : Int) :
    (solve c sources t).map Result.value = some v ↔
    (∃ ys, Feasible sources t ys ∧ cost c ys = v) ∧
    ∀ ys, Feasible sources t ys → v ≤ cost c ys := by
  constructor
  · intro h
    cases hs : solve c sources t with
    | none => simp [hs] at h
    | some b =>
      simp [hs] at h
      subst v
      have opt := solve_optimal hs
      exact ⟨⟨b.plan, opt.feasible, opt.value.symm⟩, opt.minimal⟩
  · rintro ⟨⟨ys, hy, rfl⟩, least⟩
    obtain ⟨b, hb, opt⟩ := solve_complete c hy
    have hval : b.value = cost c ys := by
      refine Int.le_antisymm (opt.minimal ys hy) ?_
      rw [opt.value]
      exact least _ opt.feasible
    rw [hb]
    exact congrArg some hval

/-! ## Several inventory chains and mutual exclusion

A joint schedule has one feasible segmentation per chain. Sources use global
identifiers. In a compatible schedule, each quota bin contains at most one
used identifier, however many periods it supplies.
-/

def Action.source : Action → Nat
  | .start k | .extend k => k

structure Route where
  sources : List Nat
  periods : Nat
  prices : Costs

inductive Joint : List Route → List Plan → Int → Prop where
  | nil : Joint [] [] 0
  | cons {r : Route} {rs : List Route} {ys : Plan} {plans : List Plan} {v : Int}
      (feasible : Feasible r.sources r.periods ys) (tail : Joint rs plans v) :
      Joint (r :: rs) (ys :: plans) (cost r.prices ys + v)

def Uses (plans : List Plan) (k : Nat) : Prop :=
  ∃ ys ∈ plans, ∃ a ∈ ys, a.source = k

def Compatible (bin : Nat → Nat) (plans : List Plan) : Prop :=
  ∀ i k, Uses plans i → Uses plans k → bin i = bin k → i = k

def Avoids (plans : List Plan) (bans : List Nat) : Prop :=
  ∀ k ∈ bans, ¬Uses plans k

def allowed (sources bans : List Nat) : List Nat :=
  sources.filter (fun k => decide (k ∉ bans))

/-- A leaf discards the bin constraints and solves each chain separately. -/
def independent (bans : List Nat) : List Route → Option Int
  | [] => some 0
  | r :: rs =>
    match solve r.prices (allowed r.sources bans) r.periods, independent bans rs with
    | some h, some v => some (h.value + v)
    | _, _ => none

variable {bans : List Nat} {rs : List Route} {plans : List Plan} {v : Int}

private theorem restrict_feasible (h : Feasible sources t xs)
    (ok : ∀ a ∈ xs, a.source ∉ bans) : Feasible (allowed sources bans) t xs := by
  induction h with
  | empty => exact .empty
  | @start _ _ k _ hj ih =>
    refine .start (ih fun a ha => ok a (List.mem_cons_of_mem _ ha)) ?_
    exact List.mem_filter.mpr ⟨hj, decide_eq_true (ok (.start k) (by simp))⟩
  | extend _ same ih =>
    exact .extend (ih fun a ha => ok a (List.mem_cons_of_mem _ ha)) same

theorem independent_bound (joint : Joint rs plans v) (avoid : Avoids plans bans) :
    ∃ w, independent bans rs = some w ∧ w ≤ v := by
  induction joint with
  | nil => exact ⟨0, rfl, Int.le_refl _⟩
  | @cons r rest ys tail _ feasible _ ih =>
    have hf : Feasible (allowed r.sources bans) r.periods ys :=
      restrict_feasible feasible fun a ha ban =>
        avoid a.source ban ⟨ys, by simp, a, ha, rfl⟩
    have ht : Avoids tail bans := by
      rintro k hk ⟨zs, hz, a, ha, eq⟩
      exact avoid k hk ⟨zs, List.mem_cons_of_mem _ hz, a, ha, eq⟩
    obtain ⟨w, hw, hle⟩ := ih ht
    obtain ⟨b, hb, opt⟩ := solve_complete r.prices hf
    exact ⟨b.value + w, by simp [independent, hb, hw], Int.add_le_add (opt.minimal ys hf) hle⟩

/-! ## Replay of arbitrary conflict trees

A checked split certifies that its distinct sources occupy a common bin.
The search heuristic choosing that split is immaterial. A missing leaf
value is skipped when combining the lower bounds from the two children.
-/

inductive Tree (bin : Nat → Nat) where
  | leaf
  | split (i k : Nat) (distinct : i ≠ k) (same : bin i = bin k) (left right : Tree bin)

def combine : Option Int → Option Int → Option Int
  | none, b => b
  | a, none => a
  | some a, some b => some (min a b)

variable {bin : Nat → Nat}

def replay (routes : List Route) : Tree bin → List Nat → Option Int
  | .leaf, blocked => independent blocked routes
  | .split i k _ _ l r, blocked =>
    combine (replay routes l (i :: blocked)) (replay routes r (k :: blocked))

private theorem avoid_more (avoid : Avoids plans bans) (unused : ¬Uses plans j) :
    Avoids plans (j :: bans) := by
  intro k hk
  rcases List.mem_cons.mp hk with rfl | hk
  · exact unused
  · exact avoid k hk

/-- Each compatible joint schedule reaches at least one finite leaf with
    value bounded by its cost. The minimum over finite leaves inherits that bound. -/
theorem replay_bound (tree : Tree bin) (joint : Joint rs plans v)
    (ok : Compatible bin plans) (avoid : Avoids plans bans) :
    ∃ w, replay rs tree bans = some w ∧ w ≤ v := by
  induction tree generalizing bans with
  | leaf => exact independent_bound joint avoid
  | split i k distinct same l r left right =>
    rw [replay]
    by_cases used : Uses plans i
    · have unused : ¬Uses plans k := fun hk => distinct (ok i k used hk same)
      obtain ⟨w, hw, hle⟩ := right (avoid_more avoid unused)
      rw [hw]
      cases replay rs l (i :: bans) with
      | none => exact ⟨w, rfl, hle⟩
      | some x => exact ⟨min x w, rfl, by omega⟩
    · obtain ⟨w, hw, hle⟩ := left (avoid_more avoid used)
      rw [hw]
      cases replay rs r (k :: bans) with
      | none => exact ⟨w, rfl, hle⟩
      | some x => exact ⟨min w x, rfl, by omega⟩

/-- A finite root result bounds all quota-compatible segmentations. -/
theorem root_lower_bound {tree : Tree bin} {w : Int} (result : replay rs tree [] = some w)
    (joint : Joint rs plans v) (ok : Compatible bin plans) : w ≤ v := by
  obtain ⟨u, hu, hle⟩ := replay_bound tree joint ok (bans := []) (by simp [Avoids])
  rw [result] at hu
  cases hu
  exact hle

/-! ## Why intervals arise

The Monge condition below is on unit prices, before multiplying by demand.
Source identifiers need not run in chain order. A separate position map
orders the sources that are open. The selection rule takes the leftmost
source among minimizers, independently in each period.
-/

variable {price : Nat → Nat → Int} {pos pick : Nat → Nat} {n : Nat}

def Monge (price : Nat → Nat → Int) (pos : Nat → Nat) (sources : List Nat) (n : Nat) : Prop :=
  ∀ i ∈ sources, ∀ k ∈ sources, pos i < pos k →
    ∀ s u, s < u → u < n → price i s + price k u ≤ price i u + price k s

structure Leftmost (price : Nat → Nat → Int) (pos : Nat → Nat) (sources : List Nat)
    (n : Nat) (pick : Nat → Nat) : Prop where
  available : ∀ s, s < n → pick s ∈ sources
  cheapest : ∀ s, s < n → ∀ i ∈ sources, price (pick s) s ≤ price i s
  ties : ∀ s, s < n → ∀ i ∈ sources, price (pick s) s = price i s → pos (pick s) ≤ pos i

theorem leftmost_monotone (monge : Monge price pos sources n)
    (choice : Leftmost price pos sources n pick) {s u : Nat} (lt : s < u) (hu : u < n) :
    pos (pick s) ≤ pos (pick u) := by
  apply Nat.le_of_not_gt
  intro rev
  have hs := Nat.lt_trans lt hu
  have a := choice.available s hs
  have b := choice.available u hu
  have m := monge _ b _ a rev s u lt hu
  have x := choice.cheapest s hs _ b
  have y := choice.cheapest u hu _ a
  exact Nat.not_lt_of_ge (choice.ties s hs _ b (by omega)) rev

/-- Contiguity of all uses of any one source. -/
def Intervals (pick : Nat → Nat) (n : Nat) : Prop :=
  ∀ s t u, s ≤ t → t ≤ u → u < n → pick s = pick u → pick t = pick u

theorem leftmost_intervals (monge : Monge price pos sources n)
    (choice : Leftmost price pos sources n pick)
    (unique : ∀ i ∈ sources, ∀ k ∈ sources, pos i = pos k → i = k) : Intervals pick n := by
  intro s t u st tu hu eq
  rcases Nat.eq_or_lt_of_le st with rfl | lt
  · exact eq
  rcases Nat.eq_or_lt_of_le tu with rfl | lt'
  · rfl
  have ht := Nat.lt_trans lt' hu
  have a := leftmost_monotone monge choice lt ht
  have b := leftmost_monotone monge choice lt' hu
  rw [eq] at a
  exact unique _ (choice.available t ht) _ (choice.available u hu) (Nat.le_antisymm b a)

/-- Represent an assignment by its maximal constant intervals. -/
def segment (pick : Nat → Nat) : Nat → Plan
  | 0 => []
  | t+1 =>
    let xs := segment pick t
    if ending xs = some (pick t) then .extend (pick t) :: xs else .start (pick t) :: xs

/-- An assignment pays setup once per distinct source, even for disjoint uses. -/
def assignmentCost (c : Costs) (pick : Nat → Nat) : Nat → Int
  | 0 => 0
  | t+1 =>
    assignmentCost c pick t +
      (if pick t ∈ (List.range t).map pick then 0 else c.setup (pick t)) + c.delivery (pick t) t

private theorem segment_last (pick : Nat → Nat) (t : Nat) :
    ending (segment pick (t+1)) = some (pick t) := by
  rw [segment]
  split <;> rfl

private theorem previous_iff (contig : Intervals pick n) (ht : t < n) :
    ending (segment pick t) = some (pick t) ↔ pick t ∈ (List.range t).map pick := by
  cases t with
  | zero => simp [segment, ending]
  | succ t =>
    rw [segment_last, Option.some.injEq, List.mem_map]
    constructor
    · exact fun h => ⟨t, List.mem_range.mpr (Nat.lt_succ_self _), h⟩
    · rintro ⟨s, hs, eq⟩
      exact contig s t (t+1) (Nat.le_of_lt_succ (List.mem_range.mp hs)) (by omega) ht eq

/-- For a contiguous assignment, the interval representation preserves the
    original once-per-source setup bill. -/
theorem segment_correct (c : Costs) (available : ∀ s, s < n → pick s ∈ sources)
    (contig : Intervals pick n) (ht : t ≤ n) :
    Feasible sources t (segment pick t) ∧ cost c (segment pick t) = assignmentCost c pick t := by
  induction t with
  | zero => exact ⟨.empty, rfl⟩
  | succ t ih =>
    have hlt : t < n := ht
    obtain ⟨prev, val⟩ := ih (Nat.le_of_lt hlt)
    rw [segment, assignmentCost]
    by_cases same : ending (segment pick t) = some (pick t)
    · have paid := (previous_iff contig hlt).mp same
      simp only [same, paid, ↓reduceIte]
      exact ⟨.extend prev same, by rw [cost, plan_length prev, val, Int.add_zero]⟩
    · have unpaid := mt (previous_iff contig hlt).mpr same
      simp only [same, unpaid, ↓reduceIte]
      exact ⟨.start prev (available t hlt), by rw [cost, plan_length prev, val]⟩

/-- Compare the executable DP with any leftmost cheapest assignment on
    any subset of open sources. The setup charge on the right is incurred
    once per used source, independently of how many periods it supplies. -/
theorem solve_monge_bound (c : Costs) {opened : List Nat}
    (allowedOpen : ∀ i ∈ opened, i ∈ sources)
    (monge : Monge price pos opened n) (choice : Leftmost price pos opened n pick)
    (unique : ∀ i ∈ opened, ∀ k ∈ opened, pos i = pos k → i = k) :
    ∃ b, solve c sources n = some b ∧ b.value ≤ assignmentCost c pick n := by
  have avail := fun s hs => allowedOpen _ (choice.available s hs)
  obtain ⟨h, hc⟩ := segment_correct c avail (leftmost_intervals monge choice unique) (Nat.le_refl n)
  obtain ⟨b, hb, opt⟩ := solve_complete c h
  exact ⟨b, hb, by rw [← hc]; exact opt.minimal _ h⟩

/-!
Scope: the network extraction, the derivation of Monge unit prices from
line distances, the conversion of capacitated flows to cheapest assignments,
and objective scaling are separate modeling obligations. The cyclic network
rule and the concrete Python implementation are outside these theorems.
-/

end OptimizeProofs.Inventory

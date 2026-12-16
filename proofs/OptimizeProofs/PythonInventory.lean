import OptimizeProofs.Inventory

/-!
Operational model of the inventory path relaxation in
`tools/rsi/advance/stockbound.py`. Inputs are already scaled routes with
distinct source identifiers and one period per original source. Filtering
removes blocked sources, never periods. We model a run within its work budget.

A Python dictionary is represented by its lookup function. A round inserts
each available source once, and the minimum reads the resulting values in
route order. A tuple is (exact cost, source bit mask). The original min-cost algorithm agrees on value and feasibility. The
list version below additionally preserves the exact ordered source choices.
-/
namespace OptimizeProofs.PythonInventory

open Inventory
set_option autoImplicit false

abbrev Pair := Int × Nat
abbrev Dict := Nat → Option Pair

structure Frame where
  prev : Dict
  best : Option Pair

def empty : Frame := ⟨fun _ => none, some (0, 0)⟩

def lexMin (a b : Pair) : Pair :=
  if a.1 < b.1 ∨ (a.1 = b.1 ∧ a.2 ≤ b.2) then a else b

def minimum : List Pair → Option Pair
  | [] => none
  | a :: xs => some (lexMin a ((minimum xs).getD a))

def entry (c : Costs) (t : Nat) (prev : Dict) (b : Pair) (j : Nat) : Pair :=
  let fresh := (b.1 + c.setup j, b.2 ||| (1 <<< j))
  let pick := lexMin fresh ((prev j).getD fresh)
  (pick.1 + c.delivery j t, pick.2)

def step (c : Costs) (sources : List Nat) (t : Nat) (s : Frame) : Frame :=
  match s.best with
  | none => ⟨fun _ => none, none⟩
  | some b =>
    let next := entry c t s.prev b
    ⟨fun j => if j ∈ sources then some (next j) else none,
     minimum (sources.map next)⟩

def state (c : Costs) (sources : List Nat) : Nat → Frame
  | 0 => empty
  | t + 1 => step c sources t (state c sources t)

def run (c : Costs) (sources : List Nat) (t : Nat) := (state c sources t).best

private theorem lex_value (a b : Pair) : (lexMin a b).1 = min a.1 b.1 := by
  unfold lexMin
  split <;> omega

private theorem min_match (rs : List Row) (f : Nat → Pair)
    (matchRows : ∀ r ∈ rs, (f r.source).1 = r.result.value) :
    (minimum (rs.map (fun r => f r.source))).map Prod.fst =
      (best rs).map Result.value := by
  induction rs with
  | nil => rfl
  | cons r rs ih =>
    specialize ih (fun p hp => matchRows p (List.mem_cons_of_mem r hp))
    have h := matchRows r List.mem_cons_self
    rw [List.map_cons, minimum, best]
    cases hm : minimum (rs.map (fun q => f q.source)) <;>
      cases hb : best rs <;> simp [hm, hb, lex_value, h] at ih ⊢
    unfold cheaper
    split <;> omega

private theorem table_sources (c : Costs) (sources : List Nat) (t : Nat) :
    (table c sources t).map Row.source = sources := by
  induction t with
  | zero => simp [table, Function.comp_def]
  | succ t ih =>
    rw [table]
    cases he : best (table c sources t) with
    | none =>
      have h : table c sources t = [] := by
        cases ht : table c sources t with
        | nil => rfl
        | cons r rs => cases hb : best rs <;> simp [ht, best, hb] at he
      exact h ▸ ih
    | some b =>
      rw [List.map_map]
      exact ih

private theorem entry_match (c : Costs) (t : Nat) (prev : Dict) (b : Pair) (u : Result)
    (r : Row) (same : b.1 = u.value)
    (lookup : (prev r.source).map Prod.fst = if t = 0 then none else some r.result.value) :
    (entry c t prev b r.source).1 = (advance c t u r).result.value := by
  simp only [entry, lex_value, advance, same]
  by_cases ht : t = 0
  · simp [ht] at lookup
    simp [ht, lookup]
  · simp only [ht, ↓reduceIte] at lookup
    obtain ⟨p, hp, hval⟩ := Option.map_eq_some_iff.mp lookup
    simp only [ht, hp, ↓reduceIte, Option.getD_some, hval, cheaper]
    split <;> simp only <;> omega

structure Aligned (c : Costs) (sources : List Nat) (t : Nat) (s : Frame) : Prop where
  rows : ∀ r ∈ table c sources t,
    (s.prev r.source).map Prod.fst = if t = 0 then none else some r.result.value
  global : s.best.map Prod.fst = (best (table c sources t)).map Result.value

theorem state_aligned (c : Costs) (sources : List Nat) (nonempty : sources ≠ []) (t : Nat) :
    Aligned c sources t (state c sources t) := by
  induction t with
  | zero =>
    constructor
    · intro _ _; rfl
    · cases sources with
      | nil => contradiction
      | cons j js =>
        have h : best (table c (j :: js) 0) = some zero := by
          clear nonempty
          induction js generalizing j with
          | nil => rfl
          | cons k ks ih =>
            change (match best (table c (k :: ks) 0) with
              | none => some zero
              | some b => some (cheaper zero b)) = some zero
            rw [ih]; rfl
        rw [h]; rfl
  | succ t ih =>
    have hg : ∃ b, best (table c sources t) = some b := by
      have hk := table_sources c sources t
      cases eq : table c sources t with
      | nil => exact False.elim (nonempty (by simpa [eq] using hk.symm))
      | cons r rs => cases e : best rs <;> simp [best, e]
    obtain ⟨u, hu⟩ := hg
    obtain ⟨b, hb, hval⟩ := Option.map_eq_some_iff.mp (ih.global.trans (by rw [hu]; rfl))
    let f := entry c t (state c sources t).prev b
    have he : ∀ r ∈ table c sources t, (f r.source).1 = (advance c t u r).result.value :=
      fun r hr => entry_match c t _ _ _ r hval (ih.rows r hr)
    rw [state]
    constructor
    · intro q hq
      rw [table, hu] at hq
      obtain ⟨r, hr, rfl⟩ := List.mem_map.mp hq
      have mem := (table_correct c sources t).sound r hr |>.available
      simp only [step, hb, advance, mem, ↓reduceIte, Option.map_some, Nat.succ_ne_zero]
      exact congrArg some (he r hr)
    · simp only [step, hb, table, hu]
      have hm : ((table c sources t).map (advance c t u)).map (fun r => f r.source) =
          sources.map f := by
        apply Eq.trans _ (congrArg (List.map f) (table_sources c sources t))
        rw [List.map_map, List.map_map]
        rfl
      rw [← hm]
      apply min_match
      intro q hq
      obtain ⟨r, hr, rfl⟩ := List.mem_map.mp hq
      exact he r hr

theorem run_value_eq (c : Costs) (sources : List Nat) (t : Nat) :
    (run c sources t).map Prod.fst = (solve c sources t).map Result.value := by
  cases t with
  | zero => rfl
  | succ t =>
    by_cases h : sources = []
    · subst sources
      have rows : table c [] (t+1) = [] :=
        List.map_eq_nil_iff.mp (table_sources c [] (t+1))
      have dead : run c [] (t+1) = none := by
        clear rows
        induction t with
        | zero => rfl
        | succ t ih =>
          unfold run at *
          rw [state, step, ih]
      simp [dead, solve, rows, best]
    · exact (state_aligned c sources h (t+1)).global

private theorem minimum_mem {xs : List Pair} {p : Pair} (h : minimum xs = some p) : p ∈ xs := by
  induction xs generalizing p with
  | nil => contradiction
  | cons a xs ih =>
    rw [minimum, Option.some.injEq] at h
    subst p
    cases eq : minimum xs with
    | none => simp [lexMin]
    | some b =>
      have hb := ih eq
      simp only [Option.getD_some, lexMin]
      split <;> simp [hb]

def MaskOf (xs : Plan) (mask : Nat) : Prop :=
  ∀ k, mask.testBit k = true ↔ ∃ a ∈ xs, a.source = k

private theorem mask_start {xs : Plan} {m : Nat} (h : MaskOf xs m) (j : Nat) :
    MaskOf (.start j :: xs) (m ||| (1 <<< j)) := by
  intro k
  simp [Nat.testBit_or, Nat.shiftLeft_eq, Nat.testBit_two_pow, h k, Action.source, or_comm]

private theorem mask_extend {xs : Plan} {m : Nat} {j : Nat}
    (h : MaskOf xs m) (same : ending xs = some j) : MaskOf (.extend j :: xs) m := by
  intro k
  rw [h]
  constructor
  · rintro ⟨a, ha, e⟩
    exact ⟨a, List.mem_cons_of_mem _ ha, e⟩
  · rintro ⟨a, ha, e⟩
    rcases List.mem_cons.mp ha with rfl | hs
    · cases xs with
      | nil => contradiction
      | cons b xs =>
        refine ⟨b, List.mem_cons_self, ?_⟩
        cases b <;> simp [ending] at same <;> exact same.trans e
    · exact ⟨a, hs, e⟩

def Witness (c : Costs) (sources : List Nat) (t : Nat) (p : Pair) (j : Option Nat) :=
  ∃ xs, Feasible sources t xs ∧ p.1 = cost c xs ∧ MaskOf xs p.2 ∧
    (∀ k, j = some k → ending xs = some k)

private theorem length_eq {sources : List Nat} {t : Nat} {xs : Plan}
    (h : Feasible sources t xs) : xs.length = t := by
  induction h with
  | empty => rfl
  | start _ _ ih | extend _ _ ih => simp [ih]

structure Realized (c : Costs) (sources : List Nat) (t : Nat) (s : Frame) : Prop where
  entries : ∀ j p, s.prev j = some p → Witness c sources t p (some j)
  best : ∀ p, s.best = some p → Witness c sources t p none

private theorem entry_witness {c : Costs} {sources : List Nat} {t : Nat} {s : Frame}
    {b : Pair} {j : Nat} (ok : Realized c sources t s) (hb : s.best = some b)
    (hj : j ∈ sources) : Witness c sources (t+1) (entry c t s.prev b j) (some j) := by
  obtain ⟨xs, hx, hv, hm, _⟩ := ok.best b hb
  have fresh : Witness c sources (t+1)
      (b.1 + c.setup j + c.delivery j t, b.2 ||| (1 <<< j)) (some j) := by
    refine ⟨.start j :: xs, .start hx hj, ?_, mask_start hm j, fun k h => h⟩
    simp [cost, length_eq hx, hv]
  simp only [entry, lexMin]
  split
  · exact fresh
  · cases eq : s.prev j with
    | none => exact fresh
    | some p =>
      obtain ⟨ys, hy, hv', hm', last⟩ := ok.entries j p eq
      have he := last j rfl
      refine ⟨.extend j :: ys, .extend hy he, ?_, mask_extend hm' he, fun k h => h⟩
      simp [cost, length_eq hy, hv']

theorem state_realized (c : Costs) (sources : List Nat) (t : Nat) :
    Realized c sources t (state c sources t) := by
  induction t with
  | zero =>
    constructor
    · intro _ _ h
      contradiction
    · rintro _ h
      cases h
      refine ⟨[], .empty, rfl, fun k => ?_, by simp⟩
      simp
  | succ t ih =>
    rw [state]
    cases hb : (state c sources t).best with
    | none =>
      constructor <;> simp [step, hb]
    | some b =>
      constructor
      · intro j p eq
        simp only [step, hb] at eq
        split at eq
        · cases eq
          exact entry_witness ih hb (by assumption)
        · contradiction
      · intro p eq
        simp only [step, hb] at eq
        obtain ⟨j, hj, rfl⟩ := List.mem_map.mp (minimum_mem eq)
        obtain ⟨xs, hx, hv, hm, _⟩ := entry_witness ih hb hj
        exact ⟨xs, hx, hv, hm, by simp⟩

/-- The returned mask describes an actual optimum, including in a cost tie. -/
theorem run_witness {c : Costs} {sources : List Nat} {t : Nat} {p : Pair}
    (found : run c sources t = some p) :
    ∃ xs, Optimal c sources t ⟨p.1, xs⟩ ∧ MaskOf xs p.2 := by
  obtain ⟨xs, hf, hv, hm, _⟩ := (state_realized c sources t).best p found
  have eq := run_value_eq c sources t
  rw [found] at eq
  exact ⟨xs, ⟨hf, hv, ((solve_value_iff p.1).mp eq.symm).2⟩, hm⟩

/-- The exact integer bit test used when appending identifiers to picks. -/
def picks (sources : List Nat) (mask : Nat) : List Nat :=
  sources.filter fun j => mask &&& (1 <<< j) != 0

theorem bit_iff (mask k : Nat) : mask &&& (1 <<< k) ≠ 0 ↔ mask.testBit k = true := by
  constructor
  · intro nz
    cases eq : mask.testBit k with
    | true => rfl
    | false =>
      exact False.elim (nz (by
        apply Nat.eq_of_testBit_eq
        intro j
        by_cases h : k = j
        · subst j
          simp [Nat.testBit_and, eq]
        · simp [Nat.testBit_and, Nat.shiftLeft_eq, h]))
  · intro h z
    have hz := congrArg (fun m : Nat => m.testBit k) z
    simp [Nat.testBit_and, Nat.shiftLeft_eq, h] at hz

def loop (blocked : List Nat) : List Route → Int → List Nat → Option Int × List Nat
  | [], total, chosen => (some total, chosen)
  | r :: routes, total, chosen =>
    match run r.prices (allowed r.sources blocked) r.periods with
    | none => (none, [])
    | some (v, m) => loop blocked routes (total + v) (chosen ++ picks r.sources m)

def relaxation (routes : List Route) (blocked : List Nat) := loop blocked routes 0 []

private theorem loop_value (blocked : List Nat) (routes : List Route) (total : Int)
    (chosen : List Nat) :
    (loop blocked routes total chosen).1 = (independent blocked routes).map (total + ·) := by
  induction routes generalizing total chosen with
  | nil => simp [loop, independent]
  | cons r routes ih =>
    have same := run_value_eq r.prices (allowed r.sources blocked) r.periods
    rw [loop, independent]
    cases hp : run r.prices (allowed r.sources blocked) r.periods <;>
      cases hs : solve r.prices (allowed r.sources blocked) r.periods <;>
      cases hi : independent blocked routes <;> simp [hp, hs] at same ⊢
    all_goals simp [ih, hi, same, Int.add_assoc]

theorem relaxation_value_eq (routes : List Route) (blocked : List Nat) :
    (relaxation routes blocked).1 = independent blocked routes := by
  simpa [relaxation] using loop_value blocked routes 0 []

private theorem allowed_sound {sources blocked : List Nat} {t : Nat} {xs : Plan}
    (h : Feasible (allowed sources blocked) t xs) :
    Feasible sources t xs ∧ ∀ a ∈ xs, a.source ∈ sources ∧ a.source ∉ blocked := by
  induction h with
  | empty => exact ⟨.empty, by simp⟩
  | start _ mem ih =>
    obtain ⟨available, ok⟩ := List.mem_filter.mp mem
    refine ⟨.start ih.1 available, ?_⟩
    intro a ha
    rcases List.mem_cons.mp ha with rfl | h
    · exact ⟨available, of_decide_eq_true ok⟩
    · exact ih.2 a h
  | @extend _ xs j _ same ih =>
    refine ⟨.extend ih.1 same, ?_⟩
    intro a ha
    rcases List.mem_cons.mp ha with rfl | h
    · cases xs with
      | nil => contradiction
      | cons x xs =>
        have he : x.source = j := by cases x <;> exact Option.some.inj same
        have used := ih.2 x List.mem_cons_self
        rw [he] at used
        exact used
    · exact ih.2 a h

private theorem picks_iff {sources : List Nat} {xs : Plan} {m : Nat}
    (h : MaskOf xs m) (available : ∀ a ∈ xs, a.source ∈ sources) (k : Nat) :
    k ∈ picks sources m ↔ ∃ a ∈ xs, a.source = k := by
  simp only [picks, List.mem_filter, bne_iff_ne, bit_iff, h k]
  constructor
  · exact And.right
  · rintro ⟨a, ha, rfl⟩
    exact ⟨available a ha, a, ha, rfl⟩

private theorem uses_cons (xs : Plan) (plans : List Plan) (k : Nat) :
    Uses (xs :: plans) k ↔ (∃ a ∈ xs, a.source = k) ∨ Uses plans k := by
  simp [Uses]

private theorem loop_witness (routes : List Route) (blocked : List Nat) (total : Int)
    (chosen : List Nat) {v : Int} {out : List Nat}
    (h : loop blocked routes total chosen = (some v, out)) :
    ∃ plans, Joint routes plans (v - total) ∧ Avoids plans blocked ∧
      ∀ k, k ∈ out ↔ k ∈ chosen ∨ Uses plans k := by
  induction routes generalizing total chosen with
  | nil =>
    simp [loop] at h
    obtain ⟨rfl, rfl⟩ := h
    exact ⟨[], by rw [Int.sub_self]; exact .nil, by simp [Avoids, Uses], by simp [Uses]⟩
  | cons r routes ih =>
    rw [loop] at h
    cases eq : run r.prices (allowed r.sources blocked) r.periods with
    | none => simp [eq] at h
    | some p =>
      rw [eq] at h
      obtain ⟨plans, joint, avoid, seen⟩ := ih _ _ h
      obtain ⟨xs, opt, mask⟩ := run_witness eq
      obtain ⟨feas, used⟩ := allowed_sound opt.feasible
      have val : p.1 = cost r.prices xs := opt.value
      refine ⟨xs :: plans, ?_, ?_, ?_⟩
      · rw [show v - total = cost r.prices xs + (v - (total + p.1)) by omega]
        exact .cons feas joint
      · intro k hk use
        rcases (uses_cons xs plans k).mp use with ⟨a, ha, rfl⟩ | pre
        · exact (used a ha).2 hk
        · exact avoid k hk pre
      · intro k
        rw [seen, List.mem_append, picks_iff mask (fun a ha => (used a ha).1), uses_cons, or_assoc]

/-- Output identifiers are exactly the support of a jointly attainable
    minimum ignoring bin constraints. No blocked source can occur. -/
theorem relaxation_witness {routes : List Route} {blocked : List Nat}
    {v : Int} {out : List Nat} (h : relaxation routes blocked = (some v, out)) :
    ∃ plans, Joint routes plans v ∧ Avoids plans blocked ∧ ∀ k, k ∈ out ↔ Uses plans k := by
  simpa using loop_witness routes blocked 0 [] h

/-! ## Iterative conflict-tree replay after structural decoding

The production stack pops the right child first. Tree constructors already
carry distinctness and equal-bin checks. The remaining guards cover known
identifiers, four decimal digits for canonical natural indices, no reuse of
blocked identifiers, depth, node count, and the work charged by `_budget()`.
The verification call has no wall-clock deadline.
-/

variable {bin : Nat → Nat}
abbrev Stack (bin : Nat → Nat) := List (Tree bin × List Nat)

/-- Every attempted route is charged before the first empty table stops
    processing that leaf. Blocked sources still count in the original size. -/
def charge (blocked : List Nat) : List Route → Nat
  | [] => 0
  | r :: rs => r.sources.length ^ 2 +
      if (run r.prices (allowed r.sources blocked) r.periods).isSome then charge blocked rs else 0

def legal (ids blocked : List Nat) (a b : Nat) : Bool :=
  decide (a < 10000 ∧ b < 10000 ∧ a ∈ ids ∧ b ∈ ids ∧
    a ∉ blocked ∧ b ∉ blocked ∧ blocked.length < 36)

def stackLoop (rs : List Route) (ids : List Nat) :
    Nat → Nat → Stack bin → List Int → Option Int
  | _, _, [], values => values.min?
  | 0, _, _ :: _, _ => none
  | n+1, w, (.leaf, blocked) :: more, values =>
    let debit := charge blocked rs
    if w < debit then none
    else
      let value := (relaxation rs blocked).1
      stackLoop rs ids n (w - debit) more (value.toList ++ values)
  | n+1, w, (.split a b _ _ l r, blocked) :: more, values =>
    if legal ids blocked a b then
      stackLoop rs ids n w ((r, b :: blocked) :: (l, a :: blocked) :: more) values
    else none

def replayStack (rs : List Route) (ids : List Nat) (tree : Tree bin) : Option Int :=
  stackLoop rs ids 1001 6000000 [(tree, [])] []

/-- Resource and validation specifications calculated structurally. -/
def nodes : Tree bin → Nat
  | .leaf => 1
  | .split _ _ _ _ l r => nodes l + nodes r + 1

def work (rs : List Route) : Tree bin → List Nat → Nat
  | .leaf, blocked => charge blocked rs
  | .split a b _ _ l r, blocked => work rs l (a :: blocked) + work rs r (b :: blocked)

def valid (ids : List Nat) : Tree bin → List Nat → Bool
  | .leaf, _ => true
  | .split a b _ _ l r, blocked =>
    legal ids blocked a b && valid ids l (a :: blocked) && valid ids r (b :: blocked)

def visits : Stack bin → Nat
  | [] => 0
  | (tree, _) :: more => nodes tree + visits more

def budget (rs : List Route) : Stack bin → Nat
  | [] => 0
  | (tree, blocked) :: more => work rs tree blocked + budget rs more

def checked (ids : List Nat) : Stack bin → Bool
  | [] => true
  | (tree, blocked) :: more => valid ids tree blocked && checked ids more

def pending (rs : List Route) : Stack bin → Option Int
  | [] => none
  | (tree, blocked) :: more => combine (replay rs tree blocked) (pending rs more)

private theorem combine_right (x : Option Int) : combine x none = x := by
  cases x <;> rfl

private theorem combine_assoc (x y z : Option Int) :
    combine x (combine y z) = combine (combine x y) z := by
  cases x <;> cases y <;> cases z <;> simp [combine] <;> omega

private theorem combine_comm (x y : Option Int) : combine x y = combine y x := by
  cases x <;> cases y <;> simp [combine] <;> omega

private theorem values_min (x : Option Int) (vs : List Int) :
    (x.toList ++ vs).min? = combine x vs.min? := by
  cases x with
  | none => simp [combine]
  | some v =>
    simp only [Option.toList_some, List.singleton_append, List.min?_cons]
    cases vs.min? <;> rfl

theorem stackLoop_eq (rs : List Route) (ids : List Nat) (n w : Nat)
    (stk : Stack bin) (values : List Int) :
    stackLoop rs ids n w stk values =
      if checked ids stk ∧ visits stk ≤ n ∧ budget rs stk ≤ w then
        combine (pending rs stk) values.min?
      else none := by
  induction n generalizing w stk values with
  | zero =>
    cases stk with
    | nil => simp [stackLoop, checked, visits, budget, pending, combine]
    | cons p more =>
      obtain ⟨tree, blocked⟩ := p
      cases tree <;> simp [stackLoop, visits, nodes]
  | succ n ih =>
    cases stk with
    | nil => simp [stackLoop, checked, visits, budget, pending, combine]
    | cons p more =>
      obtain ⟨tree, blocked⟩ := p
      cases tree with
      | leaf =>
        simp only [stackLoop, checked, valid, Bool.true_and, visits, nodes, budget, work,
          pending, replay, relaxation_value_eq, ih, values_min]
        split
        · split <;> first | rfl | omega
        · rw [combine_assoc, combine_comm (pending rs more)]
          split <;> split <;> first | rfl | grind
      | split a b h1 h2 l r =>
        simp only [stackLoop, checked, valid, Bool.and_eq_true, visits, nodes, budget, work,
          pending, replay, ih]
        rw [combine_assoc (replay rs r _), combine_comm (replay rs r _)]
        split
        · split <;> split <;> first | rfl | grind
        · split <;> first | rfl | grind

theorem replayStack_eq (rs : List Route) (ids : List Nat) (tree : Tree bin) :
    replayStack rs ids tree =
      if valid ids tree [] ∧ nodes tree ≤ 1001 ∧ work rs tree [] ≤ 6000000 then
        replay rs tree []
      else none := by
  simp [replayStack, stackLoop_eq, checked, visits, budget, pending, combine_right]

/-- A finite result from the stack is bounded by every quota-compatible
    segmentation, directly transferring the abstract correctness theorem. -/
theorem replayStack_sound {rs : List Route} {tree : Tree bin} {ids : List Nat}
    {plans : List Plan} {v w : Int} (result : replayStack rs ids tree = some w)
    (joint : Joint rs plans v) (ok : Compatible bin plans) : w ≤ v := by
  rw [replayStack_eq] at result
  split at result
  · exact root_lower_bound result joint ok
  · contradiction

/-- On tied costs, numerical equivalence does not imply identical selected
    sources. The first source has index 1, while the smaller mask uses 0. -/
theorem tied_sources_differ :
    let c : Costs := ⟨fun _ => 0, fun _ _ => 0⟩
    run c [1, 0] 2 = some (0, 1) ∧
    (solve c [1, 0] 2).map (fun b => b.plan.map Action.source) = some [1, 1] := by
  exact ⟨rfl, rfl⟩


/-! ## Exact agreement with an explicit-plan, mask-aware reference

Keep the full schedule on each row, as in Inventory. Compute its mask by
walking the list of starts, and break ties by this mask after adding the
current delivery. The dictionary implementation takes its minimum before
adding delivery and stores no schedule. The next theorem compares both
components of their answers, including tied optima and empty tables.
-/

def starts : Plan → Nat
  | [] => 0
  | .start j :: xs => starts xs ||| (1 <<< j)
  | .extend _ :: xs => starts xs

def packed (result : Result) : Pair := (result.value, starts result.plan)

def prefer (a b : Result) : Result :=
  if a.value = b.value then
    if starts a.plan ≤ starts b.plan then a else b
  else cheaper a b

def cheapest : List Row → Option Result
  | [] => none
  | r :: rs =>
    match cheapest rs with
    | none => some r.result
    | some b => some (prefer r.result b)

def nextRow (c : Costs) (t : Nat) (global : Result) (r : Row) : Row :=
  let i := r.source
  let fresh : Result := ⟨global.value + c.setup i + c.delivery i t, .start i :: global.plan⟩
  let cont : Result := ⟨r.result.value + c.delivery i t, .extend i :: r.result.plan⟩
  ⟨i, if t = 0 then fresh else prefer fresh cont⟩

def listBest (t : Nat) (rows : List Row) : Option Result :=
  if t = 0 then some zero else cheapest rows

def listTable (c : Costs) (sources : List Nat) : Nat → List Row
  | 0 => sources.map fun j => ⟨j, zero⟩
  | t+1 =>
    let rows := listTable c sources t
    rows.map (nextRow c t ((listBest t rows).getD zero))

def listSolve (c : Costs) (sources : List Nat) (t : Nat) :=
  listBest t (listTable c sources t)

private theorem prefer_eq (a b : Result) :
    packed (prefer a b) = lexMin (packed a) (packed b) := by
  simp only [prefer, cheaper, lexMin, packed]
  grind

private theorem cheapest_eq (rows : List Row) :
    (cheapest rows).map packed = minimum (rows.map fun r => packed r.result) := by
  induction rows with
  | nil => rfl
  | cons r rs ih =>
    rw [cheapest, List.map_cons, minimum, ← ih]
    cases cheapest rs with
    | none => simp [lexMin]
    | some b => exact congrArg some (prefer_eq _ _)

private theorem list_keys (c : Costs) (sources : List Nat) (t : Nat) :
    (listTable c sources t).map Row.source = sources := by
  induction t with
  | zero => simp [listTable, Function.comp_def]
  | succ t ih =>
    rw [listTable, List.map_map]
    exact ih

private theorem nextRow_eq (c : Costs) (t : Nat) (prev : Dict) (global : Result) (r : Row)
    (seen : prev r.source = if t = 0 then none else some (packed r.result)) :
    entry c t prev (packed global) r.source = packed (nextRow c t global r).result := by
  by_cases ht : t = 0
  · simp [entry, seen, nextRow, ht, packed, starts, lexMin]
  · simp only [entry, seen, nextRow, ht, ↓reduceIte, Option.getD_some, prefer_eq]
    simp only [packed, starts, lexMin]
    grind

structure ListInvariant (c : Costs) (sources : List Nat) (t : Nat) (s : Frame) : Prop where
  rows : ∀ r ∈ listTable c sources t,
    s.prev r.source = if t = 0 then none else some (packed r.result)
  global : s.best = (listSolve c sources t).map packed

private theorem cheapest_none {rows : List Row} (h : cheapest rows = none) : rows = [] := by
  cases rows with
  | nil => rfl
  | cons r rs => cases eq : cheapest rs <;> simp [cheapest, eq] at h

theorem list_invariant (c : Costs) (sources : List Nat) (t : Nat) :
    ListInvariant c sources t (state c sources t) := by
  induction t with
  | zero => exact ⟨fun _ _ => rfl, rfl⟩
  | succ t ih =>
    have hbest := ih.global
    cases hg : listSolve c sources t with
    | none =>
      rw [hg] at hbest
      have dead : listTable c sources t = [] := by
        unfold listSolve listBest at hg
        split at hg
        · contradiction
        · exact cheapest_none hg
      constructor
      · simp [listTable, dead]
      · simp [state, step, hbest, listSolve, listBest, listTable, dead, cheapest]
    | some u =>
      rw [hg, Option.map_some] at hbest
      let f := entry c t (state c sources t).prev (packed u)
      have same : ∀ r ∈ listTable c sources t, f r.source = packed (nextRow c t u r).result :=
        fun r hr => nextRow_eq c t _ _ _ (ih.rows r hr)
      change listBest t (listTable c sources t) = some u at hg
      constructor
      · intro q hq
        rw [listTable, hg] at hq
        obtain ⟨r, hr, rfl⟩ := List.mem_map.mp hq
        have mem := List.mem_map_of_mem (f := Row.source) hr
        rw [list_keys] at mem
        change (state c sources (t+1)).prev r.source = some (packed (nextRow c t u r).result)
        rw [state, step, hbest]
        simp only [mem, ↓reduceIte]
        exact congrArg some (same r hr)
      · unfold listSolve
        rw [state, step, hbest, listTable, hg]
        change minimum (sources.map f) =
          (cheapest ((listTable c sources t).map (nextRow c t u))).map packed
        rw [cheapest_eq, List.map_map]
        apply congrArg minimum
        apply Eq.trans (congrArg (List.map f) (list_keys c sources t).symm)
        rw [List.map_map]
        exact List.map_congr_left same

theorem run_eq_listSolve (c : Costs) (sources : List Nat) (t : Nat) :
    run c sources t = (listSolve c sources t).map packed :=
  (list_invariant c sources t).global


/-- A schedule-based specification of the entire multi-route result,
    including order of emitted identifiers and clearing on failure. -/
def listRelaxation (blocked : List Nat) : List Route → Option Int × List Nat
  | [] => (some 0, [])
  | r :: rs =>
    match listSolve r.prices (allowed r.sources blocked) r.periods, listRelaxation blocked rs with
    | some b, (some v, ids) => (some (b.value + v), picks r.sources (starts b.plan) ++ ids)
    | _, _ => (none, [])

private theorem loop_eq_list (routes : List Route) (blocked : List Nat)
    (total : Int) (chosen : List Nat) :
    loop blocked routes total chosen =
      match listRelaxation blocked routes with
      | (some v, ids) => (some (total + v), chosen ++ ids)
      | (none, _) => (none, []) := by
  induction routes generalizing total chosen with
  | nil => simp [loop, listRelaxation]
  | cons r routes ih =>
    rw [loop, run_eq_listSolve, listRelaxation]
    cases listSolve r.prices (allowed r.sources blocked) r.periods <;>
      cases hr : listRelaxation blocked routes with
      | mk u ids => cases u <;> simp [packed, ih, hr, Int.add_assoc]

theorem relaxation_eq_list (routes : List Route) (blocked : List Nat) :
    relaxation routes blocked = listRelaxation blocked routes := by
  rw [relaxation, loop_eq_list]
  cases routes with
  | nil => rfl
  | cons r rs =>
    rw [listRelaxation]
    cases listSolve r.prices (allowed r.sources blocked) r.periods <;>
      obtain ⟨_ | v, ids⟩ := listRelaxation blocked rs <;> simp

end OptimizeProofs.PythonInventory

import Std

/-!
Finite-domain minimization with a separable integer objective and an arbitrary
decidable constraint on complete assignments. Search threads an incumbent
through the children in input order. The root validates even a supplied hint.
-/
namespace OptimizeProofs.BoundedSearch

set_option autoImplicit false
variable {α : Type}

/-- An assignment chooses exactly one member of each domain, in order. -/
def Fits : List (List α) → List α → Prop
  | [], [] => True
  | d :: ds, x :: xs => x ∈ d ∧ Fits ds xs
  | _, _ => False

instance decideFits [DecidableEq α] (ds : List (List α)) (xs : List α) : Decidable (Fits ds xs) :=
  match ds, xs with
  | [], [] => isTrue trivial
  | [], _ :: _ | _ :: _, [] => isFalse id
  | d :: rest, x :: tail =>
    letI := decideFits rest tail
    inferInstanceAs (Decidable (x ∈ d ∧ Fits rest tail))

variable (w : Nat → α → Int) (accept : List α → Bool)

def costFrom : Nat → List α → Int
  | _, [] => 0
  | i, x :: xs => w i x + costFrom (i+1) xs

abbrev cost := costFrom w 0

theorem cost_append (pre xs : List α) (i : Nat) :
    costFrom w i (pre ++ xs) = costFrom w i pre + costFrom w (i + pre.length) xs := by
  induction pre generalizing i with
  | nil => simp [costFrom]
  | cons x tail ih =>
    simp only [List.cons_append, costFrom, ih, List.length_cons, Int.add_assoc]
    rw [show i + 1 + tail.length = i + (tail.length + 1) by omega]

/-- Empty domains have no completion, so a zero contribution is safe there. -/
def cheapest (f : α → Int) : List α → Int
  | [] => 0
  | x :: xs => if xs.isEmpty then f x else min (f x) (cheapest f xs)

theorem cheapest_le (f : α → Int) {d : List α} {x : α} (h : x ∈ d) :
    cheapest f d ≤ f x := by
  induction d with
  | nil => simp at h
  | cons a d ih =>
    rw [cheapest]
    rcases List.mem_cons.mp h with rfl | hx
    · split <;> omega
    · have hn : d.isEmpty = false := by cases d <;> simp_all
      simp only [hn, Bool.false_eq_true, ↓reduceIte]
      have := ih hx
      omega

def lower : Nat → List (List α) → Int
  | _, [] => 0
  | i, d :: ds => cheapest (w i) d + lower (i+1) ds

theorem lower_le (i : Nat) {ds : List (List α)} {xs : List α} (h : Fits ds xs) :
    lower w i ds ≤ costFrom w i xs := by
  induction ds generalizing xs i with
  | nil => cases xs <;> simp_all [Fits, lower, costFrom]
  | cons d ds ih =>
    cases xs with
    | nil => contradiction
    | cons x tail =>
      obtain ⟨hx, ht⟩ := h
      exact Int.add_le_add (cheapest_le (w i) hx) (ih (i+1) ht)

/-- A branch is specified by its mathematical set of feasible completions. -/
def Branch (pre : List α) (ds : List (List α)) (x : List α) : Prop :=
  ∃ xs, Fits ds xs ∧ pre ++ xs = x ∧ accept x = true

theorem branch_bound {pre x : List α} {ds : List (List α)} (h : Branch accept pre ds x) :
    cost w pre + lower w pre.length ds ≤ cost w x := by
  obtain ⟨xs, hx, rfl, _⟩ := h
  unfold cost
  rw [cost_append, Nat.zero_add]
  exact Int.add_le_add_left (lower_le w _ hx) _

/-- The candidate beats or ties the given assignment. -/
def Beats (r : Option (List α)) (x : List α) : Prop :=
  ∃ y, r = some y ∧ cost w y ≤ cost w x

/-- A scan selects from exactly the old incumbent and the scanned set.
    This contract does not require that the incumbent belongs to this branch. -/
structure Spec (S : List α → Prop) (old r : Option (List α)) : Prop where
  origin : ∀ x, r = some x → old = some x ∨ S x
  keep : ∀ x, old = some x → Beats w r x
  cover : ∀ x, S x → Beats w r x

private theorem scan {β : Type} (P : β → List α → Prop)
    (f : Option (List α) → β → Option (List α))
    (step : ∀ a old, Spec w (P a) old (f old a))
    (d : List β) (old : Option (List α)) :
    Spec w (fun x => ∃ a ∈ d, P a x) old (d.foldl f old) := by
  induction d generalizing old with
  | nil =>
    exact ⟨fun _ h => .inl h, fun x h => ⟨x, h, Int.le_refl _⟩, by simp⟩
  | cons a d ih =>
    have first := step a old
    have rest := ih (f old a)
    have transfer : ∀ x, Beats w (f old a) x → Beats w (d.foldl f (f old a)) x := by
      rintro x ⟨y, hy, hyx⟩
      obtain ⟨z, hz, hzy⟩ := rest.keep y hy
      exact ⟨z, hz, Int.le_trans hzy hyx⟩
    constructor
    · intro x hx
      rcases rest.origin x hx with h | ⟨b, hb, hp⟩
      · exact (first.origin x h).imp_right fun hp => ⟨a, List.mem_cons_self, hp⟩
      · exact .inr ⟨b, List.mem_cons_of_mem a hb, hp⟩
    · exact fun x h => transfer x (first.keep x h)
    · rintro x ⟨b, hb, hp⟩
      rcases List.mem_cons.mp hb with rfl | ht
      · exact transfer x (first.cover x hp)
      · exact rest.cover x ⟨b, ht, hp⟩

def prune (old : Option (List α)) (bound : Int) : Bool :=
  match old with
  | none => false
  | some y => decide (cost w y ≤ bound)

/-- Passing a custom constraint pruner requires a proof for every completion. -/
structure Pruner where
  reject : List α → List (List α) → Bool
  safe : ∀ pre ds x, Branch accept pre ds x → reject pre ds = false

def noCuts : Pruner accept := ⟨fun _ _ => false, fun _ _ _ _ => rfl⟩

variable (cuts : Pruner accept)

/-- A recursive call consumes one domain. Every child list is finite. -/
def search : List (List α) → List α → Option (List α) → Option (List α)
  | ds, pre, old =>
    if cuts.reject pre ds then old
    else if prune w old (cost w pre + lower w pre.length ds) then old
    else match ds with
      | [] => if accept pre then some pre else old
      | d :: tail => d.foldl (fun best a => search tail (pre ++ [a]) best) old
termination_by structural ds => ds

private theorem children (pre : List α) (d : List α) (ds : List (List α)) :
    Branch accept pre (d :: ds) = fun x => ∃ a ∈ d, Branch accept (pre ++ [a]) ds x := by
  funext x
  apply propext
  constructor
  · rintro ⟨_ | ⟨a, xs⟩, h, eq, valid⟩
    · contradiction
    · exact ⟨a, h.1, xs, h.2, by simpa using eq, valid⟩
  · rintro ⟨a, ha, xs, hs, eq, valid⟩
    exact ⟨a :: xs, ⟨ha, hs⟩, by simpa using eq, valid⟩

theorem search_spec (ds : List (List α)) (pre : List α) (old : Option (List α)) :
    Spec w (Branch accept pre ds) old (search w accept cuts ds pre old) := by
  induction ds generalizing pre old
  all_goals
    rw [search]
    split
    · rename_i rejected
      refine ⟨fun _ h => .inl h, fun x h => ⟨x, h, Int.le_refl _⟩, ?_⟩
      intro x hx
      rw [cuts.safe _ _ _ hx] at rejected
      contradiction
    split
    · rename_i hp
      refine ⟨fun _ h => .inl h, fun x h => ⟨x, h, Int.le_refl _⟩, ?_⟩
      intro x hx
      cases old with
      | none => contradiction
      | some y =>
        exact ⟨y, rfl, Int.le_trans (of_decide_eq_true hp) (branch_bound w accept hx)⟩
  case nil.isFalse.isFalse _ hp =>
    split
    · rename_i ha
      refine ⟨?_, ?_, ?_⟩
      · rintro x hx
        cases hx
        exact .inr ⟨[], trivial, List.append_nil _, ha⟩
      · rintro x rfl
        simp [prune, lower] at hp
        exact ⟨pre, rfl, by omega⟩
      · rintro x ⟨xs, h, rfl, _⟩
        cases xs with
        | nil => exact ⟨pre, rfl, by simp⟩
        | cons => contradiction
    · refine ⟨fun _ h => .inl h, fun x h => ⟨x, h, Int.le_refl _⟩, ?_⟩
      rintro x ⟨xs, h, rfl, ha⟩
      cases xs <;> simp_all [Fits]
  case cons.isFalse.isFalse d ds ih _ _ =>
    rw [children]
    exact scan w (fun a => Branch accept (pre ++ [a]) ds)
      (fun best a => search w accept cuts ds (pre ++ [a]) best)
      (fun a best => ih (pre ++ [a]) best) d old

def Feasible (ds : List (List α)) (x : List α) : Prop := Fits ds x ∧ accept x = true

def Optimal (ds : List (List α)) (x : List α) : Prop :=
  Feasible accept ds x ∧ ∀ y, Feasible accept ds y → cost w x ≤ cost w y

variable [DecidableEq α]

/-- A caller may pass an arbitrary heuristic result, including a malformed one. -/
def validate (ds : List (List α)) : Option (List α) → Option (List α)
  | none => none
  | some x => if Fits ds x ∧ accept x then some x else none

def solve (ds : List (List α)) (hint : Option (List α)) : Option (List α) :=
  search w accept cuts ds [] (validate accept ds hint)

theorem solve_spec (ds : List (List α)) (hint : Option (List α)) :
    Spec w (Feasible accept ds) none (solve w accept cuts ds hint) := by
  have h := search_spec w accept cuts ds [] (validate accept ds hint)
  have root : Branch accept [] ds = Feasible accept ds := by
    funext x
    apply propext
    constructor
    · rintro ⟨xs, fit, rfl, ha⟩
      exact ⟨fit, ha⟩
    · rintro ⟨fit, ha⟩
      exact ⟨x, fit, rfl, ha⟩
  rw [root] at h
  refine ⟨?_, by simp, h.cover⟩
  intro x hx
  refine .inr ?_
  rcases h.origin x hx with hv | hf
  · cases hint with
    | none => contradiction
    | some y =>
      rw [validate] at hv
      split at hv
      · cases hv
        assumption
      · contradiction
  · exact hf

theorem solve_optimal {ds : List (List α)} {hint : Option (List α)} {x : List α}
    (found : solve w accept cuts ds hint = some x) : Optimal w accept ds x := by
  have h := solve_spec w accept cuts ds hint
  refine ⟨(h.origin x found).resolve_left (by simp), ?_⟩
  intro y hy
  obtain ⟨z, hz, le⟩ := h.cover y hy
  rw [found] at hz
  cases hz
  exact le

theorem solve_none_iff (ds : List (List α)) (hint : Option (List α)) :
    solve w accept cuts ds hint = none ↔ ¬ ∃ x, Feasible accept ds x := by
  constructor
  · rintro h ⟨x, hx⟩
    obtain ⟨_, eq, _⟩ := (solve_spec w accept cuts ds hint).cover x hx
    rw [h] at eq
    contradiction
  · intro h
    cases he : solve w accept cuts ds hint with
    | none => rfl
    | some x => exact False.elim (h ⟨x, (solve_optimal w accept cuts he).1⟩)

end OptimizeProofs.BoundedSearch

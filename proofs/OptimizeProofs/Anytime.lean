import OptimizeProofs.Mip

/-!
Anytime aggregation of independently checked primal and dual proposals.

The two witnesses need not arrive together or come from the same search.
The state caches their exact values. A failed check leaves both witnesses
unchanged. A timeout discards the entire unprocessed suffix. No condition is
imposed on the proposal generator, the order, or the existence of a solution.

The generic results separate checker soundness from aggregation. The last
section instantiates both checks for finite rational mixed linear programs
using the existing weak duality theorem.
-/

namespace OptimizeProofs.Anytime

set_option autoImplicit false

structure Model (X Y : Type) where
  feasible : X → Prop
  cost : X → Rat
  checkPoint : X → Bool
  checkPrice : Y → Option Rat

variable {X Y : Type}

structure Sound (m : Model X Y) : Prop where
  point : ∀ x, m.checkPoint x = true → m.feasible x
  price : ∀ y l, m.checkPrice y = some l → ∀ x, m.feasible x → l ≤ m.cost x

inductive Event (X Y : Type) where
  | point (x : X)
  | price (y : Y)
  | timeout

structure State (X Y : Type) where
  upper : Option (X × Rat)
  lower : Option (Y × Rat)

def empty : State X Y := ⟨none, none⟩

/-- Each accepted witness is stored with its recomputed value. -/
structure Valid (m : Model X Y) (s : State X Y) : Prop where
  upper : ∀ x u, s.upper = some (x, u) →
    m.checkPoint x = true ∧ m.feasible x ∧ u = m.cost x
  lower : ∀ y l, s.lower = some (y, l) →
    m.checkPrice y = some l ∧ ∀ x, m.feasible x → l ≤ m.cost x

/-- A present endpoint remains present. Upper costs decrease weakly and
lower bounds increase weakly, even when witnesses change. -/
structure Improves (old new : State X Y) : Prop where
  upper : ∀ x u, old.upper = some (x, u) → ∃ a v, new.upper = some (a, v) ∧ v ≤ u
  lower : ∀ y l, old.lower = some (y, l) → ∃ b k, new.lower = some (b, k) ∧ l ≤ k

theorem Improves.refl (s : State X Y) : Improves s s :=
  ⟨fun x u h => ⟨x, u, h, Rat.le_refl⟩, fun y l h => ⟨y, l, h, Rat.le_refl⟩⟩

theorem Improves.trans {a b c : State X Y} (first : Improves a b)
    (later : Improves b c) : Improves a c := by
  constructor
  · intro x u h
    obtain ⟨v, r, hr, le⟩ := first.upper x u h
    obtain ⟨w, t, ht, lt⟩ := later.upper v r hr
    exact ⟨w, t, ht, Rat.le_trans lt le⟩
  · intro y l h
    obtain ⟨v, r, hr, le⟩ := first.lower y l h
    obtain ⟨w, t, ht, lt⟩ := later.lower v r hr
    exact ⟨w, t, ht, Rat.le_trans le lt⟩

/-- Only strict improvements replace existing witnesses. -/
def step (m : Model X Y) (s : State X Y) : Event X Y → State X Y
  | .point x =>
    if m.checkPoint x && s.upper.all (fun w => decide (m.cost x < w.2)) then
      { s with upper := some (x, m.cost x) }
    else s
  | .price y =>
    match m.checkPrice y with
    | none => s
    | some l =>
      if s.lower.all (fun w => decide (w.2 < l)) then
        { s with lower := some (y, l) }
      else s
  | .timeout => s

theorem rejected_point {m : Model X Y} {x : X} (s : State X Y)
    (failed : m.checkPoint x = false) : step m s (.point x) = s := by
  simp [step, failed]

theorem rejected_price {m : Model X Y} {y : Y} (s : State X Y)
    (failed : m.checkPrice y = none) : step m s (.price y) = s := by
  simp [step, failed]

theorem step_valid {m : Model X Y} {s : State X Y} (checked : Sound m)
    (ok : Valid m s) (e : Event X Y) : Valid m (step m s e) := by
  cases e with
  | timeout => exact ok
  | point x =>
    rw [step]
    split
    · rename_i accepted
      have check := (Bool.and_eq_true_iff.mp accepted).1
      refine ⟨?_, ok.lower⟩
      intro a v eq
      cases Option.some.inj eq
      exact ⟨check, checked.point x check, rfl⟩
    · exact ok
  | price y =>
    rw [step]
    split
    · exact ok
    · rename_i l check
      split
      · refine ⟨ok.upper, ?_⟩
        intro b k eq
        cases Option.some.inj eq
        exact ⟨check, checked.price y l check⟩
      · exact ok

theorem step_improves (m : Model X Y) (s : State X Y) (e : Event X Y) :
    Improves s (step m s e) := by
  cases e with
  | timeout => exact .refl s
  | point x =>
    rw [step]
    split
    · rename_i accepted
      refine ⟨?_, (Improves.refl s).lower⟩
      intro a v eq
      have better : m.cost x < v := by simpa [eq] using (Bool.and_eq_true_iff.mp accepted).2
      exact ⟨x, m.cost x, rfl, Rat.le_of_lt better⟩
    · exact .refl s
  | price y =>
    rw [step]
    split
    · exact .refl s
    · rename_i l check
      split
      · rename_i accepted
        refine ⟨(Improves.refl s).upper, ?_⟩
        intro b k eq
        have better : k < l := by simpa [eq] using accepted
        exact ⟨y, l, rfl, Rat.le_of_lt better⟩
      · exact .refl s

def stopped : Event X Y → Bool
  | .timeout => true
  | _ => false

def consume (m : Model X Y) (s : State X Y) : List (Event X Y) → State X Y
  | [] => s
  | e :: es => if stopped e then s else consume m (step m s e) es

def run (m : Model X Y) (events : List (Event X Y)) : State X Y := consume m empty events

def snapshot (m : Model X Y) (events : List (Event X Y)) (limit : Nat) : State X Y :=
  run m (events.take limit)

theorem consume_valid {m : Model X Y} {s : State X Y} (checked : Sound m)
    (ok : Valid m s) (events : List (Event X Y)) : Valid m (consume m s events) := by
  induction events generalizing s with
  | nil => exact ok
  | cons e es ih =>
    rw [consume]
    split
    · exact ok
    · exact ih (step_valid checked ok e)

theorem run_valid {m : Model X Y} (checked : Sound m) (events : List (Event X Y)) :
    Valid m (run m events) :=
  consume_valid checked ⟨by simp [empty], by simp [empty]⟩ events

theorem prefix_valid {m : Model X Y} (checked : Sound m) (events : List (Event X Y))
    (limit : Nat) : Valid m (snapshot m events limit) :=
  run_valid checked _

theorem consume_improves (m : Model X Y) (s : State X Y) (events : List (Event X Y)) :
    Improves s (consume m s events) := by
  induction events generalizing s with
  | nil => exact .refl s
  | cons e es ih =>
    rw [consume]
    split
    · exact .refl s
    · exact (step_improves m s e).trans (ih _)

theorem append_improves (m : Model X Y) (s : State X Y) (before after : List (Event X Y)) :
    Improves (consume m s before) (consume m s (before ++ after)) := by
  induction before generalizing s with
  | nil => exact consume_improves m s after
  | cons e es ih =>
    rw [List.cons_append, consume, consume]
    split
    · exact .refl s
    · exact ih _

theorem prefix_monotone (m : Model X Y) (events : List (Event X Y))
    {i j : Nat} (le : i ≤ j) : Improves (snapshot m events i) (snapshot m events j) := by
  have h := append_improves m empty ((events.take j).take i) ((events.take j).drop i)
  rw [List.take_append_drop, List.take_take, Nat.min_eq_left le] at h
  exact h

/-- No proposal after the first timeout can affect either endpoint. -/
theorem timeout_stops (m : Model X Y) (before after : List (Event X Y)) :
    run m (before ++ .timeout :: after) = run m before := by
  unfold run
  generalize empty = s
  induction before generalizing s with
  | nil => rfl
  | cons e es ih =>
    rw [List.cons_append, consume, consume]
    split
    · rfl
    · exact ih _

/-! ## Conclusions at a stopping point -/

def gap (s : State X Y) : Option Rat := do
  let (_, u) ← s.upper
  let (_, l) ← s.lower
  return u - l

def optimum (s : State X Y) : Option X := do
  let (x, u) ← s.upper
  let (_, l) ← s.lower
  if u = l then some x else none

def Minimizes (m : Model X Y) (x : X) : Prop :=
  m.feasible x ∧ ∀ a, m.feasible a → m.cost x ≤ m.cost a

theorem missing_endpoint {s : State X Y} (missing : s.upper = none ∨ s.lower = none) :
    gap s = none ∧ optimum s = none := by
  rcases missing with h | h
  · simp [gap, optimum, h]
  · cases u : s.upper <;> simp [gap, optimum, u, h]

theorem gap_of_endpoints {s : State X Y} {x : X} {y : Y} {u l : Rat}
    (point : s.upper = some (x, u)) (price : s.lower = some (y, l)) :
    gap s = some (u - l) := by
  simp [gap, point, price]

theorem gap_witnesses {s : State X Y} {d : Rat} (reported : gap s = some d) :
    ∃ x u y l, s.upper = some (x, u) ∧ s.lower = some (y, l) ∧ d = u - l := by
  obtain ⟨⟨x, u⟩, point, rest⟩ := Option.bind_eq_some_iff.mp reported
  obtain ⟨⟨y, l⟩, price, eq⟩ := Option.bind_eq_some_iff.mp rest
  exact ⟨x, u, y, l, point, price, (Option.some.inj eq).symm⟩

theorem Valid.ordered {m : Model X Y} {s : State X Y} (ok : Valid m s)
    {x : X} {u : Rat} {y : Y} {l : Rat}
    (point : s.upper = some (x, u)) (price : s.lower = some (y, l)) : l ≤ u := by
  obtain ⟨_, feasible, eq⟩ := ok.upper x u point
  rw [eq]
  exact (ok.lower y l price).2 x feasible

/-- The reported absolute gap bounds every possible improvement, without
requiring that the underlying optimization problem attains its infimum. -/
theorem gap_sound {m : Model X Y} {s : State X Y} (ok : Valid m s)
    {d : Rat} (reported : gap s = some d) :
    0 ≤ d ∧ ∃ x, s.upper = some (x, m.cost x) ∧ m.feasible x ∧
      ∀ a, m.feasible a → m.cost x - m.cost a ≤ d := by
  obtain ⟨x, u, y, l, point, price, rfl⟩ := gap_witnesses reported
  have le := ok.ordered point price
  obtain ⟨_, feasible, rfl⟩ := ok.upper x u point
  refine ⟨(Rat.le_iff_sub_nonneg _ _).mp le, x, point, feasible, ?_⟩
  intro a ha
  rw [Rat.sub_eq_add_neg, Rat.sub_eq_add_neg]
  exact Rat.add_le_add_left.mpr (Rat.neg_le_neg ((ok.lower y l price).2 a ha))

theorem gap_monotone {s t : State X Y} (better : Improves s t)
    {d : Rat} (reported : gap s = some d) :
    ∃ d', gap t = some d' ∧ d' ≤ d := by
  obtain ⟨x, u, y, l, point, price, rfl⟩ := gap_witnesses reported
  obtain ⟨a, v, nextPoint, hu⟩ := better.upper x u point
  obtain ⟨b, k, nextPrice, hl⟩ := better.lower y l price
  refine ⟨v - k, gap_of_endpoints nextPoint nextPrice, ?_⟩
  rw [Rat.sub_eq_add_neg, Rat.sub_eq_add_neg]
  exact Rat.le_trans (Rat.add_le_add_right.mpr hu)
    (Rat.add_le_add_left.mpr (Rat.neg_le_neg hl))

theorem closed_iff {s : State X Y} {x : X} :
    optimum s = some x ↔ ∃ u y, s.upper = some (x, u) ∧ s.lower = some (y, u) := by
  constructor
  · intro h
    obtain ⟨⟨a, u⟩, point, rest⟩ := Option.bind_eq_some_iff.mp h
    obtain ⟨⟨y, l⟩, price, eq⟩ := Option.bind_eq_some_iff.mp rest
    change (if u = l then some a else none) = some x at eq
    split at eq
    · rename_i h
      subst l
      exact ⟨u, y, Option.some.inj eq ▸ point, price⟩
    · contradiction
  · rintro ⟨u, y, point, price⟩
    simp [optimum, point, price]

theorem optimum_sound {m : Model X Y} {s : State X Y} (ok : Valid m s)
    {x : X} (reported : optimum s = some x) : Minimizes m x := by
  obtain ⟨u, y, point, price⟩ := closed_iff.mp reported
  obtain ⟨_, feasible, rfl⟩ := ok.upper x u point
  exact ⟨feasible, (ok.lower y _ price).2⟩

theorem prefix_optimal {m : Model X Y} (checked : Sound m)
    {events : List (Event X Y)} {limit : Nat} {x : X}
    (reported : optimum (snapshot m events limit) = some x) : Minimizes m x :=
  optimum_sound (prefix_valid checked events limit) reported

/-- Timeouts may return an optimum already certified by the preceding
events, but cannot create one or introduce a candidate from the suffix. -/
theorem timeout_optimal_iff (m : Model X Y) (before after : List (Event X Y)) (x : X) :
    optimum (run m (before ++ .timeout :: after)) = some x ↔
    ∃ u y, (run m before).upper = some (x, u) ∧ (run m before).lower = some (y, u) := by
  rw [timeout_stops, closed_iff]

/-! ## A concrete exact checker

The existing certificate library uses maximization. For aggregation use
the equivalent minimization cost offset - cᵀx. A point must pass the actual
finite row and domain tests. A price must be nonnegative with Aᵀy = c.
A dual witness for the continuous relaxation remains a bound for every
mixed assignment. This check is sufficient and need not find all bounds.
-/

abbrev Vector := Nat → Rat
abbrev Matrix := Nat → Nat → Rat

def linear (m n : Nat) (A : Matrix) (b c : Vector)
    (kinds : Nat → VariableKind) (offset : Rat) : Model Vector Vector where
  feasible x := Feasible m n A b x ∧ MixedDomain n kinds x
  cost x := offset - dot n c x
  checkPoint x :=
    decide ((∀ i : Fin m, dot n (A i.val) x ≤ b i.val) ∧
      (∀ j : Fin n, CoordinateDomain (kinds j.val) (x j.val)))
  checkPrice y :=
    if (∀ i : Fin m, 0 ≤ y i.val) ∧
        (∀ j : Fin n, qsum m (fun i => y i * A i j.val) = c j.val) then
      some (offset - dot m y b)
    else none

theorem linear_checker_sound (m n : Nat) (A : Matrix) (b c : Vector)
    (kinds : Nat → VariableKind) (offset : Rat) :
    Sound (linear m n A b c kinds offset) := by
  constructor
  · intro x hx
    simpa only [linear, Feasible, MixedDomain, decide_eq_true_eq] using hx
  · intro y l checked x feasible
    simp only [linear] at checked
    split at checked
    · rename_i dual
      rw [← Option.some.inj checked]
      change offset - dot m y b ≤ offset - dot n c x
      rw [Rat.sub_eq_add_neg, Rat.sub_eq_add_neg]
      exact Rat.add_le_add_left.mpr
        (Rat.neg_le_neg (weak_duality m n A b c x y feasible.1 dual))
    · contradiction

/-- For the executable finite checker there is no checker premise left.
The stream can even be entirely adversarial or consist only of timeouts. -/
theorem linear_prefix_valid (m n : Nat) (A : Matrix) (b c : Vector)
    (kinds : Nat → VariableKind) (offset : Rat)
    (events : List (Event Vector Vector)) (limit : Nat) :
    Valid (linear m n A b c kinds offset)
      (snapshot (linear m n A b c kinds offset) events limit) :=
  prefix_valid (linear_checker_sound m n A b c kinds offset) events limit

theorem linear_optimality_sound (m n : Nat) (A : Matrix) (b c : Vector)
    (kinds : Nat → VariableKind) (offset : Rat)
    (events : List (Event Vector Vector)) (limit : Nat) (x : Vector)
    (claim : optimum (snapshot (linear m n A b c kinds offset) events limit) = some x) :
    IsMixedOptimal m n A b c kinds x := by
  obtain ⟨⟨feasible, domain⟩, best⟩ :=
    optimum_sound (linear_prefix_valid m n A b c kinds offset events limit) claim
  refine ⟨feasible, domain, ?_⟩
  intro z valid integral
  have h : offset - dot n c x ≤ offset - dot n c z := best z ⟨valid, integral⟩
  rw [Rat.sub_eq_add_neg, Rat.sub_eq_add_neg, Rat.add_le_add_left,
      Rat.neg_le_neg_iff] at h
  exact h

/-! ## Optimality among the proposals actually examined -/

/-- Events in the unprocessed suffix are excluded, even if the caller
would have had enough budget to take a longer prefix. -/
def Seen (event : Event X Y) : List (Event X Y) → Prop
  | [] => False
  | e :: es => stopped e = false ∧ (e = event ∨ Seen event es)

private theorem seen_step (m : Model X Y) (s : State X Y)
    {event : Event X Y} {events : List (Event X Y)} (seen : Seen event events) :
    ∃ prior, Improves (step m prior event) (consume m s events) := by
  induction events generalizing s with
  | nil => contradiction
  | cons e es ih =>
    obtain ⟨live, here | later⟩ := seen
    · subst e
      simp only [consume, live, Bool.false_eq_true, ↓reduceIte]
      exact ⟨s, consume_improves m _ es⟩
    · simp only [consume, live, Bool.false_eq_true, ↓reduceIte]
      exact ih _ later

private theorem point_covered (m : Model X Y) (s : State X Y) {x : X}
    (accepted : m.checkPoint x = true) :
    ∃ a v, (step m s (.point x)).upper = some (a, v) ∧ v ≤ m.cost x := by
  cases h : s.upper with
  | none =>
    exact ⟨x, m.cost x, by simp [step, accepted, h], Rat.le_refl⟩
  | some old =>
    obtain ⟨a, u⟩ := old
    by_cases better : m.cost x < u
    · exact ⟨x, m.cost x, by simp [step, accepted, h, better], Rat.le_refl⟩
    · exact ⟨a, u, by simp [step, accepted, h, better], Rat.not_lt.mp better⟩

private theorem price_covered (m : Model X Y) (s : State X Y) {y : Y} {l : Rat}
    (accepted : m.checkPrice y = some l) :
    ∃ b k, (step m s (.price y)).lower = some (b, k) ∧ l ≤ k := by
  cases h : s.lower with
  | none =>
    exact ⟨y, l, by simp [step, accepted, h], Rat.le_refl⟩
  | some old =>
    obtain ⟨b, k⟩ := old
    by_cases better : k < l
    · exact ⟨y, l, by simp [step, accepted, h, better], Rat.le_refl⟩
    · exact ⟨b, k, by simp [step, accepted, h, better], Rat.not_lt.mp better⟩

theorem best_checked_point (m : Model X Y) (events : List (Event X Y)) (limit : Nat)
    {x : X} (seen : Seen (.point x) (events.take limit)) (accepted : m.checkPoint x = true) :
    ∃ a v, (snapshot m events limit).upper = some (a, v) ∧ v ≤ m.cost x := by
  obtain ⟨prior, better⟩ := seen_step m empty seen
  obtain ⟨a, u, h, le⟩ := point_covered m prior accepted
  obtain ⟨b, v, hb, lt⟩ := better.upper a u h
  exact ⟨b, v, hb, Rat.le_trans lt le⟩

theorem best_checked_price (m : Model X Y) (events : List (Event X Y)) (limit : Nat)
    {y : Y} {l : Rat} (seen : Seen (.price y) (events.take limit))
    (accepted : m.checkPrice y = some l) :
    ∃ b k, (snapshot m events limit).lower = some (b, k) ∧ l ≤ k := by
  obtain ⟨prior, better⟩ := seen_step m empty seen
  obtain ⟨a, u, h, le⟩ := price_covered m prior accepted
  obtain ⟨b, v, hb, lt⟩ := better.lower a u h
  exact ⟨b, v, hb, Rat.le_trans le lt⟩

/-- Reachability in the reverse direction. The witness in a reported
endpoint was actually proposed before the timeout. -/
private theorem origin {W : Type} (m : Model X Y) (s : State X Y)
    (project : State X Y → Option W) (proposal : W → Event X Y)
    (localStep : ∀ t e w, project (step m t e) = some w →
      project t = some w ∨ e = proposal w)
    {events : List (Event X Y)} {w : W} (eq : project (consume m s events) = some w) :
    project s = some w ∨ Seen (proposal w) events := by
  induction events generalizing s with
  | nil => exact .inl eq
  | cons e es ih =>
    rw [consume] at eq
    split at eq
    · exact .inl eq
    · rename_i running
      have live := Bool.eq_false_iff.mpr running
      rcases ih _ eq with h | seen
      · exact (localStep s e w h).imp_right fun matchEvent => ⟨live, .inl matchEvent⟩
      · exact .inr ⟨live, .inr seen⟩

theorem point_origin (m : Model X Y) (events : List (Event X Y)) (limit : Nat)
    {x : X} {u : Rat} (eq : (snapshot m events limit).upper = some (x, u)) :
    Seen (.point x) (events.take limit) := by
  have localStep : ∀ s e w, (step m s e).upper = some w →
      s.upper = some w ∨ e = .point w.1 := by
    intro s e w h
    cases e with
    | timeout => exact .inl h
    | point a =>
      rw [step] at h
      split at h
      · cases Option.some.inj h
        exact .inr rfl
      · exact .inl h
    | price y =>
      rw [step] at h
      split at h
      · exact .inl h
      · split at h <;> exact .inl h
  exact (origin m empty State.upper (fun w => .point w.1) localStep eq).resolve_left (by simp [empty])

theorem price_origin (m : Model X Y) (events : List (Event X Y)) (limit : Nat)
    {y : Y} {l : Rat} (eq : (snapshot m events limit).lower = some (y, l)) :
    Seen (.price y) (events.take limit) := by
  have localStep : ∀ s e w, (step m s e).lower = some w →
      s.lower = some w ∨ e = .price w.1 := by
    intro s e w h
    cases e with
    | timeout => exact .inl h
    | point x =>
      rw [step] at h
      split at h <;> exact .inl h
    | price b =>
      rw [step] at h
      split at h
      · exact .inl h
      · split at h
        · cases Option.some.inj h
          exact .inr rfl
        · exact .inl h
  exact (origin m empty State.lower (fun w => .price w.1) localStep eq).resolve_left (by simp [empty])

end OptimizeProofs.Anytime

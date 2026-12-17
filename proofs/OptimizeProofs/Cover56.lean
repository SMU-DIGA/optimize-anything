import OptimizeProofs.Certificate

/-!
Exact binary set partitioning, min c·x + offset subject to Ax = 1.
The incidence matrix is Boolean. Each equality may be priced by an arbitrary
signed rational. All statements refer to exact arithmetic.
-/

namespace OptimizeProofs.Cover56

set_option autoImplicit false

structure Problem where
  rows : Nat
  cols : Nat
  a : Nat → Nat → Bool
  c : Nat → Rat
  offset : Rat

abbrev Bits := Nat → Bool
abbrev Prices := Nat → Rat

def Hits (p : Problem) (x : Bits) (i j : Nat) : Prop :=
  j < p.cols ∧ p.a i j = true ∧ x j = true

def Cover (p : Problem) (x : Bits) : Prop :=
  ∀ i, i < p.rows → ∃ j, Hits p x i j ∧ ∀ k, Hits p x i k → k = j

def Extends (p : Problem) (s x : Bits) : Prop :=
  ∀ j, j < p.cols → s j = true → x j = true

def objective (p : Problem) (x : Bits) : Rat :=
  p.offset + qsum p.cols (fun j => if x j then p.c j else 0)

def charge (p : Problem) (y : Prices) (j : Nat) : Rat :=
  qsum p.rows (fun i => if p.a i j then y i else 0)

def reduced (p : Problem) (y : Prices) (j : Nat) : Rat :=
  p.c j - charge p y j

def lower (p : Problem) (y : Prices) : Rat :=
  p.offset + qsum p.rows y + qsum p.cols (fun j => min 0 (reduced p y j))

def premium (p : Problem) (y : Prices) (s : Bits) : Rat :=
  qsum p.cols (fun j => if s j then max 0 (reduced p y j) else 0)

def bound (p : Problem) (y : Prices) (s : Bits) : Rat :=
  lower p y + premium p y s

variable {p : Problem} {x s : Bits} {i j : Nat} {y : Prices} {t : Rat}

private theorem single (v : Rat) {n j : Nat} (hj : j < n) :
    qsum n (fun k => if k = j then v else 0) = v := by
  induction n with
  | zero => omega
  | succ n ih =>
    rw [qsum]
    by_cases eq : n = j
    · have z : qsum n (fun k => if k = j then v else 0) = 0 :=
        (qsum_congr n _ (fun _ => 0) (fun k hk => ite_eq_right (by omega))).trans (qsum_zero n)
      rw [z, ite_eq_left eq, Rat.zero_add]
    · rw [ih (by omega), ite_eq_right eq, Rat.add_zero]

/-- Each price is counted once across the selected columns. -/
theorem charge_identity (hx : Cover p x) (y : Prices) :
    qsum p.cols (fun j => if x j then charge p y j else 0) = qsum p.rows y := by
  let f := fun j i => if p.a i j && x j then y i else (0 : Rat)
  calc
    _ = qsum p.cols (fun j => qsum p.rows (f j)) := by
      apply qsum_congr
      intro j _
      cases e : x j <;> simp [f, e, charge, qsum_zero]
    _ = _ := by
      rw [qsum_swap]
      apply qsum_congr
      intro i hi
      obtain ⟨j, ⟨hj, ha, hsel⟩, unique⟩ := hx i hi
      refine Eq.trans (qsum_congr _ _ _ ?_) (single (y i) hj)
      intro k hk
      by_cases eq : k = j
      · simp [eq, ha, hsel]
      · have h : ¬(p.a i k && x k) = true :=
          fun hit => eq (unique k ⟨hk, Bool.and_eq_true _ _ |>.mp hit⟩)
        simp only [ite_eq_right h, ite_eq_right eq]

theorem price_identity (hx : Cover p x) (y : Prices) :
    objective p x = p.offset + qsum p.rows y +
      qsum p.cols (fun j => if x j then reduced p y j else 0) := by
  rw [objective, Rat.add_assoc, ← charge_identity hx y, ← qsum_add]
  congr 1
  apply qsum_congr
  intro j _
  cases e : x j <;> simp [reduced, Rat.sub_eq_add_neg] <;> grind

/-- Positive reduced costs may be charged for every forced-in column, even
when some other columns have negative reduced cost. -/
theorem bound_sound (hx : Cover p x) (hs : Extends p s x) (y : Prices) :
    bound p y s ≤ objective p x := by
  rw [bound, premium, lower, price_identity hx y, Rat.add_assoc, Rat.add_le_add_left, ← qsum_add]
  apply qsum_le
  intro j hj
  have := hs j hj
  simp only [Rat.min_def, Rat.max_def]
  split <;> split <;> split <;> grind

theorem lower_sound (hx : Cover p x) (y : Prices) : lower p y ≤ objective p x := by
  simpa [bound, premium, qsum_zero, Rat.add_zero] using
    bound_sound hx (s := fun _ => false) (by simp [Extends]) y

theorem prune_sound (cut : t ≤ bound p y s) (hx : Cover p x) (hs : Extends p s x) :
    t ≤ objective p x :=
  Rat.le_trans cut (bound_sound hx hs y)

def covered (p : Problem) (s : Bits) (i : Nat) : Bool :=
  (List.range p.cols).any (fun j => p.a i j && s j)

def remaining (p : Problem) (s : Bits) : List Nat :=
  (List.range p.rows).filter (fun i => !covered p s i)

/-- A new column must hit the pivot and avoid every already covered row. -/
def candidates (p : Problem) (s : Bits) (i : Nat) : List Nat :=
  (List.range p.cols).filter fun j =>
    p.a i j && (List.range p.rows).all (fun r => !(p.a r j && covered p s r))

def pick (s : Bits) (j : Nat) : Bits := fun k => s k || decide (k = j)

def Disjoint (p : Problem) (s : Bits) : Prop :=
  ∀ i, i < p.rows → ∀ j k, Hits p s i j → Hits p s i k → k = j

theorem covered_iff : covered p s i = true ↔ ∃ j, Hits p s i j := by
  simp [covered, Hits]

theorem remaining_iff : i ∈ remaining p s ↔ i < p.rows ∧ covered p s i = false := by
  simp [remaining]

theorem candidates_iff : j ∈ candidates p s i ↔
    j < p.cols ∧ p.a i j = true ∧
      ∀ r, r < p.rows → p.a r j = true → covered p s r = false := by
  simp [candidates]
  grind

theorem extends_pick : Extends p (pick s j) x ↔ Extends p s x ∧ (j < p.cols → x j = true) := by
  simp only [Extends, pick, Bool.or_eq_true, decide_eq_true_eq]
  grind

theorem pick_disjoint (hs : Disjoint p s) (hj : j ∈ candidates p s i) :
    Disjoint p (pick s j) := by
  obtain ⟨_, _, compat⟩ := candidates_iff.mp hj
  intro r hr a b ha hb
  have noHit (k : Nat) (hk : Hits p s r k) (h : p.a r j = true) : False := by
    have : covered p s r = true := covered_iff.mpr ⟨k, hk⟩
    exact Bool.false_ne_true ((compat r hr h).symm.trans this)
  simp only [Hits, pick, Bool.or_eq_true, decide_eq_true_eq] at ha hb
  rcases ha with ⟨ha, aa, sa | rfl⟩ <;> rcases hb with ⟨hb, ab, sb | rfl⟩
  · exact hs r hr a b ⟨ha, aa, sa⟩ ⟨hb, ab, sb⟩
  · exact (noHit a ⟨ha, aa, sa⟩ ab).elim
  · exact (noHit b ⟨hb, ab, sb⟩ aa).elim
  · rfl

/-- For any pivot policy, every feasible extension belongs to exactly one
of the retained branches. This includes singleton and empty candidate lists. -/
theorem split_unique (hi : i ∈ remaining p s) (hx : Cover p x) (hs : Extends p s x) :
    ∃ j, j ∈ candidates p s i ∧ Extends p (pick s j) x ∧
      ∀ k, k ∈ candidates p s i → Extends p (pick s k) x → k = j := by
  obtain ⟨hi, openRow⟩ := remaining_iff.mp hi
  obtain ⟨j, ⟨hj, ha, sel⟩, uniq⟩ := hx i hi
  refine ⟨j, candidates_iff.mpr ⟨hj, ha, ?_⟩, extends_pick.mpr ⟨hs, fun _ => sel⟩, ?_⟩
  · intro r hr ar
    cases hit : covered p s r
    · rfl
    exfalso
    obtain ⟨k, hk, ak, sk⟩ := covered_iff.mp hit
    obtain ⟨l, _, u⟩ := hx r hr
    have eq := (u k ⟨hk, ak, hs k hk sk⟩).trans (u j ⟨hj, ar, sel⟩).symm
    subst k
    have h : covered p s i = true := covered_iff.mpr ⟨j, hj, ha, sk⟩
    exact Bool.false_ne_true (openRow.symm.trans h)
  · intro k hk sub
    obtain ⟨lt, ak, _⟩ := candidates_iff.mp hk
    exact uniq k ⟨lt, ak, (extends_pick.mp sub).2 lt⟩

theorem dead_end (hi : i ∈ remaining p s) (dead : candidates p s i = []) :
    ¬∃ x, Cover p x ∧ Extends p s x := by
  rintro ⟨x, hx, hs⟩
  obtain ⟨j, hj, _⟩ := split_unique hi hx hs
  simp [dead] at hj

theorem covered_pick (lt : j < p.cols) (r : Nat) :
    covered p (pick s j) r = true ↔ covered p s r = true ∨ p.a r j = true := by
  simp only [covered_iff, Hits, pick, Bool.or_eq_true, decide_eq_true_eq]
  grind

theorem pick_progress (hi : i ∈ remaining p s) (hj : j ∈ candidates p s i) :
    (remaining p (pick s j)).length < (remaining p s).length := by
  obtain ⟨lt, a, _⟩ := candidates_iff.mp hj
  have eq : remaining p (pick s j) = (remaining p s).filter (fun r => !p.a r j) := by
    unfold remaining
    rw [List.filter_filter]
    congr 1
    funext r
    have := covered_pick (s := s) lt r
    grind
  rw [eq, List.length_filter_lt_length_iff_exists]
  exact ⟨i, hi, by simp [a]⟩

private theorem pick_sum (hi : i ∈ remaining p s) (hj : j ∈ candidates p s i)
    (w : Nat → Rat) :
    qsum p.cols (fun k => if pick s j k then w k else 0) =
      qsum p.cols (fun k => if s k then w k else 0) + w j := by
  obtain ⟨lt, a, _⟩ := candidates_iff.mp hj
  have fresh : s j ≠ true := by
    intro h
    have hit : covered p s i = true := covered_iff.mpr ⟨j, lt, a, h⟩
    exact Bool.false_ne_true ((remaining_iff.mp hi).2.symm.trans hit)
  let f := fun k => if s k then w k else (0 : Rat)
  let g := fun k => if k = j then w j else (0 : Rat)
  calc
    _ = qsum p.cols (fun k => f k + g k) := by
      apply qsum_congr
      intro k _
      by_cases eq : k = j
      · simp [f, g, pick, eq, fresh, Rat.zero_add]
      · simp [f, g, pick, eq, Rat.add_zero]
    _ = _ := by
      rw [qsum_add, show qsum p.cols g = _ from single (w j) lt]

/-- Each selected column contributes its original cost and positive reduced
cost exactly once. -/
theorem pick_cost (hi : i ∈ remaining p s) (hj : j ∈ candidates p s i) :
    objective p (pick s j) = objective p s + p.c j := by
  rw [objective, objective, pick_sum hi hj, Rat.add_assoc]

theorem pick_premium (hi : i ∈ remaining p s) (hj : j ∈ candidates p s i) :
    premium p y (pick s j) = premium p y s + max 0 (reduced p y j) :=
  pick_sum hi hj (fun k => max 0 (reduced p y k))

def budget (p : Problem) (y : Prices) (t : Rat) (s : Bits) : Rat :=
  t - lower p y - premium p y s

theorem pick_budget (hi : i ∈ remaining p s) (hj : j ∈ candidates p s i) :
    budget p y t (pick s j) = budget p y t s - max 0 (reduced p y j) := by
  rw [budget, budget, pick_premium hi hj]
  grind

def survivors (p : Problem) (y : Prices) (s : Bits) (i : Nat) (left : Rat) : List Nat :=
  (candidates p s i).filter fun j => decide (max 0 (reduced p y j) < left)

theorem survivors_iff {left : Rat} :
    j ∈ survivors p y s i left ↔ j ∈ candidates p s i ∧ max 0 (reduced p y j) < left := by
  simp [survivors]

/-- A child retains precisely the old survivors that avoid the new column
and remain strictly affordable after subtracting its charge. -/
theorem survivors_pick {k : Nat} {left : Rat} (lt : j < p.cols) :
    k ∈ survivors p y (pick s j) i (left - max 0 (reduced p y j)) ↔
    k ∈ survivors p y s i left ∧
      (∀ r, r < p.rows → p.a r k = true → p.a r j = false) ∧
      max 0 (reduced p y k) < left - max 0 (reduced p y j) := by
  have h := covered_pick (s := s) lt
  rw [survivors_iff, survivors_iff, candidates_iff, candidates_iff]
  have nonneg : 0 ≤ max 0 (reduced p y j) := by rw [Rat.max_def]; grind
  grind

/-- Neither the conflict filter nor the strict price filter can delete the
unique branch of a strictly cheaper cover. -/
theorem cheap_survives (hi : i ∈ remaining p s) (hx : Cover p x)
    (hs : Extends p s x) (cheap : objective p x < t) (y : Prices) :
    ∃ j, j ∈ survivors p y s i (budget p y t s) ∧ Extends p (pick s j) x := by
  obtain ⟨j, hj, he, _⟩ := split_unique hi hx hs
  have le := bound_sound hx he y
  rw [bound, pick_premium hi hj] at le
  exact ⟨j, survivors_iff.mpr ⟨hj, by unfold budget; grind⟩, he⟩

/-- Every column must occur in at least one row for a completed leaf to
determine all bits. The pricing and branching lemmas above do not require it. -/
def Supported (p : Problem) : Prop :=
  ∀ j, j < p.cols → ∃ i, i < p.rows ∧ p.a i j = true

private theorem full (done : remaining p s = []) (hi : i < p.rows) :
    covered p s i = true := by
  have h : i ∉ remaining p s := by simp [done]
  rw [remaining_iff] at h
  grind

theorem leaf_cover (disjoint : Disjoint p s) (done : remaining p s = []) : Cover p s := by
  intro i hi
  obtain ⟨j, hj⟩ := covered_iff.mp (full done hi)
  exact ⟨j, hj, fun k hk => disjoint i hi j k hj hk⟩

theorem leaf_unique (supp : Supported p) (done : remaining p s = [])
    (hx : Cover p x) (hs : Extends p s x) :
    ∀ j, j < p.cols → s j = x j := by
  intro j hj
  have fwd := hs j hj
  have rev (h : x j = true) : s j = true := by
    obtain ⟨i, hi, aj⟩ := supp j hj
    obtain ⟨k, hk, ak, sk⟩ := covered_iff.mp (full done hi)
    obtain ⟨l, _, u⟩ := hx i hi
    have eq := (u k ⟨hk, ak, hs k hk sk⟩).trans (u j ⟨hj, aj, h⟩).symm
    exact eq ▸ sk
  cases a : s j <;> cases b : x j <;> grind

/-- A policy may choose any still-uncovered row at each node. -/
structure Policy (p : Problem) where
  choose : Bits → Nat
  valid : ∀ s, remaining p s ≠ [] → choose s ∈ remaining p s

def first (p : Problem) : Policy p where
  choose s := (remaining p s).headD 0
  valid s h := by
    cases eq : remaining p s with
    | nil => contradiction
    | cons a as => simp

/-- True certifies that all extensions cost at least t. Depth exhaustion
returns false. A low premium at a complete leaf requires an original-cost
check, since negative reduced costs need not all be realized. -/
def run (p : Problem) (y : Prices) (t : Rat) (policy : Policy p) :
    Nat → Bits → Rat → Bool
  | 0, _, _ => false
  | d+1, s, left =>
    if remaining p s = [] then decide (t ≤ objective p s)
    else (survivors p y s (policy.choose s) left).all fun j =>
      run p y t policy d (pick s j) (left - max 0 (reduced p y j))

theorem interrupted (p : Problem) (y : Prices) (t : Rat) (policy : Policy p)
    (s : Bits) (left : Rat) : run p y t policy 0 s left = false := rfl

def Excludes (p : Problem) (s : Bits) (t : Rat) : Prop :=
  ∀ x, Cover p x → Extends p s x → t ≤ objective p x

variable {policy : Policy p} {d : Nat}

theorem run_sound (supp : Supported p)
    (ok : run p y t policy d s (budget p y t s) = true) : Excludes p s t := by
  induction d generalizing s with
  | zero => contradiction
  | succ d ih =>
    intro x hx hs
    rw [run] at ok
    split at ok
    · rename_i done
      have eq : objective p s = objective p x := by
        unfold objective
        congr 1
        apply qsum_congr
        intro j hj
        rw [leaf_unique supp done hx hs j hj]
      rw [← eq]
      exact of_decide_eq_true ok
    · rename_i more
      apply Rat.not_lt.mp
      intro cheap
      have hi := policy.valid s more
      obtain ⟨j, hj, he⟩ := cheap_survives hi hx hs cheap y
      have child := List.all_eq_true.mp ok j hj
      rw [← pick_budget hi (survivors_iff.mp hj).1] at child
      exact Rat.not_lt.mpr (ih child x hx he) cheap

theorem run_complete (depth : (remaining p s).length < d)
    (disjoint : Disjoint p s) (ex : Excludes p s t) :
    run p y t policy d s (budget p y t s) = true := by
  induction d generalizing s with
  | zero => omega
  | succ d ih =>
    rw [run]
    split
    · rename_i done
      exact decide_eq_true (ex s (leaf_cover disjoint done) (fun _ _ h => h))
    · rename_i more
      have hi := policy.valid s more
      apply List.all_eq_true.mpr
      intro j survives
      have hj := (survivors_iff.mp survives).1
      rw [← pick_budget hi hj]
      have progress := pick_progress hi hj
      apply ih (by omega) (pick_disjoint disjoint hj)
      exact fun x hx he => ex x hx (extends_pick.mp he).1

def certify (p : Problem) (y : Prices) (t : Rat) (policy : Policy p) : Bool :=
  run p y t policy (p.rows+1) (fun _ => false) (t - lower p y)

/-- With one step per row plus one final check, the search decides the
absence of a strictly cheaper exact cover. -/
theorem certify_iff (supp : Supported p) (policy : Policy p) (y : Prices) (t : Rat) :
    certify p y t policy = true ↔ ∀ x, Cover p x → t ≤ objective p x := by
  let root : Bits := fun _ => false
  have zero : budget p y t root = t - lower p y := by
    simp [budget, premium, root, qsum_zero, Rat.sub_eq_add_neg, Rat.add_zero]
  have depth : (remaining p root).length < p.rows+1 := by
    unfold remaining
    apply Nat.lt_succ_of_le
    simpa using List.length_filter_le (fun i => !covered p root i) (List.range p.rows)
  unfold certify
  rw [← zero]
  constructor
  · intro ok x hx
    exact run_sound supp ok x hx (by simp [Extends])
  · intro h
    exact run_complete depth (by simp [Disjoint, Hits]) (fun x hx _ => h x hx)

/-- For a threshold expressed in the original column costs, add the offset
once when converting it to a bound on the full objective. -/
theorem raw_threshold_iff (supp : Supported p) (policy : Policy p) (y : Prices) (t : Rat) :
    certify p y (p.offset + t) policy = true ↔
      ∀ x, Cover p x → t ≤ qsum p.cols (fun j => if x j then p.c j else 0) := by
  simp only [certify_iff supp, objective, Rat.add_le_add_left]

theorem optimal (supp : Supported p) (hx : Cover p x)
    (ok : certify p y (objective p x) policy = true) :
    Cover p x ∧ ∀ z, Cover p z → objective p x ≤ objective p z :=
  ⟨hx, (certify_iff supp policy y _).mp ok⟩

-- Two singleton columns of cost 1 and 2 compete with a joint column of
-- cost 4. Prices (-2,4) make the second singleton's reduced cost negative.
-- Equality at the cutoff is pruned, while the joint column requires a leaf check.
private def sample : Problem where
  rows := 2
  cols := 3
  a i j := decide (i = j ∨ j = 2)
  c j := if j = 0 then 1 else if j = 1 then 2 else 4
  offset := -1

example : certify sample (fun i => if i = 0 then -2 else 4) 2 (first sample) = true := by
  decide +kernel

example : certify sample (fun i => if i = 0 then -2 else 4) 3 (first sample) = false := by
  decide +kernel

end OptimizeProofs.Cover56

import OptimizeProofs.ReducedCore

/-!
Exact exclusion of a binary packing target by a tree of core assignments.
Every internal node combines independent extrema. They can come from
different leaves. Each bound must hold separately for every descendant.
-/

namespace OptimizeProofs.BatchBound

open ReducedCore

set_option autoImplicit false

structure Summary where
  low : Vector
  high : Vector
  best : Int
  least : Int

def point (p : Prices) (core : List Item) (xs : Bits) : Summary :=
  ⟨loads core xs, loads core xs, profit core xs, loss p core xs⟩

def combine (a b : Summary) : Summary :=
  ⟨fun i => min (a.low i) (b.low i), fun i => max (a.high i) (b.high i),
    max a.best b.best, min a.least b.least⟩

/-- Exact extrema are sufficient. Outward rounding also preserves these
inequalities and therefore the safety of the pruning rule. -/
structure Covers (s : Summary) (p : Prices) (core : List Item) (xs : Bits) : Prop where
  low : ∀ i, i < p.rows → s.low i ≤ loads core xs i
  high : ∀ i, i < p.rows → loads core xs i ≤ s.high i
  best : profit core xs ≤ s.best
  least : s.least ≤ loss p core xs

inductive Tree where
  | leaf (head : Bits) (rest : List Bits)
  | branch (l r : Tree)

def ranks : Tree → List Bits
  | .leaf head rest => head :: rest
  | .branch l r => ranks l ++ ranks r

def summarize (p : Prices) (core : List Item) (head : Bits) : List Bits → Summary
  | [] => point p core head
  | x::xs => combine (point p core x) (summarize p core head xs)

def summary (p : Prices) (core : List Item) : Tree → Summary
  | .leaf head rest => summarize p core head rest
  | .branch l r => combine (summary p core l) (summary p core r)

private theorem combine_covers {a b : Summary} {p : Prices} {core : List Item} {xs : Bits}
    (mem : Covers a p core xs ∨ Covers b p core xs) : Covers (combine a b) p core xs := by
  rcases mem with ⟨lo, hi, best, least⟩ | ⟨lo, hi, best, least⟩ <;> constructor
  all_goals try intro i h; have := lo i h; have := hi i h
  all_goals simp only [combine]; omega

theorem summary_covers (p : Prices) (core : List Item) {tree : Tree} {xs : Bits}
    (mem : xs ∈ ranks tree) : Covers (summary p core tree) p core xs := by
  have self : Covers (point p core xs) p core xs :=
    ⟨fun _ _ => Int.le_refl _, fun _ _ => Int.le_refl _, Int.le_refl _, Int.le_refl _⟩
  induction tree with
  | leaf head rest =>
    rw [summary]
    simp only [ranks] at mem
    induction rest with
    | nil =>
      simp only [List.mem_singleton] at mem
      subst head
      exact self
    | cons y ys ih =>
      rw [summarize]
      apply combine_covers
      by_cases eq : y = xs
      · subst y; exact Or.inl self
      · exact Or.inr (ih (by simpa [Ne.symm eq] using mem))
  | branch l r ihl ihr =>
    rw [summary]
    exact combine_covers ((List.mem_append.mp mem).imp ihl ihr)

private theorem value_mono {y a b : Vector} (n : Nat)
    (nonneg : ∀ i, i < n → 0 ≤ y i) (le : ∀ i, i < n → a i ≤ b i) :
    value y a n ≤ value y b n := by
  induction n with
  | zero => exact Int.le_refl _
  | succ n ih =>
    exact Int.add_le_add (ih (fun i hi => nonneg i (by omega)) (fun i hi => le i (by omega)))
      (Int.mul_le_mul_of_nonneg_left (le n (by omega)) (nonneg n (by omega)))

def available (p : Prices) (tail : List Item) (ys : Bits) : Vector :=
  fun i => p.capacity i - loads tail ys i

def unavoidable (p : Prices) (s : Summary) (remaining : Vector) : Int :=
  value p.y (fun i => max 0 (remaining i - s.high i)) p.rows

/-- Every feasible completion leaves at least this much priced slack,
even when the coordinatewise maxima occur at different leaves. -/
theorem slack_bound {p : Prices} {core tail : List Item} {s : Summary} {xs ys : Bits}
    (valid : Valid p) (covers : Covers s p core xs) (size : xs.length = core.length)
    (feas : Feasible p (core ++ tail) (xs ++ ys)) :
    unavoidable p s (available p tail ys) ≤ slack p (core ++ tail) (xs ++ ys) := by
  apply value_mono _ valid.nonneg
  intro i hi
  have cap := feas.2 i hi
  have high := covers.high i hi
  simp only [available, loads, total_append _ size] at cap high ⊢
  omega

/-- Disagreement and slack are separate summands of the exact gap.
Adding their lower bounds is sound even for unrelated minimizers. -/
theorem batch_loss {p : Prices} {core tail : List Item} {s : Summary}
    {xs ys : Bits} {target : Int} (valid : Valid p) (covers : Covers s p core xs)
    (size : xs.length = core.length) (feas : Feasible p (core ++ tail) (xs ++ ys))
    (reaches : target ≤ profit (core ++ tail) (xs ++ ys)) :
    s.least + unavoidable p s (available p tail ys) ≤
      budget p core tail target - loss p tail ys := by
  have eq := gap_identity p _ _ feas.1
  rw [loss_append p size] at eq
  have lower := slack_bound valid covers size feas
  have := covers.least
  have := Int.mul_le_mul_of_nonneg_left reaches (Int.le_of_lt valid.positive)
  unfold budget
  omega

def prune (p : Prices) (core tail : List Item) (target : Int) (ys : Bits) (s : Summary) : Bool :=
  let remaining := available p tail ys
  (List.range p.rows).any (fun i => decide (remaining i < s.low i)) ||
    decide (s.best < target - profit tail ys) ||
    decide (budget p core tail target - loss p tail ys < s.least + unavoidable p s remaining)

theorem prune_sound {p : Prices} {core tail : List Item} {s : Summary}
    {xs ys : Bits} {target : Int} (valid : Valid p) (covers : Covers s p core xs)
    (size : xs.length = core.length) (blocked : prune p core tail target ys s = true)
    (feas : Feasible p (core ++ tail) (xs ++ ys)) :
    profit (core ++ tail) (xs ++ ys) < target := by
  simp only [prune, Bool.or_eq_true, List.any_eq_true, List.mem_range, decide_eq_true_eq] at blocked
  rcases blocked with (⟨i, hi, small⟩ | small) | small
  · have row := feas.2 i hi
    have low := covers.low i hi
    simp only [available, loads, total_append _ size] at row low small
    omega
  · have best := covers.best
    simp only [profit, total_append _ size] at best small ⊢
    omega
  · exact Int.lt_of_not_ge (fun reaches =>
      Int.not_lt_of_ge (batch_loss valid covers size feas reaches) small)

theorem raise_target {p : Prices} {core tail : List Item} {ys : Bits} {s : Summary}
    {old new : Int} (valid : Valid p) (raise : old ≤ new)
    (blocked : prune p core tail old ys s = true) : prune p core tail new ys s = true := by
  have := Int.mul_le_mul_of_nonneg_left raise (Int.le_of_lt valid.positive)
  simp only [prune, Bool.or_eq_true, decide_eq_true_eq, budget] at blocked ⊢
  rcases blocked with (h | h) | h
  · exact Or.inl (Or.inl h)
  · exact Or.inl (Or.inr (by omega))
  · apply Or.inr
    apply decide_eq_true
    have := of_decide_eq_true h
    omega

def Sized (core : List Item) (tree : Tree) : Prop :=
  ∀ xs ∈ ranks tree, xs.length = core.length

def Excludes (p : Prices) (core tail : List Item) (target : Int) (ys : Bits) (tree : Tree) : Prop :=
  ∀ xs ∈ ranks tree, Feasible p (core ++ tail) (xs ++ ys) →
    profit (core ++ tail) (xs ++ ys) < target

theorem batch_excludes {p : Prices} {core tail : List Item} {tree : Tree}
    {ys : Bits} {target : Int} (valid : Valid p) (sized : Sized core tree)
    (blocked : prune p core tail target ys (summary p core tree) = true) :
    Excludes p core tail target ys tree :=
  fun xs hx => prune_sound valid (summary_covers p core hx) (sized xs hx) blocked

def misses (p : Prices) (core tail : List Item) (target : Int) (ys xs : Bits) : Bool :=
  decide (profit core xs < target - profit tail ys) ||
    (List.range p.rows).any (fun i => decide (available p tail ys i < loads core xs i))

theorem misses_iff (p : Prices) {core tail : List Item} {xs ys : Bits} {target : Int}
    (size : xs.length = core.length) (len : ys.length = tail.length) :
    misses p core tail target ys xs = true ↔
      (Feasible p (core ++ tail) (xs ++ ys) → profit (core ++ tail) (xs ++ ys) < target) := by
  simp only [misses, Bool.or_eq_true, List.any_eq_true, List.mem_range, decide_eq_true_eq]
  constructor
  · rintro (small | ⟨i, hi, overload⟩) feas
    · simp only [profit, total_append _ size] at small ⊢
      omega
    · have row := feas.2 i hi
      simp only [available, loads, total_append _ size] at row overload
      omega
  · intro below
    apply Classical.byContradiction
    intro keep
    rw [not_or] at keep
    have feas : Feasible p (core ++ tail) (xs ++ ys) := by
      refine ⟨by simp [size, len], ?_⟩
      intro i hi
      have row : loads core xs i ≤ available p tail ys i :=
        Int.le_of_not_gt (fun h => keep.2 ⟨i, hi, h⟩)
      simp only [available, loads, total_append _ size] at row ⊢
      omega
    have h := below feas
    have enough := keep.1
    simp only [profit, total_append _ size] at h enough
    omega

def leafCheck (p : Prices) (core tail : List Item) (target : Int) (ys head : Bits)
    (rest : List Bits) : Bool :=
  prune p core tail target ys (summarize p core head rest) ||
    (head :: rest).all (misses p core tail target ys)

theorem leaf_iff {p : Prices} {core tail : List Item} {head ys : Bits} {rest : List Bits}
    {target : Int} (valid : Valid p) (sized : Sized core (.leaf head rest))
    (len : ys.length = tail.length) :
    leafCheck p core tail target ys head rest = true ↔
      Excludes p core tail target ys (.leaf head rest) := by
  simp only [leafCheck, Bool.or_eq_true, List.all_eq_true]
  constructor
  · rintro (blocked | all)
    · exact batch_excludes valid sized blocked
    · exact fun x hx => (misses_iff p (sized x hx) len).mp (all x hx)
  · exact fun h => Or.inr (fun x hx => (misses_iff p (sized x hx) len).mpr (h x hx))

theorem split_iff (p : Prices) (core tail : List Item) (target : Int) (ys : Bits) (l r : Tree) :
    Excludes p core tail target ys (.branch l r) ↔
      Excludes p core tail target ys l ∧ Excludes p core tail target ys r := by
  simp only [Excludes, ranks, List.mem_append]
  exact ⟨fun h => ⟨fun x hx => h x (Or.inl hx), fun x hx => h x (Or.inr hx)⟩,
    fun h x hx => hx.elim (h.1 x) (h.2 x)⟩

/-- An exhaustive partition gives the same answer as the v54 bit mask.
The leaves may occur in any order. Duplicates only add work. -/
theorem query_iff (p : Prices) {core tail : List Item} {tree : Tree} {order : List Bits}
    (all : Complete core (ranks tree)) (ranked : Complete core order) (target : Int)
    {ys : Bits} (len : ys.length = tail.length) :
    query p core tail order target ys = 0 ↔ Excludes p core tail target ys tree := by
  simp only [ReducedCore.query_iff p ranked target len, Excludes, all _]

abbrev Check := Nat → Option Nat

/-- Success returns leftover work. An exhausted check cannot succeed. -/
def spend (f : Check) : Check
  | 0 => none
  | n+1 => f n

def both (f g : Check) : Check := fun n => (f n).bind g

def Accounts (f : Check) (work : Nat) (claim : Prop) : Prop :=
  ∀ n left, f n = some left ↔ claim ∧ work + left = n

private theorem spend_iff {f : Check} {work : Nat} {claim : Prop}
    (ok : Accounts f work claim) : Accounts (spend f) (1 + work) claim := by
  intro n left
  cases n with
  | zero => simp [spend]
  | succ n =>
    rw [spend, ok]
    exact and_congr_right (fun _ => by omega)

private theorem both_iff {f g : Check} {m n : Nat} {P Q : Prop}
    (a : Accounts f m P) (b : Accounts g n Q) :
    Accounts (both f g) (m+n) (P ∧ Q) := by
  intro fuel left
  unfold Accounts at a b
  simp only [both, Option.bind_eq_some_iff, a, b]
  constructor
  · rintro ⟨mid, ⟨hp, left₁⟩, hq, left₂⟩
    exact ⟨⟨hp, hq⟩, by omega⟩
  · rintro ⟨⟨hp, hq⟩, cost⟩
    exact ⟨n + left, ⟨hp, by omega⟩, hq, rfl⟩

private theorem one_iff {b : Bool} {P : Prop} (ok : b = true ↔ P) :
    Accounts (spend (if b then some else fun _ => none)) 1 P := by
  intro fuel left
  cases fuel with
  | zero => simp [spend]
  | succ n =>
    rw [spend]
    split
    · rename_i h
      simp [ok.mp h]
      omega
    · rename_i h
      simp [mt ok.mpr h]

def visits (p : Prices) (core tail : List Item) (target : Int) (ys : Bits) : Tree → Nat
  | .leaf _ _ => 1
  | .branch l r =>
    if prune p core tail target ys (summary p core (.branch l r)) then 1 else
      1 + (visits p core tail target ys l + visits p core tail target ys r)

def run (p : Prices) (core tail : List Item) (target : Int) (ys : Bits) : Tree → Check
  | .leaf head rest => spend (if leafCheck p core tail target ys head rest then some else fun _ => none)
  | .branch l r =>
    if prune p core tail target ys (summary p core (.branch l r)) then spend some else
      spend (both (run p core tail target ys l) (run p core tail target ys r))

theorem run_iff {p : Prices} {core tail : List Item} {tree : Tree} {ys : Bits}
    (valid : Valid p) (sized : Sized core tree) (len : ys.length = tail.length) (target : Int) :
    Accounts (run p core tail target ys tree) (visits p core tail target ys tree)
      (Excludes p core tail target ys tree) := by
  induction tree with
  | leaf head rest =>
    rw [run, visits]
    exact one_iff (leaf_iff valid sized len)
  | branch l r ihl ihr =>
    rw [run, visits]
    split
    · rename_i blocked
      have done := batch_excludes valid sized blocked
      exact one_iff (b := true) (by simp [done])
    · rw [split_iff]
      exact spend_iff (both_iff
        (ihl (fun xs hx => sized xs (by simp [ranks, hx])))
        (ihr (fun xs hx => sized xs (by simp [ranks, hx]))))


/-- Any auxiliary multiplier uses the original scale and capacities. -/
def price (p : Prices) (y : Vector) : Prices := { p with y }

def Admissible (p : Prices) (extra : List Vector) : Prop :=
  ∀ y ∈ p.y :: extra, Valid (price p y)

def upper (p : Prices) (core tail : List Item) (ys : Bits) :=
  p.scale * profit tail ys + value p.y (available p tail ys) p.rows + potential p core

private theorem potential_append (p : Prices) (core tail : List Item) :
    potential p (core ++ tail) = potential p core + potential p tail := by
  induction core <;> simp [potential, *, Int.add_assoc]

/-- Repricing residual capacities and free columns is exactly the same as
subtracting the fixed tail's disagreement penalties from the root bound. -/
theorem batch_identity (p : Prices) (core : List Item) {tail : List Item} {ys : Bits}
    (len : ys.length = tail.length) :
    upper p core tail ys = ceiling p (core ++ tail) - loss p tail ys := by
  have eq := gap_identity p tail ys len
  unfold upper ceiling available
  unfold slack ceiling at eq
  rw [potential_append]
  omega

def skip (p : Prices) (extra : List Vector) (core tail : List Item) (target : Int) (ys : Bits) :=
  extra.any (fun y => decide (upper (price p y) core tail ys < p.scale * target))

theorem skip_sound {p : Prices} {extra : List Vector} {core tail : List Item} {tree : Tree}
    {ys : Bits} {target : Int} (valid : Admissible p extra) (sized : Sized core tree)
    (len : ys.length = tail.length) (blocked : skip p extra core tail target ys = true) :
    Excludes p core tail target ys tree := by
  intro xs hx feas
  simp only [skip, List.any_eq_true, decide_eq_true_eq] at blocked
  obtain ⟨y, hy, small⟩ := blocked
  rw [batch_identity _ _ len] at small
  have vy := valid y (List.mem_cons_of_mem _ hy)
  apply Classical.byContradiction
  intro reaches
  have h := tail_budget vy (sized xs hx) (show Feasible (price p y) _ _ from feas)
    (Int.le_of_not_gt reaches)
  unfold budget at h
  change _ ≤ _ - p.scale * _ at h
  omega

/-- Count a box only if the auxiliary price test left this tail open. -/
def boxes (p : Prices) (extra : List Vector) (core tail : List Item) (target : Int)
    (tree : Tree) : List Bits → Nat
  | [] => 0
  | ys::rest =>
    (if skip p extra core tail target ys then 0 else visits p core tail target ys tree)
      + boxes p extra core tail target tree rest

def scan (p : Prices) (extra : List Vector) (core tail : List Item) (target : Int)
    (tree : Tree) : List Bits → Check
  | [] => some
  | ys::rest =>
    both (if skip p extra core tail target ys then some else run p core tail target ys tree)
      (scan p extra core tail target tree rest)

private theorem zero_iff {claim : Prop} (h : claim) : Accounts some 0 claim := by
  intro fuel left
  simp [h, eq_comm]

theorem scan_iff {p : Prices} {extra : List Vector} {core tail : List Item} {tree : Tree}
    (valid : Admissible p extra) (sized : Sized core tree) {tests : List Bits}
    (lengths : ∀ ys ∈ tests, ys.length = tail.length) (target : Int) :
    Accounts (scan p extra core tail target tree tests)
      (boxes p extra core tail target tree tests)
      (∀ ys ∈ tests, Excludes p core tail target ys tree) := by
  induction tests with
  | nil => exact zero_iff (by simp)
  | cons ys tests ih =>
    have len := lengths ys (by simp)
    have next := ih (fun y hy => lengths y (List.mem_cons_of_mem _ hy))
    rw [scan, boxes, List.forall_mem_cons]
    apply both_iff _ next
    split
    · rename_i blocked
      exact zero_iff (skip_sound valid sized len blocked)
    · exact run_iff (valid p.y (by simp)) sized len target

def choices (p : Prices) (core tail : List Item) (target : Int) :=
  tails p tail (budget p core tail target)

theorem replay_iff {p : Prices} {extra : List Vector} {core tail : List Item} {tree : Tree}
    (valid : Admissible p extra) (all : Complete core (ranks tree))
    (ordered : Ordered p tail) (target : Int) :
    Accounts (scan p extra core tail target tree (choices p core tail target))
      (boxes p extra core tail target tree (choices p core tail target))
      (Below p (core ++ tail) target) := by
  have vp : Valid p := valid p.y (by simp)
  have sized : Sized core tree := fun x hx => (all x).mp hx
  have lengths (ys : Bits) (hy : ys ∈ choices p core tail target) : ys.length = tail.length :=
    ((tails_iff ordered _ ys).mp hy).1
  have spec := scan_iff valid sized lengths target
  intro fuel left
  rw [spec, ← ReducedCore.replay_iff vp ordered all]
  simp only [replay, List.all_eq_true, decide_eq_true_eq, choices]
  apply and_congr_left
  intro _
  exact forall_congr' (fun y => forall_congr' (fun hy =>
    (query_iff p all all target (lengths y hy)).symm))


theorem visits_mono {p : Prices} {old new : Int} (valid : Valid p) (raise : old ≤ new)
    (core tail : List Item) (ys : Bits) (tree : Tree) :
    visits p core tail new ys tree ≤ visits p core tail old ys tree := by
  induction tree with
  | leaf _ _ => simp [visits]
  | branch l r ihl ihr =>
    rw [visits, visits]
    by_cases h : prune p core tail old ys (summary p core (.branch l r)) = true
    · simp only [h, raise_target valid raise h, ↓reduceIte, Nat.le_refl]
    · rw [ite_eq_right h]
      split <;> omega

/-- Extra prices can only remove box queries for the same list of tails.
Their own evaluation cost is separate from this count. -/
theorem boxes_mono {xs ys : List Vector} (more : xs ⊆ ys) (p : Prices)
    (core tail : List Item) (target : Int) (tree : Tree) (tests : List Bits) :
    boxes p ys core tail target tree tests ≤ boxes p xs core tail target tree tests := by
  induction tests with
  | nil => simp [boxes]
  | cons bits tests ih =>
    rw [boxes, boxes]
    apply Nat.add_le_add _ ih
    by_cases old : skip p xs core tail target bits = true
    · have new : skip p ys core tail target bits = true := by
        simp only [skip, List.any_eq_true] at old ⊢
        obtain ⟨y, hy, small⟩ := old
        exact ⟨y, more hy, small⟩
      simp [old, new]
    · rw [ite_eq_right old]
      split <;> omega

def checkPrices (p : Prices) (extra : List Vector) : Bool :=
  decide (0 < p.scale) && (p.y :: extra).all
    (fun y => (List.range p.rows).all (fun i => decide (0 ≤ y i)))

theorem checkPrices_iff (p : Prices) (extra : List Vector) :
    checkPrices p extra = true ↔ Admissible p extra := by
  simp only [checkPrices, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true, List.mem_range]
  exact ⟨fun h y hy => ⟨h.1, h.2 y hy⟩, fun h =>
    ⟨(h p.y (by simp)).positive, fun y hy => (h y hy).nonneg⟩⟩

def work (p : Prices) (extra : List Vector) (core tail : List Item) (target : Int) (tree : Tree) :=
  boxes p extra core tail target tree (choices p core tail target)

def verify (p : Prices) (extra : List Vector) (core tail : List Item) (target : Int)
    (tree : Tree) (tailLimit boxLimit : Nat) : Bool :=
  let tests := choices p core tail target
  checkPrices p extra && decide (tests.length ≤ tailLimit) &&
    (scan p extra core tail target tree tests boxLimit).isSome

theorem verify_iff (p : Prices) (extra : List Vector) {core tail : List Item} {tree : Tree}
    (all : Complete core (ranks tree)) (ordered : Ordered p tail)
    (target : Int) (tailLimit boxLimit : Nat) :
    verify p extra core tail target tree tailLimit boxLimit = true ↔
      Admissible p extra ∧ (choices p core tail target).length ≤ tailLimit ∧
      work p extra core tail target tree ≤ boxLimit ∧ Below p (core ++ tail) target := by
  simp only [verify, Bool.and_eq_true, checkPrices_iff, decide_eq_true_eq, Option.isSome_iff_exists]
  constructor
  · rintro ⟨⟨valid, enough⟩, left, ok⟩
    obtain ⟨below, cost⟩ := (replay_iff valid all ordered target boxLimit left).mp ok
    exact ⟨valid, enough, by unfold work; omega, below⟩
  · rintro ⟨valid, enough, fits, below⟩
    refine ⟨⟨valid, enough⟩, boxLimit - work p extra core tail target tree, ?_⟩
    exact (replay_iff valid all ordered target boxLimit _).mpr ⟨below, by unfold work at *; omega⟩

theorem interrupted (p : Prices) (extra : List Vector) {core tail : List Item} {tree : Tree}
    (all : Complete core (ranks tree)) (ordered : Ordered p tail)
    {target : Int} {tailLimit boxLimit : Nat}
    (short : tailLimit < (choices p core tail target).length ∨
      boxLimit < work p extra core tail target tree) :
    verify p extra core tail target tree tailLimit boxLimit = false := by
  apply Bool.eq_false_iff.mpr
  intro ok
  obtain ⟨_, enough, fits, _⟩ := (verify_iff p extra all ordered ..).mp ok
  omega

/-- An executable default partition, stopping after a chosen depth.
The verification theorem above allows any complete partition. -/
def partition : Nat → List Bits → Tree
  | _, [] => .leaf [] []
  | 0, x::xs => .leaf x xs
  | n+1, x::xs =>
    let k := xs.length / 2
    match xs.drop k with
    | [] => .leaf x xs
    | y::ys => .branch (partition n (x::xs.take k)) (partition n (y::ys))

theorem partition_ranks (depth : Nat) (head : Bits) (rest : List Bits) :
    ranks (partition depth (head::rest)) = head::rest := by
  induction depth generalizing head rest with
  | zero => rfl
  | succ n ih =>
    rw [partition]
    split
    · rfl
    · rename_i y ys h
      rw [ranks, ih, ih, ← h, List.cons_append, List.take_append_drop]

def index (core : List Item) (depth : Nat) := partition depth (assignments core.length)

theorem index_complete (core : List Item) (depth : Nat) :
    Complete core (ranks (index core depth)) := by
  have mem := (assignments_iff (List.replicate core.length false) core.length).mpr
    (List.length_replicate ..)
  unfold index
  cases h : assignments core.length with
  | nil => simp [h] at mem
  | cons x xs =>
    rw [partition_ranks, ← h]
    exact fun _ => assignments_iff _ _

def certify (p : Prices) (extra : List Vector) (as : List Item) (target : Int)
    (width depth tailLimit boxLimit : Nat) :=
  let sorted := orderedItems p as
  let core := sorted.take width
  verify p extra core (sorted.drop width) target (index core depth) tailLimit boxLimit

theorem bound {p : Prices} {extra : List Vector} {as : List Item}
    {target : Int} {width depth tailLimit boxLimit : Nat}
    (ok : certify p extra as target width depth tailLimit boxLimit = true)
    (offset : Rat) {xs : Bits} (feas : Feasible p as xs) :
    offset - ((target - 1 : Int) : Rat) ≤ cost offset as xs := by
  have sorted : Ordered p ((orderedItems p as).drop width) := (orderedItems_sorted p as).drop
  have perm : (orderedItems p as).Perm as := List.mergeSort_perm _ _
  have below := ((verify_iff p extra (index_complete ((orderedItems p as).take width) depth)
    sorted target tailLimit boxLimit).mp ok).2.2.2
  rw [List.take_append_drop] at below
  obtain ⟨ys, size, same⟩ := transport perm.symm xs feas.1
  have mapped : Feasible p (orderedItems p as) ys := by
    refine ⟨size, ?_⟩
    intro i hi
    have row := feas.2 i hi
    unfold loads at row ⊢
    rwa [same] at row
  have h := Rat.intCast_le_intCast.mpr (Int.le_sub_one_of_lt (below ys mapped))
  unfold cost profit
  rw [same, Rat.sub_eq_add_neg, Rat.sub_eq_add_neg]
  exact Rat.add_le_add_left.mpr (Rat.neg_le_neg h)

theorem optimal {p : Prices} {extra : List Vector} {as : List Item}
    {target : Int} {width depth tailLimit boxLimit : Nat}
    (ok : certify p extra as target width depth tailLimit boxLimit = true)
    (offset : Rat) {xs : Bits} (feas : Feasible p as xs) (matchValue : profit as xs = target - 1) :
    Feasible p as xs ∧ ∀ ys, Feasible p as ys → cost offset as xs ≤ cost offset as ys := by
  refine ⟨feas, ?_⟩
  intro ys hy
  rw [cost, matchValue]
  exact bound ok offset hy

end OptimizeProofs.BatchBound

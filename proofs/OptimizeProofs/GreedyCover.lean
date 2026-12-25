import OptimizeProofs.SafeStart

/-!
How far a greedy set cover can be from the best one, for every input.

A step takes any column whose cost per newly covered row is at most `β` times the least one. The
cover then costs at most `β * H d` times any fractional cover, where no column covers more than `d`
rows and `H d = 1 + 1/2 + ... + 1/d` (Johnson 1974, Lovász 1975, Chvátal 1979 for `β = 1`). So the
linear relaxation is no further from the optimum either. Later steps of any kind keep the
guarantee, as long as they only replace a cover by one that is no dearer.
-/

namespace OptimizeProofs.GreedyCover

variable {α : Type} [DecidableEq α]

structure Column (α : Type) where
  cost : Rat
  rows : List α

/-- Rows of `U` that the column covers, and those that it leaves. -/
def hit (c : Column α) (U : List α) : List α := U.filter (· ∈ c.rows)
def left (c : Column α) (U : List α) : List α := U.filter (· ∉ c.rows)

def total : List (Column α) → Rat
  | [] => 0
  | c :: cs => c.cost + total cs

def Covers (cs : List (Column α)) (U : List α) : Prop := ∀ e ∈ U, ∃ c ∈ cs, e ∈ c.rows

/-- Runs of the greedy method on the open rows `U`, with any rule that is wrong by at most the factor `β`. -/
inductive Run (cols : List (Column α)) (β : Rat) : List α → List (Column α) → Prop
  | done : Run cols β [] []
  | step {U c cs} (member : c ∈ cols) (useful : 0 < (hit c U).length)
      (cheap : ∀ s ∈ cols, c.cost * (hit s U).length ≤ β * s.cost * (hit c U).length)
      (rest : Run cols β (left c U) cs) : Run cols β U (c :: cs)

def H : Nat → Rat
  | 0 => 0
  | n + 1 => H n + 1 / ((n : Rat) + 1)

def sum (f : α → Rat) : List α → Rat
  | [] => 0
  | e :: U => f e + sum f U

/-- What a row pays: its part of the cost of the column that covers it first. -/
def price : List (Column α) → List α → α → Rat
  | [], _, _ => 0
  | c :: cs, U, e => if e ∈ c.rows then c.cost / (hit c U).length else price cs (left c U) e

theorem sum_split (f : α → Rat) (c : Column α) (U : List α) : sum f U = sum f (hit c U) + sum f (left c U) := by
  induction U with
  | nil => simp [hit, left, sum]; grind
  | cons e U ih => by_cases h : e ∈ c.rows <;> simp [hit, left, sum, h] at * <;> grind

omit [DecidableEq α] in
theorem sum_congr {f g : α → Rat} {U : List α} (h : ∀ e ∈ U, f e = g e) : sum f U = sum g U := by
  induction U with
  | nil => rfl
  | cons e U ih => simp [sum, h e (by simp), ih (fun x hx => h x (by simp [hx]))]

omit [DecidableEq α] in
theorem sum_const (r : Rat) (U : List α) : sum (fun _ => r) U = U.length * r := by
  induction U with
  | nil => simp [sum]
  | cons e U ih => simp [sum, ih]; grind

theorem mem_hit {c : Column α} {U : List α} {e : α} : e ∈ hit c U ↔ e ∈ U ∧ e ∈ c.rows := by simp [hit]
theorem mem_left {c : Column α} {U : List α} {e : α} : e ∈ left c U ↔ e ∈ U ∧ e ∉ c.rows := by simp [left]

/-- The rows pay the whole cost. -/
theorem price_total {cols : List (Column α)} {β : Rat} {U : List α} {cs : List (Column α)} (run : Run cols β U cs) :
    sum (price cs U) U = total cs := by
  induction run with
  | done => rfl
  | @step U c cs member useful cheap rest ih =>
    rw [sum_split _ c, total, ← ih]
    have a : sum (price (c :: cs) U) (hit c U) = c.cost := by
      rw [sum_congr (g := fun _ => c.cost / (hit c U).length) (fun e he => by simp [price, (mem_hit.mp he).2]), sum_const]
      have : ((hit c U).length : Rat) ≠ 0 := by exact_mod_cast Nat.pos_iff_ne_zero.mp useful
      grind
    have b : sum (price (c :: cs) U) (left c U) = sum (price cs (left c U)) (left c U) :=
      sum_congr (fun e he => by simp [price, (mem_left.mp he).2])
    rw [a, b]

theorem recip_pos {k : Rat} (h : 0 < k) : 0 < 1 / k := by
  rw [Rat.div_def, Rat.one_mul]; exact Rat.inv_pos.mpr h

theorem recip_le {a b : Rat} (ha : 0 < a) (h : a ≤ b) : 1 / b ≤ 1 / a := by
  have hb : 0 < b := by grind
  have x := recip_pos ha
  have y := recip_pos hb
  have p := Rat.mul_le_mul_of_nonneg_right (Rat.mul_le_mul_of_nonneg_right h (Rat.le_of_lt x)) (Rat.le_of_lt y)
  have e1 : a * (1 / a) * (1 / b) = 1 / b := by grind
  have e2 : b * (1 / a) * (1 / b) = 1 / a := by grind
  rwa [e1, e2] at p

theorem H_nonneg (n : Nat) : 0 ≤ H n := by
  induction n with
  | zero => simp [H]
  | succ n ih =>
    have := recip_pos (k := (n : Rat) + 1) (by exact_mod_cast Nat.succ_pos n)
    simp only [H]; grind

theorem H_mono {a b : Nat} (h : a ≤ b) : H a ≤ H b := by
  induction h with
  | refl => exact Rat.le_refl
  | @step n _ ih =>
    have := recip_pos (k := (n : Rat) + 1) (by exact_mod_cast Nat.succ_pos n)
    simp only [H]; grind

/-- `t` rows at the price `1 / k` fit between two harmonic numbers. -/
theorem H_gap (a t k : Nat) (hk : a + t ≤ k) : (t : Rat) * (1 / (k : Rat)) + H a ≤ H (a + t) := by
  induction t with
  | zero => simp; grind
  | succ t ih =>
    have before := ih (by omega)
    have n0 : (0 : Rat) < ((a + t : Nat) : Rat) + 1 := by exact_mod_cast Nat.succ_pos (a + t)
    have le : ((a + t : Nat) : Rat) + 1 ≤ k := by exact_mod_cast hk
    have inv := recip_le n0 le
    have e : ((t + 1 : Nat) : Rat) * (1 / (k : Rat)) = t * (1 / (k : Rat)) + 1 / (k : Rat) := by push_cast; grind
    show _ ≤ H (a + t + 1)
    simp only [H]; rw [e]; grind

theorem length_split (c : Column α) (U : List α) : (hit c U).length + (left c U).length = U.length := by
  induction U with
  | nil => rfl
  | cons e U ih => by_cases h : e ∈ c.rows <;> simp [hit, left, h] at * <;> omega

theorem swap_left (s c : Column α) (U : List α) : left c (hit s U) = hit s (left c U) := by
  simp only [hit, left, List.filter_filter]; congr; funext e; exact Bool.and_comm _ _

variable {cols : List (Column α)} {β : Rat} {U : List α} {cs : List (Column α)}

/-- No column has to bear more than its cost times the harmonic number of its open rows. -/
theorem price_bound (run : Run cols β U cs) (hβ : 0 ≤ β) {s : Column α} (hs : s ∈ cols) (cost : 0 ≤ s.cost) :
    sum (price cs U) (hit s U) ≤ β * s.cost * H (hit s U).length := by
  induction run with
  | done => simp [hit, sum, H]
  | @step U c cs member useful cheap rest ih =>
    have len := length_split c (hit s U)
    rw [swap_left] at len
    rw [sum_split _ c, swap_left]
    have a : sum (price (c :: cs) U) (hit c (hit s U)) = (hit c (hit s U)).length * (c.cost / (hit c U).length) := by
      rw [sum_congr (g := fun _ => c.cost / (hit c U).length) (fun e he => by simp [price, (mem_hit.mp he).2]), sum_const]
    have b : sum (price (c :: cs) U) (hit s (left c U)) = sum (price cs (left c U)) (hit s (left c U)) :=
      sum_congr (fun e he => by simp [price, (mem_left.mp (mem_hit.mp he).1).2])
    rw [a, b]
    generalize ht : (hit c (hit s U)).length = t at *
    generalize ha : (hit s (left c U)).length = r at *
    have bs : 0 ≤ β * s.cost := Rat.mul_nonneg hβ cost
    by_cases t0 : t = 0
    · subst t0
      have : (hit s U).length = r := by omega
      rw [this]; simp; grind
    have le := cheap s hs
    generalize hk : (hit s U).length = k at *
    generalize hn : (hit c U).length = n at *
    have k0 : (0 : Rat) < k := by exact_mod_cast (by omega : 0 < k)
    have n0 : (0 : Rat) < n := by exact_mod_cast useful
    have t1 : (0 : Rat) ≤ t := by exact_mod_cast Nat.zero_le t
    have unit : c.cost / (n : Rat) ≤ β * s.cost * (1 / (k : Rat)) := by
      have m := Rat.mul_le_mul_of_nonneg_right (Rat.mul_le_mul_of_nonneg_right le (Rat.le_of_lt (recip_pos k0))) (Rat.le_of_lt (recip_pos n0))
      have e1 : c.cost * k * (1 / (k : Rat)) * (1 / (n : Rat)) = c.cost / n := by grind
      have e2 : β * s.cost * n * (1 / (k : Rat)) * (1 / (n : Rat)) = β * s.cost * (1 / (k : Rat)) := by grind
      rwa [e1, e2] at m
    have gap := Rat.mul_le_mul_of_nonneg_left (H_gap r t k (by omega)) bs
    have paid := Rat.mul_le_mul_of_nonneg_left unit t1
    rw [show k = r + t by omega]
    grind

theorem price_nonneg (run : Run cols β U cs) (cost : ∀ s ∈ cols, 0 ≤ s.cost) (e : α) : 0 ≤ price cs U e := by
  induction run with
  | done => simp [price]
  | @step U c cs member useful cheap rest ih =>
    simp only [price]; split
    · have := recip_pos (k := ((hit c U).length : Rat)) (by exact_mod_cast useful)
      have := Rat.mul_nonneg (cost c member) (Rat.le_of_lt this)
      grind
    · exact ih

/-! Fractional covers: columns with weights that add up to at least one on every row. -/

def value : List (Column α × Rat) → Rat
  | [] => 0
  | (c, w) :: X => w * c.cost + value X

def weight : List (Column α × Rat) → α → Rat
  | [], _ => 0
  | (c, w) :: X, e => (if e ∈ c.rows then w else 0) + weight X e

structure Fractional (cols : List (Column α)) (U : List α) (X : List (Column α × Rat)) : Prop where
  member : ∀ p ∈ X, p.1 ∈ cols ∧ 0 ≤ p.2
  enough : ∀ e ∈ U, 1 ≤ weight X e

theorem sum_weight (y : α → Rat) (c : Column α) (w : Rat) (X : List (Column α × Rat)) (U : List α) :
    sum (fun e => y e * weight ((c, w) :: X) e) U = w * sum y (hit c U) + sum (fun e => y e * weight X e) U := by
  induction U with
  | nil => simp [sum, hit]; grind
  | cons e U ih => by_cases h : e ∈ c.rows <;> simp [sum, hit, weight, h] at * <;> grind

/-- Weak duality: prices that no column exceeds pay for no more than any fractional cover costs. -/
theorem duality {y : α → Rat} {r : Rat} {X : List (Column α × Rat)} (y0 : ∀ e, 0 ≤ y e)
    (fit : ∀ s ∈ cols, sum y (hit s U) ≤ r * s.cost) (X0 : Fractional cols U X) : sum y U ≤ r * value X := by
  have up : sum y U ≤ sum (fun e => y e * weight X e) U := by
    have := X0.enough
    clear fit X0
    induction U with
    | nil => simp [sum]
    | cons e U ih =>
      have a := Rat.mul_le_mul_of_nonneg_left (this e (by simp)) (y0 e)
      have b := ih (fun x hx => this x (by simp [hx]))
      simp only [sum]; grind
  have down : sum (fun e => y e * weight X e) U ≤ r * value X := by
    have := X0.member
    clear X0 up
    induction X with
    | nil => simp only [weight, value]; rw [sum_congr (g := fun _ => 0) (by simp), sum_const]; grind
    | cons p X ih =>
      obtain ⟨c, w⟩ := p
      have ⟨hc, hw⟩ := this (c, w) (by simp)
      have a := Rat.mul_le_mul_of_nonneg_left (fit c hc) hw
      have b := ih (fun x hx => this x (by simp [hx]))
      rw [sum_weight]; simp only [value]; grind
  exact Rat.le_trans up down

/-- The greedy cover against every fractional cover, hence against the linear relaxation. -/
theorem greedy_fractional (run : Run cols β U cs) (hβ : 0 ≤ β) (cost : ∀ s ∈ cols, 0 ≤ s.cost) {d : Nat}
    (width : ∀ s ∈ cols, (hit s U).length ≤ d) {X : List (Column α × Rat)} (hX : Fractional cols U X) :
    total cs ≤ β * H d * value X := by
  rw [← price_total run]
  refine duality (price_nonneg run cost) (fun s hs => ?_) hX
  have a := price_bound run hβ hs (cost s hs)
  have b := Rat.mul_le_mul_of_nonneg_left (H_mono (width s hs)) (Rat.mul_nonneg hβ (cost s hs))
  grind

theorem run_covers (run : Run cols β U cs) : Covers cs U ∧ ∀ c ∈ cs, c ∈ cols := by
  induction run with
  | done => simp [Covers]
  | @step U c cs member useful cheap rest ih =>
    refine ⟨fun e he => ?_, fun x hx => ?_⟩
    · by_cases h : e ∈ c.rows
      · exact ⟨c, by simp, h⟩
      · obtain ⟨x, hx, hr⟩ := ih.1 e (mem_left.mpr ⟨he, h⟩)
        exact ⟨x, by simp [hx], hr⟩
    · rcases List.mem_cons.mp hx with rfl | hx
      · exact member
      · exact ih.2 x hx

/-- A cover is a fractional cover with weights one. -/
theorem whole {xs : List (Column α)} (sub : ∀ c ∈ xs, c ∈ cols) (h : Covers xs U) :
    Fractional cols U (xs.map (·, 1)) ∧ value (xs.map (·, 1)) = total xs := by
  have pos : ∀ (ys : List (Column α)) (e : α), 0 ≤ weight (ys.map (·, 1)) e := by
    intro ys e
    induction ys with
    | nil => simp [weight]
    | cons c ys ih => simp only [List.map_cons, weight]; split <;> grind
  refine ⟨⟨?_, ?_⟩, ?_⟩
  · intro p hp
    obtain ⟨c, hc, rfl⟩ := List.mem_map.mp hp
    exact ⟨sub c hc, show (0 : Rat) ≤ 1 by decide⟩
  · intro e he
    obtain ⟨c, hc, hr⟩ := h e he
    clear h sub
    induction xs with
    | nil => cases hc
    | cons x xs ih =>
      simp only [List.map_cons, weight]
      rcases List.mem_cons.mp hc with rfl | hc
      · have := pos xs e; simp [hr]; grind
      · have := ih hc; split <;> grind
  · clear h sub
    induction xs with
    | nil => rfl
    | cons x xs ih => simp only [List.map_cons, value, total, ih]; grind

/-- The greedy cover against every cover. -/
theorem greedy_ratio (run : Run cols β U cs) (hβ : 0 ≤ β) (cost : ∀ s ∈ cols, 0 ≤ s.cost) {d : Nat}
    (width : ∀ s ∈ cols, (hit s U).length ≤ d) {xs : List (Column α)} (sub : ∀ c ∈ xs, c ∈ cols) (h : Covers xs U) :
    total cs ≤ β * H d * total xs := by
  have ⟨a, b⟩ := whole sub h
  rw [← b]; exact greedy_fractional run hβ cost width a

/-! The method itself, with the least cost per new row. -/

def pick (U : List α) : List (Column α) → Option (Column α)
  | [] => none
  | s :: cols => match pick U cols with
    | none => if 0 < (hit s U).length then some s else none
    | some c => if 0 < (hit s U).length ∧ s.cost * (hit c U).length < c.cost * (hit s U).length then some s else some c

theorem pick_none (h : pick U cols = none) : ∀ s ∈ cols, (hit s U).length = 0 := by
  induction cols with
  | nil => simp
  | cons s cols ih =>
    simp only [pick] at h
    split at h
    · next e => split at h <;> simp_all
    · split at h <;> simp at h

theorem pick_some {c : Column α} (cost : ∀ s ∈ cols, 0 ≤ s.cost) (h : pick U cols = some c) :
    c ∈ cols ∧ 0 < (hit c U).length ∧ ∀ s ∈ cols, c.cost * (hit s U).length ≤ s.cost * (hit c U).length := by
  induction cols generalizing c with
  | nil => simp [pick] at h
  | cons s cols ih =>
    have tail : ∀ x ∈ cols, 0 ≤ x.cost := fun x hx => cost x (by simp [hx])
    simp only [pick] at h
    split at h
    · next e =>
      split at h <;> simp at h
      subst h
      refine ⟨by simp, by assumption, fun x hx => ?_⟩
      rcases List.mem_cons.mp hx with rfl | hx
      · exact Rat.le_refl
      · have z := pick_none e x hx
        have := Rat.mul_nonneg (tail x hx) (by exact_mod_cast Nat.zero_le (hit s U).length : (0 : Rat) ≤ (hit s U).length)
        simp only [z]; grind
    · next b e =>
      have ⟨mb, ub, lb⟩ := ih tail e
      split at h <;> simp at h <;> subst h
      · next g =>
        refine ⟨by simp, g.1, fun x hx => ?_⟩
        rcases List.mem_cons.mp hx with rfl | hx
        · exact Rat.le_refl
        · have l := lb x hx
          have b0 : (0 : Rat) < (hit b U).length := by exact_mod_cast ub
          have x0 : (0 : Rat) ≤ (hit x U).length := by exact_mod_cast Nat.zero_le _
          have s0 : (0 : Rat) ≤ (hit s U).length := by exact_mod_cast Nat.zero_le _
          have p := Rat.mul_le_mul_of_nonneg_right (Rat.le_of_lt g.2) x0
          have q := Rat.mul_le_mul_of_nonneg_right l s0
          refine Rat.le_of_mul_le_mul_right (c := ((hit b U).length : Rat)) ?_ b0
          grind
      · next g =>
        refine ⟨by simp [mb], ub, fun x hx => ?_⟩
        rcases List.mem_cons.mp hx with rfl | hx
        · by_cases z : 0 < (hit x U).length
          · exact Rat.not_lt.mp (fun l => g ⟨z, l⟩)
          · have z : (hit x U).length = 0 := by omega
            have := Rat.mul_nonneg (cost x (by simp)) (by exact_mod_cast Nat.zero_le (hit b U).length : (0 : Rat) ≤ (hit b U).length)
            simp only [z]; grind
        · exact lb x hx

def greedy (cols : List (Column α)) (cost : ∀ s ∈ cols, 0 ≤ s.cost) (U : List α) : List (Column α) :=
  match h : pick U cols with
  | none => []
  | some c =>
    have : (left c U).length < U.length := by
      have := (pick_some cost h).2.1; have := length_split c U; omega
    c :: greedy cols cost (left c U)
termination_by U.length

/-- With costs that are not negative the method stops with a run, if there is a cover at all. -/
theorem greedy_run (cost : ∀ s ∈ cols, 0 ≤ s.cost) (U : List α) (possible : Covers cols U) :
    Run cols 1 U (greedy cols cost U) := by
  induction n : U.length using Nat.strongRecOn generalizing U with
  | _ n ih =>
    rw [greedy]
    split
    · next h =>
      cases U with
      | nil => exact .done
      | cons e U =>
        obtain ⟨c, hc, hr⟩ := possible e (by simp)
        have := pick_none h c hc
        have : e ∈ hit c (e :: U) := mem_hit.mpr ⟨by simp, hr⟩
        grind
    · next c h =>
      have ⟨m, u, l⟩ := pick_some cost h
      have := length_split c U
      refine .step m u (fun s hs => ?_) (ih _ (by omega) _ (fun e he => possible e (mem_left.mp he).1) rfl)
      have := l s hs; grind

/-! Any later search. -/

/-- **The guarantee.** Greedy, then any search for any number of steps: a cover within `H d` of every other one. -/
theorem search_ratio (cost : ∀ s ∈ cols, 0 ≤ s.cost) (possible : Covers cols U) {d : Nat}
    (width : ∀ s ∈ cols, (hit s U).length ≤ d) (next : Nat → List (Column α) → List (Column α)) {accept : List (Column α) → Bool}
    (sound : ∀ xs, accept xs = true → Covers xs U ∧ ∀ c ∈ xs, c ∈ cols) (n : Nat) :
    let found := SafeStart.improve total accept (greedy cols cost U) next n
    (Covers found U ∧ ∀ c ∈ found, c ∈ cols) ∧
      (∀ X, Fractional cols U X → total found ≤ H d * value X) ∧
      ∀ xs, (∀ c ∈ xs, c ∈ cols) → Covers xs U → total found ≤ H d * total xs := by
  intro found
  have run := greedy_run cost U possible
  have key := SafeStart.improve_keeps (cost := total) sound (run_covers run) next n
  refine ⟨key.1, fun X hX => ?_, fun xs sub h => ?_⟩
  · have := greedy_fractional run (by decide) cost width hX
    exact Rat.le_trans key.2 (by grind)
  · have := greedy_ratio run (by decide) cost width sub h
    exact Rat.le_trans key.2 (by grind)

/-- How far the linear relaxation can be from the best cover: every fractional cover costs at least `1 / H d` of it. -/
theorem relaxation_gap (cost : ∀ s ∈ cols, 0 ≤ s.cost) (possible : Covers cols U) {d : Nat}
    (width : ∀ s ∈ cols, (hit s U).length ≤ d) :
    ∃ xs, (Covers xs U ∧ ∀ c ∈ xs, c ∈ cols) ∧ ∀ X, Fractional cols U X → total xs ≤ H d * value X :=
  ⟨greedy cols cost U, run_covers (greedy_run cost U possible), fun X hX => by
    have := greedy_fractional (greedy_run cost U possible) (by decide) cost width hX
    grind⟩

end OptimizeProofs.GreedyCover

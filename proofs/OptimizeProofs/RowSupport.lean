import Std
import Init.Data.Rat.Lemmas

/-!
Support filtering for a bounded integer equality after a trial substitution.
The natural-number formulation counts distance from the minimizing endpoint.
A capped bitset gives an exact decision near either extreme. Beyond the cap
only necessary conditions are used, so a surviving trial need not extend to
a solution. Each occurrence of a variable in a row must be collected first.
-/

namespace OptimizeProofs.RowSupport

set_option autoImplicit false

structure Item where
  w : Nat
  u : Nat

/-- A displacement between zero and the width of each integer domain. -/
def Reach : List Item → Nat → Prop
  | [], t => t = 0
  | i :: xs, t => ∃ d ≤ i.u, ∃ s, t = i.w * d + s ∧ Reach xs s

def total : List Item → Nat
  | [] => 0
  | i :: xs => i.w * i.u + total xs

/-- Fixed terms impose no divisibility restriction, even at nonzero weight. -/
def divisor : List Item → Nat
  | [] => 0
  | i :: xs => Nat.gcd (if i.u = 0 then 0 else i.w) (divisor xs)

theorem range_bound {xs : List Item} {t : Nat} (h : Reach xs t) : t ≤ total xs := by
  induction xs generalizing t with
  | nil => simp only [Reach] at h; simp [h, total]
  | cons i xs ih =>
    obtain ⟨d, hd, s, rfl, hs⟩ := h
    exact Nat.add_le_add (Nat.mul_le_mul_left _ hd) (ih hs)

theorem divisible {xs : List Item} {t : Nat} (h : Reach xs t) : divisor xs ∣ t := by
  induction xs generalizing t with
  | nil => simp only [Reach] at h; simp [h]
  | cons i xs ih =>
    obtain ⟨d, hd, s, rfl, hs⟩ := h
    simp only [divisor]
    apply Nat.dvd_add _ (Nat.dvd_trans (Nat.gcd_dvd_right _ _) (ih hs))
    by_cases h0 : i.u = 0
    · have : d = 0 := by omega
      simp [this]
    · simp only [ite_eq_right h0]
      exact Nat.dvd_mul_right_of_dvd (Nat.gcd_dvd_left _ _) d

/-- Some active positive weight must fit inside a positive reachable sum. -/
theorem least_weight {xs : List Item} {t : Nat} (h : Reach xs t) (ht : 0 < t) :
    ∃ i ∈ xs, 0 < i.u ∧ 0 < i.w ∧ i.w ≤ t := by
  induction xs generalizing t with
  | nil => simp only [Reach] at h; omega
  | cons i xs ih =>
    obtain ⟨d, hd, s, rfl, hs⟩ := h
    by_cases h0 : i.w = 0 ∨ d = 0
    · have hz : i.w * d = 0 := Nat.mul_eq_zero.mpr h0
      obtain ⟨j, hj, hu, hw, hfit⟩ := ih hs (by omega)
      exact ⟨j, List.mem_cons_of_mem _ hj, hu, hw, by omega⟩
    · have hfit : i.w ≤ i.w * d := by
        simpa using Nat.mul_le_mul_left i.w (show 1 ≤ d by omega)
      exact ⟨i, by simp, by omega, by omega, by omega⟩

/-- Complement each displacement using the same widths. -/
theorem complement {xs : List Item} {t : Nat} (h : Reach xs t) :
    Reach xs (total xs - t) := by
  induction xs generalizing t with
  | nil => simp [total, Reach]
  | cons i xs ih =>
    obtain ⟨d, hd, s, rfl, hs⟩ := h
    refine ⟨i.u - d, by omega, total xs - s, ?_, ih hs⟩
    rw [total, Nat.mul_sub]
    have := Nat.mul_le_mul_left i.w hd
    have := range_bound hs
    omega

def mirror (xs : List Item) (t : Nat) := min t (total xs - t)

theorem mirror_iff {xs : List Item} {t : Nat} (h : t ≤ total xs) :
    Reach xs (mirror xs t) ↔ Reach xs t := by
  unfold mirror
  rw [Nat.min_def]
  split
  · exact Iff.rfl
  · exact ⟨fun h' => Nat.sub_sub_self h ▸ complement h', complement⟩

/-- Combine consecutive equal weights without losing any integer displacement. -/
theorem merge_iff (xs : List Item) (t w u v : Nat) :
    Reach (⟨w, u+v⟩ :: xs) t ↔ Reach (⟨w,u⟩ :: ⟨w,v⟩ :: xs) t := by
  constructor
  · intro h
    obtain ⟨d, hd, s, hds, hs⟩ := h
    change d ≤ u+v at hd
    change t = w*d+s at hds
    refine ⟨min d u, show min d u ≤ u by omega, w*(d-u)+s, ?_, d-u, ?_, s, rfl, hs⟩
    · have e : w * d = w * min d u + w * (d-u) := by
        rw [← Nat.mul_add]
        congr 1
        omega
      change t = w * min d u + _
      omega
    · change d-u ≤ v
      omega
  · intro h
    obtain ⟨d, hd, _, rfl, k, hk, s, rfl, hs⟩ := h
    exact ⟨d+k, Nat.add_le_add hd hk, s, by simp [Nat.mul_add, Nat.add_assoc], hs⟩

/-- Order does not affect membership, so grouping need only preserve the terms. -/
theorem perm_iff {xs ys : List Item} (p : xs.Perm ys) (t : Nat) :
    Reach xs t ↔ Reach ys t := by
  induction p generalizing t with
  | nil => exact Iff.rfl
  | cons i _ ih => simp only [Reach, ih]
  | swap i j xs =>
    constructor <;> intro h
    · obtain ⟨d, hd, _, rfl, k, hk, s, rfl, hs⟩ := h
      exact ⟨k, hk, _, by rw [Nat.add_left_comm], d, hd, s, rfl, hs⟩
    · obtain ⟨d, hd, _, rfl, k, hk, s, rfl, hs⟩ := h
      exact ⟨k, hk, _, by rw [Nat.add_left_comm], d, hd, s, rfl, hs⟩
  | trans _ _ ih jh => exact (ih _).trans (jh _)


/-- One copy of weight w. The cap is inclusive. -/
def step (cap w b : Nat) : Nat :=
  (b ||| (b <<< w)) &&& ((1 <<< (cap+1)) - 1)

theorem step_spec {cap w b t : Nat} (ht : t ≤ cap) :
    (step cap w b).testBit t = true ↔
    b.testBit t = true ∨ (w ≤ t ∧ b.testBit (t-w) = true) := by
  have hm : (1 : Nat) <<< (cap+1) = 2 ^ (cap+1) := by simp [Nat.shiftLeft_eq]
  simp [step, hm, Nat.testBit_or, Nat.testBit_shiftLeft, Nat.lt_succ_of_le ht]

/-- One unit shift per allowed unit. No low bit can use a weight above cap. -/
def addWeight (cap w b : Nat) : Nat → Nat
  | 0 => b
  | u+1 => if cap < w then b else step cap w (addWeight cap w b u)

theorem addWeight_spec {cap w b t : Nat} (u : Nat) (ht : t ≤ cap) :
    (addWeight cap w b u).testBit t = true ↔
    ∃ d ≤ u, ∃ s, t = w*d + s ∧ b.testBit s = true := by
  induction u generalizing t with
  | zero => simp [addWeight]
  | succ u ih =>
    rw [addWeight]
    split
    · rename_i hw
      constructor
      · intro h
        exact ⟨0, by omega, t, by simp, h⟩
      · rintro ⟨d, hd, s, e, hs⟩
        have hd0 : d = 0 := by
          by_cases hne : d = 0
          · exact hne
          have : w ≤ w*d := by
            simpa using Nat.mul_le_mul_left w (show 1 ≤ d by omega)
          omega
        rw [e, hd0, Nat.mul_zero, Nat.zero_add]
        exact hs
    · rw [step_spec ht, ih ht, ih (Nat.le_trans (Nat.sub_le t w) ht)]
      constructor
      · rintro (⟨d, hd, s, e, hs⟩ | ⟨hw, d, hd, s, e, hs⟩)
        · exact ⟨d, by omega, s, e, hs⟩
        · exact ⟨d+1, by omega, s, by rw [Nat.mul_succ]; omega, hs⟩
      · rintro ⟨d, hd, s, e, hs⟩
        cases d with
        | zero => exact Or.inl ⟨0, by omega, s, e, hs⟩
        | succ d =>
          rw [Nat.mul_succ] at e
          exact Or.inr ⟨by omega, d, by omega, s, by omega, hs⟩

/-- Beyond this many copies a term's contribution exceeds the cap. -/
def copies (cap : Nat) (i : Item) := min i.u (cap / i.w)

/-- The empty sum sets bit zero. Only bits up to the inclusive cap are queried. -/
def bits (cap : Nat) : List Item → Nat
  | [] => 1
  | i :: xs => addWeight cap i.w (bits cap xs) (copies cap i)

theorem bits_iff {xs : List Item} {t cap : Nat} (ht : t ≤ cap) :
    (bits cap xs).testBit t = true ↔ Reach xs t := by
  induction xs generalizing t with
  | nil =>
    change Nat.testBit 1 t = true ↔ t = 0
    have h := Nat.testBit_two_pow_sub_one 1 t
    change Nat.testBit 1 t = decide (t < 1) at h
    rw [h, decide_eq_true_eq]
    omega
  | cons i xs ih =>
    rw [bits, addWeight_spec (copies cap i) ht, Reach]
    constructor
    · rintro ⟨d, hd, s, e, hs⟩
      exact ⟨d, (Nat.le_min.mp hd).1, s, e, (ih (by omega)).mp hs⟩
    · rintro ⟨d, hd, s, e, hs⟩
      by_cases hw : i.w = 0
      · exact ⟨0, Nat.zero_le _, s, by simpa [hw] using e, (ih (by omega)).mpr hs⟩
      · have hle : d ≤ cap / i.w := by
          apply (Nat.le_div_iff_mul_le (show 0 < i.w by omega)).mpr
          rw [Nat.mul_comm]
          omega
        exact ⟨d, Nat.le_min.mpr ⟨hd, hle⟩, s, e, (ih (by omega)).mpr hs⟩


/-- Exclude inactive and too-heavy terms before taking the gcd.
For example a weight of 9 cannot break the parity obstruction to making
3 from a weight of 2. -/
def active (cap : Nat) (xs : List Item) :=
  xs.filter fun i => decide (0 < i.u ∧ 0 < i.w ∧ i.w ≤ cap)

theorem active_iff {xs : List Item} {cap t : Nat} (ht : t ≤ cap) :
    Reach (active cap xs) t ↔ Reach xs t := by
  induction xs generalizing t with
  | nil => simp [active]
  | cons i xs ih =>
    have e : active cap (i :: xs) =
        if 0 < i.u ∧ 0 < i.w ∧ i.w ≤ cap then i :: active cap xs else active cap xs := by
      simp [active, List.filter_cons]
    rw [e]
    split
    · rw [Reach, Reach]
      constructor
      · rintro ⟨d, hd, s, h, hs⟩
        exact ⟨d, hd, s, h, (ih (by omega)).mp hs⟩
      · rintro ⟨d, hd, s, h, hs⟩
        exact ⟨d, hd, s, h, (ih (by omega)).mpr hs⟩
    · rename_i skip
      rw [ih ht]
      constructor
      · intro h
        exact ⟨0, Nat.zero_le _, t, by simp, h⟩
      · rintro ⟨d, hd, s, e, hs⟩
        have hz : i.w = 0 ∨ d = 0 := by
          by_cases h0 : d = 0
          · exact Or.inr h0
          have : i.w ≤ i.w * d := by
            simpa using Nat.mul_le_mul_left i.w (show 1 ≤ d by omega)
          omega
        rw [e, Nat.mul_eq_zero.mpr hz, Nat.zero_add]
        exact hs

private theorem divides_weight {xs : List Item} {i : Item}
    (h : i ∈ xs) (hu : 0 < i.u) : divisor xs ∣ i.w := by
  induction xs with
  | nil => simp at h
  | cons j xs ih =>
    rw [divisor]
    rcases List.mem_cons.mp h with he | ht
    · subst j
      simp only [ite_eq_right (show i.u ≠ 0 by omega)]
      exact Nat.gcd_dvd_left _ _
    · exact Nat.dvd_trans (Nat.gcd_dvd_right _ _) (ih ht)

def scaled (g : Nat) (xs : List Item) :=
  xs.map fun i => Item.mk (i.w / g) i.u

theorem scaled_iff {xs : List Item} {g t : Nat} (hg : 0 < g)
    (h : ∀ i ∈ xs, g ∣ i.w) : Reach (scaled g xs) t ↔ Reach xs (g * t) := by
  induction xs generalizing t with
  | nil => simp [scaled, Reach, Nat.mul_eq_zero, show g ≠ 0 by omega]
  | cons i xs ih =>
    have hw := h i (by simp)
    have ht : ∀ j ∈ xs, g ∣ j.w := fun j hj => h j (List.mem_cons_of_mem _ hj)
    have e : scaled g (i :: xs) = ⟨i.w/g,i.u⟩ :: scaled g xs := rfl
    rw [e, Reach, Reach]
    constructor
    · rintro ⟨d, hd, s, rfl, hs⟩
      refine ⟨d, hd, g*s, ?_, (ih ht).mp hs⟩
      change g * (i.w/g*d + s) = _
      rw [Nat.mul_add, ← Nat.mul_assoc, Nat.mul_div_cancel' hw]
    · rintro ⟨d, hd, s, he, hs⟩
      have hdv : g ∣ s := by
        have hu := Nat.dvd_sub (Nat.dvd_mul_right g t) (Nat.dvd_mul_right_of_dvd hw d)
        rwa [he, Nat.add_sub_cancel_left] at hu
      refine ⟨d, hd, s/g, ?_, (ih ht).mpr (by rw [Nat.mul_div_cancel' hdv]; exact hs)⟩
      change t = i.w/g*d + s/g
      apply Nat.mul_left_cancel hg
      rw [Nat.mul_add, ← Nat.mul_assoc, Nat.mul_div_cancel' hw, Nat.mul_div_cancel' hdv]
      exact he


private theorem reach_zero (xs : List Item) : Reach xs 0 := by
  induction xs with
  | nil => rfl
  | cons i xs ih => exact ⟨0, Nat.zero_le _, 0, by simp, ih⟩

theorem singleton_iff {i : Item} {t : Nat} (hu : 0 < i.u) (hw : 0 < i.w) :
    Reach [i] t ↔ i.w ∣ t ∧ t ≤ i.w * i.u := by
  constructor
  · intro h
    have hd := divisible h
    have ht := range_bound h
    simp [divisor, show i.u ≠ 0 by omega] at hd
    exact ⟨hd, by simpa [total] using ht⟩
  · rintro ⟨hd, ht⟩
    have he := Nat.mul_div_cancel' hd
    exact ⟨t/i.w, Nat.le_of_mul_le_mul_left (by rwa [he]) hw, 0, (Nat.add_zero _ ▸ he.symm), rfl⟩

/-- If the resource budget would interrupt the shifts, keep the trial.
The empty active set has divisor zero. The zero target is handled first. -/
def test (skip : Bool) (xs : List Item) (t : Nat) : Bool :=
  let ys := active t xs
  let g := divisor ys
  if t = 0 then true
  else if g = 0 then false
  else if t % g ≠ 0 then false
  else match ys with
    | [i] => decide (t ≤ i.w * i.u)
    | _ => skip || (bits (t/g) (scaled g ys)).testBit (t/g)

private theorem active_gcd_iff {xs : List Item} {t : Nat}
    (hg : 0 < divisor (active t xs)) (hd : divisor (active t xs) ∣ t) :
    let ys := active t xs
    let g := divisor ys
    (bits (t/g) (scaled g ys)).testBit (t/g) = true ↔ Reach ys t := by
  dsimp only
  have hdv : ∀ i ∈ active t xs, divisor (active t xs) ∣ i.w := by
    intro i hi
    apply divides_weight hi
    exact (of_decide_eq_true (List.mem_filter.mp hi).2).1
  rw [bits_iff (Nat.le_refl _), scaled_iff hg hdv, Nat.mul_div_cancel' hd]

theorem test_preserves {xs : List Item} {t : Nat} (skip : Bool) (h : Reach xs t) :
    test skip xs t = true := by
  have ha := (active_iff (Nat.le_refl t)).mpr h
  have hd := divisible ha
  unfold test
  dsimp only
  split
  · rfl
  · rename_i hn
    have hg : divisor (active t xs) ≠ 0 := by
      intro hz
      rw [hz, Nat.zero_dvd] at hd
      contradiction
    have hmod := Nat.mod_eq_zero_of_dvd hd
    rw [ite_eq_right hg, ite_eq_right (show ¬ t % divisor (active t xs) ≠ 0 by omega)]
    have hb := (active_gcd_iff (by omega) hd).mpr ha
    split
    · rename_i i hi
      rw [hi] at ha
      exact decide_eq_true (by simpa [total] using range_bound ha)
    · simp [hb]

theorem test_iff {xs : List Item} {t : Nat} : test false xs t = true ↔ Reach xs t := by
  refine ⟨?_, test_preserves false⟩
  intro h
  unfold test at h
  dsimp only at h
  split at h
  · rename_i he
    rw [he]
    exact reach_zero xs
  · split at h
    · contradiction
    · rename_i hg
      split at h
      · contradiction
      · rename_i hm
        have hd : divisor (active t xs) ∣ t := Nat.dvd_of_mod_eq_zero (by omega)
        apply (active_iff (Nat.le_refl t)).mp
        split at h
        · rename_i i hi
          have hi' : i ∈ active t xs := by rw [hi]; simp
          have he := of_decide_eq_true (List.mem_filter.mp hi').2
          rw [hi] at hd ⊢
          have hu := he.1
          simp [divisor, show i.u ≠ 0 by omega] at hd
          exact (singleton_iff hu he.2.1).mpr ⟨hd, of_decide_eq_true h⟩
        · apply (active_gcd_iff (by omega) hd).mp
          simpa only [Bool.false_or] using h


/-- The caller may choose to skip the expensive bitset query for any reason. -/
def possible (skip : Bool) (xs : List Item) (demand : Int) : Bool :=
  if demand < 0 ∨ (total xs : Int) < demand then false
  else test skip xs (mirror xs demand.toNat)

theorem possible_preserves {xs : List Item} {demand : Int} {t : Nat} (skip : Bool)
    (he : demand = (t : Int)) (h : Reach xs t) : possible skip xs demand = true := by
  subst demand
  have ht := range_bound h
  unfold possible
  rw [ite_eq_right (by omega), Int.toNat_natCast]
  exact test_preserves skip ((mirror_iff ht).mpr h)

theorem possible_iff {xs : List Item} {demand : Int} :
    possible false xs demand = true ↔ ∃ t : Nat, demand = (t : Int) ∧ Reach xs t := by
  constructor
  · intro h
    unfold possible at h
    split at h
    · contradiction
    · exact ⟨demand.toNat, by omega, (mirror_iff (by omega)).mp (test_iff.mp h)⟩
  · rintro ⟨t, e, h⟩
    exact possible_preserves false e h

/-- A rational coefficient, its scaled integer, and a nonempty integer box.
Widths of zero represent fixed values. A column occurs once per row. -/
structure Term where
  a : Rat
  c : Int
  lo : Int
  width : Nat

def Term.base (i : Term) := i.c * (if i.c < 0 then i.lo + i.width else i.lo)
def Term.item (i : Term) : Item := ⟨i.c.natAbs, i.width⟩
def Term.contains (i : Term) (x : Int) : Prop := i.lo ≤ x ∧ x ≤ i.lo + i.width

def base : List Term → Int
  | [] => 0
  | i :: xs => i.base + base xs

def Satisfiable : List Term → Rat → Prop
  | [], b => b = 0
  | i :: xs, b => ∃ x, i.contains x ∧ Satisfiable xs (b - i.a * x)

/-- Reverse the displacement for a negative coefficient. -/
private theorem forward (i : Term) {x : Int} (hx : i.contains x) :
    ∃ d ≤ i.width, i.c * x = i.base + (i.c.natAbs * d : Nat) := by
  unfold Term.contains at hx
  unfold Term.base
  split
  · rename_i hc
    refine ⟨(i.lo + i.width - x).toNat, by omega, ?_⟩
    rw [Int.natCast_mul, Int.toNat_of_nonneg (by omega),
      show (i.c.natAbs : Int) = -i.c by omega, Int.neg_mul, Int.mul_sub]
    omega
  · rename_i hc
    refine ⟨(x-i.lo).toNat, by omega, ?_⟩
    rw [Int.natCast_mul, Int.toNat_of_nonneg (by omega),
      Int.natAbs_of_nonneg (by omega : 0 ≤ i.c), Int.mul_sub]
    omega

private theorem reverseTerm (i : Term) {d : Nat} (hd : d ≤ i.width) :
    ∃ x, i.contains x ∧ i.c * x = i.base + (i.c.natAbs * d : Nat) := by
  unfold Term.base Term.contains
  split
  · rename_i hc
    refine ⟨i.lo + i.width - d, by omega, ?_⟩
    rw [Int.natCast_mul, show (i.c.natAbs : Int) = -i.c by omega, Int.neg_mul, Int.mul_sub]
    omega
  · rename_i hc
    refine ⟨i.lo + d, by omega, ?_⟩
    rw [Int.natCast_mul, Int.natAbs_of_nonneg (by omega : 0 ≤ i.c), Int.mul_add]

private theorem residual {a b scale : Rat} {c k : Int} (x : Int)
    (ha : scale * a = (c : Rat)) (hb : scale * b = (k : Rat)) :
    scale * (b - a * x) = ((k - c*x : Int) : Rat) := by
  rw [Rat.intCast_sub, Rat.intCast_mul, ← ha, ← hb]
  grind

/-- A single nonzero exact scale must clear the RHS and each coefficient.
This statement needs no particular choice of denominator or variable order. -/
theorem normalize_iff {xs : List Term} {scale b : Rat} {k : Int} (hn : scale ≠ 0)
    (hs : ∀ i ∈ xs, scale * i.a = (i.c : Rat)) (hb : scale * b = (k : Rat)) :
    Satisfiable xs b ↔
    ∃ t : Nat, k - base xs = (t : Int) ∧ Reach (xs.map Term.item) t := by
  induction xs generalizing b k with
  | nil =>
    simp only [Satisfiable, base, List.map_nil, Reach]
    constructor
    · intro h
      subst b
      have hk : k = 0 := Rat.intCast_inj.mp (by rw [← hb, Rat.mul_zero, Rat.intCast_zero])
      exact ⟨0, by omega, rfl⟩
    · rintro ⟨t, e, ht⟩
      have hk : k = 0 := by omega
      rw [hk, Rat.intCast_zero] at hb
      exact (Rat.mul_eq_zero.mp hb).resolve_left hn
  | cons i xs ih =>
    have h₀ := hs i (by simp)
    have ht : ∀ j ∈ xs, scale * j.a = (j.c : Rat) :=
      fun j hj => hs j (List.mem_cons_of_mem _ hj)
    rw [Satisfiable, base, List.map_cons]
    constructor
    · rintro ⟨x, hx, h⟩
      obtain ⟨d, hd, ed⟩ := forward i hx
      obtain ⟨s, es, hrest⟩ := (ih ht (residual x h₀ hb)).mp h
      exact ⟨i.c.natAbs*d+s, by omega, d, hd, s, rfl, hrest⟩
    · rintro ⟨_, e, d, hd, s, rfl, hrest⟩
      obtain ⟨x, hx, ed⟩ := reverseTerm i hd
      change k - (i.base + base xs) = ((i.c.natAbs*d + s : Nat) : Int) at e
      exact ⟨x, hx, (ih ht (residual x h₀ hb)).mpr ⟨s, by omega, hrest⟩⟩


/-- Remove just one binary slot from its weight class. Each feasible value
has at least one child. Either child extends back to the original class. -/
theorem split_unit (xs : List Item) (w u t : Nat) :
    Reach (⟨w,u+1⟩ :: xs) t ↔
      Reach (⟨w,u⟩ :: xs) t ∨ (w ≤ t ∧ Reach (⟨w,u⟩ :: xs) (t-w)) := by
  rw [Nat.add_comm u 1, merge_iff]
  constructor
  · rintro ⟨d, hd, s, e, hs⟩
    change d ≤ 1 at hd
    change t = w*d + s at e
    rcases (show d = 0 ∨ d = 1 by omega) with hz | ho
    · rw [hz, Nat.mul_zero, Nat.zero_add] at e
      exact Or.inl (e.symm ▸ hs)
    · rw [ho, Nat.mul_one] at e
      exact Or.inr ⟨by omega, (show t-w = s by omega).symm ▸ hs⟩
  · rintro (h | ⟨hle, h⟩)
    · exact ⟨0, Nat.zero_le _, t, by simp, h⟩
    · exact ⟨1, Nat.le_refl _, t-w, by simp [Nat.add_sub_of_le hle], h⟩

/-- The binary displacement is the chosen bit or its complement. -/
theorem bit_contribution (i : Term) (h0 : i.lo = 0) (h1 : i.width = 1) (x : Int) :
    i.c * x = i.base + (i.c.natAbs : Int) * (if i.c < 0 then 1-x else x) := by
  unfold Term.base
  by_cases hn : i.c < 0
  · rw [ite_eq_left hn, ite_eq_left hn, h0, h1, show (i.c.natAbs : Int) = -i.c by omega,
        Int.neg_mul, Int.mul_sub]
    simp only [Int.natCast_one, Int.zero_add, Int.mul_one]
    omega
  · rw [ite_eq_right hn, ite_eq_right hn, h0, Int.natAbs_of_nonneg (by omega : 0 ≤ i.c)]
    simp

/-- Fix one variable in a row. The remaining boxes incorporate earlier fixings. -/
structure Query where
  trial : Term
  rest : List Term
  rhs : Rat
  k : Int
  scale : Rat
  nonzero : scale ≠ 0
  clearTrial : scale * trial.a = (trial.c : Rat)
  clearRest : ∀ i ∈ rest, scale * i.a = (i.c : Rat)
  clearRhs : scale * rhs = (k : Rat)

def Query.extendsTo (q : Query) (x : Int) : Prop :=
  Satisfiable q.rest (q.rhs - q.trial.a * x)

def allows (skip : Bool) (q : Query) (x : Int) : Bool :=
  possible skip (q.rest.map Term.item) (q.k - q.trial.c * x - base q.rest)

theorem trial_preserves {q : Query} {x : Int} (skip : Bool) (h : q.extendsTo x) :
    allows skip q x = true := by
  obtain ⟨t, e, ht⟩ :=
    (normalize_iff q.nonzero q.clearRest (residual x q.clearTrial q.clearRhs)).mp h
  exact possible_preserves skip e ht

theorem trial_iff (q : Query) (x : Int) : allows false q x = true ↔ q.extendsTo x := by
  unfold allows Query.extendsTo
  rw [possible_iff]
  exact (normalize_iff q.nonzero q.clearRest (residual x q.clearTrial q.clearRhs)).symm

/-- A sequence of tests on the same column may have different budgets.
At each test the other domains must still contain the proposed completion. -/
def prune : List (Bool × Query) → List Int → List Int
  | [], domain => domain
  | (skip, q) :: more, domain => prune more (domain.filter (allows skip q))

theorem prune_preserves {checks : List (Bool × Query)} {x : Int}
    (h : ∀ check ∈ checks, check.2.extendsTo x) (domain : List Int) :
    x ∈ prune checks domain ↔ x ∈ domain := by
  induction checks generalizing domain with
  | nil => exact Iff.rfl
  | cons check checks ih =>
    obtain ⟨skip, q⟩ := check
    have he : q.extendsTo x := h (skip, q) (by simp)
    have ht : ∀ c ∈ checks, c.2.extendsTo x :=
      fun c hc => h c (List.mem_cons_of_mem _ hc)
    rw [prune, ih ht, List.mem_filter]
    exact ⟨And.left, fun hx => ⟨hx, trial_preserves skip he⟩⟩

theorem branch_covers {q : Query} {x : Int} (skip : Bool)
    (h0 : q.trial.lo = 0) (h1 : q.trial.width = 1)
    (hx : q.trial.contains x) (h : q.extendsTo x) :
    (x = 0 ∧ allows skip q 0 = true) ∨ (x = 1 ∧ allows skip q 1 = true) := by
  have keep := trial_preserves skip h
  unfold Term.contains at hx
  rcases (show x = 0 ∨ x = 1 by omega) with rfl | rfl
  · exact Or.inl ⟨rfl, keep⟩
  · exact Or.inr ⟨rfl, keep⟩



/-! Independent replay can replace unit shifts with binary batches. -/

/-- If the prior batches cover 0 through u, one more batch of size k
leaves no hole precisely when k is at most u+1. -/
theorem batch_iff {w u k : Nat} (hk : k ≤ u+1) (xs : List Item) (t : Nat) :
    Reach (⟨w,u⟩ :: ⟨w*k,1⟩ :: xs) t ↔ Reach (⟨w,u+k⟩ :: xs) t := by
  constructor
  · rintro ⟨d, hd, _, rfl, b, hb, s, rfl, hs⟩
    change b ≤ 1 at hb
    change d ≤ u at hd
    rcases (show b = 0 ∨ b = 1 by omega) with rfl | rfl
    · exact ⟨d, show d ≤ u+k by omega, s, by simp, hs⟩
    · exact ⟨d+k, Nat.add_le_add_right hd _, s, by simp [Nat.mul_add, Nat.add_assoc], hs⟩
  · rintro ⟨d, hd, s, e, hs⟩
    change d ≤ u+k at hd
    change t = w*d + s at e
    by_cases h : d ≤ u
    · exact ⟨d, h, s, e, 0, Nat.zero_le _, s, by simp, hs⟩
    · refine ⟨d-k, show d-k ≤ u by omega, w*k+s, ?_, 1, Nat.le_refl _, s, by simp, hs⟩
      change t = w * (d-k) + _
      rw [← Nat.add_assoc, ← Nat.mul_add, Nat.sub_add_cancel (by omega)]
      exact e

/-- Starting from coverage zero this yields 1, 2, 4, ... and a final remainder. -/
def blocks (w prior left : Nat) : List Item :=
  if left = 0 then [] else
    let k := min (prior+1) left
    ⟨w*k,1⟩ :: blocks w (prior+k) (left-k)
termination_by left
decreasing_by omega

private theorem blocks_aux (w prior left : Nat) (xs : List Item) (t : Nat) :
    Reach (⟨w,prior⟩ :: (blocks w prior left ++ xs)) t ↔
    Reach (⟨w,prior+left⟩ :: xs) t := by
  induction left using Nat.strongRecOn generalizing prior with
  | ind left ih =>
    rw [blocks]
    split
    · rename_i h
      simp [h]
    · let k := min (prior+1) left
      have hk : k ≤ prior+1 := Nat.min_le_left _ _
      have hle : k ≤ left := Nat.min_le_right _ _
      have hlt : left-k < left := by unfold k; omega
      change Reach (⟨w, prior⟩ :: ⟨w*k,1⟩ :: (blocks w (prior+k) (left-k) ++ xs)) t ↔ _
      rw [batch_iff hk, ih (left-k) hlt, show prior+k+(left-k) = prior+left by omega]

theorem blocks_iff (w u : Nat) (xs : List Item) (t : Nat) :
    Reach (blocks w 0 u ++ xs) t ↔ Reach (⟨w,u⟩ :: xs) t := by
  have h := blocks_aux w 0 u xs t
  rw [Nat.zero_add, Reach] at h
  simpa using h

def pack (cap : Nat) : List Item → List Item
  | [] => []
  | i :: xs => blocks i.w 0 (copies cap i) ++ pack cap xs

theorem pack_iff {cap t : Nat} {xs : List Item} (ht : t ≤ cap) :
    Reach (pack cap xs) t ↔ Reach xs t := by
  induction xs generalizing t with
  | nil => exact Iff.rfl
  | cons i xs ih =>
    rw [pack, blocks_iff, Reach, Reach]
    constructor
    · rintro ⟨d, hd, s, e, hs⟩
      change t = i.w*d+s at e
      exact ⟨d, (Nat.le_min.mp hd).1, s, e, (ih (by omega)).mp hs⟩
    · rintro ⟨d, hd, s, e, hs⟩
      by_cases hw : i.w = 0
      · exact ⟨0, Nat.zero_le _, s, by simpa [hw] using e, (ih (by omega)).mpr hs⟩
      · have hle : d ≤ cap / i.w := by
          apply (Nat.le_div_iff_mul_le (show 0 < i.w by omega)).mpr
          rw [Nat.mul_comm]
          omega
        exact ⟨d, Nat.le_min.mpr ⟨hd, hle⟩, s, e, (ih (by omega)).mpr hs⟩

theorem packed_bits_iff {cap t : Nat} (xs : List Item) (ht : t ≤ cap) :
    (bits cap (pack cap xs)).testBit t = true ↔ (bits cap xs).testBit t = true := by
  rw [bits_iff ht, bits_iff ht, pack_iff ht]


/-- A failed support query excludes an entire equality after earlier fixings. -/
theorem exclude_sound {xs : List Term} {scale b : Rat} {k : Int} (hn : scale ≠ 0)
    (hs : ∀ i ∈ xs, scale * i.a = (i.c : Rat)) (hb : scale * b = (k : Rat))
    (failed : possible false (xs.map Term.item) (k - base xs) = false) :
    ¬ Satisfiable xs b := by
  intro h
  have hp := possible_iff.mpr ((normalize_iff hn hs hb).mp h)
  rw [failed] at hp
  contradiction

/-- A semantic trail for a system of rows. At each node P describes the original
solutions consistent with earlier fixings. The projection obligations say that
the cited row and its current box still include every such solution. A step
must refute the opposite bit. A last step must refute the entire cited row.
This rule does not model parsing, index lookup or allocation limits. -/
inductive Refutation {α : Type} : (α → Prop) → Prop where
  | stop {P : α → Prop} (xs : List Term) (scale b : Rat) (k : Int)
      (hn : scale ≠ 0) (hs : ∀ i ∈ xs, scale * i.a = (i.c : Rat))
      (hb : scale * b = (k : Rat))
      (project : ∀ x, P x → Satisfiable xs b)
      (failed : possible false (xs.map Term.item) (k - base xs) = false) :
      Refutation P
  | force {P : α → Prop} (q : Query) (value : α → Int) (v : Int)
      (bit : v = 0 ∨ v = 1)
      (domain : ∀ x, P x → value x = 0 ∨ value x = 1)
      (project : ∀ x, P x → q.extendsTo (value x))
      (failed : allows false q (1-v) = false)
      (next : Refutation (fun x => P x ∧ value x = v)) :
      Refutation P

theorem refute_sound {α : Type} {P : α → Prop} (proof : Refutation P) :
    ∀ x, ¬ P x := by
  induction proof with
  | stop xs scale b k hn hs hb project failed =>
    exact fun x hx => exclude_sound hn hs hb failed (project x hx)
  | force q value v bit domain project failed _ ih =>
    intro x hx
    have ok := trial_preserves false (project x hx)
    have dom := domain x hx
    have hv : value x = v := by
      by_cases h : value x = v
      · exact h
      · have opposite : value x = 1-v := by omega
        rw [opposite, failed] at ok
        contradiction
    exact ih x ⟨hx, hv⟩

/-- Weight 19 cannot fill the missing residue 9 of the five binary terms.
The tail sum t may even range over all integers, independently of k. -/
theorem separation_family (k t x a b c d : Int)
    (hx : x = 0 ∨ x = 1) (ha : a = 0 ∨ a = 1) (hb : b = 0 ∨ b = 1)
    (hc : c = 0 ∨ c = 1) (hd : d = 0 ∨ d = 1) :
    2*x + 3*(a+b) + 5*(c+d) + 19*t ≠ 9 + 19*k := by
  omega

end OptimizeProofs.RowSupport

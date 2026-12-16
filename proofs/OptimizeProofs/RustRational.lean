import OptimizeProofs.Certificate

/-!
Operational model of the checked fraction operations in solver-core.
The private Rust fields of a reduced rational are represented by Rat.num
and Rat.den. Inputs to the machine operations are assumed representable.
All errors have the same observable outcome here, none. The Rust error
text, allocator, parsing and execution environment are outside this model.
-/
namespace OptimizeProofs.RustRational

set_option autoImplicit false

def limit : Nat := 2 ^ 127 - 1

def Fits (a : Rat) : Prop := a.num.natAbs ≤ limit ∧ a.den ≤ limit

def inRange (z : Int) : Prop := -(2 ^ 127) ≤ z ∧ z ≤ (limit : Int)

instance (z : Int) : Decidable (inRange z) := by unfold inRange; infer_instance

def checked (z : Int) : Option Int := if inRange z then some z else none

def checkedAbs (z : Int) : Option Nat :=
  if z.natAbs ≤ limit then some z.natAbs else none

def gcd (a b : Nat) : Nat :=
  if b = 0 then a else gcd b (a % b)
termination_by b
decreasing_by exact Nat.mod_lt _ (by omega)

def new (n d : Int) : Option Rat := do
  if d = 0 then return ← none
  let u ← checkedAbs n
  let v ← checkedAbs d
  let g := gcd u v
  let sign : Int := if (decide (n < 0)) != (decide (d < 0)) then -1 else 1
  return mkRat ((↑(u / g) : Int) * sign) (v / g)

def checkedNeg (a : Rat) : Option Rat := do
  let n ← checked (-a.num)
  new n a.den

def checkedAdd (a b : Rat) : Option Rat := do
  if a.num = 0 then return b
  if b.num = 0 then return a
  let g := gcd a.den b.den
  let l ← checked (a.num * (b.den / g : Nat))
  let r ← checked (b.num * (a.den / g : Nat))
  let n ← checked (l + r)
  let d ← checked (↑(a.den / g) * (b.den : Int))
  new n d

def checkedSub (a b : Rat) : Option Rat := do
  checkedAdd a (← checkedNeg b)

def checkedMul (a b : Rat) : Option Rat := do
  if a.num = 0 ∨ b.num = 0 then return 0
  if a = 1 then return b
  if b = 1 then return a
  let g1 := gcd (← checkedAbs a.num) b.den
  let g2 := gcd (← checkedAbs b.num) a.den
  let n ← checked (a.num.tdiv g1 * b.num.tdiv g2)
  let d ← checked (↑(a.den / g2) * (↑(b.den / g1) : Int))
  new n d

def checkedDiv (a b : Rat) : Option Rat := do
  if b.num = 0 then return ← none
  checkedMul a (← new b.den b.num)

def checkedCmp (a b : Rat) : Option Ordering := do
  if a = b then return .eq
  if decide (a.num < 0) != decide (b.num < 0) then return compare a.num b.num
  let g := gcd a.den b.den
  let l ← checked (a.num * (b.den / g : Nat))
  let r ← checked (b.num * (a.den / g : Nat))
  return compare l r

def checkedDot (xs ys : List Rat) : Option Rat := do
  if xs.length ≠ ys.length then return ← none
  (xs.zip ys).foldlM (fun s ab => do checkedAdd s (← checkedMul ab.1 ab.2)) 0


/-- Nonnegative Rust operands make the loop remainder the natural remainder. -/
theorem gcd_eq (a b : Nat) : gcd a b = a.gcd b := by
  induction a, b using gcd.induct with
  | case1 a => simp [gcd]
  | case2 a b hb ih =>
    rw [gcd, ite_eq_right hb, ih, Nat.gcd_comm a b, Nat.gcd_rec b a, Nat.gcd_comm b]

/-- Both fields computed by Rational::new are already in canonical form.
    Passing those fields to mkRat in the model is a representation change only. -/
theorem normalized_fields (n d : Int) (hd : d ≠ 0) :
    let g := gcd n.natAbs d.natAbs
    let s : Int := if decide (n < 0) != decide (d < 0) then -1 else 1
    ((↑(n.natAbs / g) : Int) * s, d.natAbs / g) =
      ((Rat.divInt n d).num, (Rat.divInt n d).den) := by
  dsimp only
  rw [gcd_eq, Rat.num_divInt, Rat.den_divInt, ite_eq_right hd]
  unfold Int.gcd
  rw [Nat.gcd_comm d.natAbs]
  have dvd : (↑(n.natAbs.gcd d.natAbs) : Int) ∣ n := Rat.normalize.dvd_num rfl
  rw [Int.mul_ediv_assoc d.sign dvd, ← Int.tdiv_eq_ediv_of_dvd dvd, Int.ofNat_tdiv]
  by_cases hn : n < 0
  · have heq : (n.natAbs : Int) = -n := by omega
    rw [heq, Int.neg_tdiv]
    by_cases h : d < 0
    · simp [hn, h, Int.sign_eq_neg_one_of_neg h]
    · simp [hn, h, Int.sign_eq_one_of_pos (show 0 < d by omega)]
  · rw [Int.natAbs_of_nonneg (by omega)]
    by_cases h : d < 0
    · simp [hn, h, Int.sign_eq_neg_one_of_neg h]
    · simp [hn, h, Int.sign_eq_one_of_pos (show 0 < d by omega)]

abbrev NewSafe (n d : Int) : Prop := d ≠ 0 ∧ n.natAbs ≤ limit ∧ d.natAbs ≤ limit

theorem new_spec (n d : Int) :
    new n d = if NewSafe n d then some (Rat.divInt n d) else none := by
  by_cases hd : d = 0
  · simp [new, NewSafe, hd]
  by_cases hn : n.natAbs ≤ limit
  · by_cases he : d.natAbs ≤ limit
    · have fields := normalized_fields n d hd
      simp only [new, NewSafe, hd, hn, he, ne_eq, not_false_eq_true, and_self, checkedAbs,
        ↓reduceIte, Option.bind, Bind.bind, Option.pure_def]
      rw [(Prod.mk.inj fields).1, (Prod.mk.inj fields).2, Rat.mkRat_self]
    · simp [new, checkedAbs, NewSafe, hd, he, hn]
  · simp [new, checkedAbs, NewSafe, hd, hn]

theorem new_fits {n d : Int} {r : Rat} (h : new n d = some r) : Fits r := by
  rw [new_spec] at h
  split at h
  · rename_i hs
    cases h
    obtain ⟨hd, hn, he⟩ := hs
    have fields := normalized_fields n d hd
    unfold Fits
    rw [← (Prod.mk.inj fields).1, ← (Prod.mk.inj fields).2]
    refine ⟨?_, Nat.le_trans (Nat.div_le_self _ _) he⟩
    simp only [Int.natAbs_mul, Int.natAbs_natCast]
    split <;> simpa using Nat.le_trans (Nat.div_le_self n.natAbs (gcd n.natAbs d.natAbs)) hn
  · contradiction


/-- checked_mul or checked_add may produce i128::MIN as an intermediate.
    The final checked_abs in new additionally excludes that endpoint. -/
private theorem checked_new (n d : Int) :
    (do let i ← checked n; let j ← checked d; new i j) =
      if NewSafe n d then some (Rat.divInt n d) else none := by
  by_cases hn : inRange n
  · by_cases hd : inRange d
    · simp [checked, hn, hd, new_spec]
    · have h : ¬ NewSafe n d := by unfold NewSafe inRange limit at *; omega
      simp [checked, hn, hd, h]
  · have h : ¬ NewSafe n d := by unfold NewSafe inRange limit at *; omega
    simp [checked, hn, h]

def left (a b : Rat) := a.num * (↑(b.den / gcd a.den b.den) : Int)
def right (a b : Rat) := b.num * (↑(a.den / gcd a.den b.den) : Int)
def common (a b : Rat) := (↑(a.den / gcd a.den b.den) : Int) * b.den

abbrev CrossSafe (a b : Rat) : Prop := inRange (left a b) ∧ inRange (right a b)

abbrev AddSafe (a b : Rat) : Prop :=
  a.num = 0 ∨ b.num = 0 ∨
  (CrossSafe a b ∧ NewSafe (left a b + right a b) (common a b))

private theorem cross {α : Type} (a b : Rat) (f : Int → Int → Option α) :
    (do let i ← checked (left a b); let j ← checked (right a b); f i j) =
      if CrossSafe a b then f (left a b) (right a b) else none := by
  by_cases hl : inRange (left a b) <;> by_cases hr : inRange (right a b) <;>
    simp [CrossSafe, checked, hl, hr]

theorem add_fraction (a b : Rat) :
    Rat.divInt (left a b + right a b) (common a b) = a + b := by
  unfold left right common
  rw [gcd_eq, ← Int.natCast_mul, Rat.divInt_ofNat, Rat.add_def']
  have hp := Nat.gcd_ne_zero_left (n := b.den) a.den_nz
  rw [← Rat.mkRat_mul_right hp]
  simp only [Int.add_mul, Int.mul_assoc, Int.ofNat_mul_ofNat,
    Nat.div_mul_cancel (Nat.gcd_dvd_left ..), Nat.div_mul_cancel (Nat.gcd_dvd_right ..)]
  rw [Nat.mul_right_comm, Nat.div_mul_cancel (Nat.gcd_dvd_left ..)]

theorem checkedAdd_spec (a b : Rat) :
    checkedAdd a b = if AddSafe a b then some (a + b) else none := by
  by_cases ha : a.num = 0
  · rw [Rat.num_eq_zero.mp ha]
    simp [checkedAdd, AddSafe, Rat.zero_add]
  by_cases hb : b.num = 0
  · rw [Rat.num_eq_zero.mp hb]
    simp [checkedAdd, AddSafe, Rat.add_zero, ha]
  simp only [checkedAdd, ha, hb, ↓reduceIte, AddSafe, false_or]
  erw [cross a b (fun i j => do
    let n ← checked (i + j)
    let d ← checked (common a b)
    new n d)]
  split
  · rename_i good
    rw [checked_new, add_fraction]
    simp only [and_iff_right good]
  · rename_i bad
    simp [bad]


def productNum (a b : Rat) : Int :=
  a.num.tdiv (gcd a.num.natAbs b.den) * b.num.tdiv (gcd b.num.natAbs a.den)

def productDen (a b : Rat) : Int :=
  (↑(a.den / gcd b.num.natAbs a.den) : Int) * ↑(b.den / gcd a.num.natAbs b.den)

abbrev MulSafe (a b : Rat) : Prop :=
  (a.num = 0 ∨ b.num = 0) ∨ a = 1 ∨ b = 1 ∨
  (a.num.natAbs ≤ limit ∧ b.num.natAbs ≤ limit ∧ NewSafe (productNum a b) (productDen a b))

theorem mul_fraction (a b : Rat) :
    Rat.divInt (productNum a b) (productDen a b) = a * b := by
  unfold productNum productDen
  rw [gcd_eq, gcd_eq, ← Int.natCast_mul, Rat.divInt_ofNat, Rat.mul_def']
  have h₁ : a.num.natAbs.gcd b.den ≠ 0 := Nat.gcd_ne_zero_right b.den_nz
  have h₂ : b.num.natAbs.gcd a.den ≠ 0 := Nat.gcd_ne_zero_right a.den_nz
  rw [← Rat.mkRat_mul_right (Nat.mul_ne_zero h₁ h₂)]
  rw [Int.natCast_mul, ← Int.mul_assoc, Int.mul_right_comm (Int.tdiv ..),
      Int.tdiv_mul_cancel (Int.ofNat_dvd_left.2 <| Nat.gcd_dvd_left ..), Int.mul_assoc,
      Int.tdiv_mul_cancel (Int.ofNat_dvd_left.2 <| Nat.gcd_dvd_left ..)]
  rw [← Nat.mul_assoc, Nat.mul_right_comm, Nat.mul_right_comm (_/_),
      Nat.div_mul_cancel (Nat.gcd_dvd_right ..), Nat.mul_assoc,
      Nat.div_mul_cancel (Nat.gcd_dvd_right ..)]

theorem checkedMul_spec (a b : Rat) :
    checkedMul a b = if MulSafe a b then some (a * b) else none := by
  by_cases zero : a.num = 0 ∨ b.num = 0
  · rcases zero with ha|hb
    · simp [checkedMul, MulSafe, Rat.num_eq_zero.mp ha]
    · simp [checkedMul, MulSafe, Rat.num_eq_zero.mp hb]
  by_cases ha : a = 1
  · simp only [checkedMul, MulSafe, zero, false_or, ↓reduceIte]
    simp [ha]
  by_cases hb : b = 1
  · simp only [checkedMul, MulSafe, zero, ha, false_or, ↓reduceIte]
    simp [hb]
  simp only [checkedMul, MulSafe, zero, ha, hb, ↓reduceIte, false_or]
  by_cases hn : a.num.natAbs ≤ limit
  · by_cases hm : b.num.natAbs ≤ limit
    · simp only [checkedAbs, hn, hm, ↓reduceIte, true_and, Option.bind, Bind.bind]
      change (do let i ← checked (productNum a b); let j ← checked (productDen a b); new i j) = _
      rw [checked_new, mul_fraction]
    · simp [checkedAbs, hn, hm]
  · simp [checkedAbs, hn]

theorem checkedNeg_spec (a : Rat) (fa : Fits a) : checkedNeg a = some (-a) := by
  have h : inRange (-a.num) := by unfold Fits inRange limit at *; omega
  have q : NewSafe (-a.num) a.den := by
    simp [NewSafe, a.den_nz, fa.1, fa.2]
  have e : Rat.divInt (-a.num) a.den = -a := by
    rw [← Rat.neg_divInt, Rat.num_divInt_den]
  simp only [checkedNeg, h, checked, new_spec, ite_eq_left q, e, ↓reduceIte, Option.bind, Bind.bind]

theorem checkedSub_spec (a b : Rat) (fb : Fits b) :
    checkedSub a b = if AddSafe a (-b) then some (a - b) else none := by
  simp [checkedSub, checkedNeg_spec b fb, checkedAdd_spec, Rat.sub_eq_add_neg]

theorem checkedDiv_spec (a b : Rat) (fb : Fits b) :
    checkedDiv a b = if b ≠ 0 ∧ MulSafe a b⁻¹ then some (a / b) else none := by
  by_cases h : b.num = 0
  · simp [checkedDiv, Rat.num_eq_zero.mp h]
  have safe : NewSafe b.den b.num := by simp [NewSafe, h, fb.1, fb.2]
  have eq : Rat.divInt b.den b.num = b⁻¹ := by
    rw [← Rat.inv_divInt, Rat.num_divInt_den]
  have nz := mt Rat.num_eq_zero.mpr h
  simp only [checkedDiv, h, new_spec, ite_eq_left safe, eq, checkedMul_spec, Rat.div_def,
    and_iff_right nz, ↓reduceIte, Option.bind, Bind.bind]


def orderOf (a b : Rat) : Ordering :=
  if a < b then .lt else if b < a then .gt else .eq

abbrev OppositeSign (a b : Rat) : Prop := (decide (a.num < 0) != decide (b.num < 0)) = true

abbrev CmpSafe (a b : Rat) : Prop := a = b ∨ OppositeSign a b ∨ CrossSafe a b

theorem scaled_lt (a b : Rat) : left a b < right a b ↔ a < b := by
  unfold left right
  rw [gcd_eq, Rat.lt_iff]
  have hg : 0 < (↑(a.den.gcd b.den) : Int) :=
    by have := Nat.gcd_pos_of_pos_left b.den a.den_pos; omega
  rw [← Int.mul_lt_mul_right hg]
  simp only [Int.mul_assoc, Int.ofNat_mul_ofNat, Nat.div_mul_cancel (Nat.gcd_dvd_left ..),
    Nat.div_mul_cancel (Nat.gcd_dvd_right ..)]

theorem scaled_cmp (a b : Rat) : compare (left a b) (right a b) = orderOf a b := by
  have ab := scaled_lt a b
  have ba : right a b < left a b ↔ b < a := by
    simpa only [left, right, gcd_eq, Nat.gcd_comm b.den] using scaled_lt b a
  unfold orderOf
  split
  · apply Int.compare_eq_lt.mpr
    exact ab.mpr (by assumption)
  · split
    · apply Int.compare_eq_gt.mpr
      exact ba.mpr (by assumption)
    · rename_i notab notba
      apply Int.compare_eq_eq.mpr
      have := mt ab.mp notab
      have := mt ba.mp notba
      omega

private theorem opposite_lt {a b : Rat} (hn : a.num < 0) (hp : ¬ b.num < 0) : a < b := by
  have l : a < 0 := by
    rw [Rat.lt_iff]
    simpa using hn
  apply Rat.not_le.mp
  intro h
  exact Rat.not_lt.mpr (Rat.le_trans (Rat.num_nonneg.mp (by omega)) h) l

theorem opposite_cmp (a b : Rat) (h : OppositeSign a b) :
    compare a.num b.num = orderOf a b := by
  unfold orderOf
  by_cases ha : a.num < 0
  · have hb : ¬ b.num < 0 := by simpa [OppositeSign, ha] using h
    rw [ite_eq_left (opposite_lt ha hb)]
    exact Int.compare_eq_lt.mpr (by omega)
  · have hb : b.num < 0 := by simpa [OppositeSign, ha] using h
    have lt := opposite_lt hb ha
    rw [ite_eq_right (Rat.not_lt.mpr (Rat.le_of_lt lt)), ite_eq_left lt]
    exact Int.compare_eq_gt.mpr (by omega)

theorem checkedCmp_spec (a b : Rat) :
    checkedCmp a b = if CmpSafe a b then some (orderOf a b) else none := by
  by_cases eq : a = b
  · subst b
    have h : ¬ a < a := Rat.not_lt.mpr Rat.le_refl
    simp [checkedCmp, CmpSafe, orderOf, h]
  by_cases h : OppositeSign a b
  · rw [ite_eq_left (show CmpSafe a b from .inr (.inl h))]
    simp only [checkedCmp, eq, h, ↓reduceIte, opposite_cmp a b h, Option.pure_def]
  · simp only [checkedCmp, CmpSafe, eq, false_or, h, ↓reduceIte]
    erw [cross a b (fun i j => some (compare i j)), scaled_cmp]


/-- Safety is computed along the unbounded mathematical partial sums.
    It mentions neither the checked loop nor its result. -/
def partialSafe (s : Rat) : List (Rat × Rat) → Bool
  | [] => true
  | (a,b) :: rest =>
    decide (MulSafe a b ∧ AddSafe s (a * b)) && partialSafe (s + a * b) rest

abbrev DotSafe (xs ys : List Rat) : Prop :=
  xs.length = ys.length ∧ partialSafe 0 (xs.zip ys) = true

theorem fold_spec (s : Rat) (ps : List (Rat × Rat)) :
    ps.foldlM (fun c ab => do checkedAdd c (← checkedMul ab.1 ab.2)) s =
      if partialSafe s ps then some (ps.foldl (fun c ab => c + ab.1 * ab.2) s) else none := by
  induction ps generalizing s with
  | nil => rfl
  | cons ab ps ih =>
    obtain ⟨a, b⟩ := ab
    have step : (do checkedAdd s (← checkedMul a b)) =
        if MulSafe a b ∧ AddSafe s (a*b) then some (s+a*b) else none := by
      rw [checkedMul_spec]
      split
      · rename_i hm
        simp only [and_iff_right hm, Bind.bind, Option.bind, checkedAdd_spec]
      · rename_i hm
        simp [hm]
    rw [List.foldlM_cons, List.foldl_cons, partialSafe, step]
    simp only [Bool.and_eq_true, decide_eq_true_eq]
    split
    · rename_i ok
      simp only [and_iff_right ok]
      exact ih _
    · rename_i bad
      simp [bad]

private theorem qsum_shift (n : Nat) (f : Nat → Rat) :
    qsum (n+1) f = f 0 + qsum n (fun i => f (i+1)) := by
  induction n with
  | zero => simp [qsum, Rat.add_zero, Rat.zero_add]
  | succ n ih =>
    rw [qsum, ih, Rat.add_assoc]
    rfl

theorem fold_dot (xs ys : List Rat) (s : Rat) (eq : xs.length = ys.length) :
    (xs.zip ys).foldl (fun c ab => c + ab.1 * ab.2) s =
      s + dot xs.length (fun i => xs.getD i 0) (fun i => ys.getD i 0) := by
  induction xs generalizing ys s with
  | nil => simp [dot, qsum, Rat.add_zero]
  | cons a xs ih =>
    cases ys with
    | nil => simp at eq
    | cons b ys =>
      simp only [List.length_cons, Nat.succ.injEq] at eq
      rw [List.zip_cons_cons, List.foldl_cons, ih ys _ eq]
      unfold dot
      rw [List.length_cons, qsum_shift, Rat.add_assoc]
      simp only [List.getD_cons_zero, List.getD_cons_succ]

theorem checkedDot_spec (xs ys : List Rat) :
    checkedDot xs ys = if DotSafe xs ys then
      some (dot xs.length (fun i => xs.getD i 0) (fun i => ys.getD i 0)) else none := by
  by_cases eq : xs.length = ys.length
  · simp only [checkedDot, DotSafe, eq, ne_eq, not_true_eq_false, ↓reduceIte, true_and]
    rw [fold_spec, fold_dot xs ys _ eq, Rat.zero_add, eq]
  · simp [checkedDot, DotSafe, eq]

theorem overflow_separates :
    Fits (limit : Rat) ∧ Fits 1 ∧
    checkedAdd (limit : Rat) 1 = none ∧ (limit : Rat) + 1 = ((2 ^ 127 : Nat) : Rat) := by
  unfold Fits
  decide +kernel


theorem checkedAdd_fits {a b q : Rat} (fa : Fits a) (fb : Fits b)
    (h : checkedAdd a b = some q) : Fits q := by
  rw [checkedAdd] at h
  split at h
  · cases h
    exact fb
  split at h
  · cases h
    exact fa
  simp only [Bind.bind, Option.bind_eq_some_iff] at h
  obtain ⟨_, _, _, _, _, _, _, _, done⟩ := h
  exact new_fits done

theorem checkedMul_fits {a b q : Rat} (fa : Fits a) (fb : Fits b)
    (h : checkedMul a b = some q) : Fits q := by
  rw [checkedMul] at h
  split at h
  · cases h
    unfold Fits
    decide
  split at h
  · cases h
    exact fb
  split at h
  · cases h
    exact fa
  simp only [Bind.bind, Option.bind_eq_some_iff] at h
  obtain ⟨_, _, _, _, _, _, _, _, done⟩ := h
  exact new_fits done

theorem checkedDot_fits {xs ys : List Rat} {q : Rat}
    (fx : ∀ a ∈ xs, Fits a) (fy : ∀ b ∈ ys, Fits b)
    (h : checkedDot xs ys = some q) : Fits q := by
  suffices ∀ ps : List (Rat × Rat), ∀ s : Rat, Fits s →
      (∀ ab ∈ ps, Fits ab.1 ∧ Fits ab.2) →
      ps.foldlM (fun c ab => do checkedAdd c (← checkedMul ab.1 ab.2)) s = some q → Fits q by
    rw [checkedDot] at h
    split at h
    · contradiction
    apply this _ 0 (by unfold Fits; decide) _ h
    exact fun ab mem => ⟨fx _ (List.of_mem_zip mem).1, fy _ (List.of_mem_zip mem).2⟩
  intro ps
  induction ps with
  | nil =>
    intro s fs _ h
    cases h
    exact fs
  | cons ab ps ih =>
    intro s fs fp h
    rw [List.foldlM_cons] at h
    simp only [Bind.bind, Option.bind_eq_some_iff] at h
    obtain ⟨v, ⟨u, hu, hv⟩, rest⟩ := h
    obtain ⟨fa, fb⟩ := fp ab (by simp)
    exact ih v (checkedAdd_fits fs (checkedMul_fits fa fb hu) hv)
      (fun ab mem => fp ab (List.mem_cons_of_mem _ mem)) rest


def checkedFloor (a : Rat) : Option Int :=
  let q := a.num.tdiv a.den
  if a.num < 0 ∧ a.num.tmod a.den ≠ 0 then checked (q - 1) else some q

def checkedCeil (a : Rat) : Option Int :=
  let q := a.num.tdiv a.den
  if a.num > 0 ∧ a.num.tmod a.den ≠ 0 then checked (q + 1) else some q

private theorem floor_bound (a : Rat) (h : Fits a) : a.floor.natAbs ≤ limit := by
  rw [Rat.floor_def]
  have d : 0 < (a.den : Int) := by have := a.den_pos; omega
  have bound := h.1
  by_cases hn : 0 ≤ a.num
  · have := Int.ediv_le_self (a.den : Int) hn
    have := Int.ediv_nonneg hn (Int.le_of_lt d)
    omega
  · have left : a.num ≤ a.num / a.den := by
      rw [Int.le_ediv_iff_mul_le d]
      simpa using Int.mul_le_mul_of_nonpos_left (show a.num ≤ 0 by omega)
        (show 1 ≤ (a.den : Int) by omega)
    have right : a.num / a.den < 0 := by
      apply Int.not_le.mp
      rw [Int.le_ediv_iff_mul_le d, Int.zero_mul]
      exact hn
    omega

private theorem floor_adjust (a : Rat) :
    a.floor = if a.num < 0 ∧ a.num.tmod a.den ≠ 0
      then a.num.tdiv a.den - 1 else a.num.tdiv a.den := by
  simp only [Rat.floor_def, Int.ediv_eq_tdiv, Int.sign_natCast_of_ne_zero a.den_nz,
    Int.dvd_iff_tmod_eq_zero]
  split <;> split <;> omega

theorem checkedFloor_spec (a : Rat) (ha : Fits a) : checkedFloor a = some a.floor := by
  have bound := floor_bound a ha
  have h : inRange a.floor := by unfold inRange limit at *; omega
  rw [floor_adjust] at h ⊢
  unfold checkedFloor
  split <;> simp_all [checked]

theorem checkedCeil_spec (a : Rat) (ha : Fits a) : checkedCeil a = some a.ceil := by
  have hn : Fits (-a) := by simpa [Fits, Rat.neg_num, Rat.neg_den] using ha
  have bound := floor_bound (-a) hn
  have h : inRange a.ceil := by rw [Rat.ceil_eq_neg_floor_neg]; unfold inRange limit at *; omega
  have he : a.ceil = if a.num > 0 ∧ a.num.tmod a.den ≠ 0
      then a.num.tdiv a.den + 1 else a.num.tdiv a.den := by
    rw [Rat.ceil_eq_neg_floor_neg, floor_adjust, Rat.neg_num, Rat.neg_den, Int.neg_tdiv, Int.neg_tmod]
    split <;> split <;> omega
  rw [he] at h ⊢
  unfold checkedCeil
  split <;> simp_all [checked]

end OptimizeProofs.RustRational

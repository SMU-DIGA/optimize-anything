
import OptimizeProofs.Anytime

/-!
Semantics of the exact-vector part of tools/rsi/milp/verify.py. Columns
combine the parallel arrays. An ordered list of entries represents row.items().
An absent endpoint represents infinity, in the direction given by its field.
Only decoded int/Fraction values are represented. Rejection of a wrong length
or failed feasibility check is represented by none, as is an infinite bound.
-/

namespace OptimizeProofs.PythonSparse

set_option autoImplicit false

structure Column where
  cost : Rat
  lo : Option Rat
  hi : Option Rat
  discrete : Bool
  deriving Inhabited

abbrev Entries := List (Nat × Rat)

structure Row where
  lo : Option Rat
  terms : Entries
  hi : Option Rat

structure Problem where
  cols : List Column
  rows : List Row
  offset : Rat

def WellFormed (p : Problem) : Prop :=
  ∀ r ∈ p.rows, ∀ t ∈ r.terms, t.1 < p.cols.length

abbrev Vec := Nat → Rat
abbrev col (p : Problem) (j : Nat) := p.cols.getD j default
abbrev val (x : List Rat) (j : Nat) := x.getD j 0
abbrev costs (p : Problem) (j : Nat) := (col p j).cost

def contains (lo hi : Option Rat) (v : Rat) : Prop :=
  (∀ a, lo = some a → a ≤ v) ∧ (∀ b, hi = some b → v ≤ b)

/-- Coefficient of a dense column in the mathematical matrix. -/
def coeff : Entries → Vec
  | [], _ => 0
  | (i,a)::ts, j => (if i = j then a else 0) + coeff ts j

def Feasible (p : Problem) (x : List Rat) : Prop :=
  x.length = p.cols.length ∧
  (∀ j, j < p.cols.length → contains (col p j).lo (col p j).hi (val x j) ∧
    ((col p j).discrete = true → ∃ z : Int, val x j = (z : Rat))) ∧
  ∀ r ∈ p.rows, contains r.lo r.hi (dot p.cols.length (coeff r.terms) (val x))

def cost (p : Problem) (x : List Rat) : Rat :=
  p.offset + dot p.cols.length (costs p) (val x)

/-! Point check, including the sparse-to-dense equality. -/

def inside (v : Rat) (lo hi : Option Rat) : Bool :=
  lo.all (fun a => decide (a ≤ v)) && hi.all (fun b => decide (v ≤ b))

theorem inside_iff (v : Rat) (lo hi : Option Rat) :
    inside v lo hi = true ↔ contains lo hi v := by
  cases lo <;> cases hi <;> simp [inside, contains]

def rowSum (ts : Entries) (x : Vec) : Rat :=
  ts.foldl (fun s t => s + t.2 * x t.1) 0

def objective (p : Problem) (x : List Rat) : Option Rat :=
  let js := List.range p.cols.length
  if x.length ≠ p.cols.length then none
  else if js.all (fun j => inside (val x j) (col p j).lo (col p j).hi &&
      (!(col p j).discrete || decide ((val x j).den = 1))) then
    if p.rows.all (fun r => inside (rowSum r.terms (val x)) r.lo r.hi) then
      some (p.offset + js.foldl (fun s j => s + costs p j * val x j) 0)
    else none
  else none

private theorem sum_range (f : Vec) (n : Nat) :
    (List.range n).foldl (fun s j => s + f j) 0 = qsum n f := by
  induction n with
  | zero => rfl
  | succ n ih => rw [List.range_succ, List.foldl_append, ih, qsum]; rfl

private theorem single (n i : Nat) (a : Rat) (x : Vec) (h : i < n) :
    qsum n (fun j => (if i = j then a else 0) * x j) = a * x i := by
  induction n with
  | zero => omega
  | succ n ih =>
    rw [qsum]
    by_cases hi : i = n
    · have eq : qsum n (fun j => (if i = j then a else 0) * x j) = 0 := by
        apply Eq.trans _ (qsum_zero n)
        apply qsum_congr
        intro j hj
        simp [show i ≠ j by omega]
      rw [eq]
      simp [hi, Rat.zero_add]
    · simp [ih (by omega), hi, Rat.add_zero]

private theorem rowSum_acc (n : Nat) (ts : Entries) (x : Vec)
    (valid : ∀ t ∈ ts, t.1 < n) (s : Rat) :
    ts.foldl (fun z t => z + t.2 * x t.1) s = s + dot n (coeff ts) x := by
  induction ts generalizing s with
  | nil => simp [dot, coeff, qsum_zero, Rat.add_zero]
  | cons t ts ih =>
    obtain ⟨i, a⟩ := t
    have hi : i < n := valid (i,a) (by simp)
    have tail := fun t ht => valid t (List.mem_cons_of_mem (i,a) ht)
    rw [List.foldl_cons, ih tail]
    simp only [dot, coeff, Rat.add_mul, qsum_add, single n i a x hi, Rat.add_assoc]

theorem rowSum_eq (n : Nat) (ts : Entries) (x : Vec)
    (valid : ∀ t ∈ ts, t.1 < n) :
    rowSum ts x = dot n (coeff ts) x := by
  simpa [rowSum, Rat.zero_add] using rowSum_acc n ts x valid 0

private theorem integral_iff (q : Rat) : q.den = 1 ↔ ∃ z : Int, q = (z : Rat) := by
  constructor
  · intro h
    exact ⟨q.num, Rat.ext rfl h⟩
  · rintro ⟨z, rfl⟩
    rfl

private theorem discrete_iff (flag : Bool) (v : Rat) :
    (!flag || decide (v.den = 1)) = true ↔
    (flag = true → ∃ z : Int, v = (z : Rat)) := by
  cases flag <;> simp [integral_iff]

theorem objective_iff {p : Problem} (hp : WellFormed p) (x : List Rat) (u : Rat) :
    objective p x = some u ↔ Feasible p x ∧ cost p x = u := by
  have sparse : (∀ r ∈ p.rows, contains r.lo r.hi (rowSum r.terms (val x))) ↔
      (∀ r ∈ p.rows, contains r.lo r.hi (dot p.cols.length (coeff r.terms) (val x))) := by
    constructor <;> intro h r hr <;> simpa only [rowSum_eq _ _ _ (hp r hr)] using h r hr
  have eq := sum_range (fun j => costs p j * val x j) p.cols.length
  unfold objective
  dsimp only
  simp only [eq]
  repeat' first | split
  all_goals
    simp only [List.all_eq_true, Bool.and_eq_true, List.mem_range, inside_iff, discrete_iff, sparse,
      Option.some.injEq, Feasible, ne_eq] at *
    unfold cost
    simp only [dot] at *
    grind



/-! Exact objective lattice, including the early exit on a paid continuous column. -/

def grid : List Column → Nat → Nat → Option (Nat × Nat)
  | [], a, b => some (a,b)
  | c::cs, a, b =>
    if c.cost = 0 then grid cs a b
    else if c.discrete then grid cs (a.gcd c.cost.num.natAbs) (b.lcm c.cost.den)
    else none

def spacing (a b : Nat) := Rat.divInt a b

def lattice (p : Problem) (lower : Rat) : Rat :=
  match grid p.cols 0 1 with
  | none => lower
  | some (a,b) =>
    if a = 0 then lower else
      let step := spacing a b
      p.offset + step * (((lower - p.offset) / step).ceil : Rat)

def OnGrid (a b : Nat) (c : Column) : Prop :=
  c.cost ≠ 0 → c.discrete = true ∧ a ∣ c.cost.num.natAbs ∧ c.cost.den ∣ b

theorem grid_spec {cs : List Column} {u v a b : Nat} (hv : 0 < v)
    (ok : grid cs u v = some (a,b)) :
    a ∣ u ∧ v ∣ b ∧ 0 < b ∧ ∀ c ∈ cs, OnGrid a b c := by
  induction cs generalizing u v with
  | nil =>
    simp only [grid, Option.some.injEq, Prod.mk.injEq] at ok
    obtain ⟨rfl, rfl⟩ := ok
    simp [hv]
  | cons c cs ih =>
    rw [grid] at ok
    split at ok
    · rename_i z
      obtain ⟨ha, hb, hp, ht⟩ := ih hv ok
      refine ⟨ha, hb, hp, ?_⟩
      intro d hd
      rcases List.mem_cons.mp hd with rfl | h
      · simp [OnGrid, z]
      exact ht d h
    · split at ok
      · rename_i disc
        obtain ⟨ha, hb, hp, ht⟩ := ih (Nat.lcm_pos hv c.cost.den_pos) ok
        refine ⟨Nat.dvd_trans ha (Nat.gcd_dvd_left ..),
          Nat.dvd_trans (Nat.dvd_lcm_left ..) hb, hp, ?_⟩
        intro d hd
        rcases List.mem_cons.mp hd with rfl | h
        · exact fun _ => ⟨disc, Nat.dvd_trans ha (Nat.gcd_dvd_right ..),
            Nat.dvd_trans (Nat.dvd_lcm_right ..) hb⟩
        exact ht d h
      · contradiction

private theorem grid_multiple {q : Rat} {a b : Nat} (hb : 0 < b)
    (top : a ∣ q.num.natAbs) (bottom : q.den ∣ b) :
    ∃ k : Int, q = spacing a b * (k : Rat) := by
  obtain ⟨x, hx⟩ := Int.ofNat_dvd_left.mpr top
  obtain ⟨d, rfl⟩ := bottom
  have nd : (d : Int) ≠ 0 := by
    intro h
    have : d = 0 := by omega
    simp [this] at hb
  refine ⟨x * d, ?_⟩
  have cast : ((x * (d : Int) : Int) : Rat) = Rat.divInt (x*d) 1 := by
    exact (Rat.num_divInt_den ((x * d : Int) : Rat)).symm
  rw [spacing, cast, Rat.divInt_mul_divInt, Int.mul_one, Int.natCast_mul, ← Int.mul_assoc,
    ← hx, Rat.divInt_mul_right nd, Rat.num_divInt_den]

private theorem grid_dot (n : Nat) (step : Rat) (x c : Vec)
    (multiple : ∀ j, j < n → ∃ k : Int, c j * x j = step * (k : Rat)) :
    ∃ k : Int, dot n c x = step * (k : Rat) := by
  induction n with
  | zero => exact ⟨0, by simp [dot, qsum]⟩
  | succ n ih =>
    obtain ⟨i, hi⟩ := ih fun j hj => multiple j (by omega)
    obtain ⟨k, hk⟩ := multiple n (by omega)
    exact ⟨i+k, by rw [dot, qsum, hk, Rat.intCast_add, Rat.mul_add, ← hi]; rfl⟩

theorem grid_cost {p : Problem} {x : List Rat} {a b : Nat} (hx : Feasible p x)
    (ok : grid p.cols 0 1 = some (a,b)) :
    ∃ k : Int, cost p x = p.offset + spacing a b * (k : Rat) := by
  obtain ⟨_, _, pos, all⟩ := grid_spec (by decide) ok
  unfold cost
  obtain ⟨k, hk⟩ := grid_dot p.cols.length (spacing a b) (val x) (costs p) (by
    intro j hj
    by_cases z : (col p j).cost = 0
    · exact ⟨0, by rw [costs, z]; simp⟩
    have mem : col p j ∈ p.cols := by
      simpa only [col, List.getD_eq_getElem?_getD, List.getElem?_eq_getElem hj,
        Option.getD_some] using List.getElem_mem hj
    obtain ⟨disc, top, bottom⟩ := all _ mem z
    obtain ⟨r, hr⟩ := grid_multiple pos top bottom
    obtain ⟨v, hv⟩ := (hx.2.1 j hj).2 disc
    exact ⟨r*v, by rw [hv, costs, hr, Rat.intCast_mul, Rat.mul_assoc]⟩)
  exact ⟨k, congrArg (p.offset + ·) hk⟩

theorem lattice_sound {p : Problem} {x : List Rat} {l : Rat} (hx : Feasible p x)
    (valid : l ≤ cost p x) : lattice p l ≤ cost p x := by
  unfold lattice
  split
  · exact valid
  · rename_i a b eq
    split
    · exact valid
    · rename_i ha
      have hb := (grid_spec (by decide) eq).2.2.1
      have hs : 0 < spacing a b := by
        rw [spacing, Rat.divInt_eq_div, Rat.div_def, Rat.intCast_natCast, Rat.intCast_natCast]
        exact Rat.mul_pos (Rat.natCast_pos.mpr (Nat.pos_of_ne_zero ha))
          (Rat.inv_pos.mpr (Rat.natCast_pos.mpr hb))
      obtain ⟨k, hk⟩ := grid_cost hx eq
      dsimp only
      rw [hk] at valid ⊢
      apply Rat.add_le_add_left.mpr
      apply Rat.mul_le_mul_of_nonneg_left _ (Rat.le_of_lt hs)
      apply Rat.intCast_le_intCast.mpr
      apply Rat.ceil_le_iff.mpr
      apply Rat.le_of_mul_le_mul_right _ hs
      rw [Rat.div_mul_cancel (Rat.ne_of_gt hs), Rat.mul_comm (k : Rat)]
      grind


/-! The mutable reduced-cost array represented by its lookup function. -/

def scatter (y : Rat) : Entries → Vec → Vec
  | [], c => c
  | (i,a)::ts, c => scatter y ts (fun j => if j = i then c j - y * a else c j)

theorem scatter_eq (y : Rat) (ts : Entries) (c : Vec) (j : Nat) :
    scatter y ts c j = c j - y * coeff ts j := by
  induction ts generalizing c with
  | nil => simp [scatter, coeff, Rat.sub_eq_add_neg, Rat.add_zero]
  | cons t ts ih =>
    obtain ⟨i,a⟩ := t
    rw [scatter, ih, coeff]
    by_cases h : i = j
    · subst i
      simp [Rat.mul_add, Rat.sub_eq_add_neg, Rat.add_assoc, Rat.neg_add]
    · simp [h, Ne.symm h, Rat.zero_add]

/-- A multiplier of zero uses neither endpoint. -/
def charge (v : Rat) (lo hi : Option Rat) : Option Rat :=
  if v = 0 then some 0
  else (if 0 < v then lo else hi).map (fun a => v * a)

def Active (v : Rat) (lo hi : Option Rat) : Prop :=
  (0 < v → lo.isSome = true) ∧ (v < 0 → hi.isSome = true)

def payment (v : Rat) (lo hi : Option Rat) : Rat :=
  v * (if 0 < v then lo.getD 0 else hi.getD 0)

theorem charge_iff (v : Rat) (lo hi : Option Rat) (a : Rat) :
    charge v lo hi = some a ↔ Active v lo hi ∧ payment v lo hi = a := by
  by_cases zero : v = 0
  · subst v
    simp [charge, Active, payment, Rat.lt_irrefl]
  by_cases pos : 0 < v
  · have neg : ¬ v < 0 := Rat.not_lt.mpr (Rat.le_of_lt pos)
    cases lo <;> simp [charge, Active, payment, pos, zero, neg]
  · have neg : v < 0 := by grind
    cases hi <;> simp [charge, Active, payment, pos, zero, neg]

theorem payment_le {v x : Rat} {lo hi : Option Rat} (finite : Active v lo hi)
    (ok : contains lo hi x) : payment v lo hi ≤ v * x := by
  by_cases pos : 0 < v
  · obtain ⟨a, ha⟩ := Option.isSome_iff_exists.mp (finite.1 pos)
    simp only [payment, pos, ↓reduceIte, ha, Option.getD_some]
    exact Rat.mul_le_mul_of_nonneg_left (ok.1 a ha) (Rat.le_of_lt pos)
  by_cases neg : v < 0
  · obtain ⟨a, ha⟩ := Option.isSome_iff_exists.mp (finite.2 neg)
    have h := Rat.mul_le_mul_of_nonneg_left (ok.2 a ha) (show 0 ≤ -v by grind)
    rw [Rat.neg_mul, Rat.neg_mul, Rat.neg_le_neg_iff] at h
    simpa only [payment, pos, ↓reduceIte, ha, Option.getD_some] using h
  have z : v = 0 := by grind
  simp [z, payment]

abbrev Priced := List (Rat × Row)

/-- First loop from bound. Reject a missing active row endpoint immediately. -/
def rowsLoop : Priced → Rat → Vec → Option (Rat × Vec)
  | [], l, c => some (l,c)
  | (y,r)::rs, l, c =>
    if y = 0 then rowsLoop rs l c
    else (charge y r.lo r.hi).bind fun a =>
      rowsLoop rs (l+a) (scatter y r.terms c)

/-- Direct weighted matrix transpose, independent of the array update order. -/
def transpose : Priced → Vec
  | [], _ => 0
  | (y,r)::rs, j => y * coeff r.terms j + transpose rs j

def rowTotal : Priced → Rat
  | [] => 0
  | (y,r)::rs => payment y r.lo r.hi + rowTotal rs

def RowsFinite (rs : Priced) : Prop := ∀ t ∈ rs, Active t.1 t.2.lo t.2.hi

theorem rows_eq (rs : Priced) (l : Rat) (c : Vec) (s : Rat × Vec) :
    rowsLoop rs l c = some s ↔ RowsFinite rs ∧
      (l + rowTotal rs, fun j => c j - transpose rs j) = s := by
  induction rs generalizing l c with
  | nil => simp [rowsLoop, RowsFinite, rowTotal, transpose, Rat.sub_eq_add_neg, Rat.add_zero]
  | cons t rs ih =>
    obtain ⟨y,r⟩ := t
    rw [rowsLoop, rowTotal]
    have rf : RowsFinite ((y,r) :: rs) ↔ Active y r.lo r.hi ∧ RowsFinite rs := by
      simp [RowsFinite]
    rw [rf]
    split
    · rename_i z
      subst y
      rw [ih]
      simp [Active, payment, transpose, Rat.lt_irrefl, Rat.zero_add]
    · rw [Option.bind_eq_some_iff]
      have costEq : (fun j => scatter y r.terms c j - transpose rs j) =
          (fun j => c j - transpose ((y,r) :: rs) j) := by
        funext j
        rw [scatter_eq, transpose]
        simp [Rat.sub_eq_add_neg, Rat.neg_add, Rat.add_assoc]
      simp only [charge_iff, ih, costEq, Rat.add_assoc]
      constructor
      · rintro ⟨a, ⟨fin, rfl⟩, rest, valEq⟩
        exact ⟨⟨fin,rest⟩, valEq⟩
      · rintro ⟨⟨fin, rest⟩, valEq⟩
        exact ⟨_, ⟨fin, rfl⟩, rest, valEq⟩


/-- Second loop from bound, in column order. -/
def colsLoop (p : Problem) (c : Vec) : List Nat → Rat → Option Rat
  | [], l => some l
  | j::js, l =>
    if c j = 0 then colsLoop p c js l
    else (charge (c j) (col p j).lo (col p j).hi).bind (fun a => colsLoop p c js (l+a))

def colPay (p : Problem) (c : Vec) : Vec :=
  fun j => payment (c j) (col p j).lo (col p j).hi

private theorem cols_spec (p : Problem) (c : Vec) (js : List Nat) (l v : Rat) :
    colsLoop p c js l = some v ↔
    (∀ j ∈ js, Active (c j) (col p j).lo (col p j).hi) ∧
      js.foldl (fun z j => z + colPay p c j) l = v := by
  induction js generalizing l with
  | nil => simp [colsLoop]
  | cons j js ih =>
    rw [colsLoop, List.foldl_cons]
    split
    · rename_i z
      rw [ih]
      simp [colPay, payment, Active, z, Rat.lt_irrefl, Rat.add_zero]
    · rw [Option.bind_eq_some_iff]
      simp only [charge_iff, ih, colPay]
      constructor
      · rintro ⟨_, ⟨fin, rfl⟩, tail, eq⟩
        refine ⟨?_, eq⟩
        intro k hk
        rcases List.mem_cons.mp hk with rfl | rest
        · exact fin
        · exact tail k rest
      · rintro ⟨all, eq⟩
        exact ⟨_, ⟨all j List.mem_cons_self, rfl⟩, fun k hk =>
          all k (List.mem_cons_of_mem _ hk), eq⟩

private theorem sum_from (f : Vec) (n : Nat) (l : Rat) :
    (List.range n).foldl (fun s j => s + f j) l = l + qsum n f := by
  induction n with
  | zero => simp [qsum, Rat.add_zero]
  | succ n ih => simp [List.range_succ, List.foldl_append, ih, qsum, Rat.add_assoc]

def ColsFinite (p : Problem) (c : Vec) : Prop :=
  ∀ j, j < p.cols.length → Active (c j) (col p j).lo (col p j).hi

theorem cols_eq (p : Problem) (c : Vec) (l v : Rat) :
    colsLoop p c (List.range p.cols.length) l = some v ↔
      ColsFinite p c ∧ l + qsum p.cols.length (colPay p c) = v := by
  rw [cols_spec, sum_from]
  simp [ColsFinite]

def bound (p : Problem) (prices : List Rat) : Option Rat :=
  if prices.length ≠ p.rows.length then none else
    (rowsLoop (prices.zip p.rows) p.offset (costs p)).bind fun s =>
      (colsLoop p s.2 (List.range p.cols.length) s.1).map (lattice p)

def reduced (p : Problem) (rs : Priced) (j : Nat) : Rat := costs p j - transpose rs j

def dualValue (p : Problem) (rs : Priced) : Rat :=
  p.offset + rowTotal rs + qsum p.cols.length (colPay p (reduced p rs))

def FinitePrice (p : Problem) (prices : List Rat) : Prop :=
  prices.length = p.rows.length ∧ RowsFinite (prices.zip p.rows) ∧
    ColsFinite p (reduced p (prices.zip p.rows))

/-- The two mutable sparse loops return exactly the scalar formula computed
from a matrix transpose and sign-selected endpoints. -/
theorem bound_iff (p : Problem) (prices : List Rat) (l : Rat) :
    bound p prices = some l ↔ FinitePrice p prices ∧
      lattice p (dualValue p (prices.zip p.rows)) = l := by
  unfold bound
  split
  · rename_i dim
    simp [FinitePrice, dim]
  · rename_i dim
    have size : prices.length = p.rows.length := by omega
    simp only [Option.bind_eq_some_iff, rows_eq, Option.map_eq_some_iff]
    constructor
    · rintro ⟨_, ⟨rows, rfl⟩, v, cols, h⟩
      obtain ⟨finite, rfl⟩ := (cols_eq _ _ _ _).mp cols
      exact ⟨⟨size, rows, finite⟩, h⟩
    · rintro ⟨⟨_, rows, cols⟩, h⟩
      exact ⟨_, ⟨rows, rfl⟩, _, (cols_eq _ _ _ _).mpr ⟨cols, rfl⟩, h⟩

theorem missing_endpoint_iff (p : Problem) (prices : List Rat) :
    bound p prices = none ↔ ¬ FinitePrice p prices := by
  constructor
  · intro h finite
    have eq := (bound_iff p prices _).mpr ⟨finite, rfl⟩
    rw [h] at eq
    contradiction
  · intro h
    cases eq : bound p prices with
    | none => rfl
    | some v => exact False.elim (h ((bound_iff p prices v).mp eq).1)


private theorem rows_le {p : Problem} {x : List Rat} (hx : Feasible p x)
    (rs : Priced) (finite : RowsFinite rs) (fromRows : ∀ t ∈ rs, t.2 ∈ p.rows) :
    rowTotal rs ≤ dot p.cols.length (transpose rs) (val x) := by
  induction rs with
  | nil => simp [rowTotal, dot, transpose, qsum_zero]
  | cons t rs ih =>
    obtain ⟨y,r⟩ := t
    have first := payment_le (finite (y,r) List.mem_cons_self)
      (hx.2.2 r (fromRows (y,r) List.mem_cons_self))
    have later := ih (fun s h => finite s (List.mem_cons_of_mem _ h))
      (fun s h => fromRows s (List.mem_cons_of_mem _ h))
    simp only [rowTotal, dot, transpose, Rat.add_mul, qsum_add, Rat.mul_assoc,
      qsum_mul_left]
    exact Rat.le_trans (Rat.add_le_add_right.mpr first) (Rat.add_le_add_left.mpr later)

private theorem cols_le {p : Problem} {x : List Rat} (hx : Feasible p x)
    {c : Vec} (finite : ColsFinite p c) :
    qsum p.cols.length (colPay p c) ≤ dot p.cols.length c (val x) := by
  apply qsum_le
  exact fun j h => payment_le (finite j h) (hx.2.1 j h).1

theorem dualValue_le {p : Problem} {x prices : List Rat}
    (finite : FinitePrice p prices) (hx : Feasible p x) :
    dualValue p (prices.zip p.rows) ≤ cost p x := by
  let rs := prices.zip p.rows
  have rowBound := rows_le hx rs finite.2.1 (by
    rintro ⟨y,r⟩ h
    exact (List.of_mem_zip h).2)
  have colBound := cols_le hx finite.2.2
  have split : dot p.cols.length (transpose rs) (val x) +
      dot p.cols.length (reduced p rs) (val x) = dot p.cols.length (costs p) (val x) := by
    rw [dot, dot, dot, ← qsum_add]
    apply qsum_congr
    intro j _
    rw [← Rat.add_mul, reduced, Rat.add_comm, Rat.sub_add_cancel]
  rw [cost, ← split, dualValue, Rat.add_assoc]
  apply Rat.add_le_add_left.mpr
  exact Rat.le_trans (Rat.add_le_add_right.mpr rowBound) (Rat.add_le_add_left.mpr colBound)

theorem bound_sound {p : Problem} {prices : List Rat} {l : Rat}
    (ok : bound p prices = some l) (x : List Rat) (hx : Feasible p x) :
    l ≤ cost p x := by
  obtain ⟨finite, rfl⟩ := (bound_iff _ _ _).mp ok
  exact lattice_sound hx (dualValue_le finite hx)

/-- The point and price checks for the same feasible set and cost. -/
def model (p : Problem) : Anytime.Model (List Rat) (List Rat) where
  feasible := Feasible p
  cost := cost p
  checkPoint x := (objective p x).isSome
  checkPrice := bound p

theorem model_sound {p : Problem} (hp : WellFormed p) : Anytime.Sound (model p) := by
  constructor
  · intro x ok
    obtain ⟨u, h⟩ := Option.isSome_iff_exists.mp ok
    exact ((objective_iff hp x u).mp h).1
  · intro prices l ok
    exact bound_sound ok

theorem sparse_optimal {p : Problem} (hp : WellFormed p)
    {events : List (Anytime.Event (List Rat) (List Rat))} {limit : Nat} {x : List Rat}
    (ok : Anytime.optimum (Anytime.snapshot (model p) events limit) = some x) :
    Feasible p x ∧ ∀ y, Feasible p y → cost p x ≤ cost p y :=
  Anytime.prefix_optimal (model_sound hp) ok




/-! Preserve observable failures, including the first invalid column in input
order. A missing active endpoint is a normal return, not a failed vector check. -/

inductive Failure where
  | vector
  | domain
  | fractional
  | row
  deriving DecidableEq, Repr

def checkColumns (p : Problem) (x : List Rat) : List Nat → Option Failure
  | [] => none
  | j::js =>
    if !inside (val x j) (col p j).lo (col p j).hi then some .domain
    else if (col p j).discrete && decide ((val x j).den ≠ 1) then some .fractional
    else checkColumns p x js

theorem columns_ok_iff (p : Problem) (x : List Rat) (js : List Nat) :
    checkColumns p x js = none ↔
    js.all (fun j => inside (val x j) (col p j).lo (col p j).hi &&
      (!(col p j).discrete || decide ((val x j).den = 1))) = true := by
  induction js with
  | nil => simp [checkColumns]
  | cons j js ih =>
    rw [checkColumns, List.all_cons]
    cases inside (val x j) (col p j).lo (col p j).hi <;>
      cases (col p j).discrete <;> by_cases z : (x[j]?.getD 0).den = 1 <;> simp [z, ih]

def objectiveResult (p : Problem) (x : List Rat) : Except Failure Rat :=
  if x.length ≠ p.cols.length then .error .vector
  else match checkColumns p x (List.range p.cols.length) with
    | some e => .error e
    | none =>
      if p.rows.all (fun r => inside (rowSum r.terms (val x)) r.lo r.hi) then
        .ok (p.offset + (List.range p.cols.length).foldl (fun s j => s + costs p j * val x j) 0)
      else .error .row

theorem objectiveResult_eq (p : Problem) (x : List Rat) :
    (objectiveResult p x).toOption = objective p x := by
  unfold objectiveResult objective
  dsimp only
  simp only [← columns_ok_iff]
  cases checkColumns p x (List.range p.cols.length) <;>
    repeat' first | split | rfl | contradiction

theorem objectiveResult_iff {p : Problem} (hp : WellFormed p) (x : List Rat) (u : Rat) :
    objectiveResult p x = .ok u ↔ Feasible p x ∧ cost p x = u := by
  rw [← objective_iff hp, ← objectiveResult_eq]
  cases objectiveResult p x <;> simp [Except.toOption]

def boundResult (p : Problem) (prices : List Rat) : Except Failure (Option Rat) :=
  if prices.length ≠ p.rows.length then .error .vector
  else .ok (bound p prices)

theorem boundResult_iff (p : Problem) (prices : List Rat) :
    (boundResult p prices = .error .vector ↔ prices.length ≠ p.rows.length) ∧
    (boundResult p prices = .ok none ↔ prices.length = p.rows.length ∧ ¬ FinitePrice p prices) ∧
    ∀ l, boundResult p prices = .ok (some l) ↔ FinitePrice p prices ∧
      lattice p (dualValue p (prices.zip p.rows)) = l := by
  by_cases h : prices.length = p.rows.length
  · simp [boundResult, h, missing_endpoint_iff, bound_iff]
  · simp [boundResult, h, FinitePrice]

end OptimizeProofs.PythonSparse

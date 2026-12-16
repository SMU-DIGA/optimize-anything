import Std

/-!
An integer kernel witness for gated signed differences. Only the selected
homogeneous equations, the gates, the boxes and one row excluding zero
are needed. Integer coefficients on gate and mandatory rows can be
obtained by clearing denominators and orienting the mandatory row so that
its left side is positive. The checker verifies linear combinations of
original equations instead of relying on a claimed matrix rank.
-/
namespace OptimizeProofs.IntegerKernel

set_option autoImplicit false

abbrev modulus : Int := 65537

def total : Nat → (Nat → Int) → Int
  | 0, _ => 0
  | n+1, f => total n f + f n

structure Gate where
  cap : Nat
  a : Int
  b : Int

structure Model where
  pairs : Nat
  rows : Nat
  plus : Nat → Gate
  minus : Nat → Gate
  coeff : Nat → Nat → Int
  needPlus : Nat → Int
  needMinus : Nat → Int

structure Assignment where
  plus : Nat → Int
  minus : Nat → Int
  leftSwitch : Nat → Int
  rightSwitch : Nat → Int

def diff (x : Assignment) (j : Nat) := x.plus j - x.minus j

def allowed (g : Gate) (v s : Int) : Prop :=
  0 ≤ v ∧ v ≤ (g.cap : Int) ∧ 0 ≤ s ∧ s ≤ 1 ∧ g.a * v ≤ g.b * s

structure Feasible (p : Model) (x : Assignment) : Prop where
  left : ∀ j < p.pairs, allowed (p.plus j) (x.plus j) (x.leftSwitch j)
  right : ∀ j < p.pairs, allowed (p.minus j) (x.minus j) (x.rightSwitch j)
  exclusive : ∀ j < p.pairs, x.leftSwitch j + x.rightSwitch j ≤ 1
  equation : ∀ i < p.rows, total p.pairs (fun j =>
    p.coeff i j * x.plus j - p.coeff i j * x.minus j) = 0
  required : 0 < total p.pairs (fun j =>
    p.needPlus j * x.plus j + p.needMinus j * x.minus j)

/-- Row j of the supplied combination matrix must produce
`e_j - direction[j] * e_free` modulo the fixed modulus. In the full-rank
case the direction can be identically zero. -/
structure Witness where
  free : Nat
  direction : Nat → Int
  weight : Nat → Nat → Int

def entry (i k : Nat) : Int := if k = i then 1 else 0

def combined (p : Model) (w : Witness) (j k : Nat) : Int :=
  total p.rows (fun i => w.weight j i * p.coeff i k)

def target (w : Witness) (j k : Nat) : Int :=
  entry j k - w.direction j * entry w.free k

def rowCheck (p : Model) (w : Witness) : Prop :=
  ∀ j ∈ List.range p.pairs, ∀ k ∈ List.range p.pairs,
    combined p w j k % modulus = target w j k % modulus

instance (p : Model) (w : Witness) : Decidable (rowCheck p w) := by
  unfold rowCheck
  infer_instance

private theorem total_zero (n : Nat) (f : Nat → Int) (h : ∀ i < n, f i = 0) :
    total n f = 0 := by
  induction n with
  | zero => rfl
  | succ n ih => rw [total, ih (fun i hi => h i (by omega)), h n (by omega), Int.add_zero]

private theorem total_add (n : Nat) (f g : Nat → Int) :
    total n (fun j => f j + g j) = total n f + total n g := by
  induction n with
  | zero => rfl
  | succ n ih => simp only [total, ih, Int.add_assoc, Int.add_left_comm, Int.add_comm]

private theorem total_sub (n : Nat) (f g : Nat → Int) :
    total n (fun j => f j - g j) = total n f - total n g := by
  induction n with
  | zero => rfl
  | succ n ih =>
    rw [total, total, total, ih]
    omega

private theorem total_scale (n : Nat) (a : Int) (f : Nat → Int) :
    total n (fun j => a * f j) = a * total n f := by
  induction n with
  | zero => simp [total]
  | succ n ih => rw [total, total, ih, Int.mul_add]

private theorem transpose (m n : Nat) (A : Nat → Nat → Int) (u v : Nat → Int) :
    total n (fun j => total m (fun i => u i * A i j) * v j) =
      total m (fun i => u i * total n (fun j => A i j * v j)) := by
  induction m with
  | zero =>
    rw [total]
    apply total_zero
    intro j _
    simp [total]
  | succ m ih =>
    simp only [total, Int.add_mul]
    rw [total_add, ih]
    simp only [Int.mul_assoc]
    rw [total_scale]

private theorem basis_eval (n i : Nat) (v : Nat → Int) (hi : i < n) :
    total n (fun k => entry i k * v k) = v i := by
  induction n with
  | zero => omega
  | succ n ih =>
    rw [total]
    by_cases h : i = n
    · subst i
      have z : total n (fun k => entry n k * v k) = 0 := by
        apply total_zero
        intro k hk
        simp [entry, show k ≠ n by omega]
      rw [z]
      simp [entry]
    · rw [ih (by omega)]
      simp [entry, Ne.symm h]

private theorem congruent (n : Nat) (f g v : Nat → Int)
    (h : ∀ k < n, f k % modulus = g k % modulus) :
    total n (fun k => f k * v k) % modulus =
      total n (fun k => g k * v k) % modulus := by
  induction n with
  | zero => rfl
  | succ n ih =>
    rw [total, total, Int.add_emod, Int.add_emod (total n (fun k => g k * v k)),
        ih (fun k hk => h k (by omega)), Int.mul_emod (f n), Int.mul_emod (g n), h n (by omega)]

variable {p : Model} {w : Witness} {x : Assignment}

/-- Every original feasible difference vector must have the certified residue
in every coordinate. The proof uses no assumption about elimination pivots. -/
theorem rowCheck_sound (hx : Feasible p x) (hf : w.free < p.pairs)
    (rows : rowCheck p w) (j : Nat) (hj : j < p.pairs) :
    diff x j % modulus = (diff x w.free * w.direction j) % modulus := by
  have h := congruent p.pairs (combined p w j) (target w j) (diff x)
    (fun k hk => rows j (List.mem_range.mpr hj) k (List.mem_range.mpr hk))
  have lhs : total p.pairs (fun k => combined p w j k * diff x k) = 0 := by
    unfold combined
    rw [transpose]
    apply total_zero
    intro i hi
    simp only [diff, Int.mul_sub, hx.equation i hi, Int.mul_zero]
  have rhs : total p.pairs (fun k => target w j k * diff x k) =
      diff x j - diff x w.free * w.direction j := by
    simp only [target, Int.sub_mul]
    rw [total_sub, basis_eval _ _ _ hj]
    simp only [Int.mul_assoc]
    rw [total_scale, basis_eval _ _ _ hf, Int.mul_comm]
  rw [lhs, rhs] at h
  exact Int.emod_eq_emod_iff_emod_sub_eq_zero.mpr h.symm

def validGate (g : Gate) : Prop := g.cap ≤ 255 ∧ 0 < g.a ∧ 0 < g.b

instance (g : Gate) : Decidable (validGate g) := by
  unfold validGate
  infer_instance

def validBoxes (p : Model) : Prop :=
  ∀ j ∈ List.range p.pairs, validGate (p.plus j) ∧ validGate (p.minus j)

instance (p : Model) : Decidable (validBoxes p) := by
  unfold validBoxes
  infer_instance

/-- Enumerate the entire signed domain of the free difference. -/
def candidates (p : Model) (j : Nat) : List Int :=
  (List.range ((p.minus j).cap + (p.plus j).cap + 1)).map
    (fun (i : Nat) => (i : Int) - (p.minus j).cap)

def excluded (p : Model) (w : Witness) (t : Int) (j : Nat) : Prop :=
  let r := t * w.direction j % modulus
  ((p.plus j).cap : Int) < r ∧ r < modulus - (p.minus j).cap

instance (p : Model) (w : Witness) (t : Int) (j : Nat) :
    Decidable (excluded p w t j) := by
  unfold excluded
  infer_instance

/-- For full rank the direction is zero. The free coordinate's own
identity then excludes every nonzero candidate in its box. -/
def exhaust (p : Model) (w : Witness) : Prop :=
  ∀ t ∈ candidates p w.free,
    t = 0 ∨ t % modulus ≠ (t * w.direction w.free) % modulus ∨
      ∃ j ∈ List.range p.pairs, excluded p w t j

instance (p : Model) (w : Witness) : Decidable (exhaust p w) := by
  unfold exhaust
  infer_instance

theorem diff_bounds (hx : Feasible p x) (j : Nat) (hj : j < p.pairs) :
    -((p.minus j).cap : Int) ≤ diff x j ∧ diff x j ≤ ((p.plus j).cap : Int) := by
  obtain ⟨ha, hb, _⟩ := hx.left j hj
  obtain ⟨hc, hd, _⟩ := hx.right j hj
  unfold diff
  omega

theorem enumerated (hx : Feasible p x) (j : Nat) (hj : j < p.pairs) :
    diff x j ∈ candidates p j := by
  obtain ⟨lo, hi⟩ := diff_bounds hx j hj
  apply List.mem_map.mpr
  refine ⟨(diff x j + (p.minus j).cap).toNat, List.mem_range.mpr ?_, ?_⟩
  · omega
  · omega

/-- A bounded signed integer has residue at one end of the modular interval.
Negative values occupy the high end. Both endpoints are attainable. -/
theorem free_zero (hx : Feasible p x) (hf : w.free < p.pairs)
    (rows : rowCheck p w) (all : exhaust p w) : diff x w.free = 0 := by
  rcases all _ (enumerated hx w.free hf) with zero | mismatch | ⟨j, mem, gap⟩
  · exact zero
  · exact False.elim (mismatch (rowCheck_sound hx hf rows w.free hf))
  · have hj := List.mem_range.mp mem
    have eq := rowCheck_sound hx hf rows j hj
    unfold excluded at gap
    rw [← eq] at gap
    obtain ⟨lo, hi⟩ := diff_bounds hx j hj
    unfold modulus at gap
    omega

theorem differences_zero (hx : Feasible p x) (hf : w.free < p.pairs)
    (boxes : validBoxes p) (rows : rowCheck p w) (all : exhaust p w)
    (j : Nat) (hj : j < p.pairs) : diff x j = 0 := by
  have eq := rowCheck_sound hx hf rows j hj
  rw [free_zero hx hf rows all, Int.zero_mul, Int.zero_emod] at eq
  obtain ⟨ha, hb⟩ := boxes j (List.mem_range.mpr hj)
  obtain ⟨lo, hi⟩ := diff_bounds hx j hj
  unfold validGate at ha hb
  unfold modulus at eq
  omega

private theorem switch_on {g : Gate} {v s : Int} (ok : validGate g)
    (dom : allowed g v s) (pos : 0 < v) : 1 ≤ s := by
  obtain ⟨_, ha, hb⟩ := ok
  have left := Int.mul_pos ha pos
  obtain ⟨_, _, _, _, linked⟩ := dom
  by_cases h : s ≤ 0
  · have right := Int.mul_nonpos_of_nonneg_of_nonpos (Int.le_of_lt hb) h
    omega
  · omega

/-- Equal signed parts imply both vanish, since the two gates cannot both open. -/
theorem pair_zero (hx : Feasible p x) (boxes : validBoxes p)
    (j : Nat) (hj : j < p.pairs) (hz : diff x j = 0) :
    x.plus j = 0 ∧ x.minus j = 0 := by
  obtain ⟨a, b⟩ := boxes j (List.mem_range.mpr hj)
  have left := hx.left j hj
  have right := hx.right j hj
  unfold diff at hz
  by_cases pos : 0 < x.plus j
  · have s := switch_on a left pos
    have t := switch_on b right (by omega)
    have exclusive := hx.exclusive j hj
    omega
  · have nonneg := left.1
    omega

def verify (p : Model) (w : Witness) : Bool :=
  decide (w.free < p.pairs ∧ validBoxes p ∧ rowCheck p w ∧ exhaust p w)

/-- A successful replay excludes every integer assignment to the original
paired system, including the case where all differences vanish. -/
theorem verify_sound (p : Model) (w : Witness) (h : verify p w = true) :
    ¬ ∃ x, Feasible p x := by
  intro ⟨x, hx⟩
  unfold verify at h
  obtain ⟨hf, boxes, rows, all⟩ := of_decide_eq_true h
  have need := hx.required
  have zero : total p.pairs (fun j =>
      p.needPlus j * x.plus j + p.needMinus j * x.minus j) = 0 := by
    apply total_zero
    intro j hj
    obtain ⟨l, r⟩ := pair_zero hx boxes j hj (differences_zero hx hf boxes rows all j hj)
    rw [l, r, Int.mul_zero, Int.mul_zero, Int.add_zero]
  omega


/-! Executable elimination. Augment each row with its unit vector of weights.
    Row operations act on both halves together. The replay above independently
    checks the outcome, so the soundness proof does not rely on an inverse
    routine, a primality theorem, or a choice of pivots. -/

private abbrev Row := Array Int

private def read (row : Row) (i : Nat) : Int := row[i]?.getD 0

private def initialRow (p : Model) (i : Nat) : Row :=
  ((List.range p.pairs).map (fun j => p.coeff i j % modulus) ++
    (List.range p.rows).map (fun k => entry i k)).toArray

/-- The recurrence e ↦ 2e + 1 produces exponent 65535 in sixteen steps. -/
private def inverseCandidate (a : Int) : Nat → Int
  | 0 => 1
  | k+1 =>
    let b := inverseCandidate a k
    (b * b * a) % modulus

private def clear (j : Nat) (pivot row : Row) : Row :=
  let c := read row j
  if c = 0 then row
  else row.zipWith (fun a b => (a - c * b) % modulus) pivot

private structure State where
  equations : List Row
  pivots : List (Nat × Row)
  free : List Nat

private def step (s : State) (j : Nat) : State :=
  match s.equations.find? (fun row => decide (read row j ≠ 0)) with
  | none => {s with free := j :: s.free}
  | some r =>
    let inv := inverseCandidate (read r j) 16
    let pivot := r.map fun a => (a * inv) % modulus
    -- A pivot cleared against itself becomes zero and cannot be selected again.
    { equations := s.equations.map (clear j pivot)
      pivots := (j, pivot) :: s.pivots.map (fun (i, row) => (i, clear j pivot row))
      free := s.free }

def eliminate (p : Model) : Option Witness := do
  if p.pairs = 0 ∨ p.pairs > 64 ∨ p.rows > 1536 then return ← none
  let initial : State := ⟨(List.range p.rows).map (initialRow p), [], []⟩
  let state := (List.range p.pairs).foldl step initial
  if state.free.length > 1 then return ← none
  let rows := ((List.range p.pairs).map fun j => (state.pivots.lookup j).getD #[]).toArray
  let free := state.free.headD 0
  let direction := fun j =>
    if state.free.isEmpty then 0
    else if j = free then 1
    else (-read (rows[j]?.getD #[]) free) % modulus
  return { free := free, direction := direction
           weight := fun j i => read (rows[j]?.getD #[]) (p.pairs + i) }

/-- A negative result is inconclusive. The positive result includes both
modular elimination and independent replay of the derived witness. -/
def refute (p : Model) : Bool :=
  match eliminate p with
  | none => false
  | some w => verify p w

theorem refute_sound (p : Model) (h : refute p = true) : ¬ ∃ x, Feasible p x := by
  unfold refute at h
  split at h
  · contradiction
  · exact verify_sound p _ h

end OptimizeProofs.IntegerKernel

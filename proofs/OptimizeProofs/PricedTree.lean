/-!
A checker for priced search trees, and the proof that it is right.

The model is a mixed-integer program with integer data. A certificate claims that `scale` times the
cost of every feasible point is at least `target`. It is a list of numbers that says how to split the
model and which prices to put on the rows, see `tools/tracks/check/tree.py`. `check` replays it, and
`check_sound` proves the claim for every input that `check` accepts. This is the program that runs:
`RunPricedTree.lean` only reads the integers of the model and the bytes of the certificate.
What the proof does not cover is the way from the MPS file to these integers.
-/

namespace OptimizeProofs.PricedTree

set_option autoImplicit false

abbrev Side := Option Int × Option Int

structure Column where
  cost : Int
  rows : List (Nat × Int)
  whole : Bool

/-- A column whose value is not settled yet, with its box. -/
structure Open where
  id : Nat
  col : Column
  lo : Option Int
  hi : Option Int

/-- What is left of the model: open columns, sides of the rows without the settled columns, and their cost. -/
structure Node where
  free : List Open
  sides : Array Side
  paid : Int

/-! ### Meaning -/

abbrev Point := Nat → Rat

def within (s : Side) (v : Rat) : Prop :=
  (∀ a, s.1 = some a → (a : Rat) ≤ v) ∧ (∀ b, s.2 = some b → v ≤ (b : Rat))

def coef : List (Nat × Int) → Nat → Int
  | [], _ => 0
  | (k, a) :: rows, i => (if k = i then a else 0) + coef rows i

def total (f : Open → Rat) : List Open → Rat
  | [] => 0
  | o :: os => f o + total f os

def activity (free : List Open) (x : Point) (i : Nat) : Rat :=
  total (fun o => (coef o.col.rows i : Rat) * x o.id) free

def side (sides : Array Side) (i : Nat) : Side := sides.getD i (none, none)

def Allowed (o : Open) (x : Point) : Prop :=
  within (o.lo, o.hi) (x o.id) ∧ (o.col.whole = true → ∃ z : Int, x o.id = (z : Rat))

def Node.cost (n : Node) (x : Point) : Rat :=
  (n.paid : Rat) + total (fun o => (o.col.cost : Rat) * x o.id) n.free

def Node.Feasible (n : Node) (x : Point) : Prop :=
  (∀ o ∈ n.free, Allowed o x) ∧ ∀ i, within (side n.sides i) (activity n.free x i)

/-! ### Program -/

def shiftSide (s : Side) (d : Int) : Side := (s.1.map (· - d), s.2.map (· - d))

/-- Takes a column with value `v` out of the sides. -/
def settle (rows : List (Nat × Int)) (v : Int) (sides : Array Side) : Array Side :=
  if v = 0 then sides else rows.foldl (fun s e => s.modify e.1 (shiftSide · (e.2 * v))) sides

def reduced (scale : Int) (y : Array Int) (c : Column) : Int :=
  c.rows.foldl (fun r e => r - y.getD e.1 0 * e.2) (scale * c.cost)

/-- What the prices of the first `k` rows pay. -/
def rowPay (sides : Array Side) (y : Array Int) : Nat → Int → Option Int
  | 0, sum => some sum
  | k + 1, sum =>
    let v := y.getD k 0
    if v = 0 then rowPay sides y k sum
    else match if 0 < v then (side sides k).1 else (side sides k).2 with
      | none => none
      | some b => rowPay sides y k (sum + v * b)

/-- The least reduced cost of every open column in its box. -/
def boxPay : List Open → List Int → Int → Option Int
  | o :: os, r :: rs, sum =>
    if r = 0 then boxPay os rs sum
    else match if 0 < r then o.lo else o.hi with
      | none => none
      | some b => boxPay os rs (sum + r * b)
  | [], [], sum => some sum
  | _, _, _ => none

def capped (h : Option Int) (v : Int) : Option Int := some (match h with | none => v | some b => min b v)
def raised (l : Option Int) (v : Int) : Option Int := some (match l with | none => v | some a => max a v)

/-- The values that a reduced cost `r` leaves when less than `gap` may be lost. -/
def narrow (gap r : Int) (o : Open) : Side :=
  if o.col.whole = false ∨ r = 0 then (o.lo, o.hi)
  else if 0 < r then
    match o.lo with
    | none => (o.lo, o.hi)
    | some a => (o.lo, capped o.hi (a + (gap - 1) / r))
  else
    match o.hi with
    | none => (o.lo, o.hi)
    | some b => (raised o.lo (b - (gap - 1) / (-r)), o.hi)

/-- Puts a column with a new box in front of `n`, or settles it. -/
def place (o : Open) (box : Side) (n : Node) : Node :=
  match box with
  | (some a, some b) =>
    if a = b then ⟨n.free, settle o.col.rows a n.sides, n.paid + o.col.cost * a⟩
    else ⟨⟨o.id, o.col, some a, some b⟩ :: n.free, n.sides, n.paid⟩
  | (a, b) => ⟨⟨o.id, o.col, a, b⟩ :: n.free, n.sides, n.paid⟩

def tighten (gap : Int) : List Open → List Int → Array Side → Int → Node
  | o :: os, r :: rs, sides, paid => place o (narrow gap r o) (tighten gap os rs sides paid)
  | os, _, sides, paid => ⟨os, sides, paid⟩

/-- The node after the column at place `p` gets a new box. -/
def rebox (n : Node) (p : Nat) (o : Open) (box : Side) : Node :=
  match box with
  | (some a, some b) =>
    if a = b then ⟨n.free.eraseIdx p, settle o.col.rows a n.sides, n.paid + o.col.cost * a⟩
    else {n with free := n.free.set p ⟨o.id, o.col, some a, some b⟩}
  | (a, b) => {n with free := n.free.set p ⟨o.id, o.col, a, b⟩}

/-! Reading. Nothing has to be known about these functions, since any prices and splits are sound. -/

def natural (data : ByteArray) : Nat → Nat → Nat → Nat → Option (Nat × Nat)
  | 0, _, _, _ => none
  | fuel + 1, pos, shift, sum =>
    if h : pos < data.size then
      let b := (data[pos]'h).toNat
      if b < 128 then some (sum + b <<< shift, pos + 1)
      else natural data fuel (pos + 1) (shift + 7) (sum + (b - 128) <<< shift)
    else none

def readNat (data : ByteArray) (pos : Nat) : Option (Nat × Nat) := natural data 100 pos 0 0

def readInt (data : ByteArray) (pos : Nat) : Option (Int × Nat) :=
  match readNat data pos with
  | none => none
  | some (v, pos) => some (if v % 2 = 0 then Int.ofNat (v / 2) else -Int.ofNat (v / 2 + 1), pos)

def readDense (data : ByteArray) (y : Array Int) : Nat → Nat → Array Int → Option (Array Int × Nat)
  | 0, pos, out => some (out, pos)
  | k + 1, pos, out =>
    match readInt data pos with
    | none => none
    | some (d, pos) => readDense data y k pos (out.push (y.getD out.size 0 + d))

def readSparse (data : ByteArray) : Nat → Nat → Nat → Array Int → Option (Array Int × Nat)
  | 0, pos, _, y => some (y, pos)
  | k + 1, pos, i, y =>
    match readNat data pos with
    | none => none
    | some (g, pos) =>
      match readInt data pos with
      | none => none
      | some (d, pos) => if i + g < y.size then readSparse data k pos (i + g + 1) (y.modify (i + g) (· + d)) else none

def readPrices (data : ByteArray) (code pos : Nat) (y : Array Int) : Option (Array Int × Nat) :=
  if code = 0 then readDense data y y.size pos (Array.mkEmpty y.size)
  else match readNat data pos with
    | none => none
    | some (k, pos) => readSparse data k pos 0 y

/-- Only integer columns occur in row `f`. -/
def wholeRow (f : Nat) (free : List Open) : Bool :=
  free.all fun o => o.col.whole || o.col.rows.all (fun e => e.1 != f)

/-- Replays the steps from `pos` until the node is closed. Returns the place after them. -/
def replay (scale target : Int) (rows : Nat) (data : ByteArray) : Nat → Nat → Node → Array Int → Option Nat
  | 0, _, _, _ => none
  | fuel + 1, pos, n, y =>
    match readNat data pos with
    | none => none
    | some (code, pos) =>
      if code < 2 then
        match readPrices data code pos y with
        | none => none
        | some (y, pos) =>
          if y.size = n.sides.size then
            match rowPay n.sides y n.sides.size (scale * n.paid) with
            | none => none
            | some sum =>
              let rs := n.free.map fun o => reduced scale y o.col
              match boxPay n.free rs sum with
              | none => none
              | some bound =>
                if target ≤ bound then some pos
                else replay scale target rows data fuel pos (tighten (target - bound) n.free rs n.sides n.paid) y
          else none
      else if code = 2 then
        match readNat data pos with
        | none => none
        | some (f, pos) =>
          match readInt data pos with
          | none => none
          | some (k, pos) =>
            if rows + f < n.sides.size ∧ wholeRow (rows + f) n.free = true then
              match replay scale target rows data fuel pos
                  {n with sides := n.sides.modify (rows + f) fun s => (s.1, capped s.2 k)} y with
              | none => none
              | some pos => replay scale target rows data fuel pos
                  {n with sides := n.sides.modify (rows + f) fun s => (raised s.1 (k + 1), s.2)} y
            else none
      else
        let p := (code - 3) / 2
        match n.free[p]? with
        | none => none
        | some o =>
          match o.lo, o.hi with
          | some a, some b =>
            if o.col.whole then
              match if b - a ≤ 1 then some (0, pos) else readNat data pos with
              | none => none
              | some (k, pos) =>
                if a + Int.ofNat k < b then
                  let low := rebox n p o (some a, some (a + Int.ofNat k))
                  let high := rebox n p o (some (a + Int.ofNat k + 1), some b)
                  match replay scale target rows data fuel pos (if code % 2 = 1 then low else high) y with
                  | none => none
                  | some pos => replay scale target rows data fuel pos (if code % 2 = 1 then high else low) y
                else none
            else none
          | _, _ => none

/-- True if the certificate shows that `scale` times the cost never falls below `target`. -/
def check (scale target : Int) (rows : Nat) (data : ByteArray) (n : Node) : Bool :=
  decide (0 < scale) &&
    (replay scale target rows data (data.size + 1) 0 n (Array.replicate n.sides.size 0) == some data.size)

/-! Lemmas. The cost is replaced by a row, so that a tree proves a lower side of that row. -/

/-- The node with the coefficients of row `r` as costs. -/
def costs (n : Node) (r : Nat) : Node :=
  ⟨n.free.map fun o => ⟨o.id, ⟨coef o.col.rows r, o.col.rows, o.col.whole⟩, o.lo, o.hi⟩, n.sides, 0⟩

/-- The node with the lower side `k` of row `r` in addition. -/
def raiseRow (n : Node) (r : Nat) (k : Int) : Node := ⟨n.free, n.sides.modify r fun s => (raised s.1 k, s.2), n.paid⟩

/-- Row, scale, target and proof of a lemma. -/
structure Lemma where
  row : Nat
  scale : Int
  target : Int
  proof : ByteArray

/-- Adds one side after the other to the node, if the proofs are right. -/
def learn (rows : Nat) : List Lemma → Node → Option Node
  | [], n => some n
  | l :: ls, n =>
    if l.row < n.sides.size ∧ check l.scale l.target rows l.proof (costs n l.row) = true then
      if l.scale = 1 then learn rows ls (raiseRow n l.row l.target)
      else if wholeRow l.row n.free then learn rows ls (raiseRow n l.row (-((-l.target) / l.scale)))
      else none
    else none

/-- True if the lemmas and the tree are right. -/
def checkAll (scale target : Int) (rows : Nat) (lemmas : List Lemma) (data : ByteArray) (n : Node) : Bool :=
  match learn rows lemmas n with
  | none => false
  | some n => check scale target rows data n

/-! ### Sums over open columns -/

theorem total_add (f g : Open → Rat) (os : List Open) : total (fun o => f o + g o) os = total f os + total g os := by
  induction os with
  | nil => simp only [total]; grind
  | cons o os ih => simp only [total, ih]; grind

theorem total_mul (c : Rat) (f : Open → Rat) (os : List Open) : total (fun o => c * f o) os = c * total f os := by
  induction os with
  | nil => simp only [total]; grind
  | cons o os ih => simp only [total, ih]; grind

theorem total_congr {f g : Open → Rat} {os : List Open} (h : ∀ o ∈ os, f o = g o) : total f os = total g os := by
  induction os with
  | nil => rfl
  | cons o os ih =>
    simp only [total]
    rw [h o (by simp), ih fun q hq => h q (by simp [hq])]

/-! ### Settling a column -/

theorem shift_within (s : Side) (d : Int) (v : Rat) : within (shiftSide s d) (v - d) ↔ within s v := by
  obtain ⟨a, b⟩ := s
  constructor
  · intro ⟨h₁, h₂⟩
    refine ⟨fun k hk => ?_, fun k hk => ?_⟩
    · have := h₁ (k - d) (by simp only at hk; simp [shiftSide, hk])
      rw [Rat.intCast_sub] at this; grind
    · have := h₂ (k - d) (by simp only at hk; simp [shiftSide, hk])
      rw [Rat.intCast_sub] at this; grind
  · intro ⟨h₁, h₂⟩
    refine ⟨fun k hk => ?_, fun k hk => ?_⟩
    · simp only [shiftSide, Option.map_eq_some_iff] at hk
      obtain ⟨t, ht, rfl⟩ := hk
      have := h₁ t ht
      rw [Rat.intCast_sub]; grind
    · simp only [shiftSide, Option.map_eq_some_iff] at hk
      obtain ⟨t, ht, rfl⟩ := hk
      have := h₂ t ht
      rw [Rat.intCast_sub]; grind

theorem shift_shift (s : Side) (d e : Int) : shiftSide (shiftSide s d) e = shiftSide s (d + e) := by
  obtain ⟨a, b⟩ := s
  cases a <;> cases b <;> simp [shiftSide] <;> omega

theorem shift_zero (s : Side) : shiftSide s 0 = s := by
  obtain ⟨a, b⟩ := s
  cases a <;> cases b <;> simp [shiftSide]

theorem side_modify (sides : Array Side) (k i : Nat) (f : Side → Side) (hf : f (none, none) = (none, none)) :
    side (sides.modify k f) i = if k = i then f (side sides i) else side sides i := by
  simp only [side, Array.getD_eq_getD_getElem?, Array.getElem?_modify]
  split
  · cases sides[i]? <;> simp [hf]
  · rfl

theorem settle_side (rows : List (Nat × Int)) (v : Int) (sides : Array Side) (i : Nat) :
    side (settle rows v sides) i = shiftSide (side sides i) (coef rows i * v) := by
  unfold settle
  split
  · next h => simp [h, shift_zero]
  · next h =>
    clear h
    induction rows generalizing sides with
    | nil => simp [coef, shift_zero]
    | cons e rows ih =>
      obtain ⟨k, a⟩ := e
      simp only [List.foldl_cons]
      rw [ih, side_modify _ _ _ _ (by simp [shiftSide])]
      simp only [coef]
      split
      · rw [shift_shift, Int.add_mul]
      · rw [Int.zero_add]

/-! ### What the prices pay -/

def rowSum (g : Nat → Rat) : Nat → Rat
  | 0 => 0
  | k + 1 => g k + rowSum g k

theorem rowSum_add (f g : Nat → Rat) (k : Nat) : rowSum (fun i => f i + g i) k = rowSum f k + rowSum g k := by
  induction k with
  | zero => simp only [rowSum]; grind
  | succ k ih => simp only [rowSum, ih]; grind

theorem rowSum_single (y : Nat → Rat) (j : Nat) (a : Rat) (k : Nat) :
    rowSum (fun i => y i * (if j = i then a else 0)) k = if j < k then y j * a else 0 := by
  induction k with
  | zero => simp [rowSum]
  | succ k ih =>
    simp only [rowSum, ih]
    by_cases h : j = k
    · subst h; simp; grind
    · by_cases h₂ : j < k
      · simp [h, h₂, show j < k + 1 by omega]; grind
      · simp [h, h₂, show ¬ j < k + 1 by omega]; grind

theorem mul_le (v b w : Int) (r : Rat) (h : (0 < v ∧ (b : Rat) ≤ r) ∨ (v < 0 ∧ r ≤ (b : Rat))) (hw : w = v * b) :
    (w : Rat) ≤ (v : Rat) * r := by
  subst hw
  rw [Rat.intCast_mul]
  rcases h with ⟨hv, h⟩ | ⟨hv, h⟩
  · exact Rat.mul_le_mul_of_nonneg_left h (by exact_mod_cast Int.le_of_lt hv)
  · have hv' : (0 : Rat) ≤ -(v : Rat) := by
      have : (v : Rat) ≤ 0 := by exact_mod_cast Int.le_of_lt hv
      grind
    have := Rat.mul_le_mul_of_nonneg_left h hv'
    grind

theorem rowPay_le {sides : Array Side} {y : Array Int} {act : Nat → Rat} (h : ∀ i, within (side sides i) (act i))
    {k : Nat} {sum t : Int} (ok : rowPay sides y k sum = some t) :
    (t : Rat) ≤ sum + rowSum (fun i => ((y.getD i 0 : Int) : Rat) * act i) k := by
  induction k generalizing sum with
  | zero => simp only [rowPay, Option.some.injEq] at ok; subst ok; simp only [rowSum]; grind
  | succ k ih =>
    simp only [rowPay] at ok
    simp only [rowSum]
    split at ok
    · next hv => have := ih ok; rw [hv]; grind
    · next hv =>
      split at ok
      · simp at ok
      · next b hb =>
        have h₁ := ih ok
        have h₂ : ((y.getD k 0 * b : Int) : Rat) ≤ ((y.getD k 0 : Int) : Rat) * act k := by
          refine mul_le _ b _ _ ?_ rfl
          by_cases pos : 0 < y.getD k 0
          · rw [ite_eq_left pos] at hb; exact .inl ⟨pos, (h k).1 b hb⟩
          · rw [ite_eq_right pos] at hb; exact .inr ⟨by omega, (h k).2 b hb⟩
        rw [Rat.intCast_add] at h₁
        grind

/-- What the prices pay for one unit of a column. -/
def paySum (y : Array Int) : List (Nat × Int) → Int
  | [] => 0
  | e :: rows => y.getD e.1 0 * e.2 + paySum y rows

theorem reduced_eq (scale : Int) (y : Array Int) (c : Column) : reduced scale y c = scale * c.cost - paySum y c.rows := by
  unfold reduced
  generalize scale * c.cost = r
  induction c.rows generalizing r with
  | nil => simp [paySum]
  | cons e rows ih => simp only [List.foldl_cons, ih, paySum]; omega

theorem rowSum_coef (y : Array Int) (rows : List (Nat × Int)) :
    rowSum (fun i => ((y.getD i 0 : Int) : Rat) * (coef rows i : Rat)) y.size = (paySum y rows : Rat) := by
  induction rows with
  | nil =>
    have (k : Nat) : rowSum (fun i => ((y.getD i 0 : Int) : Rat) * (coef [] i : Rat)) k = 0 := by
      induction k with
      | zero => rfl
      | succ k ih => rw [rowSum, ih]; show _ * ((0 : Int) : Rat) + 0 = 0; grind
    exact this _
  | cons e rows ih =>
    obtain ⟨j, a⟩ := e
    have split : (fun i => ((y.getD i 0 : Int) : Rat) * (coef ((j, a) :: rows) i : Rat)) =
        fun i => ((y.getD i 0 : Int) : Rat) * (if j = i then (a : Rat) else 0) +
          ((y.getD i 0 : Int) : Rat) * (coef rows i : Rat) := by
      funext i
      simp only [coef, Rat.intCast_add]
      split <;> grind
    rw [split, rowSum_add, ih, rowSum_single (fun i => ((y.getD i 0 : Int) : Rat))]
    simp only [paySum, Rat.intCast_add, Rat.intCast_mul]
    split
    · rfl
    · next h =>
      have : ((y.getD j 0 : Int) : Rat) = 0 := by
        simp [Array.getD_eq_getD_getElem?, Array.getElem?_eq_none (by omega : y.size ≤ j)]
      grind

theorem exchange (y : Nat → Rat) (free : List Open) (x : Point) (k : Nat) :
    rowSum (fun i => y i * activity free x i) k =
      total (fun o => rowSum (fun i => y i * (coef o.col.rows i : Rat)) k * x o.id) free := by
  induction k with
  | zero =>
    have : (fun o : Open => rowSum (fun i => y i * (coef o.col.rows i : Rat)) 0 * x o.id) = fun o => 0 * x o.id := rfl
    rw [this, total_mul]
    simp only [rowSum]; grind
  | succ k ih =>
    simp only [rowSum, ih]
    rw [activity, ← total_mul, ← total_add]
    apply total_congr
    intro o _
    grind

/-- The scaled cost is what the rows get for their prices plus the reduced costs. -/
theorem cost_split (n : Node) (scale : Int) (y : Array Int) (x : Point) :
    (scale : Rat) * n.cost x = ((scale * n.paid : Int) : Rat) +
      rowSum (fun i => ((y.getD i 0 : Int) : Rat) * activity n.free x i) y.size +
      total (fun o => (reduced scale y o.col : Rat) * x o.id) n.free := by
  rw [exchange]
  simp only [rowSum_coef]
  rw [Rat.add_assoc, ← total_add]
  have : (fun o : Open => (paySum y o.col.rows : Rat) * x o.id + (reduced scale y o.col : Rat) * x o.id) =
      fun o => (scale : Rat) * ((o.col.cost : Rat) * x o.id) := by
    funext o
    rw [reduced_eq, Rat.intCast_sub, Rat.intCast_mul]
    grind
  rw [this, total_mul, Node.cost, Rat.intCast_mul]
  grind

/-- What a column loses against the best end of its box. -/
def loss (r : Int) (o : Open) (x : Point) : Rat :=
  if r = 0 then 0
  else if 0 < r then (r : Rat) * x o.id - ((r * o.lo.getD 0 : Int) : Rat)
  else (r : Rat) * x o.id - ((r * o.hi.getD 0 : Int) : Rat)

theorem boxPay_eq (f : Open → Int) (x : Point) {os : List Open} (h : ∀ o ∈ os, Allowed o x) {sum t : Int}
    (ok : boxPay os (os.map f) sum = some t) :
    (t : Rat) + total (fun o => loss (f o) o x) os = sum + total (fun o => (f o : Rat) * x o.id) os ∧
      ∀ o ∈ os, 0 ≤ loss (f o) o x := by
  induction os generalizing sum with
  | nil => simp only [boxPay, List.map_nil, Option.some.injEq] at ok; subst ok; simp [total]
  | cons o os ih =>
    have rest {s : Int} := ih (fun q hq => h q (by simp [hq])) (sum := s)
    have box := (h o (by simp)).1
    simp only [boxPay, List.map_cons] at ok
    split at ok
    · next hr =>
      obtain ⟨h₁, h₂⟩ := rest ok
      have : loss (f o) o x = 0 := by simp [loss, hr]
      refine ⟨?_, fun q hq => ?_⟩
      rotate_left
      · rcases List.mem_cons.mp hq with rfl | hq
        · rw [this]; exact Rat.le_refl
        · exact h₂ q hq
      simp only [total, hr]
      grind
    · next hr =>
      split at ok
      · simp at ok
      · next b hb =>
        obtain ⟨h₁, h₂⟩ := rest ok
        have eq : loss (f o) o x = (f o : Rat) * x o.id - ((f o * b : Int) : Rat) := by
          unfold loss
          rw [ite_eq_right hr]
          split
          · next pos => rw [ite_eq_left pos] at hb; simp [hb]
          · next pos => rw [ite_eq_right pos] at hb; simp [hb]
        have nonneg : 0 ≤ loss (f o) o x := by
          have : ((f o * b : Int) : Rat) ≤ (f o : Rat) * x o.id := by
            refine mul_le _ b _ _ ?_ rfl
            by_cases pos : 0 < f o
            · rw [ite_eq_left pos] at hb; exact .inl ⟨pos, box.1 b hb⟩
            · rw [ite_eq_right pos] at hb; exact .inr ⟨by omega, box.2 b hb⟩
          rw [eq]; grind
        refine ⟨?_, fun q hq => ?_⟩
        rotate_left
        · rcases List.mem_cons.mp hq with rfl | hq
          · exact nonneg
          · exact h₂ q hq
        simp only [total]
        rw [Rat.intCast_add] at h₁
        grind

theorem le_total {f : Open → Rat} {os : List Open} (h : ∀ o ∈ os, 0 ≤ f o) : 0 ≤ total f os ∧ ∀ o ∈ os, f o ≤ total f os := by
  induction os with
  | nil => simp [total]
  | cons q os ih =>
    obtain ⟨h₁, h₂⟩ := ih fun o ho => h o (by simp [ho])
    have hq := h q (by simp)
    simp only [total, List.mem_cons, forall_eq_or_imp]
    refine ⟨by grind, by grind, fun o ho => ?_⟩
    have := h₂ o ho
    grind

/-! ### Smaller boxes -/

theorem small_room {r w gap : Int} (hr : 0 < r) (h : (r : Rat) * (w : Rat) < (gap : Rat)) : w ≤ (gap - 1) / r := by
  rw [Int.le_ediv_iff_mul_le hr]
  have : r * w < gap := by exact_mod_cast (Rat.intCast_mul r w ▸ h : ((r * w : Int) : Rat) < (gap : Rat))
  rw [Int.mul_comm] at this
  omega

theorem narrow_keeps {gap r : Int} {o : Open} {x : Point} (h : Allowed o x) (small : loss r o x < gap) :
    within (narrow gap r o) (x o.id) := by
  obtain ⟨box, int⟩ := h
  unfold narrow
  split
  · exact box
  · next hw =>
    simp only [not_or, Bool.not_eq_false] at hw
    obtain ⟨z, hz⟩ := int hw.1
    unfold loss at small
    rw [ite_eq_right hw.2] at small
    split
    · next pos =>
      rw [ite_eq_left pos] at small
      split
      · exact box
      · next a ha =>
        have low := box.1 a ha
        have room : z - a ≤ (gap - 1) / r := by
          apply small_room pos
          rw [Rat.intCast_sub]
          simp only [ha, Option.getD_some, Rat.intCast_mul, hz] at small
          grind
        have top : x o.id ≤ ((a + (gap - 1) / r : Int) : Rat) := by
          rw [hz]; exact_mod_cast (by omega : z ≤ a + (gap - 1) / r)
        refine ⟨box.1, fun k hk => ?_⟩
        simp only [capped, Option.some.injEq] at hk
        subst hk
        split
        · exact top
        · next b hb =>
          have := box.2 b hb
          rcases (show min b (a + (gap - 1) / r) = b ∨ min b (a + (gap - 1) / r) = a + (gap - 1) / r by omega) with e | e
          all_goals first | (rw [e]; assumption)
    · next pos =>
      rw [ite_eq_right pos] at small
      split
      · exact box
      · next b hb =>
        have high := box.2 b hb
        have room : b - z ≤ (gap - 1) / (-r) := by
          apply small_room (by omega)
          rw [Rat.intCast_sub, Rat.intCast_neg]
          simp only [hb, Option.getD_some, Rat.intCast_mul, hz] at small
          grind
        have bottom : ((b - (gap - 1) / (-r) : Int) : Rat) ≤ x o.id := by
          rw [hz]; exact_mod_cast (by omega : b - (gap - 1) / (-r) ≤ z)
        refine ⟨fun k hk => ?_, box.2⟩
        simp only [raised, Option.some.injEq] at hk
        subst hk
        split
        · exact bottom
        · next a ha =>
          have := box.1 a ha
          rcases (show max a (b - (gap - 1) / (-r)) = a ∨ max a (b - (gap - 1) / (-r)) = b - (gap - 1) / (-r) by omega) with e | e
          all_goals first | (rw [e]; assumption)

/-- `n` describes the columns `free` as well: some are settled, and the others have boxes that hold `x`. -/
def Covers (free : List Open) (sides : Array Side) (paid : Int) (n : Node) (x : Point) : Prop :=
  (∀ o ∈ n.free, Allowed o x) ∧ (paid : Rat) + total (fun o => (o.col.cost : Rat) * x o.id) free = n.cost x ∧
    ∃ d : Nat → Int, (∀ i, side n.sides i = shiftSide (side sides i) (d i)) ∧
      ∀ i, activity free x i = activity n.free x i + (d i : Rat)

theorem Covers.feasible {m n : Node} {x : Point} (c : Covers m.free m.sides m.paid n x) (h : m.Feasible x) :
    n.Feasible x ∧ n.cost x = m.cost x := by
  obtain ⟨boxes, cost, d, hs, ha⟩ := c
  refine ⟨⟨boxes, fun i => ?_⟩, cost.symm⟩
  have := h.2 i
  rw [ha i] at this
  rw [hs i, show activity n.free x i = activity n.free x i + (d i : Rat) - (d i : Rat) by grind]
  exact (shift_within _ _ _).2 this

theorem place_covers {o : Open} {os : List Open} {sides : Array Side} {paid : Int} {n : Node} {x : Point} {box : Side}
    (c : Covers os sides paid n x) (h : Allowed o x) (hb : within box (x o.id)) :
    Covers (o :: os) sides paid (place o box n) x := by
  obtain ⟨boxes, cost, d, hs, ha⟩ := c
  have keep (a b : Option Int) (hb : within (a, b) (x o.id)) :
      Covers (o :: os) sides paid ⟨⟨o.id, o.col, a, b⟩ :: n.free, n.sides, n.paid⟩ x := by
    refine ⟨?_, ?_, d, hs, fun i => ?_⟩
    · intro q hq
      rcases List.mem_cons.mp hq with rfl | hq
      · exact ⟨hb, h.2⟩
      · exact boxes q hq
    · simp only [Node.cost, total] at *; grind
    · have := ha i
      simp only [activity, total] at *; grind
  unfold place
  split
  · next a b =>
    split
    · next e =>
      subst e
      have value : x o.id = (a : Rat) := Rat.le_antisymm (hb.2 a rfl) (hb.1 a rfl)
      refine ⟨boxes, ?_, fun i => d i + coef o.col.rows i * a, fun i => ?_, fun i => ?_⟩
      · simp only [Node.cost, total, Rat.intCast_add, Rat.intCast_mul, value] at *; grind
      · rw [settle_side, hs i, shift_shift]
      · have := ha i
        simp only [activity, total, Rat.intCast_add, Rat.intCast_mul, value] at *; grind
    · exact keep _ _ hb
  · exact keep _ _ hb

theorem tighten_covers {gap : Int} (f : Open → Int) {os : List Open} {sides : Array Side} {paid : Int} {x : Point}
    (h : ∀ o ∈ os, Allowed o x ∧ loss (f o) o x < gap) : Covers os sides paid (tighten gap os (os.map f) sides paid) x := by
  induction os with
  | nil =>
    refine ⟨by simp [tighten], rfl, fun _ => 0, fun i => by simp [tighten, shift_zero], fun i => ?_⟩
    simp only [tighten]; grind
  | cons o os ih =>
    have ho := h o (by simp)
    exact place_covers (ih fun q hq => h q (by simp [hq])) ho.1 (narrow_keeps ho.1 ho.2)

/-! ### Splits -/

theorem total_erase (f : Open → Rat) {os : List Open} {p : Nat} {o : Open} (h : os[p]? = some o) :
    total f os = f o + total f (os.eraseIdx p) := by
  induction os generalizing p with
  | nil => simp at h
  | cons q os ih =>
    cases p with
    | zero => simp only [List.getElem?_cons_zero, Option.some.injEq] at h; subst h; rfl
    | succ p =>
      simp only [List.getElem?_cons_succ] at h
      simp only [total, List.eraseIdx_cons_succ, ih h]; grind

theorem total_set (f : Open → Rat) {os : List Open} {p : Nat} {o q : Open} (h : os[p]? = some o) (e : f q = f o) :
    total f (os.set p q) = total f os := by
  induction os generalizing p with
  | nil => simp at h
  | cons r os ih =>
    cases p with
    | zero => simp only [List.getElem?_cons_zero, Option.some.injEq] at h; subst h; simp [total, e]
    | succ p =>
      simp only [List.getElem?_cons_succ] at h
      simp only [List.set_cons_succ, total, ih h]

theorem rebox_covers {n : Node} {p : Nat} {o : Open} {box : Side} {x : Point} (hp : n.free[p]? = some o)
    (h : ∀ o ∈ n.free, Allowed o x) (hb : within box (x o.id)) :
    Covers n.free n.sides n.paid (rebox n p o box) x := by
  have ho := h o (List.mem_of_getElem? hp)
  have keep (a b : Option Int) (hb : within (a, b) (x o.id)) :
      Covers n.free n.sides n.paid {n with free := n.free.set p ⟨o.id, o.col, a, b⟩} x := by
    refine ⟨?_, ?_, fun _ => 0, fun i => by simp [shift_zero], fun i => ?_⟩
    · intro q hq
      rcases List.mem_or_eq_of_mem_set hq with hq | rfl
      · exact h q hq
      · exact ⟨hb, ho.2⟩
    · simp only [Node.cost]
      rw [total_set (o := o) (q := ⟨o.id, o.col, a, b⟩) (fun o => (o.col.cost : Rat) * x o.id) hp rfl]
    · simp only [activity]
      rw [total_set (o := o) (q := ⟨o.id, o.col, a, b⟩) (fun o => (coef o.col.rows i : Rat) * x o.id) hp rfl]
      grind
  unfold rebox
  split
  · next a b =>
    split
    · next e =>
      subst e
      have value : x o.id = (a : Rat) := Rat.le_antisymm (hb.2 a rfl) (hb.1 a rfl)
      refine ⟨fun q hq => h q (List.mem_of_mem_eraseIdx hq), ?_, fun i => coef o.col.rows i * a,
        fun i => settle_side _ _ _ i, fun i => ?_⟩
      · simp only [Node.cost, Rat.intCast_add, Rat.intCast_mul]
        rw [total_erase _ hp, value]; grind
      · simp only [activity, Rat.intCast_mul]
        rw [total_erase _ hp, value]; grind
    · exact keep _ _ hb
  · exact keep _ _ hb

theorem activity_whole {f : Nat} {free : List Open} {x : Point} (h : ∀ o ∈ free, Allowed o x)
    (ok : wholeRow f free = true) : ∃ z : Int, activity free x f = (z : Rat) := by
  induction free with
  | nil => exact ⟨0, rfl⟩
  | cons o os ih =>
    simp only [wholeRow, List.all_cons, Bool.and_eq_true] at ok
    obtain ⟨z, hz⟩ := ih (fun q hq => h q (by simp [hq])) ok.2
    have : ∃ w : Int, (coef o.col.rows f : Rat) * x o.id = (w : Rat) := by
      rcases Bool.or_eq_true _ _ ▸ ok.1 with hw | hw
      · obtain ⟨v, hv⟩ := (h o (by simp)).2 hw
        exact ⟨coef o.col.rows f * v, by rw [hv, Rat.intCast_mul]⟩
      · refine ⟨0, ?_⟩
        have zero : coef o.col.rows f = 0 := by
          clear ok ih h
          generalize o.col.rows = rows at hw
          induction rows with
          | nil => rfl
          | cons e rows ih =>
            simp only [List.all_cons, Bool.and_eq_true, bne_iff_ne] at hw
            simp [coef, hw.1, ih hw.2]
        rw [zero]; grind
    obtain ⟨w, hw⟩ := this
    refine ⟨w + z, ?_⟩
    simp only [activity, total] at *
    rw [hw, hz, Rat.intCast_add]

theorem cap_feasible {n : Node} {x : Point} {f : Nat} {k : Int} (h : n.Feasible x) (le : activity n.free x f ≤ (k : Rat)) :
    Node.Feasible {n with sides := n.sides.modify f fun s => (s.1, capped s.2 k)} x := by
  refine ⟨h.1, fun i => ?_⟩
  by_cases hf : f < n.sides.size
  · have hi := h.2 i
    simp only [side, Array.getD_eq_getD_getElem?, Array.getElem?_modify] at hi ⊢
    split
    · next e =>
      subst e
      rw [Array.getElem?_eq_getElem hf] at hi ⊢
      simp only [Option.map_some, Option.getD_some] at hi ⊢
      refine ⟨hi.1, fun b hb => ?_⟩
      simp only [capped, Option.some.injEq] at hb
      subst hb
      split
      · exact le
      · next b hb =>
        have := hi.2 b hb
        rcases (show min b k = b ∨ min b k = k by omega) with e | e
        all_goals first | (rw [e]; assumption)
    · exact hi
  · have : n.sides.modify f (fun s => (s.1, capped s.2 k)) = n.sides := by
      apply Array.ext_getElem?
      intro j
      rw [Array.getElem?_modify]
      split
      · next e => subst e; simp [Array.getElem?_eq_none (by omega : n.sides.size ≤ f)]
      · rfl
    simp only [this]; exact h.2 i

theorem raise_feasible {n : Node} {x : Point} {f : Nat} {k : Int} (h : n.Feasible x) (le : (k : Rat) ≤ activity n.free x f) :
    Node.Feasible {n with sides := n.sides.modify f fun s => (raised s.1 k, s.2)} x := by
  refine ⟨h.1, fun i => ?_⟩
  by_cases hf : f < n.sides.size
  · have hi := h.2 i
    simp only [side, Array.getD_eq_getD_getElem?, Array.getElem?_modify] at hi ⊢
    split
    · next e =>
      subst e
      rw [Array.getElem?_eq_getElem hf] at hi ⊢
      simp only [Option.map_some, Option.getD_some] at hi ⊢
      refine ⟨fun b hb => ?_, hi.2⟩
      simp only [raised, Option.some.injEq] at hb
      subst hb
      split
      · exact le
      · next b hb =>
        have := hi.1 b hb
        rcases (show max b k = b ∨ max b k = k by omega) with e | e
        all_goals first | (rw [e]; assumption)
    · exact hi
  · have : n.sides.modify f (fun s => (raised s.1 k, s.2)) = n.sides := by
      apply Array.ext_getElem?
      intro j
      rw [Array.getElem?_modify]
      split
      · next e => subst e; simp [Array.getElem?_eq_none (by omega : n.sides.size ≤ f)]
      · rfl
    simp only [this]; exact h.2 i

theorem Node.Feasible.point {n : Node} {x : Point} (h : n.Feasible x) (a : Rat) (i : Nat) (e : activity n.free x i = a) :
    within (side n.sides i) a := e ▸ h.2 i

/-- An integer is at most `k` or at least `k + 1`. -/
theorem two_sides {v : Rat} (h : ∃ z : Int, v = (z : Rat)) (k : Int) : v ≤ (k : Rat) ∨ ((k + 1 : Int) : Rat) ≤ v := by
  obtain ⟨z, rfl⟩ := h
  by_cases h : k < z
  · exact .inr (by exact_mod_cast h)
  · exact .inl (by exact_mod_cast (by omega : z ≤ k))

/-! ### The program is right -/

/-- A closed node holds no point below the target. -/
theorem replay_sound {scale target : Int} {rows : Nat} {data : ByteArray} {x : Point} {fuel : Nat} :
    ∀ {pos : Nat} {n : Node} {y : Array Int} {last : Nat}, replay scale target rows data fuel pos n y = some last →
      n.Feasible x → (target : Rat) ≤ (scale : Rat) * n.cost x := by
  induction fuel with
  | zero => intro _ _ _ _ ok; simp [replay] at ok
  | succ fuel ih =>
    intro pos n y last ok h
    simp only [replay] at ok
    split at ok
    · simp at ok
    · next code pos₁ _ =>
      split at ok
      · -- New prices
        split at ok
        · simp at ok
        · next y₁ pos₂ _ =>
          split at ok
          · next size =>
            split at ok
            · simp at ok
            · next sum hsum =>
              split at ok
              · simp at ok
              · next bound hbound =>
                have pay := rowPay_le h.2 hsum
                obtain ⟨eq, nonneg⟩ := boxPay_eq (fun o => reduced scale y₁ o.col) x h.1 hbound
                have split := cost_split n scale y₁ x
                rw [size] at split
                have parts := le_total nonneg
                have whole : (bound : Rat) + total (fun o => loss (reduced scale y₁ o.col) o x) n.free ≤
                    (scale : Rat) * n.cost x := by
                  rw [split, eq]; grind
                split at ok
                · next closed =>
                  have : (target : Rat) ≤ (bound : Rat) := by exact_mod_cast closed
                  have := parts.1
                  grind
                · -- A point below the target would survive the tightening.
                  apply Classical.byContradiction
                  intro below
                  have small : ∀ o ∈ n.free, Allowed o x ∧
                      loss ((fun o => reduced scale y₁ o.col) o) o x < ((target - bound : Int) : Rat) := by
                    intro o ho
                    refine ⟨h.1 o ho, ?_⟩
                    have := parts.2 o ho
                    rw [Rat.intCast_sub]
                    grind
                  obtain ⟨feasible, cost⟩ := (tighten_covers _ small).feasible h
                  exact below (cost ▸ ih ok feasible)
          · simp at ok
      · split at ok
        · -- Split on a form
          split at ok
          · simp at ok
          · split at ok
            · simp at ok
            · next f _ _ k _ _ =>
              split at ok
              · next int =>
                split at ok
                · simp at ok
                · next first =>
                  rcases two_sides (activity_whole h.1 int.2) k with le | le
                  · have := ih first (cap_feasible h le)
                    exact this
                  · have := ih ok (raise_feasible h le)
                    exact this
              · simp at ok
        · -- Split on a column
          split at ok
          · simp at ok
          · next o ho =>
            split at ok
            · next a b ha hb =>
              split at ok
              · next int =>
                split at ok
                · simp at ok
                · next k pos₂ _ =>
                  have allowed := h.1 o (List.mem_of_getElem? ho)
                  have box := allowed.1
                  have both (low : Bool) (s : Side) (hs : within s (x o.id))
                      (r : ∃ pos last, replay scale target rows data fuel pos (rebox n ((code - 3) / 2) o s) y = some last) :
                      (target : Rat) ≤ (scale : Rat) * n.cost x := by
                    obtain ⟨_, _, r⟩ := r
                    obtain ⟨feasible, cost⟩ := (rebox_covers ho h.1 hs).feasible h
                    exact cost ▸ ih r feasible
                  split at ok
                  · split at ok
                    · simp at ok
                    · next first =>
                      have below : x o.id ≤ ((a + Int.ofNat k : Int) : Rat) → within (some a, some (a + Int.ofNat k)) (x o.id) :=
                        fun le => ⟨fun v hv => box.1 v (ha.trans hv), fun v hv => by cases hv; exact le⟩
                      have above : ((a + Int.ofNat k + 1 : Int) : Rat) ≤ x o.id → within (some (a + Int.ofNat k + 1), some b) (x o.id) :=
                        fun le => ⟨fun v hv => by cases hv; exact le, fun v hv => box.2 v (hb.trans hv)⟩
                      rcases two_sides (allowed.2 int) (a + Int.ofNat k) with le | le
                      · by_cases c : code % 2 = 1
                        · rw [ite_eq_left c] at first; exact both true _ (below le) ⟨_, _, first⟩
                        · rw [ite_eq_right c] at ok; exact both true _ (below le) ⟨_, _, ok⟩
                      · by_cases c : code % 2 = 1
                        · rw [ite_eq_left c] at ok; exact both true _ (above le) ⟨_, _, ok⟩
                        · rw [ite_eq_right c] at first; exact both true _ (above le) ⟨_, _, first⟩
                  · simp at ok
              · simp at ok
            · simp at ok

/-- What `check` accepts is true: no feasible point has a scaled cost below the target. -/
theorem check_sound {scale target : Int} {rows : Nat} {data : ByteArray} {n : Node} {x : Point}
    (ok : check scale target rows data n = true) (h : n.Feasible x) :
    (target : Rat) ≤ (scale : Rat) * n.cost x := by
  simp only [check, Bool.and_eq_true, decide_eq_true_eq, beq_iff_eq] at ok
  exact replay_sound ok.2 h

theorem costs_total (f : Open → Rat) (r : Nat) (os : List Open) :
    total f (os.map fun o => ⟨o.id, ⟨coef o.col.rows r, o.col.rows, o.col.whole⟩, o.lo, o.hi⟩) =
      total (fun o => f ⟨o.id, ⟨coef o.col.rows r, o.col.rows, o.col.whole⟩, o.lo, o.hi⟩) os := by
  induction os with
  | nil => rfl
  | cons o os ih => simp only [List.map_cons, total, ih]

theorem costs_feasible {n : Node} {x : Point} (h : n.Feasible x) (r : Nat) :
    (costs n r).Feasible x ∧ (costs n r).cost x = activity n.free x r := by
  refine ⟨⟨fun o ho => ?_, fun i => ?_⟩, ?_⟩
  · simp only [costs, List.mem_map] at ho
    obtain ⟨q, hq, rfl⟩ := ho
    exact h.1 q hq
  · have := h.2 i
    simp only [costs, activity] at *
    rw [costs_total]; exact this
  · simp only [costs, Node.cost, activity]
    rw [costs_total]
    show ((0 : Int) : Rat) + _ = _
    grind

/-- Lemmas leave every feasible point feasible. -/
theorem learn_sound {rows : Nat} {x : Point} {ls : List Lemma} :
    ∀ {n m : Node}, learn rows ls n = some m → n.Feasible x → m.Feasible x ∧ m.cost x = n.cost x := by
  induction ls with
  | nil => intro n m ok h; simp only [learn, Option.some.injEq] at ok; subst ok; exact ⟨h, rfl⟩
  | cons l ls ih =>
    intro n m ok h
    simp only [learn] at ok
    split at ok
    · next proof =>
      obtain ⟨h', e⟩ := costs_feasible h l.row
      have side := check_sound proof.2 h'
      rw [e] at side
      split at ok
      · next one =>
        rw [one] at side
        have side : (l.target : Rat) ≤ activity n.free x l.row := by grind
        have raised : (raiseRow n l.row l.target).Feasible x := raise_feasible h side
        have := ih ok raised
        exact this
      · split at ok
        · next int =>
          obtain ⟨z, hz⟩ := activity_whole h.1 int
          rw [hz, ← Rat.intCast_mul] at side
          have side : l.target ≤ l.scale * z := by exact_mod_cast side
          have pos : 0 < l.scale := by
            simp only [check, Bool.and_eq_true, decide_eq_true_eq] at proof; exact proof.2.1
          have : -((-l.target) / l.scale) ≤ z := by
            have : -z ≤ (-l.target) / l.scale := by
              rw [Int.le_ediv_iff_mul_le pos, Int.neg_mul, Int.mul_comm]; omega
            omega
          have raised : (raiseRow n l.row (-((-l.target) / l.scale))).Feasible x := by
            refine raise_feasible h ?_
            rw [hz]; exact_mod_cast this
          have := ih ok raised
          exact this
        · simp at ok
    · simp at ok

/-- The same with lemmas. -/
theorem checkAll_sound {scale target : Int} {rows : Nat} {lemmas : List Lemma} {data : ByteArray} {n : Node} {x : Point}
    (ok : checkAll scale target rows lemmas data n = true) (h : n.Feasible x) :
    (target : Rat) ≤ (scale : Rat) * n.cost x := by
  unfold checkAll at ok
  split at ok
  · simp at ok
  · next learned =>
    obtain ⟨h', e⟩ := learn_sound learned h
    exact e ▸ check_sound ok h'

/-- A feasible point whose cost is less than one step above the bound is optimal, if costs are integral. -/
theorem check_optimal {scale target : Int} {rows : Nat} {lemmas : List Lemma} {data : ByteArray} {n : Node} {best : Point} {value : Int}
    (ok : checkAll scale target rows lemmas data n = true) (pos : 0 < scale) (feasible : n.Feasible best) (hv : n.cost best = (value : Rat))
    (close : scale * (value - 1) < target) (int : ∀ x, n.Feasible x → ∃ z : Int, n.cost x = (z : Rat)) :
    n.Feasible best ∧ ∀ x, n.Feasible x → n.cost best ≤ n.cost x := by
  refine ⟨feasible, fun x hx => ?_⟩
  obtain ⟨z, hz⟩ := int x hx
  have bound := checkAll_sound ok hx
  rw [hz, ← Rat.intCast_mul] at bound
  have bound : target ≤ scale * z := by exact_mod_cast bound
  rw [hv, hz]
  have : value - 1 < z := Int.lt_of_mul_lt_mul_left (Int.lt_of_lt_of_le close bound) (Int.le_of_lt pos)
  exact_mod_cast (by omega : value ≤ z)

end OptimizeProofs.PricedTree

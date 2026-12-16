import Std
import Init.Data.Rat.Lemmas

/-!
Exact exclusion of an integer profit target in binary packing. Prices use
a common positive denominator. Columns may be reordered before selecting
the core. Each bit of a natural-number mask is indexed by a common rank in
the core assignment list. The proofs do not require a machine word size.
-/

namespace OptimizeProofs.ReducedCore

set_option autoImplicit false

abbrev Vector := Nat → Int
abbrev Bits := List Bool

structure Item where
  profit : Int
  weight : Vector

structure Prices where
  rows : Nat
  capacity : Vector
  y : Vector
  scale : Int

structure Valid (p : Prices) : Prop where
  positive : 0 < p.scale
  nonneg : ∀ i, i < p.rows → 0 ≤ p.y i

def value (y a : Vector) : Nat → Int
  | 0 => 0
  | n+1 => value y a n + y n * a n

private theorem value_add (y a b : Vector) (n : Nat) :
    value y (fun i => a i + b i) n = value y a n + value y b n := by
  induction n <;> simp_all only [value, Int.mul_add] <;> omega

private theorem value_sub (y a b : Vector) (n : Nat) :
    value y (fun i => a i - b i) n = value y a n - value y b n := by
  induction n <;> simp_all only [value, Int.mul_sub] <;> omega

private theorem value_zero (y : Vector) (n : Nat) : value y (fun _ => 0) n = 0 := by
  induction n <;> simp [value, *]

private theorem value_nonneg {y a : Vector} (n : Nat)
    (hy : ∀ i, i < n → 0 ≤ y i) (ha : ∀ i, i < n → 0 ≤ a i) : 0 ≤ value y a n := by
  induction n with
  | zero => exact Int.le_refl _
  | succ n ih =>
    exact Int.add_nonneg (ih (fun i hi => hy i (by omega)) (fun i hi => ha i (by omega)))
      (Int.mul_nonneg (hy n (by omega)) (ha n (by omega)))

def gain (p : Prices) (a : Item) : Int :=
  p.scale * a.profit - value p.y a.weight p.rows

def base (p : Prices) (a : Item) : Bool := decide (0 < gain p a)
def penalty (p : Prices) (a : Item) : Int := (gain p a).natAbs

def total (f : Item → Int) : List Item → Bits → Int
  | a::as, b::bs => (if b then f a else 0) + total f as bs
  | _, _ => 0

abbrev profit := total Item.profit

def loads (as : List Item) (xs : Bits) : Vector :=
  fun i => total (fun a => a.weight i) as xs

def Feasible (p : Prices) (as : List Item) (xs : Bits) : Prop :=
  xs.length = as.length ∧ ∀ i, i < p.rows → loads as xs i ≤ p.capacity i

def potential (p : Prices) : List Item → Int
  | [] => 0
  | a::as => max (gain p a) 0 + potential p as

def loss (p : Prices) : List Item → Bits → Int
  | a::as, b::bs => (if b = base p a then 0 else penalty p a) + loss p as bs
  | _, _ => 0

def ceiling (p : Prices) (as : List Item) : Int :=
  value p.y p.capacity p.rows + potential p as

def slack (p : Prices) (as : List Item) (xs : Bits) : Int :=
  value p.y (fun i => p.capacity i - loads as xs i) p.rows

theorem loss_nonneg (p : Prices) (as : List Item) (xs : Bits) : 0 ≤ loss p as xs := by
  induction as generalizing xs with
  | nil => simp [loss]
  | cons a as ih =>
    cases xs with
    | nil => simp [loss]
    | cons b bs =>
      have := ih bs
      rw [loss]
      unfold penalty
      split <;> omega

private theorem item_identity (p : Prices) (a : Item) (b : Bool) :
    max (gain p a) 0 - (if b then gain p a else 0) =
    if b = base p a then 0 else penalty p a := by
  cases b <;> simp [base, penalty] <;> split <;> omega

private theorem envelope (p : Prices) (as : List Item) (xs : Bits)
    (size : xs.length = as.length) :
    potential p as + value p.y (loads as xs) p.rows - p.scale * profit as xs =
      loss p as xs := by
  induction as generalizing xs with
  | nil =>
    simp [profit, total, loss, potential]
    exact value_zero p.y _
  | cons a as ih =>
    cases xs with
    | nil => simp at size
    | cons b bs =>
      have prev := ih bs (by simpa using size)
      have step := item_identity p a b
      unfold gain at step
      unfold profit at prev ⊢
      rw [potential, loss, total, Int.mul_add]
      cases b with
      | false =>
        rw [show loads (a::as) (false::bs) = loads as bs by funext i; simp [loads, total]]
        simp only [Bool.false_eq_true, ↓reduceIte, Int.mul_zero] at step ⊢
        unfold gain
        omega
      | true =>
        rw [show loads (a::as) (true::bs) = fun i => a.weight i + loads as bs i by rfl, value_add]
        simp only [↓reduceIte] at step ⊢
        unfold gain
        omega

/-- Exact scaled Lagrangian gap for arbitrary binary choices. Signs of
multipliers matter only when this identity is turned into an inequality. -/
theorem gap_identity (p : Prices) (as : List Item) (xs : Bits)
    (size : xs.length = as.length) :
    ceiling p as - p.scale * profit as xs = slack p as xs + loss p as xs := by
  have := envelope p as xs size
  unfold ceiling slack
  rw [value_sub]
  omega

theorem gap_bound {p : Prices} {as : List Item} {xs : Bits}
    (valid : Valid p) (feas : Feasible p as xs) :
    loss p as xs ≤ ceiling p as - p.scale * profit as xs := by
  have h : 0 ≤ slack p as xs :=
    value_nonneg p.rows valid.nonneg (fun i hi => Int.sub_nonneg_of_le (feas.2 i hi))
  rw [gap_identity p as xs feas.1]
  omega


theorem total_append (f : Item → Int) {as : List Item} {xs : Bits}
    (size : xs.length = as.length) (bs : List Item) (ys : Bits) :
    total f (as ++ bs) (xs ++ ys) = total f as xs + total f bs ys := by
  induction as generalizing xs with
  | nil => simp [show xs = [] by simpa using size, total]
  | cons a as ih =>
    cases xs with
    | nil => simp at size
    | cons b xs => simp [total, ih (show xs.length = as.length by simpa using size), Int.add_assoc]

theorem loss_append (p : Prices) {as : List Item} {xs : Bits}
    (size : xs.length = as.length) (bs : List Item) (ys : Bits) :
    loss p (as ++ bs) (xs ++ ys) = loss p as xs + loss p bs ys := by
  induction as generalizing xs with
  | nil => simp [show xs = [] by simpa using size, loss]
  | cons a as ih =>
    cases xs with
    | nil => simp at size
    | cons b xs => simp [loss, ih (show xs.length = as.length by simpa using size), Int.add_assoc]

def budget (p : Prices) (core tail : List Item) (target : Int) : Int :=
  ceiling p (core ++ tail) - p.scale * target

/-- No core assignment can compensate for an excessive tail deviation.
A zero penalty remains eligible, including at exact equality. -/
theorem tail_budget {p : Prices} {core tail : List Item} {xs ys : Bits} {target : Int}
    (valid : Valid p) (size : xs.length = core.length)
    (feas : Feasible p (core ++ tail) (xs ++ ys))
    (reaches : target ≤ profit (core ++ tail) (xs ++ ys)) :
    loss p tail ys ≤ budget p core tail target := by
  have bound := gap_bound valid feas
  rw [loss_append p size] at bound
  have := Int.mul_le_mul_of_nonneg_left reaches (Int.le_of_lt valid.positive)
  have := loss_nonneg p core xs
  unfold budget
  omega

theorem base_loss (p : Prices) (as : List Item) :
    loss p as (as.map (base p)) = 0 := by
  induction as <;> simp_all [loss]

/-- If every remaining change is too expensive, only the sign choice
fits. A sorted implementation only needs to inspect the first penalty. -/
theorem forced_suffix {p : Prices} {as : List Item} {xs : Bits} {b : Int}
    (large : ∀ a ∈ as, b < penalty p a)
    (size : xs.length = as.length) (ok : loss p as xs ≤ b) : xs = as.map (base p) := by
  induction as generalizing xs with
  | nil => simpa using size
  | cons a as ih =>
    cases xs with
    | nil => simp at size
    | cons x xs =>
      have h := large a (by simp)
      have hz := loss_nonneg p as xs
      rw [loss] at ok
      split at ok
      · rename_i eq
        have rest := ih (fun j hj => large j (List.mem_cons_of_mem _ hj))
          (by simpa using size) (by omega)
        simp [eq, rest]
      · omega

def Ordered (p : Prices) (as : List Item) :=
  as.Pairwise (fun a c => penalty p a ≤ penalty p c)

/-- Enumerate subsets of deviations. Both the no-flip and flip branches
are retained whenever the next flip fits. The first penalty larger than
the remaining budget ends a sorted suffix. -/
def tails (p : Prices) : List Item → Int → List Bits
  | [], b => if b < 0 then [] else [[]]
  | a::as, b =>
    if b < 0 then [] else
    if b < penalty p a then [(a::as).map (base p)] else
      (tails p as b).map (base p a :: ·) ++
      (tails p as (b - penalty p a)).map ((!base p a) :: ·)

theorem tails_iff {p : Prices} {as : List Item} (sorted : Ordered p as) (b : Int) (xs : Bits) :
    xs ∈ tails p as b ↔ xs.length = as.length ∧ loss p as xs ≤ b := by
  induction as generalizing b xs with
  | nil =>
    rw [tails]
    split
    · simp [loss]; omega
    · simp [loss]; omega
  | cons a as ih =>
    obtain ⟨first,rest⟩ := List.pairwise_cons.mp sorted
    rw [tails]
    split
    · have := loss_nonneg p (a::as) xs
      simp only [List.not_mem_nil, false_iff]
      omega
    split
    · rename_i high
      have large : ∀ c ∈ a::as, b < penalty p c := by
        intro c hc
        rcases List.mem_cons.mp hc with rfl | hc
        · assumption
        · exact Int.lt_of_lt_of_le high (first c hc)
      rw [List.mem_singleton]
      constructor
      · rintro rfl
        rw [List.length_map, base_loss]
        omega
      · exact fun ⟨size,ok⟩ => forced_suffix large size ok
    · cases xs with
      | nil => simp
      | cons x xs =>
        simp only [List.mem_append, List.mem_map, List.cons.injEq, ih rest,
          List.length_cons, Nat.succ.injEq, loss]
        cases x <;> cases hb : base p a <;> simp <;> omega


/-- A better incumbent can raise the target. It never creates an
additional affordable tail for the same prices and partition. -/
theorem raise_target {p : Prices} (valid : Valid p) (core : List Item)
    {tail : List Item} (sorted : Ordered p tail) {old new : Int} (raise : old ≤ new) :
    tails p tail (budget p core tail new) ⊆ tails p tail (budget p core tail old) := by
  intro ys h
  rw [tails_iff sorted] at h ⊢
  have := Int.mul_le_mul_of_nonneg_left raise (Int.le_of_lt valid.positive)
  unfold budget at *
  exact ⟨h.1,by omega⟩

private theorem nodup_prefix {x : Bool} {l : List Bits} (nd : l.Nodup) :
    (l.map (x :: ·)).Nodup := by
  induction l with
  | nil => simp
  | cons a l ih =>
    rw [List.nodup_cons] at nd
    simp [ih nd.2, nd.1]

theorem tails_distinct (p : Prices) (as : List Item) (b : Int) :
    (tails p as b).Nodup := by
  induction as generalizing b with
  | nil => rw [tails]; split <;> simp
  | cons a as ih =>
    rw [tails]
    split
    · simp
    split
    · simp
    rw [List.nodup_append]
    refine ⟨nodup_prefix (ih _), nodup_prefix (ih _), ?_⟩
    intro x hx y hy eq
    obtain ⟨_,_,rfl⟩ := List.mem_map.mp hx
    obtain ⟨_,_,rfl⟩ := List.mem_map.mp hy
    simp at eq

def assignments : Nat → List Bits
  | 0 => [[]]
  | n+1 => (assignments n).map (false :: ·) ++ (assignments n).map (true :: ·)

theorem assignments_iff (xs : Bits) (n : Nat) : xs ∈ assignments n ↔ xs.length = n := by
  induction n generalizing xs with
  | zero => simp [assignments]
  | succ n ih =>
    cases xs with
    | nil => simp [assignments]
    | cons x xs => cases x <;> simp [assignments, ih]

/-- Bit positions correspond to ranks in a common assignment list. -/
def mask (accept : Bits → Bool) : List Bits → Nat
  | [] => 0
  | x::xs => 2 * mask accept xs + (if accept x then 1 else 0)

theorem mask_bit (f : Bits → Bool) (xs : List Bits) (i : Nat) :
    (mask f xs).testBit i = true ↔ ∃ x, xs[i]? = some x ∧ f x = true := by
  induction xs generalizing i with
  | nil => simp [mask]
  | cons x xs ih =>
    cases i with
    | zero =>
      simp only [mask, Nat.testBit_zero, List.getElem?_cons_zero, Option.some.injEq,
        exists_eq_left', decide_eq_true_eq]
      cases h : f x <;> simp <;> omega
    | succ i =>
      rw [mask, Nat.testBit_succ, List.getElem?_cons_succ]
      rw [show (2 * mask f xs + (if f x then 1 else 0)) / 2 = mask f xs by split <;> omega]
      exact ih i

theorem mask_and (f g : Bits → Bool) (xs : List Bits) :
    mask f xs &&& mask g xs = mask (fun x => f x && g x) xs := by
  apply Nat.eq_of_testBit_eq
  intro i
  apply Bool.eq_iff_iff.mpr
  simp only [Nat.testBit_and, Bool.and_eq_true, mask_bit]
  cases h : xs[i]? <;> simp

theorem mask_empty (f : Bits → Bool) (xs : List Bits) :
    mask f xs = 0 ↔ ∀ x ∈ xs, f x ≠ true := by
  constructor
  · intro empty x hx ok
    obtain ⟨i,hi⟩ := List.mem_iff_getElem?.mp hx
    have := (mask_bit _ _ _).mpr ⟨x,hi,ok⟩
    simp [empty] at this
  · intro none
    apply Nat.eq_of_testBit_eq
    intro i
    have h : ¬ (mask f xs).testBit i = true := by
      rw [mask_bit]
      rintro ⟨x,hx,ok⟩
      exact none x (List.mem_iff_getElem?.mpr ⟨i,hx⟩) ok
    simp [Bool.eq_false_iff.mpr h]

/-- In descending profit order, the positions passing the profit test
form a prefix, represented by the low bits of one integer. -/
theorem mask_prefix (f : Bits → Bool) (yes no : List Bits)
    (ok : ∀ x ∈ yes, f x = true) (reject : ∀ x ∈ no, f x ≠ true) :
    mask f (yes ++ no) = (1 <<< yes.length) - 1 := by
  rw [Nat.one_shiftLeft]
  suffices mask f (yes ++ no) + 1 = 2^yes.length by omega
  induction yes with
  | nil => simp [(mask_empty f no).mpr reject]
  | cons x xs ih =>
    have prev := ih (fun b hb => ok b (List.mem_cons_of_mem _ hb))
    simp only [List.cons_append, mask, ok x (by simp), ↓reduceIte, List.length_cons, Nat.pow_succ]
    omega

/-- Restrict the profit mask by successively intersecting the capacity
masks. A position survives exactly when it passes every test. -/
def intersect (ranks : List Bits) (needed : Bits → Bool)
    (fits : Nat → Bits → Bool) : Nat → Nat
  | 0 => mask needed ranks
  | n+1 => intersect ranks needed fits n &&& mask (fits n) ranks

theorem intersect_eq (ranks : List Bits) (needed : Bits → Bool)
    (fits : Nat → Bits → Bool) (n : Nat) :
    intersect ranks needed fits n =
      mask (fun x => needed x && (List.range n).all (fun i => fits i x)) ranks := by
  induction n with
  | zero => simp [intersect]
  | succ n ih =>
    rw [intersect, ih, mask_and]
    simp [List.range_succ, List.all_append, Bool.and_assoc]


/-- Every ranking of all core assignments is admissible. In particular,
the checker can order positions by descending profit to use a prefix mask. -/
def Complete (core : List Item) (ranks : List Bits) : Prop :=
  ∀ x, x ∈ ranks ↔ x.length = core.length

def query (p : Prices) (core tail : List Item) (ranks : List Bits)
    (target : Int) (ys : Bits) : Nat :=
  intersect ranks
    (fun x => decide (target - profit tail ys ≤ profit core x))
    (fun i x => decide (loads core x i ≤ p.capacity i - loads tail ys i)) p.rows

/-- A zero result cannot exclude a qualifying completion, and a nonzero
result always witnesses a feasible completion attaining the target. -/
theorem query_iff (p : Prices) {core tail : List Item} {ranks : List Bits}
    (all : Complete core ranks) (target : Int) {ys : Bits} (size : ys.length = tail.length) :
    query p core tail ranks target ys = 0 ↔
      ∀ x, x.length = core.length → Feasible p (core ++ tail) (x ++ ys) →
        profit (core ++ tail) (x ++ ys) < target := by
  rw [query, intersect_eq, mask_empty]
  simp only [ne_eq, all _, Bool.and_eq_true, List.all_eq_true, List.mem_range, decide_eq_true_eq]
  constructor
  · intro none x hx feasible
    have cap (i : Nat) (hi : i < p.rows) :
        loads core x i ≤ p.capacity i - loads tail ys i := by
      have row := feasible.2 i hi
      unfold loads at row ⊢
      rw [total_append _ hx] at row
      omega
    unfold profit
    rw [total_append _ hx]
    have h : ¬ target - profit tail ys ≤ profit core x := fun g => none x hx ⟨g,cap⟩
    unfold profit at h
    omega
  · rintro bound x hx ⟨enough, cap⟩
    have feasible : Feasible p (core ++ tail) (x ++ ys) := by
      refine ⟨by simp [size,hx], ?_⟩
      intro i hi
      have row := cap i hi
      unfold loads at row ⊢
      rw [total_append _ hx]
      omega
    have := bound x hx feasible
    unfold profit at this enough
    rw [total_append _ hx] at this
    omega

def Below (p : Prices) (as : List Item) (target : Int) : Prop :=
  ∀ x, Feasible p as x → profit as x < target

def replay (p : Prices) (core tail : List Item) (ranks : List Bits) (target : Int) :=
  (tails p tail (budget p core tail target)).all
    (fun ys => decide (query p core tail ranks target ys = 0))

/-- An exhaustive check is both sound and complete for target exclusion.
Negative loss budgets produce the empty list and certify exclusion directly. -/
theorem replay_iff {p : Prices} {core tail : List Item} {ranks : List Bits}
    (valid : Valid p) (ordered : Ordered p tail) (all : Complete core ranks) (target : Int) :
    replay p core tail ranks target = true ↔ Below p (core ++ tail) target := by
  simp only [replay, List.all_eq_true, tails_iff ordered, decide_eq_true_eq]
  constructor
  · intro check bits feas
    let xs := bits.take core.length
    let ys := bits.drop core.length
    have sizes : bits.length = core.length + tail.length := by
      simpa using feas.1
    have xsize : xs.length = core.length := by simp [xs, sizes]
    have ysize : ys.length = tail.length := by simp [ys, sizes]
    have split : xs ++ ys = bits := List.take_append_drop _ _
    apply Classical.byContradiction
    intro reaches
    rw [← split] at feas reaches
    have affordable := tail_budget valid xsize feas (Int.le_of_not_gt reaches)
    have none := check ys ⟨ysize,affordable⟩
    exact reaches ((query_iff p all target ysize).mp none xs xsize feas)
  · intro bound ys mem
    apply (query_iff p all target mem.1).mpr
    exact fun x _ feas => bound _ feas

/-- An unfinished enumeration is rejected, including a prefix whose
tested masks were all empty. Fuel here counts tested tail assignments. -/
def verify (p : Prices) (core tail : List Item) (target : Int) (limit : Nat) : Bool :=
  let tests := tails p tail (budget p core tail target)
  decide (tests.length ≤ limit) && replay p core tail (assignments core.length) target

theorem verify_iff {p : Prices} {core tail : List Item} (valid : Valid p)
    (ordered : Ordered p tail) (target : Int) (limit : Nat) :
    verify p core tail target limit = true ↔
      (tails p tail (budget p core tail target)).length ≤ limit ∧
      Below p (core ++ tail) target := by
  have all : Complete core (assignments core.length) := fun _ => assignments_iff _ _
  simp [verify, replay_iff valid ordered all]

theorem interrupted (p : Prices) (core tail : List Item) (target : Int) (limit : Nat)
    (short : limit < (tails p tail (budget p core tail target)).length) :
    verify p core tail target limit = false := by
  simp [verify, Nat.not_le_of_lt short]


/-- A column permutation can be applied to the chosen bits at the same
time. It preserves the profit and every resource total, even with ties. -/
theorem transport {as bs : List Item} (perm : as.Perm bs) (xs : Bits)
    (size : xs.length = as.length) :
    ∃ ys : Bits, ys.length = bs.length ∧ ∀ f, total f as xs = total f bs ys := by
  induction perm generalizing xs with
  | nil => exact ⟨xs,size,fun _ => rfl⟩
  | cons a perm ih =>
    cases xs with
    | nil => simp at size
    | cons x xs =>
      obtain ⟨ys,hy,same⟩ := ih xs (by simpa using size)
      exact ⟨x::ys, by simp [hy], fun f => by simp [total,same]⟩
  | swap a b as =>
    cases xs with
    | nil => simp at size
    | cons x xs =>
      cases xs with
      | nil => simp at size
      | cons y xs =>
        exact ⟨y::x::xs, by simpa using size, fun f => by simp only [total]; omega⟩
  | trans _ _ ih₁ ih₂ =>
    obtain ⟨ys,hy,one⟩ := ih₁ xs size
    obtain ⟨zs,hz,two⟩ := ih₂ ys hy
    exact ⟨zs,hz,fun f => (one f).trans (two f)⟩

private theorem transfer {p : Prices} {as bs : List Item} {target : Int}
    (perm : as.Perm bs) (below : Below p bs target) : Below p as target := by
  intro xs feas
  obtain ⟨ys,size,same⟩ := transport perm xs feas.1
  unfold profit
  rw [same]
  apply below ys
  refine ⟨size,?_⟩
  intro i hi
  have row := feas.2 i hi
  unfold loads at row ⊢
  rwa [same] at row

def orderedItems (p : Prices) (as : List Item) :=
  as.mergeSort (fun a b => decide (penalty p a ≤ penalty p b))

theorem orderedItems_sorted (p : Prices) (as : List Item) : Ordered p (orderedItems p as) := by
  let le := fun a b => decide (penalty p a ≤ penalty p b)
  have trans : ∀ a b c, le a b = true → le b c = true → le a c = true := by
    simp only [le, decide_eq_true_eq]
    exact fun _ _ _ => Int.le_trans
  have all : ∀ a b, (le a b || le b a) = true := by
    simp only [le, Bool.or_eq_true, decide_eq_true_eq]
    exact fun _ _ => Int.le_total _ _
  simpa only [le, Ordered, orderedItems, decide_eq_true_eq] using List.pairwise_mergeSort trans all as

def visits (p : Prices) (as : List Item) (target : Int) (width : Nat) :=
  let sorted := orderedItems p as
  let rest := sorted.drop width
  (tails p rest (budget p (sorted.take width) rest target)).length

/-- The executable mathematical checker rejects invalid prices itself.
It need not know how the multiplier or target was selected. -/
def certify (p : Prices) (as : List Item) (target : Int) (width limit : Nat) : Bool :=
  let sorted := orderedItems p as
  decide (0 < p.scale) && (List.range p.rows).all (fun i => decide (0 ≤ p.y i)) &&
    verify p (sorted.take width) (sorted.drop width) target limit

theorem certify_iff (p : Prices) (as : List Item) (target : Int) (width limit : Nat) :
    certify p as target width limit = true ↔
      Valid p ∧ visits p as target width ≤ limit ∧ Below p as target := by
  have sorted : Ordered p ((orderedItems p as).drop width) := (orderedItems_sorted p as).drop
  have perm : (orderedItems p as).Perm as := List.mergeSort_perm _ _
  simp only [certify, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true, List.mem_range]
  constructor
  · rintro ⟨⟨pos,nonneg⟩,ok⟩
    have valid : Valid p := ⟨pos,nonneg⟩
    rw [verify_iff valid sorted, List.take_append_drop] at ok
    exact ⟨valid,ok.1,transfer perm.symm ok.2⟩
  · rintro ⟨valid,enough,below⟩
    rw [verify_iff valid sorted, List.take_append_drop]
    exact ⟨⟨valid.positive, valid.nonneg⟩, enough, transfer perm below⟩

def cost (offset : Rat) (as : List Item) (xs : Bits) : Rat := offset - (profit as xs : Rat)

/-- Integer profits convert strict exclusion into a one-unit improvement
before the rational objective offset is restored. -/
theorem bound {p : Prices} {as : List Item} {target : Int} {width limit : Nat}
    (ok : certify p as target width limit = true) (offset : Rat)
    {xs : Bits} (feas : Feasible p as xs) :
    offset - ((target - 1 : Int) : Rat) ≤ cost offset as xs := by
  have strict := ((certify_iff _ _ _ _ _).mp ok).2.2 xs feas
  have h := Rat.intCast_le_intCast.mpr (Int.le_sub_one_of_lt strict)
  unfold cost
  rw [Rat.sub_eq_add_neg, Rat.sub_eq_add_neg]
  exact Rat.add_le_add_left.mpr (Rat.neg_le_neg h)

theorem optimal {p : Prices} {as : List Item} {target : Int} {width limit : Nat}
    (ok : certify p as target width limit = true) (offset : Rat)
    {xs : Bits} (feas : Feasible p as xs) (matchValue : profit as xs = target - 1) :
    Feasible p as xs ∧ ∀ ys, Feasible p as ys → cost offset as xs ≤ cost offset as ys := by
  refine ⟨feas,?_⟩
  intro ys hy
  rw [cost, matchValue]
  exact bound ok offset hy

end OptimizeProofs.ReducedCore

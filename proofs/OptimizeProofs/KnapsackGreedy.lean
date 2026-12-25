import OptimizeProofs.SafeStart

/-!
How far a greedy selection can be from the best one, for a knapsack with any number of rows.

Every row `i` gets a price `u i`. Items come in the order of profit per priced weight, until the first
one that does not fit. Let `Y` be the price of all capacities together and `δ` the least price of the
capacity of one row. Then the selection, or the best single item, earns at least `δ / (2 Y)` of the
best selection. Prices that weigh all capacities alike give `1 / (2 m)` for `m` rows. Other prices are
allowed, for example those of a relaxation, and the theorem says what they are worth.
-/

namespace OptimizeProofs.KnapsackGreedy

variable {I : Type}

def tot (f : I → Rat) : List I → Rat
  | [] => 0
  | j :: l => f j + tot f l

def upTo (g : Nat → Rat) : Nat → Rat
  | 0 => 0
  | m + 1 => upTo g m + g m

/-- `m` rows with weights and capacities. -/
structure Knapsack (I : Type) where
  m : Nat
  profit : I → Rat
  weight : I → Nat → Rat
  capacity : Nat → Rat

variable (k : Knapsack I)

def Fits (l : List I) : Prop := ∀ i, i < k.m → tot (k.weight · i) l ≤ k.capacity i

/-- Priced weight of an item. -/
def size (u : Nat → Rat) (j : I) : Rat := upTo (fun i => u i * k.weight j i) k.m

theorem tot_append (f : I → Rat) (b : List I) : ∀ a, tot f (a ++ b) = tot f a + tot f b
  | [] => by simp [tot]; grind
  | j :: a => by simp only [List.cons_append, tot, tot_append f b a]; grind

theorem tot_perm (f : I → Rat) {a b : List I} (h : a.Perm b) : tot f a = tot f b := by
  induction h with
  | nil => rfl
  | cons x _ ih => simp only [tot, ih]
  | swap x y l => simp only [tot]; grind
  | trans _ _ h1 h2 => rw [h1, h2]

theorem tot_nonneg {f : I → Rat} : ∀ {l : List I}, (∀ j ∈ l, 0 ≤ f j) → 0 ≤ tot f l
  | [], _ => Rat.le_refl
  | j :: l, h => by
    have := h j (by simp); have := tot_nonneg (l := l) (fun x hx => h x (by simp [hx])); simp only [tot]; grind

theorem tot_linear (f g : I → Rat) (a : Rat) : ∀ l, tot (fun j => f j - a * g j) l = tot f l - a * tot g l
  | [] => by simp [tot]; grind
  | j :: l => by simp only [tot, tot_linear f g a l]; grind

theorem tot_nonpos {f : I → Rat} : ∀ {l : List I}, (∀ j ∈ l, f j ≤ 0) → tot f l ≤ 0
  | [], _ => Rat.le_refl
  | j :: l, h => by
    have := h j (by simp); have := tot_nonpos (l := l) (fun x hx => h x (by simp [hx])); simp only [tot]; grind

/-- Where `f` is not negative on `A` and not positive on `R`, no choice from both beats `A`. -/
theorem tot_best [DecidableEq I] {f : I → Rat} : ∀ {A R O : List I}, O.Nodup → (∀ j ∈ O, j ∈ A ∨ j ∈ R) → (∀ j ∈ A, 0 ≤ f j) →
    (∀ j ∈ R, f j ≤ 0) → tot f O ≤ tot f A
  | [], R, O, _, sub, _, low => by
    simp only [List.not_mem_nil, false_or] at sub
    exact tot_nonpos (fun j hj => low j (sub j hj))
  | a :: A, R, O, nd, sub, up, low => by
    have a0 := up a (by simp)
    have rest : ∀ j ∈ A, 0 ≤ f j := fun j hj => up j (by simp [hj])
    by_cases h : a ∈ O
    · have := tot_perm f (List.perm_cons_erase h)
      have := tot_best (A := A) (R := R) (nd.erase a) (fun j hj => by
        have ⟨ne, hj⟩ := (List.Nodup.mem_erase_iff nd).mp hj
        have := sub j hj; grind) rest low
      simp only [tot] at *; grind
    · have := tot_best (A := A) (R := R) nd (fun j hj => by have := sub j hj; grind) rest low
      simp only [tot]; grind

theorem upTo_nonneg {g : Nat → Rat} : ∀ {m : Nat}, (∀ i, i < m → 0 ≤ g i) → 0 ≤ upTo g m
  | 0, _ => Rat.le_refl
  | m + 1, h => by have := upTo_nonneg (m := m) (fun i hi => h i (by omega)); have := h m (by omega); simp only [upTo]; grind

theorem upTo_mono {f g : Nat → Rat} : ∀ {m : Nat}, (∀ i, i < m → f i ≤ g i) → upTo f m ≤ upTo g m
  | 0, _ => Rat.le_refl
  | m + 1, h => by have := upTo_mono (m := m) (fun i hi => h i (by omega)); have := h m (by omega); simp only [upTo]; grind

theorem upTo_term {g : Nat → Rat} : ∀ {m : Nat}, (∀ i, i < m → 0 ≤ g i) → ∀ i, i < m → g i ≤ upTo g m
  | 0, _, i, hi => by omega
  | m + 1, h, i, hi => by
    have low : ∀ i, i < m → 0 ≤ g i := fun i hi => h i (by omega)
    have := h m (by omega)
    simp only [upTo]
    by_cases e : i = m
    · subst e; have := upTo_nonneg low; grind
    · have := upTo_term low i (by omega); grind

theorem upTo_add (f g : Nat → Rat) : ∀ m, upTo (fun i => f i + g i) m = upTo f m + upTo g m
  | 0 => by simp [upTo]; grind
  | m + 1 => by simp only [upTo, upTo_add f g m]; grind

/-- The priced weight of a selection, row by row. -/
theorem size_tot (u : Nat → Rat) : ∀ l, tot (size k u) l = upTo (fun i => u i * tot (k.weight · i) l) k.m
  | [] => by
    simp only [tot]
    have : ∀ m, upTo (fun i => u i * 0) m = 0 := fun m => by
      induction m with
      | zero => rfl
      | succ m ih => simp only [upTo, ih]; grind
    rw [this]
  | j :: l => by
    simp only [tot, size_tot u l, size]
    rw [← upTo_add]; congr 1; funext i; grind

variable {k}

/-- What the rows, their prices and the order have to satisfy. -/
structure Priced (k : Knapsack I) (u : Nat → Rat) (δ : Rat) (items : List I) : Prop where
  profit : ∀ j ∈ items, 0 ≤ k.profit j
  weight : ∀ j ∈ items, ∀ i, i < k.m → 0 ≤ k.weight j i
  price : ∀ i, i < k.m → 0 ≤ u i
  least : ∀ i, i < k.m → δ ≤ u i * k.capacity i
  positive : 0 < δ
  sorted : items.Pairwise fun a b => k.profit b * size k u a ≤ k.profit a * size k u b

/-- The items up to the first one that does not fit earn `δ / Y` of the best selection. -/
theorem prefix_ratio [DecidableEq I] {u : Nat → Rat} {δ : Rat} {G R O : List I} {next : I} (h : Priced k u δ (G ++ next :: R))
    (cap : ∀ i, i < k.m → 0 ≤ k.capacity i) (fits : Fits k G) (full : ¬Fits k (G ++ [next])) (nd : O.Nodup) (sub : ∀ j ∈ O, j ∈ G ++ next :: R) (ok : Fits k O) :
    δ * tot k.profit O ≤ upTo (fun i => u i * k.capacity i) k.m * tot k.profit (G ++ [next]) := by
  -- The row that is too full.
  obtain ⟨i, hi, over⟩ : ∃ i, i < k.m ∧ k.capacity i < tot (k.weight · i) (G ++ [next]) := by
    apply Classical.byContradiction; intro no
    exact full (fun i hi => Rat.not_lt.mp (fun lt => no ⟨i, hi, lt⟩))
  have w0 : ∀ j ∈ G ++ next :: R, 0 ≤ size k u j := fun j hj =>
    upTo_nonneg (fun i hi => Rat.mul_nonneg (h.price i hi) (h.weight j hj i hi))
  have u0 : 0 < u i := by
    rcases Rat.le_iff_lt_or_eq.mp (h.price i hi) with lt | e
    · exact lt
    · have := h.least i hi; have := h.positive; rw [← e] at *; grind
  have heavy : 0 < k.weight next i := by
    have := fits i hi; rw [tot_append] at over; simp only [tot] at over; grind
  have s0 : 0 < size k u next := by
    have := upTo_term (g := fun i => u i * k.weight next i) (fun i hi => Rat.mul_nonneg (h.price i hi) (h.weight next (by simp) i hi)) i hi
    have := Rat.mul_pos u0 heavy
    simp only [size] at *; grind
  generalize hS : tot (size k u) (G ++ [next]) = S
  generalize hP : tot k.profit (G ++ [next]) = P
  generalize hY : upTo (fun i => u i * k.capacity i) k.m = Y
  have big : δ ≤ S := by
    rw [← hS, size_tot]
    have sum0 : ∀ i, i < k.m → 0 ≤ u i * tot (k.weight · i) (G ++ [next]) := fun i hi =>
      Rat.mul_nonneg (h.price i hi) (tot_nonneg (fun j hj => h.weight j (by grind) i hi))
    have := upTo_term sum0 i hi
    have := Rat.mul_le_mul_of_nonneg_left (Rat.le_of_lt over) (h.price i hi)
    have := h.least i hi
    grind
  have small : tot (size k u) O ≤ Y := by
    rw [← hY, size_tot]
    exact upTo_mono (fun i hi => Rat.mul_le_mul_of_nonneg_left (ok i hi) (h.price i hi))
  have δY : δ ≤ Y := by
    rw [← hY]
    have := upTo_term (g := fun i => u i * k.capacity i) (fun i hi => Rat.mul_nonneg (h.price i hi) (cap i hi)) i hi
    have := h.least i hi; grind
  -- The rate of the item that did not fit.
  generalize hρ : k.profit next / size k u next = ρ
  have rate : k.profit next = ρ * size k u next := by rw [← hρ]; grind
  have ρ0 : 0 ≤ ρ := by
    have := h.profit next (by simp)
    rw [← hρ, Rat.div_def]; exact Rat.mul_nonneg this (Rat.le_of_lt (Rat.inv_pos.mpr s0))
  have order := List.pairwise_append.mp h.sorted
  have good : ∀ j ∈ G ++ [next], 0 ≤ k.profit j - ρ * size k u j := by
    intro j hj
    rcases List.mem_append.mp hj with hj | hj
    · have := order.2.2 j hj next (by simp)
      have : ρ * size k u j * size k u next ≤ k.profit j * size k u next := by rw [rate] at this; grind
      have := Rat.le_of_mul_le_mul_right this s0; grind
    · have : j = next := by simpa using hj
      subst this; grind
  have bad : ∀ j ∈ R, k.profit j - ρ * size k u j ≤ 0 := by
    intro j hj
    have := (List.pairwise_cons.mp order.2.1).1 j hj
    have : k.profit j * size k u next ≤ ρ * size k u j * size k u next := by rw [rate] at this; grind
    have := Rat.le_of_mul_le_mul_right this s0; grind
  have best := tot_best (f := fun j => k.profit j - ρ * size k u j) (A := G ++ [next]) (R := R) nd (fun j hj => by have := sub j hj; grind) good bad
  have own := tot_nonneg good
  rw [tot_linear] at best own
  rw [tot_linear, hS, hP] at best
  rw [hS, hP] at own
  have δ0 := h.positive
  have a := Rat.mul_le_mul_of_nonneg_left small ρ0
  have opt : tot k.profit O ≤ ρ * Y + P - ρ * S := by grind
  have opt := Rat.mul_le_mul_of_nonneg_left opt (Rat.le_of_lt h.positive)
  have b := Rat.mul_nonneg (by grind : 0 ≤ Y - δ) own
  have c := Rat.mul_nonneg (Rat.mul_nonneg ρ0 (by grind : 0 ≤ Y)) (by grind : 0 ≤ S - δ)
  grind

/-! The method. -/

instance (l : List I) : Decidable (Fits k l) := inferInstanceAs (Decidable (∀ i, i < k.m → _))

/-- Takes items in order until the first one that does not fit. -/
def fill (k : Knapsack I) : List I → List I → List I × Option I
  | G, [] => (G, none)
  | G, j :: R => if Fits k (G ++ [j]) then fill k (G ++ [j]) R else (G, some j)

theorem fill_spec : ∀ (R G : List I), Fits k G →
    match fill k G R with
    | (A, none) => A = G ++ R ∧ Fits k A
    | (A, some j) => Fits k A ∧ ¬Fits k (A ++ [j]) ∧ ∃ B, G ++ R = A ++ j :: B
  | [], G, h => by simp [fill, h]
  | j :: R, G, h => by
    by_cases f : Fits k (G ++ [j])
    · have := fill_spec R (G ++ [j]) f
      simp only [fill, f, ite_true]; simpa using this
    · have e : fill k G (j :: R) = (G, some j) := by simp [fill, f]
      rw [e]; exact ⟨h, f, R, rfl⟩

/-- **The guarantee.** Take a selection that earns no less than the greedy one and than any single item, then any search that
only takes selections that fit and earn no less. It earns at least `δ / (2 Y)` of every selection that fits. -/
theorem search_ratio [DecidableEq I] {u : Nat → Rat} {δ : Rat} {items first : List I} (h : Priced k u δ items)
    (cap : ∀ i, i < k.m → 0 ≤ k.capacity i) (allowed : Fits k first ∧ first.Nodup ∧ ∀ j ∈ first, j ∈ items)
    (greedy : tot k.profit (fill k [] items).1 ≤ tot k.profit first) (single : ∀ j ∈ items, k.profit j ≤ tot k.profit first)
    {accept : List I → Bool} (sound : ∀ l, accept l = true → Fits k l ∧ l.Nodup ∧ ∀ j ∈ l, j ∈ items) (rows : 0 < k.m)
    (next : Nat → List I → List I) (n : Nat) :
    let found := SafeStart.improve (fun l => -tot k.profit l) accept first next n
    (Fits k found ∧ found.Nodup ∧ ∀ j ∈ found, j ∈ items) ∧
      ∀ O : List I, Fits k O → O.Nodup → (∀ j ∈ O, j ∈ items) →
        δ * tot k.profit O ≤ 2 * upTo (fun i => u i * k.capacity i) k.m * tot k.profit found := by
  intro found
  have key := SafeStart.improve_keeps (cost := fun l => -tot k.profit l) sound allowed next n
  refine ⟨key.1, fun O ok nd sub => ?_⟩
  have up : tot k.profit first ≤ tot k.profit found := by have := key.2; grind
  have δY : δ ≤ upTo (fun i => u i * k.capacity i) k.m := by
    have := upTo_term (g := fun i => u i * k.capacity i) (fun i hi => Rat.mul_nonneg (h.price i hi) (cap i hi)) 0 rows
    have := h.least 0 rows; grind
  have δ0 := h.positive
  generalize hY : upTo (fun i => u i * k.capacity i) k.m = Y at *
  have empty : Fits k ([] : List I) := fun i hi => by simpa [tot] using cap i hi
  have spec := fill_spec items [] empty
  generalize hf : fill k [] items = f at spec greedy
  obtain ⟨A, o⟩ := f
  cases o with
  | none =>
    simp only [List.nil_append] at spec
    obtain ⟨rfl, _⟩ := spec
    have all := tot_best (f := k.profit) (A := A) (R := []) nd (fun j hj => .inl (sub j hj)) h.profit (by simp)
    have O0 : 0 ≤ tot k.profit O := tot_nonneg (fun j hj => h.profit j (sub j hj))
    have a := Rat.mul_le_mul_of_nonneg_left (Rat.le_trans all (Rat.le_trans greedy up)) (Rat.le_of_lt δ0)
    have f0 : 0 ≤ tot k.profit found := by grind
    have b := Rat.mul_le_mul_of_nonneg_right δY f0
    have c := Rat.mul_nonneg (by grind : 0 ≤ Y) f0
    grind
  | some j =>
    simp only [List.nil_append] at spec greedy
    obtain ⟨fA, full, B, rfl⟩ := spec
    have r := prefix_ratio h cap fA full nd sub ok
    rw [hY, tot_append] at r
    have s := single j (by simp)
    have t : tot k.profit A + tot k.profit [j] ≤ 2 * tot k.profit found := by simp only [tot]; grind
    have := Rat.mul_le_mul_of_nonneg_left t (by grind : 0 ≤ Y)
    grind

end OptimizeProofs.KnapsackGreedy

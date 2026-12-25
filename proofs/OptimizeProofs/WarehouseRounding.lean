import OptimizeProofs.KnapsackGreedy

/-!
How far a plan of warehouses can be from the best one. Sites have a fixed cost and a capacity, demand may be split.

The relaxation pays the fixed cost of a site by the share of its capacity in use. `settle` moves demand, at no cost, until
every customer uses at most one site with room left. So at most as many sites as customers are partly full, and opening all
used sites costs at most one fixed cost per customer more than the best plan. If the customers need a share `1 / K` of a site
on average, that is a factor of `1 + K`. Without a condition no constant factor is likely, since set cover is a special case.
-/

namespace OptimizeProofs.WarehouseRounding

open KnapsackGreedy (tot tot_nonneg)

variable {S J : Type}

structure Sites (S J : Type) where
  sites : List S
  customers : List J
  fixed : S → Rat
  capacity : S → Rat
  demand : J → Rat
  unit : S → J → Rat

/-! Sums. -/

section
variable {I : Type}

theorem tot_congr {f g : I → Rat} : ∀ {l : List I}, (∀ a ∈ l, f a = g a) → tot f l = tot g l
  | [], _ => rfl
  | a :: l, h => by simp only [tot]; rw [h a (by simp), tot_congr (fun b hb => h b (by simp [hb]))]

theorem tot_mono {f g : I → Rat} : ∀ {l : List I}, (∀ a ∈ l, f a ≤ g a) → tot f l ≤ tot g l
  | [], _ => Rat.le_refl
  | a :: l, h => by
    have := h a (by simp); have := tot_mono (l := l) (fun b hb => h b (by simp [hb])); simp only [tot]; grind

theorem tot_add (f g : I → Rat) : ∀ l, tot (fun a => f a + g a) l = tot f l + tot g l
  | [] => by simp [tot]; grind
  | a :: l => by simp only [tot, tot_add f g l]; grind

theorem tot_mul (f : I → Rat) (r : Rat) : ∀ l, tot (fun a => r * f a) l = r * tot f l
  | [] => by simp [tot]
  | a :: l => by simp only [tot, tot_mul f r l]; grind

theorem tot_const (r : Rat) : ∀ l : List I, tot (fun _ => r) l = l.length * r
  | [] => by simp [tot]
  | a :: l => by simp only [tot, tot_const r l, List.length_cons]; push_cast; grind

theorem tot_swap {A B : Type} (f : A → B → Rat) (l : List B) : ∀ k : List A, tot (fun a => tot (f a) l) k = tot (fun b => tot (fun a => f a b) k) l
  | [] => by simp only [tot]; rw [tot_const]; grind
  | a :: k => by simp only [tot, tot_swap f l k]; rw [← tot_add]

theorem tot_term {f : I → Rat} : ∀ {l : List I}, (∀ a ∈ l, 0 ≤ f a) → ∀ a ∈ l, f a ≤ tot f l
  | [], _, a, ha => by simp at ha
  | b :: l, h, a, ha => by
    have r : ∀ a ∈ l, 0 ≤ f a := fun a ha => h a (by simp [ha])
    have := h b (by simp); have := tot_nonneg r
    simp only [tot]
    rcases List.mem_cons.mp ha with rfl | ha
    · grind
    · have := tot_term r a ha; grind

theorem tot_one {f g : I → Rat} {a : I} : ∀ {l : List I}, l.Nodup → a ∈ l → (∀ b ∈ l, b ≠ a → g b = f b) → tot g l = tot f l + (g a - f a)
  | [], _, h, _ => by simp at h
  | b :: l, nd, h, same => by
    have ⟨out, nd⟩ := List.nodup_cons.mp nd
    simp only [tot]
    by_cases e : a = b
    · subst e
      rw [tot_congr (f := g) (g := f) (fun b hb => same b (by simp [hb]) (fun e => out (e ▸ hb)))]; grind
    · have h : a ∈ l := by simpa [e] using h
      rw [tot_one nd h (fun b hb => same b (by simp [hb])), same b (by simp) (fun x => e x.symm)]; grind

theorem tot_two [DecidableEq I] {f g : I → Rat} {a c : I} {l : List I} (nd : l.Nodup) (ha : a ∈ l) (hc : c ∈ l) (ne : a ≠ c)
    (same : ∀ b ∈ l, b ≠ a → b ≠ c → g b = f b) : tot g l = tot f l + (g a - f a) + (g c - f c) := by
  have one := tot_one (f := f) (g := fun b => if b = a then g a else f b) nd ha (fun b _ h => by simp [h])
  have two := tot_one (f := fun b => if b = a then g a else f b) (g := g) nd hc (fun b hb h => by
    by_cases e : b = a
    · simp [e]
    · simp [e, same b hb e h])
  have : c ≠ a := fun e => ne e.symm
  simp only [this, ite_true, ite_false] at one two
  rw [two, one]

def count (f : I → Nat) : List I → Nat
  | [] => 0
  | a :: l => f a + count f l

theorem count_le {f g : I → Nat} : ∀ {l : List I}, (∀ a ∈ l, f a ≤ g a) → count f l ≤ count g l
  | [], _ => Nat.le_refl _
  | a :: l, h => by
    have := h a (by simp); have := count_le (l := l) (fun b hb => h b (by simp [hb])); simp only [count]; omega

theorem count_lt {f g : I → Nat} {a : I} (lt : f a < g a) : ∀ {l : List I}, a ∈ l → (∀ a ∈ l, f a ≤ g a) → count f l < count g l
  | [], h, _ => by simp at h
  | b :: l, h, le => by
    have r : ∀ a ∈ l, f a ≤ g a := fun a ha => le a (by simp [ha])
    simp only [count]
    rcases List.mem_cons.mp h with rfl | h
    · have := count_le r; omega
    · have := le b (by simp); have := count_lt lt h r; omega

/-- Different things with different partners in `k` are no more than `k`. -/
theorem partners {A : Type} [DecidableEq A] {g : I → A} : ∀ {l : List I} {k : List A}, l.Nodup → (∀ a ∈ l, g a ∈ k) →
    (∀ a ∈ l, ∀ b ∈ l, g a = g b → a = b) → l.length ≤ k.length
  | [], _, _, _, _ => by simp
  | a :: l, k, nd, sub, inj => by
    have ⟨out, nd⟩ := List.nodup_cons.mp nd
    have ga := sub a (by simp)
    have := partners (g := g) (l := l) (k := k.erase (g a)) nd (fun b hb => by
      have ne : g b ≠ g a := fun e => out (inj b (by simp [hb]) a (by simp) e ▸ hb)
      exact (List.mem_erase_of_ne ne).mpr (sub b (by simp [hb]))) (fun b hb c hc => inj b (by simp [hb]) c (by simp [hc]))
    have := List.length_erase_of_mem ga
    have := List.length_pos_of_mem ga
    simp only [List.length_cons]; omega
end

variable (p : Sites S J)

def load (y : S → J → Rat) (i : S) : Rat := tot (y i) p.customers

/-- Fixed cost per unit of capacity. -/
def rent (i : S) : Rat := p.fixed i / p.capacity i

def shipping (y : S → J → Rat) : Rat := tot (fun i => tot (fun j => p.unit i j * y i j) p.customers) p.sites

/-- The cost of the relaxation. -/
def relaxed (y : S → J → Rat) : Rat := tot (fun i => tot (fun j => (p.unit i j + rent p i) * y i j) p.customers) p.sites

structure Flow (y : S → J → Rat) : Prop where
  nonneg : ∀ i ∈ p.sites, ∀ j ∈ p.customers, 0 ≤ y i j
  served : ∀ j ∈ p.customers, tot (fun i => y i j) p.sites = p.demand j
  room : ∀ i ∈ p.sites, load p y i ≤ p.capacity i

/-- A plan opens sites and ships from open sites only. -/
def Allowed (P : (S → Bool) × (S → J → Rat)) : Prop :=
  Flow p P.2 ∧ ∀ i ∈ p.sites, P.1 i = false → load p P.2 i = 0

def cost (P : (S → Bool) × (S → J → Rat)) : Rat := shipping p P.2 + tot (fun i => if P.1 i then p.fixed i else 0) p.sites

structure Valid : Prop where
  distinct : p.sites.Nodup ∧ p.customers.Nodup
  fixed : ∀ i ∈ p.sites, 0 ≤ p.fixed i
  capacity : ∀ i ∈ p.sites, 0 < p.capacity i

variable {p}

theorem relaxed_split (y : S → J → Rat) : relaxed p y = shipping p y + tot (fun i => rent p i * load p y i) p.sites := by
  unfold relaxed shipping
  rw [← tot_add]
  refine tot_congr (fun i _ => ?_)
  unfold load
  rw [← tot_mul, ← tot_add]
  exact tot_congr (fun j _ => by grind)

theorem rent_full {i : S} (h : 0 < p.capacity i) : rent p i * p.capacity i = p.fixed i := by unfold rent; grind

theorem rent_nonneg (v : Valid p) {i : S} (h : i ∈ p.sites) : 0 ≤ rent p i := by
  unfold rent; rw [Rat.div_def]
  exact Rat.mul_nonneg (v.fixed i h) (Rat.le_of_lt (Rat.inv_pos.mpr (v.capacity i h)))

/-- No plan is cheaper than its relaxation. -/
theorem lower (v : Valid p) {P : (S → Bool) × (S → J → Rat)} (h : Allowed p P) : relaxed p P.2 ≤ cost p P := by
  rw [relaxed_split]; unfold cost
  refine Rat.add_le_add_left.mpr (tot_mono (fun i hi => ?_))
  cases o : P.1 i with
  | false => rw [h.2 i hi o]; simp
  | true =>
    have := Rat.mul_le_mul_of_nonneg_left (h.1.room i hi) (rent_nonneg v hi)
    rw [rent_full (v.capacity i hi)] at this; simpa using this

/-! Moving demand of one customer between two sites with room. -/

def shift [DecidableEq S] [DecidableEq J] (y : S → J → Rat) (i k : S) (j : J) (t : Rat) : S → J → Rat :=
  fun a b => if b = j then (if a = i then y a b - t else if a = k then y a b + t else y a b) else y a b

/-- Every customer uses at most one site with room left. -/
def Settled (p : Sites S J) (y : S → J → Rat) : Prop :=
  ∀ j ∈ p.customers, ∀ i ∈ p.sites, ∀ k ∈ p.sites, 0 < y i j → 0 < y k j →
    load p y i < p.capacity i → load p y k < p.capacity k → i = k

variable [DecidableEq S] [DecidableEq J]

section
variable {y : S → J → Rat} {i k : S} {j : J} {t : Rat}

theorem shift_row (w : S → J → Rat) (nd : p.customers.Nodup) (hj : j ∈ p.customers) (a : S) :
    tot (fun b => w a b * shift y i k j t a b) p.customers =
      tot (fun b => w a b * y a b) p.customers + w a j * (if a = i then -t else if a = k then t else 0) := by
  rw [tot_one (f := fun b => w a b * y a b) nd hj (fun b _ h => by simp [shift, h])]
  simp only [shift, ite_true]; grind

theorem shift_load (nd : p.customers.Nodup) (hj : j ∈ p.customers) (a : S) :
    load p (shift y i k j t) a = load p y a + (if a = i then -t else if a = k then t else 0) := by
  have := shift_row (y := y) (i := i) (k := k) (t := t) (p := p) (fun _ _ => 1) nd hj a
  simpa [load, Rat.one_mul] using this

theorem shift_flow (v : Valid p) (f : Flow p y) (hi : i ∈ p.sites) (hk : k ∈ p.sites) (hj : j ∈ p.customers) (ne : i ≠ k)
    (t0 : 0 ≤ t) (have_ : t ≤ y i j) (fits : load p y k + t ≤ p.capacity k) : Flow p (shift y i k j t) := by
  refine ⟨fun a ha b hb => ?_, fun b hb => ?_, fun a ha => ?_⟩
  · have := f.nonneg a ha b hb
    simp only [shift]; grind
  · by_cases e : b = j
    · subst e
      rw [tot_two (f := fun a => y a b) v.distinct.1 hi hk ne (fun a _ h1 h2 => by simp [shift, h1, h2]), f.served b hb]
      have : k ≠ i := fun e => ne e.symm
      simp only [shift, ite_true, this, ite_false]; grind
    · rw [← f.served b hb]; exact tot_congr (fun a _ => by simp [shift, e])
  · rw [shift_load v.distinct.2 hj]
    have := f.room a ha
    grind

theorem shift_cost (v : Valid p) (hi : i ∈ p.sites) (hk : k ∈ p.sites) (hj : j ∈ p.customers) (ne : i ≠ k) :
    relaxed p (shift y i k j t) = relaxed p y + t * ((p.unit k j + rent p k) - (p.unit i j + rent p i)) := by
  have row := shift_row (y := y) (i := i) (k := k) (t := t) (p := p) (fun a b => p.unit a b + rent p a) v.distinct.2 hj
  unfold relaxed
  rw [tot_two (f := fun a => tot (fun b => (p.unit a b + rent p a) * y a b) p.customers) v.distinct.1 hi hk ne
    (fun a _ h1 h2 => by rw [row a]; simp [h1, h2]; grind)]
  have : k ≠ i := fun e => ne e.symm
  rw [row i, row k]; simp only [ite_true, this, ite_false]; grind
end

/-- Arcs in use and room left, which every move makes less. -/
def size (p : Sites S J) (y : S → J → Rat) : Nat :=
  count (fun i => count (fun j => if 0 < y i j then 1 else 0) p.customers + if load p y i < p.capacity i then 1 else 0) p.sites

/-- **Settling.** Every cheapest flow can be changed at no cost, by at most `size` moves, until every customer uses at most one
site with room left. -/
theorem settle (v : Valid p) : ∀ (n : Nat) (y : S → J → Rat), size p y ≤ n → Flow p y → (∀ z, Flow p z → relaxed p y ≤ relaxed p z) →
    ∃ z, Flow p z ∧ relaxed p z = relaxed p y ∧ Settled p z := by
  intro n
  induction n with
  | zero =>
    intro y small f _
    refine ⟨y, f, rfl, fun j _ i hi _ _ _ _ open' _ => ?_⟩
    have : 0 < size p y := by
      have := count_lt (f := fun _ => 0) (g := fun i => count (fun j => if 0 < y i j then 1 else 0) p.customers + if load p y i < p.capacity i then 1 else 0)
        (a := i) (by simp [open']) hi (fun _ _ => Nat.zero_le _)
      unfold size; omega
    omega
  | succ n ih =>
    intro y small f best
    by_cases done : Settled p y
    · exact ⟨y, f, rfl, done⟩
    · simp only [Settled, Classical.not_forall] at done
      obtain ⟨j, hj, i, hi, k, hk, yi, yk, li, lk, ne⟩ := done
      have ne' : k ≠ i := fun e => ne e.symm
      -- Both directions are free, because neither can be a gain.
      have free : (p.unit k j + rent p k) - (p.unit i j + rent p i) = 0 := by
        have way : ∀ a b, a ∈ p.sites → b ∈ p.sites → a ≠ b → 0 < y a j → load p y b < p.capacity b →
            0 ≤ (p.unit b j + rent p b) - (p.unit a j + rent p a) := by
          intro a b ha hb ne ya lb
          obtain ⟨t, t0, t1, t2⟩ : ∃ t : Rat, 0 < t ∧ t ≤ y a j ∧ load p y b + t ≤ p.capacity b := by
            by_cases c : y a j ≤ p.capacity b - load p y b
            · exact ⟨y a j, ya, Rat.le_refl, by grind⟩
            · exact ⟨p.capacity b - load p y b, by grind, by grind, by grind⟩
          have := best _ (shift_flow v f ha hb hj ne (Rat.le_of_lt t0) t1 t2)
          rw [shift_cost v ha hb hj ne] at this
          refine Rat.le_of_mul_le_mul_left (c := t) ?_ t0
          grind
        have := way i k hi hk ne yi lk
        have := way k i hk hi ne' yk li
        grind
      obtain ⟨t, t0, t1, t2, full⟩ : ∃ t : Rat, 0 < t ∧ t ≤ y i j ∧ load p y k + t ≤ p.capacity k ∧ (t = y i j ∨ load p y k + t = p.capacity k) := by
        by_cases c : y i j ≤ p.capacity k - load p y k
        · exact ⟨y i j, yi, Rat.le_refl, by grind, .inl rfl⟩
        · exact ⟨p.capacity k - load p y k, by grind, by grind, by grind, .inr (by grind)⟩
      have f' := shift_flow v f hi hk hj ne (Rat.le_of_lt t0) t1 t2
      have c' : relaxed p (shift y i k j t) = relaxed p y := by rw [shift_cost v hi hk hj ne, free]; grind
      have l' := shift_load (y := y) (i := i) (k := k) (t := t) (p := p) v.distinct.2 hj
      have arcs : ∀ a, ∀ b ∈ p.customers, (if 0 < shift y i k j t a b then 1 else 0) ≤ (if 0 < y a b then 1 else 0) := by
        intro a b _
        simp only [shift]; grind
      have flags : ∀ a, (if load p (shift y i k j t) a < p.capacity a then 1 else 0) ≤ (if load p y a < p.capacity a then 1 else 0) := by
        intro a
        rw [l' a]; grind
      have less : size p (shift y i k j t) < size p y := by
        rcases full with e | e
        · refine count_lt (a := i) ?_ hi (fun a _ => Nat.add_le_add (count_le (arcs a)) (flags a))
          have := count_lt (f := fun b => if 0 < shift y i k j t i b then 1 else 0) (g := fun b => if 0 < y i b then 1 else 0) (a := j)
            (by simp only [shift]; grind) hj (arcs i)
          have := flags i
          omega
        · refine count_lt (a := k) ?_ hk (fun a _ => Nat.add_le_add (count_le (arcs a)) (flags a))
          have := count_le (arcs k)
          have : (if load p (shift y i k j t) k < p.capacity k then 1 else 0) < (if load p y k < p.capacity k then 1 else 0) := by
            rw [l' k]; grind
          omega
      obtain ⟨z, fz, cz, sz⟩ := ih _ (by omega) f' (fun z hz => by rw [c']; exact best z hz)
      exact ⟨z, fz, by rw [cz, c'], sz⟩

/-- Opens exactly the sites in use. -/
def openUsed (p : Sites S J) (y : S → J → Rat) : (S → Bool) × (S → J → Rat) := (fun i => decide (0 < load p y i), y)

omit [DecidableEq S] [DecidableEq J] in
theorem load_nonneg {y : S → J → Rat} (f : Flow p y) {i : S} (hi : i ∈ p.sites) : 0 ≤ load p y i := tot_nonneg (f.nonneg i hi)

omit [DecidableEq S] [DecidableEq J] in
theorem open_allowed {y : S → J → Rat} (f : Flow p y) : Allowed p (openUsed p y) := by
  refine ⟨f, fun i hi h => ?_⟩
  have := load_nonneg f hi
  simp only [openUsed, decide_eq_false_iff_not] at h ⊢; grind

omit [DecidableEq S] in
/-- Rounding a settled flow costs at most one fixed cost per customer. -/
theorem rounding (v : Valid p) {y : S → J → Rat} (f : Flow p y) (s : Settled p y) {F : Rat} (F0 : 0 ≤ F) (most : ∀ i ∈ p.sites, p.fixed i ≤ F) :
    cost p (openUsed p y) ≤ relaxed p y + p.customers.length * F := by
  let part := fun i => decide (0 < load p y i ∧ load p y i < p.capacity i)
  have each : ∀ i ∈ p.sites, (if (openUsed p y).1 i then p.fixed i else 0) ≤ rent p i * load p y i + (if part i then F else 0) := by
    intro i hi
    have l0 := load_nonneg f hi
    have r0 := Rat.mul_nonneg (rent_nonneg v hi) l0
    have := most i hi
    by_cases u : 0 < load p y i
    · by_cases w : load p y i < p.capacity i
      · simp only [openUsed, part, u, w]; simp; grind
      · have e : load p y i = p.capacity i := by have := f.room i hi; grind
        have := rent_full (v.capacity i hi)
        simp only [openUsed, part, u, w]; simp; rw [e, this]; grind
    · simp only [openUsed, part, u]; simp; grind
  have sum := tot_mono each
  rw [tot_add] at sum
  have number : tot (fun i => if part i then F else 0) p.sites = (p.sites.filter part).length * F := by
    generalize p.sites = l
    induction l with
    | nil => simp [tot]
    | cons a l ih =>
      simp only [tot, ih, List.filter_cons]
      cases part a <;> simp <;> grind
  -- Every partly full site has a customer of its own.
  have own : ∀ i ∈ p.sites.filter part, ∃ j, j ∈ p.customers ∧ 0 < y i j := by
    intro i h
    have u : 0 < load p y i := (of_decide_eq_true (List.mem_filter.mp h).2).1
    apply Classical.byContradiction; intro no
    have : load p y i ≤ 0 := KnapsackGreedy.tot_nonpos (fun j hj => Rat.not_lt.mp (fun lt => no ⟨j, hj, lt⟩))
    grind
  have few : (p.sites.filter part).length ≤ p.customers.length := by
    by_cases c : p.sites.filter part = []
    · simp [c]
    · obtain ⟨a, ha⟩ := List.exists_mem_of_ne_nil _ c
      have : Nonempty J := ⟨(own a ha).choose⟩
      let g := fun i => Classical.epsilon (fun j => j ∈ p.customers ∧ 0 < y i j)
      have spec : ∀ i ∈ p.sites.filter part, g i ∈ p.customers ∧ 0 < y i (g i) := fun i h => Classical.epsilon_spec (own i h)
      refine partners (g := g) (v.distinct.1.filter _) (fun a ha => (spec a ha).1) (fun a ha b hb e => ?_)
      have ⟨ja, ya⟩ := spec a ha
      have ⟨_, yb⟩ := spec b hb
      have ⟨sa, ta⟩ := List.mem_filter.mp ha
      have ⟨sb, tb⟩ := List.mem_filter.mp hb
      rw [← e] at yb
      exact s _ ja a sa b sb ya yb (of_decide_eq_true ta).2 (of_decide_eq_true tb).2
  have few : ((p.sites.filter part).length : Rat) ≤ p.customers.length := by exact_mod_cast few
  have few := Rat.mul_le_mul_of_nonneg_right few F0
  rw [relaxed_split]
  unfold cost
  have : shipping p (openUsed p y).2 = shipping p y := rfl
  grind

omit [DecidableEq S] in
/-- **The guarantee.** Open the used sites of a settled cheapest flow, then use any search that only takes plans that are
allowed and no dearer. The result costs at most one fixed cost per customer more than any plan. -/
theorem search_gap (v : Valid p) {y : S → J → Rat} (f : Flow p y) (best : ∀ z, Flow p z → relaxed p y ≤ relaxed p z) (s : Settled p y)
    {F : Rat} (F0 : 0 ≤ F) (most : ∀ i ∈ p.sites, p.fixed i ≤ F) {accept : (S → Bool) × (S → J → Rat) → Bool}
    (sound : ∀ P, accept P = true → Allowed p P) (next : Nat → (S → Bool) × (S → J → Rat) → (S → Bool) × (S → J → Rat)) (n : Nat) :
    let found := SafeStart.improve (cost p) accept (openUsed p y) next n
    Allowed p found ∧ ∀ P, Allowed p P → cost p found ≤ cost p P + p.customers.length * F := by
  intro found
  have key := SafeStart.improve_keeps (cost := cost p) sound (open_allowed f) next n
  refine ⟨key.1, fun P hP => ?_⟩
  have := key.2; have := rounding v f s F0 most; have := best _ hP.1; have := lower v hP
  grind

omit [DecidableEq S] [DecidableEq J] in
/-- Every plan pays the least rent for the whole demand, if shipping costs nothing less than nothing. -/
theorem demand_bound (v : Valid p) (unit : ∀ i ∈ p.sites, ∀ j ∈ p.customers, 0 ≤ p.unit i j) {ρ : Rat} (cheap : ∀ i ∈ p.sites, ρ ≤ rent p i)
    {P : (S → Bool) × (S → J → Rat)} (h : Allowed p P) : ρ * tot p.demand p.customers ≤ cost p P := by
  have a := lower v h
  rw [relaxed_split] at a
  have b : 0 ≤ shipping p P.2 := tot_nonneg (fun i hi => tot_nonneg (fun j hj => Rat.mul_nonneg (unit i hi j hj) (h.1.nonneg i hi j hj)))
  have c : tot (fun i => ρ * load p P.2 i) p.sites ≤ tot (fun i => rent p i * load p P.2 i) p.sites :=
    tot_mono (fun i hi => Rat.mul_le_mul_of_nonneg_right (cheap i hi) (load_nonneg h.1 hi))
  have d : tot (load p P.2) p.sites = tot p.demand p.customers := by
    unfold load; rw [tot_swap]; exact tot_congr (fun j hj => h.1.served j hj)
  rw [tot_mul, d] at c
  grind

omit [DecidableEq S] in
/-- **When it is a constant factor.** If one fixed cost per customer is at most `K` times the least rent for the demand, the
result costs at most `1 + K` times any plan. With equal sites `1 / K` is the mean demand as a share of the capacity. -/
theorem search_ratio (v : Valid p) (unit : ∀ i ∈ p.sites, ∀ j ∈ p.customers, 0 ≤ p.unit i j) {y : S → J → Rat} (f : Flow p y)
    (best : ∀ z, Flow p z → relaxed p y ≤ relaxed p z) (s : Settled p y) {F ρ K : Rat} (F0 : 0 ≤ F) (K0 : 0 ≤ K)
    (most : ∀ i ∈ p.sites, p.fixed i ≤ F) (cheap : ∀ i ∈ p.sites, ρ ≤ rent p i)
    (large : p.customers.length * F ≤ K * (ρ * tot p.demand p.customers)) {accept : (S → Bool) × (S → J → Rat) → Bool}
    (sound : ∀ P, accept P = true → Allowed p P) (next : Nat → (S → Bool) × (S → J → Rat) → (S → Bool) × (S → J → Rat)) (n : Nat) :
    ∀ P, Allowed p P → cost p (SafeStart.improve (cost p) accept (openUsed p y) next n) ≤ (1 + K) * cost p P := by
  intro P hP
  have := (search_gap v f best s F0 most sound next n).2 P hP
  have := Rat.mul_le_mul_of_nonneg_left (demand_bound v unit cheap hP) K0
  grind

end OptimizeProofs.WarehouseRounding

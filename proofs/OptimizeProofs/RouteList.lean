import OptimizeProofs.RoutePricing

/-!
The list of all routes that a better plan can have, and the search among them.

It follows `Pricing.listed` and `pool_bound` in `tools/tracks/check/listing.py`. A plan that costs less
than `upper` can be taken with the shortest order of every route. Each of its routes has a reduced cost
within the gap, so the list has a route with the same customers that is no longer. Prices with stronger
cuts, and splits on pairs of customers, then bound all plans that use listed routes only.

A partial route is dropped for one with the same last customer and the same customers that is shorter, or
as long and no worse in its reduced cost and open triples. Length alone is not enough: with a price for a
branch, orders of the same length can differ in reduced cost.

`proof_bound` covers whole evidence: trees of splits whose leaves have prices, or prices and a list.
Decoding, distances from coordinates and the data structures of the Python program are not covered.
-/

namespace OptimizeProofs.RouteList

open RouteBound RoutePricing

set_option autoImplicit false

theorem both_nonneg (l : List Subset) (s t : List Bool) : 0 ≤ both l s t := by
  induction l generalizing s t with
  | nil => simp [both]
  | cons c l ih => have := ih s.tail t.tail; have := fee_nonneg c (s.headD false && t.headD false); simp only [both]; omega

/-- Lengths as a pricing problem without prices. -/
def plain (dist : Nat → Nat → Int) (back : Nat → Int) : Prices := ⟨[], 0, fun _ => 0, back, dist, fun _ => 0, fun _ _ => false, []⟩

theorem charged_none (x : List Nat) : charged [] x = 0 := by
  induction x with
  | nil => rfl
  | cons v x ih => simp only [charged, owed, ih]; rfl

theorem plain_tour (dist : Nat → Nat → Int) (back : Nat → Int) (r : Route) : (plain dist back).closed r.reverse = tour dist back r := by
  cases r with
  | nil => rfl
  | cons k r =>
    have rest : ∀ (r : Route) (i : Nat), (plain dist back).rest i r = way dist back i r := by
      intro r
      induction r with
      | nil => intro i; rfl
      | cons k r ih => intro i; simp only [Prices.rest, way, ih]; simp [plain]
    rw [List.reverse_cons, Prices.walk_rest, rest]
    simp only [plain, charged_none, Prices.walk, tour]; omega

section Listing

variable (p q : Prices)

/-- Reduced cost of a partial route with its charges. -/
def spent (x : List Nat) : Int := p.walk x + charged p.subsets x

/-- No worse in reduced cost, whatever follows. -/
def Ahead (a b : List Nat) : Prop := spent p a + only p.subsets (opens p.subsets a) (opens p.subsets b) ≤ spent p b

def sameSet (a b : List Nat) : Bool := a.all (fun v => b.contains v) && b.all fun v => a.contains v

/-- The first partial route replaces the second one. -/
def shorter (a b : List Nat) : Bool :=
  a.head? == b.head? && sameSet a b && (decide (q.walk a < q.walk b) ||
    decide (q.walk a = q.walk b) && decide (spent p a + only p.subsets (opens p.subsets a) (opens p.subsets b) ≤ spent p b))

/-- Sharper bound for the way home: ends are partial routes of the first program. -/
def homeward (home : Nat → Nat → Int) (labels : List Label) (r j : Nat) : Int :=
  max (home r j) (((labels.filter fun l => l.last != j && decide (l.load ≤ r)).map fun l => p.edge j l.last + l.cost).foldl min (p.out j))

def onward (home : Nat → Nat → Int) (gap : Int) (x : List Nat) : List (List Nat) :=
  (p.customers.filter fun k => !x.contains k && decide (p.weight (k :: x) ≤ p.capacity)
    && decide (spent p (k :: x) + home (p.capacity - p.weight (k :: x)) k ≤ gap)).map (· :: x)

def paths (home : Nat → Nat → Int) (gap : Int) (middle : Nat) : List (List Nat) :=
  (Sweep.run p.weight (shorter p q) q.walk (onward p home gap) middle (onward p home gap []) (p.capacity + 1)).1

/-- All routes that the program lists, from partial routes and from pairs of them. -/
def joins (gap : Int) (middle : Nat) (kept : List (List Nat)) : List Route :=
  let small := kept.filter fun x => decide (p.weight x ≤ middle)
  kept.filter (fun x => decide (p.closed x ≤ gap)) ++
    (kept.filter fun x => decide (middle < p.weight x)).flatMap fun a => small.filterMap fun b =>
      if (a.all fun v => !b.contains v) = true ∧ p.weight a + p.weight b ≤ p.capacity ∧ p.closed (b.reverse ++ a) ≤ gap then
        some (b.reverse ++ a) else none

def candidates (gap : Int) : List Route :=
  let rows := p.rows p.capacity
  let home := fun r j => ((rows.getD r []).get j).best
  let labels := p.sweep home gap p.capacity
  let middle := p.capacity / 2
  joins p gap middle (paths p q (homeward p home labels) gap middle)

structure Short (a b : List Nat) : Prop where
  head : a.head? = b.head?
  perm : a.Perm b
  less : q.walk a < q.walk b ∨ q.walk a = q.walk b ∧ Ahead p a b

variable {p q}

theorem short_of {a b : List Nat} (ha : a.Nodup) (hb : b.Nodup) (h : shorter p q a b = true) : Short p q a b := by
  simp only [shorter, sameSet, Bool.and_eq_true, Bool.or_eq_true, decide_eq_true_eq, beq_iff_eq, List.all_eq_true,
    List.contains_iff_mem] at h
  exact ⟨h.1.1, (List.perm_ext_iff_of_nodup ha hb).mpr fun v => ⟨h.1.2.1 v, h.1.2.2 v⟩, h.2⟩

theorem shorter_self (a : List Nat) : shorter p q a a = true := by
  simp [shorter, sameSet, only_self]

theorem Ahead.trans {a b c : List Nat} (h₁ : Ahead p a b) (h₂ : Ahead p b c) : Ahead p a c := by
  have := only_trans p.subsets (opens p.subsets a) (opens p.subsets b) (opens p.subsets c)
  unfold Ahead at *; omega

theorem walk_cons {a b : List Nat} (h : a.head? = b.head?) (k : Nat) : p.walk (k :: a) - p.walk a = p.walk (k :: b) - p.walk b := by
  cases a <;> cases b <;> simp at h
  · simp [Prices.walk]
  · subst h; simp only [Prices.walk]; omega

theorem Ahead.cons {a b : List Nat} (head : a.head? = b.head?) (h : Ahead p a b) (k : Nat) : Ahead p (k :: a) (k :: b) := by
  have := walk_cons (p := p) head k
  have := only_next p.subsets (opens p.subsets a) (opens p.subsets b) k
  rw [next_opens, next_opens] at this
  unfold Ahead spent at *; simp only [charged]; omega

theorem Short.trans {a b c : List Nat} (h₁ : Short p q a b) (h₂ : Short p q b c) : Short p q a c := by
  refine ⟨h₁.head.trans h₂.head, h₁.perm.trans h₂.perm, ?_⟩
  rcases h₁.less with h | ⟨h, g⟩ <;> rcases h₂.less with h' | ⟨h', g'⟩
  · left; omega
  · left; omega
  · left; omega
  · right; exact ⟨by omega, g.trans g'⟩

theorem Short.cons {a b : List Nat} (h : Short p q a b) (k : Nat) : Short p q (k :: a) (k :: b) := by
  have := walk_cons (p := q) h.head k
  refine ⟨rfl, h.perm.cons k, ?_⟩
  rcases h.less with l | ⟨l, g⟩
  · left; omega
  · right; exact ⟨by omega, g.cons h.head k⟩

theorem Short.append {a b : List Nat} (h : Short p q a b) (r : List Nat) : Short p q (r ++ a) (r ++ b) := by
  induction r with
  | nil => exact h
  | cons k r ih => exact ih.cons k

theorem closed_spent (j : Nat) (x : List Nat) : p.closed (j :: x) = spent p (j :: x) + p.out j := by
  simp only [Prices.closed, spent]; omega

theorem closed_reverse (sym : ∀ a b, p.edge a b = p.edge b a) (x : List Nat)
    (inner : ∀ v ∈ x, ∀ c ∈ p.subsets, c.set v = true → c.memory v = true) : p.closed x.reverse = p.closed x := by
  match x with
  | [] => rfl
  | [_] => rfl
  | j :: i :: x =>
    have a := p.joined_closed sym [] i x j (by intro v hv; exact inner v (by simp at hv; simp [hv]))
    have b := p.joined_closed sym x j [] i (by intro v hv; exact inner v (List.mem_cons_of_mem _ hv))
    rw [p.joined_comm sym] at b
    simp only [List.reverse_nil, List.nil_append] at a
    rw [← a, b]; simp

/-- The shortest order of its customers, within the gap. -/
structure Good (p q : Prices) (gap : Int) (x : List Nat) : Prop where
  shortest : ∀ y : List Nat, y.Perm x → q.closed x ≤ q.closed y
  within : p.closed x ≤ gap

theorem Good.replace {gap : Int} {a b : List Nat} (plain : q.subsets = []) (h : Short p q a b) (r : List Nat)
    (g : Good p q gap (r ++ b)) : Good p q gap (r ++ a) ∧ q.closed (r ++ a) = q.closed (r ++ b) := by
  have s := h.append r
  have free : ∀ x, charged q.subsets x = 0 := by rw [plain]; exact charged_none
  have ends : ∀ x y : List Nat, x.head? = y.head? → ∀ p : Prices, p.closed x - spent p x = p.closed y - spent p y := by
    intro x y h p
    cases x <;> cases y <;> simp at h
    · rfl
    · subst h; rw [closed_spent, closed_spent]; omega
  have eq := ends _ _ s.head q
  have ep := ends _ _ s.head p
  have low := g.shortest _ s.perm
  simp only [spent, free] at eq
  rcases s.less with l | ⟨l, ahead⟩
  · omega
  · have := only_nonneg p.subsets (opens p.subsets (r ++ a)) (opens p.subsets (r ++ b))
    have := g.within
    unfold Ahead at ahead
    exact ⟨⟨fun y hy => by have := g.shortest y (hy.trans s.perm); omega, by omega⟩, by omega⟩

theorem Good.reverse {gap : Int} {x : List Nat} (sym : ∀ a b, p.edge a b = p.edge b a) (symq : ∀ a b, q.edge a b = q.edge b a)
    (plain : q.subsets = []) (inner : ∀ v ∈ x, ∀ c ∈ p.subsets, c.set v = true → c.memory v = true)
    (g : Good p q gap x) : Good p q gap x.reverse := by
  have e := closed_reverse symq x (by rw [plain]; intro v _ c hc; simp at hc)
  exact ⟨fun y hy => by rw [e]; exact g.shortest y (hy.trans x.reverse_perm), by rw [closed_reverse sym x inner]; exact g.within⟩

theorem foldl_min_le (l : List Int) (a : Int) : l.foldl min a ≤ a ∧ ∀ v ∈ l, l.foldl min a ≤ v := Prices.foldl_min l a

/-- A partial route of a route within the gap is not pruned. -/
theorem home_within {home : Nat → Nat → Int} {gap : Int} {labels : List Label}
    (sym : ∀ a b, p.edge a b = p.edge b a) (inner : ∀ v ∈ p.customers, ∀ c ∈ p.subsets, c.set v = true → c.memory v = true)
    (t : p.Table home gap p.capacity labels)
    (below : ∀ j ∈ p.customers, ∀ t : List Nat, (∀ v ∈ t, v ∈ p.customers) → (j :: t).Nodup → ∀ r, r ≤ p.capacity →
      p.weight t ≤ r → home r j ≤ p.rest j t) (r : List Nat) (k : Nat) (x : List Nat)
    (members : ∀ v ∈ r.reverse ++ k :: x, v ∈ p.customers) (nodup : (r.reverse ++ k :: x).Nodup)
    (fits : p.weight (r.reverse ++ k :: x) ≤ p.capacity) (good : p.closed (r.reverse ++ k :: x) ≤ gap) :
    spent p (k :: x) + homeward p home labels (p.capacity - p.weight (k :: x)) k ≤ gap := by
  obtain ⟨nr, nx, apart⟩ := List.nodup_append.mp nodup
  have room := fits
  rw [Prices.weight_append, Prices.weight_reverse] at room
  have first : spent p (k :: x) + home (p.capacity - p.weight (k :: x)) k ≤ gap := by
    have way := below k (members k (by simp)) r (fun v hv => members v (by simp [hv]))
      (List.nodup_cons.mpr ⟨fun h => apart k (by simp [h]) k (by simp) rfl, (List.reverse_perm _).nodup_iff.mp nr⟩)
      (p.capacity - p.weight (k :: x)) (by omega) (by omega)
    have := p.walk_rest r k x
    have := charged_append p.subsets r.reverse (k :: x)
    unfold spent; omega
  have second : ∃ v, (v = p.out k ∨ v ∈ ((labels.filter fun l => l.last != k && decide (l.load ≤ p.capacity - p.weight (k :: x))).map
      fun l => p.edge k l.last + l.cost)) ∧ spent p (k :: x) + v ≤ gap := by
    cases r with
    | nil =>
      refine ⟨_, Or.inl rfl, ?_⟩
      simp only [List.reverse_nil, List.nil_append, closed_spent] at good; exact good
    | cons i r =>
      have flip : (k :: x).reverse ++ i :: r = ((i :: r).reverse ++ k :: x).reverse := by simp
      obtain ⟨a, ha, c⟩ := Prices.short_covered t below r i (k :: x)
        (by rw [flip]; intro v hv; exact members v (List.mem_reverse.mp hv))
        (by rw [flip]; exact (List.reverse_perm _).nodup_iff.mpr nodup)
        (by rw [flip, Prices.weight_reverse]; exact fits)
        (by rw [flip, closed_reverse sym _ fun v hv => inner v (members v hv)]; exact good)
        (by simp [Prices.weight] at room ⊢; omega)
      refine ⟨_, Or.inr (List.mem_map.mpr ⟨a, List.mem_filter.mpr ⟨ha, ?_⟩, rfl⟩), ?_⟩
      · have ne : a.last ≠ k := by rw [c.last]; intro h; exact apart i (by simp) k (by simp) h
        have := c.load
        simp only [Bool.and_eq_true, bne_iff_ne, ne_eq, decide_eq_true_eq]; exact ⟨ne, by omega⟩
      · have cut := p.joined_closed sym r k x i fun v hv => inner v (members v (by
          rcases List.mem_cons.mp hv with rfl | hv <;> simp [*]))
        have shape : (i :: r).reverse ++ k :: x = r.reverse ++ i :: k :: x := by simp
        rw [shape, ← cut] at good
        have := c.cost
        have := only_nonneg p.subsets a.opened (opens p.subsets (i :: r))
        have := both_nonneg p.subsets (opens p.subsets (k :: x)) (opens p.subsets (i :: r))
        rw [c.last]; simp only [Prices.joined] at good; unfold spent; omega
  obtain ⟨v, hv, le⟩ := second
  have low := foldl_min_le ((labels.filter fun l => l.last != k && decide (l.load ≤ p.capacity - p.weight (k :: x))).map
      fun l => p.edge k l.last + l.cost) (p.out k)
  unfold homeward
  rcases hv with rfl | hv
  · have := low.1; omega
  · have := low.2 v hv; omega

section Found

variable {home : Nat → Nat → Int} {gap : Int} {middle : Nat}

/-- What the bound for the way home has to promise. -/
def Within (p : Prices) (home : Nat → Nat → Int) (gap : Int) : Prop :=
  ∀ (r : List Nat) (k : Nat) (x : List Nat), (∀ v ∈ r.reverse ++ k :: x, v ∈ p.customers) → (r.reverse ++ k :: x).Nodup →
    p.weight (r.reverse ++ k :: x) ≤ p.capacity → p.closed (r.reverse ++ k :: x) ≤ gap →
    spent p (k :: x) + home (p.capacity - p.weight (k :: x)) k ≤ gap

/-- Kept partial routes are real. -/
theorem paths_real : ∀ x ∈ paths p q home gap middle, x.Nodup ∧ x ≠ [] := by
  have step : ∀ x : List Nat, x.Nodup → ∀ y ∈ onward p home gap x, y.Nodup ∧ y ≠ [] := by
    intro x hx y hy
    simp only [onward, List.mem_map, List.mem_filter, Bool.and_eq_true, Bool.not_eq_true'] at hy
    obtain ⟨k, ⟨_, ⟨new, _⟩, _⟩, rfl⟩ := hy
    exact ⟨List.nodup_cons.mpr ⟨by simpa using new, hx⟩, by simp⟩
  exact (Sweep.run_from p.weight (shorter p q) q.walk (onward p home gap) middle (fun x => x.Nodup ∧ x ≠ []) _
    (step [] List.nodup_nil) (fun x hx => step x hx.1) _).1

theorem weight_perm {a b : List Nat} (h : a.Perm b) : p.weight a = p.weight b := (h.map p.load).sum_nat

/-- The next customer of a good route is a step that the program has made. -/
theorem path_step (positive : ∀ v ∈ p.customers, 0 < p.load v) (within : Within p home gap) (r : List Nat) (k : Nat) (x : List Nat)
    (hx : x = [] ∨ x ∈ paths p q home gap middle ∧ p.weight x ≤ middle)
    (members : ∀ v ∈ r.reverse ++ k :: x, v ∈ p.customers) (nodup : (r.reverse ++ k :: x).Nodup)
    (fits : p.weight (r.reverse ++ k :: x) ≤ p.capacity) (good : p.closed (r.reverse ++ k :: x) ≤ gap) :
    ∃ a ∈ paths p q home gap middle, Short p q a (k :: x) := by
  have nx := (List.nodup_append.mp nodup).2.1
  have room := fits
  rw [Prices.weight_append] at room
  have next : k :: x ∈ onward p home gap x := by
    simp only [onward, List.mem_map, List.mem_filter, Bool.and_eq_true, Bool.not_eq_true', decide_eq_true_eq]
    exact ⟨k, ⟨members k (by simp), ⟨by simpa using (List.nodup_cons.mp nx).1, by omega⟩, within r k x members nodup fits good⟩, rfl⟩
  obtain ⟨starts, steps⟩ := Sweep.run_table p.weight (shorter p q) q.walk (onward p home gap) middle shorter_self (by
      intro l m hm
      simp only [onward, List.mem_map, List.mem_filter] at hm
      obtain ⟨k, ⟨hk, _⟩, rfl⟩ := hm
      have := positive k hk; simp [Prices.weight]; omega) (onward p home gap []) (p.capacity + 1)
  have : ∃ a ∈ paths p q home gap middle, shorter p q a (k :: x) = true := by
    rcases hx with rfl | ⟨hx, small⟩
    · exact starts _ next (by omega)
    · exact steps x hx small _ next (by omega)
  obtain ⟨a, ha, h⟩ := this
  exact ⟨a, ha, short_of (paths_real a ha).1 nx h⟩

theorem members_perm {a b : List Nat} (h : a.Perm b) (r : List Nat) (m : ∀ v ∈ r ++ b, v ∈ p.customers) : ∀ v ∈ r ++ a, v ∈ p.customers :=
  fun v hv => m v ((h.append_left r).mem_iff.mp hv)

/-- Partial routes up to half the capacity of a good route have a kept replacement. -/
theorem path_short (positive : ∀ v ∈ p.customers, 0 < p.load v) (plain : q.subsets = []) (within : Within p home gap)
    (x : List Nat) (j : Nat) (r : List Nat) (members : ∀ v ∈ r.reverse ++ j :: x, v ∈ p.customers) (nodup : (r.reverse ++ j :: x).Nodup)
    (fits : p.weight (r.reverse ++ j :: x) ≤ p.capacity) (good : Good p q gap (r.reverse ++ j :: x)) (small : p.weight x ≤ middle) :
    ∃ a ∈ paths p q home gap middle, Short p q a (j :: x) := by
  induction x generalizing j r with
  | nil => exact path_step positive within r j [] (Or.inl rfl) members nodup fits good.within
  | cons i x ih =>
    have shape : (j :: r).reverse ++ i :: x = r.reverse ++ j :: i :: x := by simp
    have less : p.weight x ≤ p.weight (i :: x) := by simp [Prices.weight]
    obtain ⟨a, ha, s⟩ := ih i (j :: r) (by rw [shape]; exact members) (by rw [shape]; exact nodup) (by rw [shape]; exact fits)
      (by rw [shape]; exact good) (by omega)
    have s' := s.cons j
    have whole := s'.perm.append_left r.reverse
    obtain ⟨b, hb, t⟩ := path_step (q := q) (middle := middle) positive within r j a (Or.inr ⟨ha, by rw [weight_perm s.perm]; exact small⟩)
      (members_perm s'.perm _ members) (whole.nodup_iff.mpr nodup) (by rw [weight_perm whole]; exact fits)
      (Good.replace plain s' r.reverse good).1.within
    exact ⟨b, hb, t.trans s'⟩

/-- **Every good route is listed**, up to its order and with no more length. -/
theorem join_found (positive : ∀ v ∈ p.customers, 0 < p.load v) (sym : ∀ a b, p.edge a b = p.edge b a)
    (symq : ∀ a b, q.edge a b = q.edge b a) (plain : q.subsets = [])
    (inner : ∀ v ∈ p.customers, ∀ c ∈ p.subsets, c.set v = true → c.memory v = true) (within : Within p home gap)
    (half : p.capacity ≤ 2 * middle + 1) (r x : List Nat) (hx : x ∈ paths p q home gap middle)
    (members : ∀ v ∈ r.reverse ++ x, v ∈ p.customers) (nodup : (r.reverse ++ x).Nodup)
    (fits : p.weight (r.reverse ++ x) ≤ p.capacity) (good : Good p q gap (r.reverse ++ x)) :
    ∃ f ∈ joins p gap middle (paths p q home gap middle), f.Perm (r.reverse ++ x) ∧ q.closed f ≤ q.closed (r.reverse ++ x) := by
  induction r generalizing x with
  | nil =>
    refine ⟨x, ?_, List.Perm.refl _, Int.le_refl _⟩
    simp only [joins, List.mem_append, List.mem_filter, decide_eq_true_eq]
    exact Or.inl ⟨hx, good.within⟩
  | cons k r ih =>
    have shape : (k :: r).reverse ++ x = r.reverse ++ k :: x := by simp
    by_cases small : p.weight x ≤ middle
    · rw [shape] at members nodup fits good ⊢
      obtain ⟨a, ha, s⟩ := path_step (q := q) positive within r k x (Or.inr ⟨hx, small⟩) members nodup fits good.within
      have whole := s.perm.append_left r.reverse
      obtain ⟨g, e⟩ := Good.replace plain s r.reverse good
      obtain ⟨f, hf, perm, le⟩ := ih a ha (members_perm s.perm _ members) (whole.nodup_iff.mpr nodup) (by rw [weight_perm whole]; exact fits) g
      exact ⟨f, hf, perm.trans whole, by omega⟩
    · have flip : ((k :: r).reverse ++ x).reverse = x.reverse ++ k :: r := by simp
      have room := fits
      rw [Prices.weight_append, Prices.weight_reverse] at room
      have back := good.reverse sym symq plain fun v hv => inner v (members v hv)
      rw [flip] at back
      have members' : ∀ v ∈ x.reverse ++ k :: r, v ∈ p.customers := by
        rw [← flip]; intro v hv; exact members v (List.mem_reverse.mp hv)
      have nodup' : (x.reverse ++ k :: r).Nodup := by rw [← flip]; exact (List.reverse_perm _).nodup_iff.mpr nodup
      have tail : p.weight (k :: r) = p.load k + p.weight r := by simp [Prices.weight]
      obtain ⟨b, hb, s⟩ := path_short (middle := middle) positive plain within r k x members' nodup'
        (by rw [← flip, Prices.weight_reverse]; exact fits) back (by omega)
      obtain ⟨g, e⟩ := Good.replace plain s x.reverse back
      have whole := s.perm.append_left x.reverse
      have members'' := members_perm s.perm _ members'
      have g' := g.reverse sym symq plain fun v hv => inner v (members'' v hv)
      have flip' : (x.reverse ++ b).reverse = b.reverse ++ x := by simp
      rw [flip'] at g'
      have weigh := weight_perm (p := p) s.perm
      refine ⟨b.reverse ++ x, ?_, ?_, ?_⟩
      · simp only [joins, List.mem_append, List.mem_flatMap, List.mem_filterMap, List.mem_filter, decide_eq_true_eq]
        refine Or.inr ⟨x, ⟨hx, by omega⟩, b, ⟨hb, by omega⟩, ?_⟩
        rw [ite_eq_left]
        refine ⟨?_, by omega, g'.within⟩
        rw [List.all_eq_true]; intro v hv
        have : v ∉ b := fun h => (List.nodup_append.mp nodup').2.2 v (List.mem_reverse.mpr hv) v (s.perm.mem_iff.mp h) rfl
        simpa using this
      · rw [← flip']
        exact (List.reverse_perm _).trans (whole.trans (by rw [← flip]; exact List.reverse_perm _))
      · have a := closed_reverse symq (x.reverse ++ b) (by rw [plain]; intro v _ c hc; simp at hc)
        have c := closed_reverse symq ((k :: r).reverse ++ x) (by rw [plain]; intro v _ c hc; simp at hc)
        rw [flip'] at a; rw [flip] at c
        omega

end Found

/-- **The list has all good routes.** -/
theorem listed_found {gap : Int} (positive : ∀ v ∈ p.customers, 0 < p.load v) (sym : ∀ a b, p.edge a b = p.edge b a)
    (symq : ∀ a b, q.edge a b = q.edge b a) (plain : q.subsets = [])
    (inner : ∀ v ∈ p.customers, ∀ c ∈ p.subsets, c.set v = true → c.memory v = true)
    (x : List Nat) (some : x ≠ []) (members : ∀ v ∈ x, v ∈ p.customers) (nodup : x.Nodup) (fits : p.weight x ≤ p.capacity)
    (good : Good p q gap x) : ∃ f ∈ candidates p q gap, f.Perm x ∧ q.closed f ≤ q.closed x := by
  obtain ⟨y, j, rfl⟩ : ∃ y j, x = y ++ [j] := ⟨x.dropLast, x.getLast some, (List.dropLast_concat_getLast some).symm⟩
  have shape : y ++ [j] = y.reverse.reverse ++ [j] := by simp
  rw [shape] at members nodup fits good ⊢
  have below := fun j hj t ht nd r hr hw => (p.rows_home positive p.capacity r hr j hj t ht nd hw).1
  have within : Within p (homeward p (fun r j => (((p.rows p.capacity).getD r []).get j).best)
      (p.sweep (fun r j => (((p.rows p.capacity).getD r []).get j).best) gap p.capacity)) gap :=
    fun r k x m n f g => home_within sym inner (p.sweep_table positive _ gap p.capacity) below r k x m n f g
  obtain ⟨a, ha, s⟩ := path_step (q := q) (middle := p.capacity / 2) positive within y.reverse j [] (Or.inl rfl) members nodup fits good.within
  have whole := s.perm.append_left y.reverse.reverse
  obtain ⟨g, e⟩ := Good.replace plain s y.reverse.reverse good
  obtain ⟨f, hf, perm, le⟩ := join_found positive sym symq plain inner within (by omega) y.reverse a ha
    (members_perm s.perm _ members) (whole.nodup_iff.mpr nodup) (by rw [weight_perm whole]; exact fits) g
  exact ⟨f, hf, perm.trans whole, by omega⟩

end Listing

/-! ### Search among the listed routes -/

/-- A set that needs a number of routes, or weights whose sums are rounded down after a division. -/
inductive PoolCut where
  | enough (set : Members) (need : Int)
  | rounded (weight : Nat → Int) (whole : Int)

def PoolCut.pay : PoolCut → Route → Int
  | .enough s _, r => touch s r
  | .rounded w d, r => -(total w r / d)

def PoolCut.worth (customers : List Nat) : PoolCut → Int
  | .enough _ k => k
  | .rounded w d => -(total w customers / d)

def PoolCut.ok (customers : List Nat) (demand : Nat → Nat) (capacity : Nat) : PoolCut → Bool
  | .enough s k => decide (capacity * (k - 1) < total (load demand s) customers)
  | .rounded _ d => decide (0 < d)

structure Step where
  price : Nat → Int
  cuts : List (PoolCut × Nat)

def Step.pay (s : Step) (r : Route) : Int := total s.price r + total (fun c => c.2 * c.1.pay r) s.cuts
def Step.worth (s : Step) (customers : List Nat) : Int := total s.price customers + total (fun c => c.2 * c.1.worth customers) s.cuts

inductive Pool where
  | stop
  | prices (s : Step) (rest : Pool)
  | pair (a b : Nat) (both apart : Pool)

/-- Least cost, times the scale, of a plan of the given routes that costs less than `upper`. `value` is a bound
known so far. Without routes there is no such plan. `none` when a route costs less than its prices. -/
def Pool.run (customers : List Nat) (demand : Nat → Nat) (capacity : Nat) (cost : Route → Int) (scale : Nat) (upper : Int) :
    Pool → List Route → Int → Option Int
  | .stop, routes, value => some (if routes.isEmpty then scale * upper else value)
  | .prices s rest, routes, value =>
    if s.cuts.all (fun c => c.1.ok customers demand capacity) && routes.all (fun r => decide (s.pay r ≤ scale * cost r)) then
      rest.run customers demand capacity cost scale upper
        (routes.filter fun r => decide (scale * cost r - s.pay r ≤ scale * (upper - 1) - s.worth customers)) (max value (s.worth customers))
    else none
  | .pair a b both apart, routes, value =>
    match both.run customers demand capacity cost scale upper (routes.filter fun r => r.contains a == r.contains b) value,
      apart.run customers demand capacity cost scale upper (routes.filter fun r => !(r.contains a && r.contains b)) value with
    | some x, some y => some (min x y)
    | _, _ => none

section Rules

variable {customers : List Nat} {demand : Nat → Nat} {capacity : Nat} {cost : Route → Int} {scale : Nat} {upper : Int}

theorem step_collects (p : Plan customers demand capacity) (s : Step)
    (ok : ∀ c ∈ s.cuts, c.1.ok customers demand capacity = true) : s.worth customers ≤ total s.pay p.routes := by
  have cuts : total (fun c => c.2 * c.1.worth customers) s.cuts ≤ total (fun r => total (fun c => c.2 * c.1.pay r) s.cuts) p.routes := by
    rw [total_swap (fun (c : PoolCut × Nat) r => (c.2 : Int) * c.1.pay r)]
    apply total_mono
    intro c hc
    rw [total_mul]
    apply Int.mul_le_mul_of_nonneg_left _ (by omega)
    have h := ok c hc
    revert h
    cases c.1 with
    | enough s k => intro h; exact enough_routes p s k (by simpa [PoolCut.ok] using h)
    | rounded w d =>
      intro h
      have := rank_one p w d (by simpa [PoolCut.ok] using h)
      have e : total (PoolCut.rounded w d).pay p.routes = -total (fun r => total w r / d) p.routes := total_neg _ _
      simp only [PoolCut.worth]; omega
  have := visits p s.price
  unfold Step.worth Step.pay
  rw [total_add]; omega

/-- **The search bounds every plan of the given routes** that costs less than `upper`. -/
theorem pool_sound (p : Plan customers demand capacity) (unique : customers.Nodup) (some : customers ≠ [])
    (better : (scale : Int) * total cost p.routes ≤ scale * (upper - 1)) (t : Pool) (routes : List Route) (value low : Int)
    (listed : ∀ r ∈ p.routes, r ∈ routes) (known : value ≤ scale * total cost p.routes)
    (run : t.run customers demand capacity cost scale upper routes value = .some low) : low ≤ scale * total cost p.routes := by
  induction t generalizing routes value low with
  | stop =>
    simp only [Pool.run, Option.some.injEq] at run
    cases routes with
    | nil =>
      have : p.routes = [] := List.eq_nil_iff_forall_not_mem.mpr fun r hr => by have := listed r hr; simp at this
      have h := p.covers
      rw [this] at h
      exact absurd (List.nil_perm.mp h) some
    | cons r l => simp at run; omega
  | prices s rest ih =>
    simp only [Pool.run] at run
    split at run
    · rename_i ok
      simp only [Bool.and_eq_true, List.all_eq_true, decide_eq_true_eq] at ok
      have a := step_collects p s ok.1
      have each : ∀ l : List Route, (∀ r ∈ l, s.pay r ≤ scale * cost r) → total s.pay l ≤ scale * total cost l ∧
          ∀ r ∈ l, scale * cost r - s.pay r ≤ scale * total cost l - total s.pay l := by
        intro l
        induction l with
        | nil => intro _; simp [total]
        | cons q l ih =>
          intro h
          have here := h q (by simp)
          obtain ⟨h₁, h₂⟩ := ih fun r hr => h r (by simp [hr])
          simp only [total, Int.mul_add]
          refine ⟨by omega, ?_⟩
          intro r hr
          rcases List.mem_cons.mp hr with rfl | hr
          · omega
          · have := h₂ r hr; omega
      obtain ⟨h₁, h₂⟩ := each p.routes fun r hr => ok.2 r (listed r hr)
      refine ih _ _ _ (fun r hr => List.mem_filter.mpr ⟨listed r hr, ?_⟩) (by omega) run
      have := h₂ r hr
      simp only [decide_eq_true_eq]; omega
    · cases run
  | pair a b both apart hb ha =>
    simp only [Pool.run] at run
    split at run
    · rename_i x y ex ey
      cases run
      rcases pair_split p unique a b with h | h
      · have := hb _ _ x (fun r hr => List.mem_filter.mpr ⟨listed r hr, by
          have := h r hr
          by_cases m : a ∈ r
          · simp [m, this.mp m]
          · have n : b ∉ r := fun n => m (this.mpr n)
            simp [m, n]⟩) known ex
        omega
      · have := ha _ _ y (fun r hr => List.mem_filter.mpr ⟨listed r hr, by
          have := h r hr
          by_cases m : a ∈ r
          · have n : b ∉ r := fun n => this ⟨m, n⟩
            simp [n]
          · simp [m]⟩) known ey
        omega
    · cases run

/-- Routes can be exchanged for others with the same customers. -/
theorem exchange (ok : Route → Prop) (l : List Route) (h : ∀ r ∈ l, ∃ f, ok f ∧ f.Perm r ∧ cost f ≤ cost r) :
    ∃ m : List Route, m.flatten.Perm l.flatten ∧ total cost m ≤ total cost l ∧ (∀ f ∈ m, ok f ∧ ∃ r ∈ l, f.Perm r) ∧
      ((∀ r ∈ l, ∀ f : Route, f.Perm r → cost r ≤ cost f) → total cost l ≤ total cost m) := by
  induction l with
  | nil => exact ⟨[], List.Perm.refl _, Int.le_refl _, by simp, fun _ => Int.le_refl _⟩
  | cons r l ih =>
    obtain ⟨f, hf, perm, le⟩ := h r (by simp)
    obtain ⟨m, pm, lm, om, back⟩ := ih fun q hq => h q (by simp [hq])
    refine ⟨f :: m, by simpa using perm.append pm, by simp only [total]; omega, ?_, fun short => by
      have := short r (by simp) f perm
      have := back fun q hq => short q (by simp [hq])
      simp only [total]; omega⟩
    intro g hg
    rcases List.mem_cons.mp hg with rfl | hg
    · exact ⟨hf, r, by simp, perm⟩
    · obtain ⟨o, q, hq, e⟩ := om g hg
      exact ⟨o, q, by simp [hq], e⟩

theorem exchange_plan (p : Plan customers demand capacity) (ok : Route → Prop)
    (h : ∀ r ∈ p.routes, ∃ f, ok f ∧ f.Perm r ∧ cost f ≤ cost r) :
    ∃ m : Plan customers demand capacity, total cost m.routes ≤ total cost p.routes ∧ (∀ f ∈ m.routes, ok f) ∧
      ((∀ r ∈ p.routes, ∀ f : Route, f.Perm r → cost r ≤ cost f) → total cost p.routes ≤ total cost m.routes) := by
  obtain ⟨m, perm, le, all, back⟩ := exchange ok p.routes h
  refine ⟨⟨m, perm.trans p.covers, ?_⟩, le, fun f hf => (all f hf).1, back⟩
  intro f hf
  obtain ⟨_, r, hr, e⟩ := all f hf
  rw [total_perm _ e]; exact p.fits r hr

end Rules

section Whole

variable {customers : List Nat} {demand : Nat → Nat} {capacity : Nat} {dist : Nat → Nat → Int} {back : Nat → Int}

theorem tour_nonneg (far : ∀ a b, 0 ≤ dist a b) (out : ∀ a, 0 ≤ back a) (r : Route) : 0 ≤ tour dist back r := by
  have rest : ∀ (r : Route) (i : Nat), 0 ≤ way dist back i r := by
    intro r
    induction r with
    | nil => intro i; exact out i
    | cons k r ih => intro i; have := ih k; have := far i k; simp only [way]; omega
  cases r with
  | nil => simp [tour]
  | cons k r => have := rest r k; have := out k; simp only [tour]; omega

theorem shortest_order (far : ∀ a b, 0 ≤ dist a b) (out : ∀ a, 0 ≤ back a) (n : Nat) (r : Route) (h : (tour dist back r).toNat ≤ n) :
    ∃ f : Route, (∀ y : Route, y.Perm f → tour dist back f ≤ tour dist back y) ∧ f.Perm r ∧ tour dist back f ≤ tour dist back r := by
  induction n generalizing r with
  | zero =>
    have := tour_nonneg far out r
    exact ⟨r, fun y _ => by have := tour_nonneg far out y; omega, List.Perm.refl _, Int.le_refl _⟩
  | succ n ih =>
    by_cases better : ∃ y : Route, y.Perm r ∧ tour dist back y < tour dist back r
    · obtain ⟨y, hy, less⟩ := better
      have := tour_nonneg far out y
      obtain ⟨f, a, b, c⟩ := ih y (by omega)
      exact ⟨f, a, b.trans hy, by omega⟩
    · exact ⟨r, fun y hy => Int.not_lt.mp fun h => better ⟨y, hy, h⟩, List.Perm.refl _, Int.le_refl _⟩

/-- No route is empty, and each has the shortest order of its customers. -/
def Settled (dist : Nat → Nat → Int) (back : Nat → Int) (routes : List Route) : Prop :=
  ∀ r ∈ routes, r ≠ [] ∧ ∀ y : Route, y.Perm r → tour dist back r ≤ tour dist back y

theorem settle (p : Plan customers demand capacity) (far : ∀ a b, 0 ≤ dist a b) (out : ∀ a, 0 ≤ back a) :
    ∃ m : Plan customers demand capacity, total (tour dist back) m.routes ≤ total (tour dist back) p.routes ∧ Settled dist back m.routes := by
  obtain ⟨m, le, all, _⟩ := exchange_plan p (fun f => ∀ y : Route, y.Perm f → tour dist back f ≤ tour dist back y)
    fun r _ => shortest_order far out _ r (Nat.le_refl _)
  have flat : ∀ l : List Route, (l.filter fun r => !r.isEmpty).flatten = l.flatten := by
    intro l
    induction l with
    | nil => rfl
    | cons r l ih => cases r <;> simp [ih]
  have sum : ∀ l : List Route, total (tour dist back) (l.filter fun r => !r.isEmpty) = total (tour dist back) l := by
    intro l
    induction l with
    | nil => rfl
    | cons r l ih => cases r <;> simp [total, ih, tour]
  refine ⟨⟨m.routes.filter fun r => !r.isEmpty, by rw [flat]; exact m.covers, fun r hr => m.fits r (List.mem_filter.mp hr).1⟩,
    by simp only [sum]; exact le, ?_⟩
  intro r hr
  obtain ⟨hr, some⟩ := List.mem_filter.mp hr
  exact ⟨by intro h; simp [h] at some, all r hr⟩

/-- Evidence as the checker reads it. -/
inductive Proof where
  | leaf (e : Evidence) (near : Nat → Members)
  | listed (e : Evidence) (near : Nat → Members) (upper : Int) (scale : Nat) (pool : Pool)
  | split (set : Members) (k : Int) (low high : Proof)

/-- Bound of the prices of a leaf, rounded up. -/
def claim (customers : List Nat) (e : Evidence) (path : List Side) : Int := -(-(e.worth customers path) / e.scale)

/-- The bound that the evidence proves, or nothing. -/
def Proof.value (customers : List Nat) (demand : Nat → Nat) (capacity : Nat) (dist : Nat → Nat → Int) (back : Nat → Int) :
    Proof → List Side → Option Int
  | .leaf e near, path => if leafCheck customers demand capacity dist back e near path then some (claim customers e path) else none
  | .listed e near upper scale pool, path =>
    if leafCheck customers demand capacity dist back e near path && !customers.isEmpty && decide (0 < scale) then
      let routes := candidates (pricesOf customers demand capacity dist back e near path) (plain dist back)
        (e.scale * (upper - 1) - e.worth customers path)
      match pool.run customers demand capacity (tour dist back) scale upper routes (scale * claim customers e path) with
      | some low => some (max (claim customers e path) (if scale * (upper - 1) < low then upper else -(-low / scale)))
      | none => none
    else none
  | .split s k low high, path =>
    match low.value customers demand capacity dist back (path ++ [⟨s, k, true⟩]),
      high.value customers demand capacity dist back (path ++ [⟨s, k, false⟩]) with
    | some x, some y => some (min x y)
    | _, _ => none

theorem claim_sound (p : Plan customers demand capacity) (unique : customers.Nodup) (sym : ∀ a b, dist a b = dist b a)
    (e : Evidence) (near : Nat → Members) (path : List Side) (ok : leafCheck customers demand capacity dist back e near path = true)
    (inside : Inside path p.routes) : claim customers e path ≤ total (tour dist back) p.routes :=
  tree_bound_at p unique _ (.leaf e) path (leaf_valid sym e near path ok) inside

/-- The routes of a better plan are listed. -/
theorem listed_plan (p : Plan customers demand capacity) (unique : customers.Nodup) (sym : ∀ a b, dist a b = dist b a)
    (settled : Settled dist back p.routes) (e : Evidence) (near : Nat → Members) (path : List Side) (upper : Int)
    (ok : leafCheck customers demand capacity dist back e near path = true) (inside : Inside path p.routes)
    (better : total (tour dist back) p.routes ≤ upper - 1) :
    ∃ m : Plan customers demand capacity, total (tour dist back) m.routes = total (tour dist back) p.routes ∧
      ∀ r ∈ m.routes, r ∈ candidates (pricesOf customers demand capacity dist back e near path) (plain dist back)
        (e.scale * (upper - 1) - e.worth customers path) := by
  have valid := leaf_valid sym e near path ok
  have gaps := within_gap p unique e path _ valid.2 inside upper better
  have nodup := route_nodup _ (p.covers.nodup_iff.mpr unique)
  simp only [leafCheck, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true, Bool.or_eq_true, Bool.not_eq_true'] at ok
  obtain ⟨⟨⟨⟨_, positive⟩, _⟩, subsets⟩, _⟩ := ok
  suffices h : ∀ r ∈ p.routes, ∃ f, f ∈ candidates (pricesOf customers demand capacity dist back e near path) (plain dist back)
      (e.scale * (upper - 1) - e.worth customers path) ∧ f.Perm r ∧ tour dist back f ≤ tour dist back r by
    obtain ⟨m, le, all, same⟩ := exchange_plan p _ h
    exact ⟨m, Int.le_antisymm le (same fun r hr f => (settled r hr).2 f), all⟩
  intro r hr
  have turn := fun x : Route => closed_reverse (p := plain dist back) sym x (by intro v _ c hc; simp [plain] at hc)
  obtain ⟨f, hf, perm, le⟩ := listed_found (p := pricesOf customers demand capacity dist back e near path) (q := plain dist back)
    (gap := e.scale * (upper - 1) - e.worth customers path)
    (fun v hv => Nat.div_pos (Nat.le_of_dvd (positive v hv) (unit_dvd _ _ v hv)) (Nat.pos_of_dvd_of_pos (unit_dvd _ _ v hv) (positive v hv)))
    (fun a b => by simp only [pricesOf, toll, sym a b, eq_comm]) sym rfl
    (fun v hv c hc hs => by rcases (subsets c hc).2 v hv with h | h
                            · rw [h] at hs; cases hs
                            · exact h)
    r.reverse (by simpa using (settled r hr).1) (fun v hv => on_route p r hr v (List.mem_reverse.mp hv))
    ((List.reverse_perm _).nodup_iff.mpr (nodup r hr))
    (by rw [Prices.weight_reverse]; exact weight_units _ r (p.fits r hr))
    ⟨fun y hy => by
        rw [plain_tour, ← turn y, plain_tour]
        exact (settled r hr).2 y (hy.trans (List.reverse_perm _)), by rw [closed_tour]; exact gaps r hr⟩
  refine ⟨f, hf, perm.trans (List.reverse_perm _), ?_⟩
  rw [plain_tour, ← turn f, plain_tour] at le
  exact le

theorem value_bound (p : Plan customers demand capacity) (unique : customers.Nodup) (sym : ∀ a b, dist a b = dist b a)
    (settled : Settled dist back p.routes) (t : Proof) (path : List Side) (inside : Inside path p.routes) (bound : Int)
    (ok : t.value customers demand capacity dist back path = some bound) : bound ≤ total (tour dist back) p.routes := by
  induction t generalizing path bound with
  | leaf e near =>
    simp only [Proof.value] at ok
    split at ok
    · rename_i h; cases ok; exact claim_sound p unique sym e near path h inside
    · cases ok
  | listed e near upper scale pool =>
    simp only [Proof.value] at ok
    split at ok
    · rename_i h
      simp only [Bool.and_eq_true, decide_eq_true_eq, Bool.not_eq_true'] at h
      obtain ⟨⟨check, some⟩, positive⟩ := h
      have first := claim_sound p unique sym e near path check inside
      split at ok
      · rename_i low run
        cases ok
        have pos : (0 : Int) < scale := by omega
        by_cases better : total (tour dist back) p.routes ≤ upper - 1
        · obtain ⟨m, same, all⟩ := listed_plan p unique sym settled e near path upper check inside better
          rw [← same] at better first ⊢
          have h := pool_sound m unique (by intro h; simp [h] at some) (Int.mul_le_mul_of_nonneg_left better (Int.le_of_lt pos))
            pool _ _ low all (Int.mul_le_mul_of_nonneg_left first (Int.le_of_lt pos)) run
          have top := Int.mul_le_mul_of_nonneg_left better (Int.le_of_lt pos)
          have : -(total (tour dist back) m.routes) ≤ -low / scale :=
            Int.le_ediv_of_mul_le pos (by rw [Int.neg_mul, Int.mul_comm]; omega)
          split <;> omega
        · split
          · omega
          · rename_i h
            have : -(upper - 1) ≤ -low / scale :=
              Int.le_ediv_of_mul_le pos (by rw [Int.neg_mul, Int.mul_comm]; omega)
            omega
      · cases ok
    · cases ok
  | split s k low high il ih =>
    simp only [Proof.value] at ok
    split at ok
    · rename_i x y ex ey
      cases ok
      rcases split_covers p s k with h | h
      · have := il _ (inside_snoc (s := ⟨s, k, true⟩) inside (by simpa using h)) x ex; omega
      · have := ih _ (inside_snoc (s := ⟨s, k, false⟩) inside (by simpa using h)) y ey; omega
    · cases ok

/-- **Whole evidence bounds the length of every plan**: prices, cuts, splits, lists of routes and the search
among them. Distances are symmetric and not negative. -/
theorem proof_bound (p : Plan customers demand capacity) (unique : customers.Nodup) (sym : ∀ a b, dist a b = dist b a)
    (far : ∀ a b, 0 ≤ dist a b) (out : ∀ a, 0 ≤ back a) (t : Proof) (bound : Int)
    (ok : t.value customers demand capacity dist back [] = some bound) : bound ≤ total (tour dist back) p.routes := by
  obtain ⟨m, le, settled⟩ := settle p far out
  have := value_bound m unique sym settled t [] (by intro s hs; simp at hs) bound ok
  omega

/-- A plan as long as the bound is optimal. -/
theorem proof_optimal (p : Plan customers demand capacity) (unique : customers.Nodup) (sym : ∀ a b, dist a b = dist b a)
    (far : ∀ a b, 0 ≤ dist a b) (out : ∀ a, 0 ≤ back a) (t : Proof)
    (ok : t.value customers demand capacity dist back [] = some (total (tour dist back) p.routes)) :
    ∀ q : Plan customers demand capacity, total (tour dist back) p.routes ≤ total (tour dist back) q.routes :=
  fun q => proof_bound q unique sym far out t _ ok

end Whole

end OptimizeProofs.RouteList

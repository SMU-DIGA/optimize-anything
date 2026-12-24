import OptimizeProofs.RouteBound

/-!
The dynamic program which shows that no route costs less than what it collects.

It follows `Pricing.least` in `tools/tracks/check/listing.py`. Partial routes from the depot carry
their cost, load, a memory of customers and the open triples. One is dropped when another one ends
at the same customer and is no worse in any of these, or when no way home brings it below zero.
Two partial routes are joined where the load passes half the capacity.

`least_sound` proves that no route of customers within the capacity costs less than zero if the
program finds nothing below zero. `checked_bound` combines it with `tree_bound`: evidence that
passes the executable check bounds the cost of every plan, without a further hypothesis on routes.

The model keeps partial routes in lists. The buckets, sorted lists and work limits of the Python
program are not modelled. Neither are decoding, distances from coordinates and lists of routes.
-/

namespace OptimizeProofs.RoutePricing

open RouteBound

set_option autoImplicit false

/-- Costs without the prices of customers, which `price` has. `near k j` says that `k` remembers `j`. -/
structure Prices where
  customers : List Nat
  capacity : Nat
  load : Nat → Nat
  out : Nat → Int
  edge : Nat → Nat → Int
  price : Nat → Int
  near : Nat → Members
  subsets : List Subset

/-! ### Open triples -/

/-- Whether the count is open after a visit. -/
def turn (c : Subset) (o : Bool) (v : Nat) : Bool := if c.set v then !(o && c.memory v) else o && c.memory v

def second (c : Subset) (o : Bool) (v : Nat) : Bool := c.set v && (o && c.memory v)

def fee (c : Subset) (b : Bool) : Int := if b then c.price else 0

theorem fee_nonneg (c : Subset) (b : Bool) : 0 ≤ fee c b := by unfold fee; split <;> omega

def next : List Subset → List Bool → Nat → List Bool
  | [], _, _ => []
  | c :: l, s, v => turn c (s.headD false) v :: next l s.tail v

/-- Charge for a visit. -/
def owed : List Subset → List Bool → Nat → Int
  | [], _, _ => 0
  | c :: l, s, v => fee c (second c (s.headD false) v) + owed l s.tail v

/-- Price of the triples that are open in the first state only. -/
def only : List Subset → List Bool → List Bool → Int
  | [], _, _ => 0
  | c :: l, s, t => fee c (s.headD false && !t.headD false) + only l s.tail t.tail

/-- Price of the triples that are open in both states. -/
def both : List Subset → List Bool → List Bool → Int
  | [], _, _ => 0
  | c :: l, s, t => fee c (s.headD false && t.headD false) + both l s.tail t.tail

theorem owed_nonneg (l : List Subset) (s : List Bool) (v : Nat) : 0 ≤ owed l s v := by
  induction l generalizing s with
  | nil => simp [owed]
  | cons c l ih => have := ih s.tail; have := fee_nonneg c (second c (s.headD false) v); simp only [owed]; omega

theorem only_self (l : List Subset) (s : List Bool) : only l s s = 0 := by
  induction l generalizing s with
  | nil => rfl
  | cons c l ih => simp only [only, ih]; cases s.headD false <;> simp [fee]

theorem only_trans (l : List Subset) (a b c : List Bool) : only l a c ≤ only l a b + only l b c := by
  induction l generalizing a b c with
  | nil => simp [only]
  | cons x l ih =>
    have := ih a.tail b.tail c.tail
    simp only [only]
    cases a.headD false <;> cases b.headD false <;> cases c.headD false <;> simp [fee] <;> omega

theorem only_next_one (c : Subset) (a b : Bool) (v : Nat) :
    fee c (second c a v) + fee c (turn c a v && !turn c b v)
      ≤ fee c (a && !b) + fee c (second c b v) := by
  unfold turn second fee
  cases a <;> cases b <;> cases c.set v <;> cases c.memory v <;> simp

theorem only_nonneg (l : List Subset) (s t : List Bool) : 0 ≤ only l s t := by
  induction l generalizing s t with
  | nil => simp [only]
  | cons c l ih => have := ih s.tail t.tail; have := fee_nonneg c (s.headD false && !t.headD false); simp only [only]; omega

/-- An advantage that pays for all triples which only it has open stays one after the next visit. -/
theorem only_next (l : List Subset) (a b : List Bool) (v : Nat) :
    owed l a v + only l (next l a v) (next l b v) ≤ only l a b + owed l b v := by
  induction l generalizing a b with
  | nil => simp [only, owed]
  | cons c l ih =>
    have := ih a.tail b.tail
    have := only_next_one c (a.headD false) (b.headD false) v
    simp only [only, owed, next, List.headD_cons, List.tail_cons]
    omega

theorem both_le (l : List Subset) (a b x y : List Bool) :
    both l a b ≤ only l a x + only l b y + both l x y := by
  induction l generalizing a b x y with
  | nil => simp [only, both]
  | cons c l ih =>
    have := ih a.tail b.tail x.tail y.tail
    simp only [only, both]
    cases a.headD false <;> cases b.headD false <;> cases x.headD false <;> cases y.headD false <;> simp [fee] <;> omega

/-! ### Partial routes, last customer first -/

def after (c : Subset) : List Nat → Bool
  | [] => false
  | v :: x => turn c (after c x) v

def opens (l : List Subset) (x : List Nat) : List Bool := l.map fun c => after c x

/-- All charges on a partial route. -/
def charged (l : List Subset) : List Nat → Int
  | [] => 0
  | v :: x => owed l (opens l x) v + charged l x

theorem next_opens (l : List Subset) (x : List Nat) (v : Nat) : next l (opens l x) v = opens l (v :: x) := by
  induction l with
  | nil => rfl
  | cons c l ih =>
    simp only [opens, List.map_cons, next, List.headD_cons, List.tail_cons, after] at ih ⊢
    rw [ih]

theorem next_nil (l : List Subset) (v : Nat) : next l [] v = opens l [v] := by
  induction l with
  | nil => rfl
  | cons c l ih =>
    simp only [opens, List.map_cons, next, List.headD_nil, List.tail_nil, after] at ih ⊢
    rw [ih]

theorem owed_empty (l : List Subset) (v : Nat) : owed l (opens l []) v = 0 := by
  induction l with
  | nil => rfl
  | cons c l ih =>
    simp only [opens, List.map_cons, owed, List.headD_cons, List.tail_cons, after, second] at ih ⊢
    rw [ih]; simp [fee]

theorem charged_nonneg (l : List Subset) (x : List Nat) : 0 ≤ charged l x := by
  induction x with
  | nil => simp [charged]
  | cons v x ih => have := owed_nonneg l (opens l x) v; simp only [charged]; omega

theorem charged_append (l : List Subset) (a x : List Nat) : charged l x ≤ charged l (a ++ x) := by
  induction a with
  | nil => simp
  | cons v a ih => have := owed_nonneg l (opens l (a ++ x)) v; simp only [List.cons_append, charged]; omega

theorem both_shift_one (c : Subset) (x y : Bool) (k : Nat) (inner : c.set k = true → c.memory k = true) :
    fee c (second c x k) + fee c (turn c x k && y)
      = fee c (second c y k) + fee c (x && turn c y k) := by
  revert inner
  unfold turn second fee
  cases x <;> cases y <;> cases c.set k <;> cases c.memory k <;> simp

/-- A visit counts the same whichever side of the join it is on. -/
theorem both_shift (l : List Subset) (x y : List Nat) (k : Nat) (inner : ∀ c ∈ l, c.set k = true → c.memory k = true) :
    owed l (opens l x) k + both l (opens l (k :: x)) (opens l y)
      = owed l (opens l y) k + both l (opens l x) (opens l (k :: y)) := by
  induction l with
  | nil => rfl
  | cons c l ih =>
    have := ih fun d hd => inner d (by simp [hd])
    have here := both_shift_one c (after c x) (after c y) k (inner c (by simp))
    simp only [opens, List.map_cons, owed, both, List.headD_cons, List.tail_cons, after] at this ⊢
    omega

theorem both_comm (l : List Subset) (s t : List Bool) : both l s t = both l t s := by
  induction l generalizing s t with
  | nil => rfl
  | cons c l ih => simp only [both, ih s.tail t.tail, Bool.and_comm]

theorem both_empty (l : List Subset) (s : List Bool) : both l s (opens l []) = 0 := by
  induction l generalizing s with
  | nil => rfl
  | cons c l ih =>
    simp only [opens, List.map_cons, both, List.headD_cons, List.tail_cons, after] at ih ⊢
    rw [ih]; simp [fee]

namespace Prices

variable (p : Prices)

/-- Cost of a partial route without charges. -/
def walk : List Nat → Int
  | [] => 0
  | [j] => p.out j - p.price j
  | k :: j :: x => p.edge j k - p.price k + walk (j :: x)

/-- Cost of all that follows after customer `i`. -/
def rest : Nat → List Nat → Int
  | i, [] => p.out i
  | i, k :: r => p.edge i k - p.price k + rest k r

/-- Reduced cost of a route. -/
def closed : List Nat → Int
  | [] => 0
  | j :: x => p.walk (j :: x) + p.out j + charged p.subsets (j :: x)

def weight (x : List Nat) : Nat := (x.map p.load).sum

/-- Reduced cost of a route from two partial routes that meet between `i` and `j`. -/
def joined (i : Nat) (x : List Nat) (j : Nat) (y : List Nat) : Int :=
  p.walk (i :: x) + p.edge i j + p.walk (j :: y) + charged p.subsets (i :: x) + charged p.subsets (j :: y)
    + both p.subsets (opens p.subsets (i :: x)) (opens p.subsets (j :: y))

theorem walk_rest (r : List Nat) (i : Nat) (x : List Nat) :
    p.closed (r.reverse ++ i :: x) = p.walk (i :: x) + p.rest i r + charged p.subsets (r.reverse ++ i :: x) := by
  induction r generalizing i x with
  | nil => simp [closed, rest]
  | cons k r ih =>
    have := ih k (i :: x)
    simp only [List.reverse_cons, List.append_assoc, List.cons_append, List.nil_append]
    rw [this]; simp only [walk, rest]; omega

/-- What is meant to be used for a symmetric network: a route can be cut anywhere. -/
theorem joined_closed (sym : ∀ a b, p.edge a b = p.edge b a) (y : List Nat) (i : Nat) (x : List Nat) (j : Nat)
    (inner : ∀ v ∈ j :: y, ∀ c ∈ p.subsets, c.set v = true → c.memory v = true) :
    p.joined i x j y = p.closed (y.reverse ++ j :: i :: x) := by
  induction y generalizing i x j with
  | nil =>
    have := both_shift p.subsets (i :: x) [] j (inner j (by simp))
    rw [both_empty, owed_empty] at this
    simp only [joined, List.reverse_nil, List.nil_append, closed, walk, charged, owed_empty] at this ⊢
    omega
  | cons k y ih =>
    have h := ih j (i :: x) k fun v hv => inner v (List.mem_cons_of_mem _ hv)
    simp only [List.reverse_cons, List.append_assoc, List.cons_append, List.nil_append]
    rw [← h]
    have := both_shift p.subsets (i :: x) (k :: y) j (inner j (by simp))
    have := sym j k
    simp only [joined, walk, charged] at *
    omega

theorem joined_comm (sym : ∀ a b, p.edge a b = p.edge b a) (i : Nat) (x : List Nat) (j : Nat) (y : List Nat) :
    p.joined i x j y = p.joined j y i x := by
  simp only [joined, sym i j, both_comm p.subsets (opens p.subsets (i :: x))]; omega

end Prices

/-! ### Least cost of the way home -/

/-- The least cost, the customer it goes to first, and the least cost over all others. -/
structure End where
  best : Int
  first : Option Nat
  other : Option Int

instance : Inhabited End := ⟨⟨0, none, none⟩⟩

def End.offer (e : End) (o : Int × Nat) : End :=
  if o.1 < e.best then ⟨o.1, some o.2, if e.first = some o.2 then e.other else some e.best⟩
  else if e.first = some o.2 then e
  else match e.other with
    | none => { e with other := some o.1 }
    | some w => if o.1 < w then { e with other := some o.1 } else e

/-- The entry is at most `v`, also when its first customer is not allowed and `k` is another one. -/
def End.Below (e : End) (v : Int) (k : Option Nat) : Prop :=
  e.best ≤ v ∧ (k ≠ e.first → ∃ w, e.other = some w ∧ w ≤ v)

theorem End.offer_keeps (e : End) (o : Int × Nat) (v : Int) (k : Option Nat) (h : e.Below v k) : (e.offer o).Below v k := by
  obtain ⟨h₁, h₂⟩ := h
  unfold End.offer
  split
  · refine ⟨by simp only; omega, ?_⟩
    intro hk
    simp only at hk ⊢
    split
    · rename_i same; exact h₂ (by rw [same]; exact hk)
    · exact ⟨_, rfl, h₁⟩
  · split
    · exact ⟨h₁, h₂⟩
    · split
      · rename_i none
        refine ⟨h₁, fun hk => ?_⟩
        obtain ⟨w, hw, _⟩ := h₂ hk
        rw [none] at hw; cases hw
      · rename_i w some
        split
        · refine ⟨h₁, fun hk => ?_⟩
          obtain ⟨u, hu, hv⟩ := h₂ hk
          rw [some] at hu; cases hu
          exact ⟨_, rfl, by omega⟩
        · exact ⟨h₁, h₂⟩

theorem End.offer_below (e : End) (o : Int × Nat) : (e.offer o).Below o.1 (some o.2) := by
  unfold End.offer
  split
  · exact ⟨by simp, fun h => absurd rfl h⟩
  · split
    · rename_i same; exact ⟨by omega, fun h => absurd same.symm h⟩
    · split
      · exact ⟨by simp only; omega, fun _ => ⟨_, rfl, by omega⟩⟩
      · split
        · exact ⟨by simp only; omega, fun _ => ⟨_, rfl, by omega⟩⟩
        · rename_i w some _
          exact ⟨by omega, fun _ => ⟨w, some, by omega⟩⟩

theorem End.fold_keeps (l : List (Int × Nat)) (e : End) (v : Int) (k : Option Nat) (h : e.Below v k) :
    (l.foldl End.offer e).Below v k := by
  induction l generalizing e with
  | nil => exact h
  | cons o l ih => exact ih _ (e.offer_keeps o v k h)

theorem End.fold_below (l : List (Int × Nat)) (e : End) (o : Int × Nat) (h : o ∈ l) :
    (l.foldl End.offer e).Below o.1 (some o.2) := by
  induction l generalizing e with
  | nil => simp at h
  | cons a l ih =>
    rcases List.mem_cons.mp h with rfl | h
    · exact End.fold_keeps l _ _ _ (e.offer_below o)
    · exact ih _ h

abbrev Row := List (Nat × End)

def Row.get (row : Row) (j : Nat) : End := (row.lookup j).getD default

theorem Row.get_map (l : List Nat) (f : Nat → End) (j : Nat) (h : j ∈ l) : Row.get (l.map fun i => (i, f i)) j = f j := by
  unfold Row.get
  induction l with
  | nil => simp at h
  | cons a l ih =>
    simp only [List.map_cons, List.lookup_cons]
    by_cases e : j = a
    · subst e; simp
    · have : (j == a) = false := by simpa using e
      rw [this]; exact ih (by simpa [e] using h)

namespace Prices

variable (p : Prices)

/-- Ends after `j` that go to `k` first. They do not turn straight back to `j` if `k` remembers it. -/
def offers (rows : List Row) (r j : Nat) : List (Int × Nat) :=
  p.customers.filterMap fun k =>
    if k ≠ j ∧ p.load k ≤ r then
      let e := (rows.getD (r - p.load k) []).get k
      (if p.near k j = true ∧ e.first = some j then e.other else some e.best).map fun v => (p.edge j k - p.price k + v, k)
    else none

/-- Row `r` has the least cost of ends that load at most `r`. -/
def rows : Nat → List Row
  | 0 => [p.customers.map fun j => (j, ⟨p.out j, none, none⟩)]
  | r + 1 => let before := rows r
    before ++ [p.customers.map fun j => (j, (p.offers before (r + 1) j).foldl End.offer ((before.getD r []).get j))]

theorem rows_length (r : Nat) : (p.rows r).length = r + 1 := by
  induction r with
  | zero => rfl
  | succ r ih => simp [rows, ih]

/-- What a row promises. -/
def Home (r : Nat) (row : Row) : Prop :=
  ∀ j ∈ p.customers, ∀ t : List Nat, (∀ v ∈ t, v ∈ p.customers) → (j :: t).Nodup → p.weight t ≤ r →
    (row.get j).Below (p.rest j t) t.head?

theorem rows_home (positive : ∀ v ∈ p.customers, 0 < p.load v) (r : Nat) :
    ∀ i, i ≤ r → p.Home i ((p.rows r).getD i []) := by
  induction r with
  | zero =>
    intro i hi j hj t ht _ hw
    obtain rfl : i = 0 := by omega
    cases t with
    | nil =>
      simp only [rows, List.getD_cons_zero]
      rw [Row.get_map _ _ _ hj]
      exact ⟨Int.le_refl _, fun h => absurd rfl h⟩
    | cons k t =>
      have := positive k (ht k (by simp))
      simp [weight] at hw; omega
  | succ r ih =>
    intro i hi
    have size := p.rows_length r
    by_cases old : i ≤ r
    · have : (p.rows (r + 1)).getD i [] = (p.rows r).getD i [] := by
        simp only [rows, List.getD_eq_getElem?_getD]
        rw [List.getElem?_append_left (by omega)]
      rw [this]; exact ih i old
    · obtain rfl : i = r + 1 := by omega
      have : (p.rows (r + 1)).getD (r + 1) [] =
          p.customers.map fun j => (j, (p.offers (p.rows r) (r + 1) j).foldl End.offer (((p.rows r).getD r []).get j)) := by
        simp only [rows, List.getD_eq_getElem?_getD]
        rw [List.getElem?_append_right (by omega), size]; simp
      rw [this]
      intro j hj t ht nodup hw
      rw [Row.get_map _ _ _ hj]
      cases t with
      | nil => exact End.fold_keeps _ _ _ _ (ih r (Nat.le_refl r) j hj [] ht nodup (by simp [weight]))
      | cons k t =>
        have hk := ht k (by simp)
        have pos := positive k hk
        have hw' : p.load k + p.weight t ≤ r + 1 := by simpa [weight] using hw
        obtain ⟨notin, nodup'⟩ := List.nodup_cons.mp nodup
        have kj : k ≠ j := fun h => notin (by simp [h])
        have jt : j ∉ t := fun h => notin (by simp [h])
        have h := ih (r + 1 - p.load k) (by omega) k hk t (fun v hv => ht v (by simp [hv])) nodup' (by omega)
        have : ∃ v, (v, k) ∈ p.offers (p.rows r) (r + 1) j ∧ v ≤ p.rest j (k :: t) := by
          unfold offers
          simp only [List.mem_filterMap]
          by_cases back : p.near k j = true ∧ (((p.rows r).getD (r + 1 - p.load k) []).get k).first = some j
          · obtain ⟨w, hw, le⟩ := h.2 (by
              rw [back.2]; intro e
              cases t with
              | nil => simp at e
              | cons a t => simp at e; exact jt (by simp [e]))
            refine ⟨p.edge j k - p.price k + w, ⟨k, hk, ?_⟩, by simp only [rest]; omega⟩
            rw [ite_eq_left ⟨kj, by omega⟩]; simp only [ite_eq_left back, hw, Option.map_some]
          · refine ⟨p.edge j k - p.price k + (((p.rows r).getD (r + 1 - p.load k) []).get k).best, ⟨k, hk, ?_⟩, ?_⟩
            · rw [ite_eq_left ⟨kj, by omega⟩]; simp only [ite_eq_right back, Option.map_some]
            · have := h.1; simp only [rest]; omega
        obtain ⟨v, hv, le⟩ := this
        obtain ⟨a, b⟩ := End.fold_below _ (((p.rows r).getD r []).get j) _ hv
        exact ⟨by simp only at a; omega, fun hk => by
          obtain ⟨w, hw, hl⟩ := b (by simpa using hk)
          exact ⟨w, hw, by simp only at hl; omega⟩⟩

end Prices

/-! ### Sweeps over loads -/

/- Items are handled by load, the lowest rank first. One is dropped when a kept one beats it. Kept ones
with a load within the reach are followed by their next items, which load more. -/
namespace Sweep

variable {α : Type} (load : α → Nat) (beats : α → α → Bool) (rank : α → Int) (next : α → List α) (reach : Nat)

def sift (kept : List α) : List α → List α
  | [] => kept
  | l :: g => if kept.any (fun a => beats a l) then sift kept g else sift (l :: kept) g

/-- All items of load `q`. The state has the kept items and those that wait. -/
def round (q : Nat) (s : List α × List α) : List α × List α :=
  let kept := sift beats s.1 ((s.2.filter fun l => load l == q).mergeSort fun a b => decide (rank a ≤ rank b))
  let fresh := kept.filter fun l => load l == q && decide (q ≤ reach)
  (kept, s.2.filter (fun l => load l != q) ++ fresh.flatMap next)

def run (first : List α) : Nat → List α × List α
  | 0 => ([], first)
  | q + 1 => round load beats rank next reach q (run first q)

theorem sift_keeps (g kept : List α) : ∀ a ∈ kept, a ∈ sift beats kept g := by
  induction g generalizing kept with
  | nil => intro a h; exact h
  | cons l g ih =>
    intro a h; simp only [sift]; split
    · exact ih kept a h
    · exact ih (l :: kept) a (by simp [h])

theorem sift_beats (self : ∀ a, beats a a = true) (g kept : List α) : ∀ l ∈ g, ∃ a ∈ sift beats kept g, beats a l = true := by
  induction g generalizing kept with
  | nil => intro l h; simp at h
  | cons x g ih =>
    intro l h; simp only [sift]
    rcases List.mem_cons.mp h with rfl | h <;> split
    · rename_i any
      obtain ⟨a, ha, hb⟩ := List.any_eq_true.mp any
      exact ⟨a, sift_keeps beats g kept a ha, hb⟩
    · exact ⟨l, sift_keeps beats g _ l (by simp), self l⟩
    · exact ih kept l h
    · exact ih _ l h

theorem sift_from (g kept : List α) : ∀ a ∈ sift beats kept g, a ∈ kept ∨ a ∈ g := by
  induction g generalizing kept with
  | nil => intro a h; exact Or.inl h
  | cons l g ih =>
    intro a h; simp only [sift] at h; split at h
    · rcases ih kept a h with h | h <;> simp [h]
    · rcases ih _ a h with h | h
      · rcases List.mem_cons.mp h with h | h <;> simp [h]
      · simp [h]

/-- What holds for the first items and carries over to next ones holds for all kept ones. -/
theorem run_from (good : α → Prop) (first : List α) (h₀ : ∀ l ∈ first, good l) (h₁ : ∀ l, good l → ∀ m ∈ next l, good m)
    (q : Nat) : (∀ l ∈ (run load beats rank next reach first q).1, good l) ∧
      ∀ l ∈ (run load beats rank next reach first q).2, good l := by
  induction q with
  | zero => exact ⟨by simp [run], h₀⟩
  | succ q ih =>
    have kept : ∀ l ∈ (run load beats rank next reach first (q + 1)).1, good l := by
      intro l hl
      rcases sift_from beats _ _ l hl with h | h
      · exact ih.1 l h
      · exact ih.2 l (by simp at h; exact h.1)
    refine ⟨kept, ?_⟩
    intro l hl
    simp only [run, round, List.mem_append, List.mem_filter, List.mem_flatMap] at hl
    rcases hl with ⟨h, _⟩ | ⟨a, ⟨ha, _⟩, h⟩
    · exact ih.2 l h
    · exact h₁ a (kept a ha) l h

/-- An item is beaten by a kept one, or waits. -/
def Seen (s : List α × List α) (l : α) : Prop := (∃ a ∈ s.1, beats a l = true) ∨ l ∈ s.2

structure Inv (first : List α) (q : Nat) (s : List α × List α) : Prop where
  done : ∀ l ∈ s.1, load l < q
  waits : ∀ l ∈ s.2, q ≤ load l
  starts : ∀ l ∈ first, Seen beats s l
  steps : ∀ l ∈ s.1, load l ≤ reach → ∀ m ∈ next l, Seen beats s m

theorem round_seen (self : ∀ a, beats a a = true) (q : Nat) (s : List α × List α) (l : α) (h : Seen beats s l) :
    Seen beats (round load beats rank next reach q s) l := by
  rcases h with ⟨a, ha, hb⟩ | h
  · exact Or.inl ⟨a, sift_keeps beats _ _ a ha, hb⟩
  · by_cases e : load l = q
    · left; exact sift_beats beats self _ _ l (by simp [h, e])
    · right; simp only [round, List.mem_append]; left; simp [h, e]

theorem run_inv (self : ∀ a, beats a a = true) (grows : ∀ l, ∀ m ∈ next l, load l < load m) (first : List α) (q : Nat) :
    Inv load beats next reach first q (run load beats rank next reach first q) := by
  induction q with
  | zero => exact ⟨by simp [run], fun _ _ => Nat.zero_le _, fun l hl => Or.inr hl, by simp [run]⟩
  | succ q ih =>
    simp only [run]
    generalize run load beats rank next reach first q = s at ih
    refine ⟨?_, ?_, fun l hl => round_seen load beats rank next reach self _ _ _ (ih.starts l hl), ?_⟩
    · intro l hl
      rcases sift_from beats _ _ l hl with h | h
      · have := ih.done l h; omega
      · simp at h; omega
    · intro l hl
      simp only [round, List.mem_append, List.mem_filter, List.mem_flatMap] at hl
      rcases hl with ⟨h, ne⟩ | ⟨a, ⟨_, ha⟩, h⟩
      · have := ih.waits l h; simp at ne; omega
      · have := grows a l h; simp at ha; omega
    · intro l hl small m hm
      rcases sift_from beats _ _ l hl with h | h
      · exact round_seen load beats rank next reach self _ _ _ (ih.steps l h small m hm)
      · right
        have e : load l = q := by simp at h; exact h.2
        simp only [round, List.mem_append, List.mem_flatMap, List.mem_filter]
        exact Or.inr ⟨l, ⟨hl, by simp [e]; omega⟩, hm⟩

/-- First items and next items below the limit are beaten by a kept one. -/
theorem run_table (self : ∀ a, beats a a = true) (grows : ∀ l, ∀ m ∈ next l, load l < load m) (first : List α) (limit : Nat) :
    (∀ l ∈ first, load l < limit → ∃ a ∈ (run load beats rank next reach first limit).1, beats a l = true) ∧
      ∀ l ∈ (run load beats rank next reach first limit).1, load l ≤ reach → ∀ m ∈ next l, load m < limit →
        ∃ a ∈ (run load beats rank next reach first limit).1, beats a m = true := by
  have inv := run_inv load beats rank next reach self grows first limit
  constructor
  · intro l hl fits
    rcases inv.starts l hl with h | h
    · exact h
    · have := inv.waits _ h; omega
  · intro l hl small m hm fits
    rcases inv.steps l hl small m hm with h | h
    · exact h
    · have := inv.waits _ h; omega

end Sweep

/-! ### Partial routes with dominance -/

structure Label where
  last : Nat
  load : Nat
  memory : List Nat
  opened : List Bool
  cost : Int

namespace Prices

variable (p : Prices)

def start (j : Nat) : Label := ⟨j, p.load j, [j], next p.subsets [] j, p.out j - p.price j⟩

def extend (l : Label) (k : Nat) : Label :=
  ⟨k, l.load + p.load k, k :: l.memory.filter (p.near k), next p.subsets l.opened k,
    l.cost + (p.edge l.last k - p.price k) + owed p.subsets l.opened k⟩

/-- The first partial route is no worse than the second one, whatever follows. -/
def beats (a b : Label) : Bool :=
  a.last == b.last && decide (a.load ≤ b.load) && a.memory.all (fun v => b.memory.contains v)
    && decide (a.cost + only p.subsets a.opened b.opened ≤ b.cost)

/-- Steps to customers outside the memory, within the capacity, that can still end at `gap`. -/
def allowed (home : Nat → Nat → Int) (gap : Int) (l : Label) (k : Nat) : Bool :=
  !l.memory.contains k && k != l.last && decide (l.load + p.load k ≤ p.capacity)
    && decide ((p.extend l k).cost + home (p.capacity - (l.load + p.load k)) k ≤ gap)

/-- All partial routes that the program keeps. They go on from loads within the reach. -/
def sweep (home : Nat → Nat → Int) (gap : Int) (reach : Nat) : List Label :=
  (Sweep.run Label.load p.beats Label.cost (fun l => (p.customers.filter (p.allowed home gap l)).map (p.extend l)) reach
    (p.customers.map p.start) (p.capacity + 1)).1

/-- Reduced costs of all routes that the program looks at. -/
def values (middle : Nat) (kept : List Label) : List Int :=
  let small := kept.filter fun l => decide (l.load ≤ middle)
  kept.map (fun l => l.cost + p.out l.last) ++
    (kept.filter fun l => decide (middle < l.load)).flatMap fun a => small.filterMap fun b =>
      if a.last ≠ b.last ∧ a.load + b.load ≤ p.capacity ∧ (a.memory.all fun v => !b.memory.contains v) = true then
        some (a.cost + p.edge a.last b.last + b.cost + both p.subsets a.opened b.opened)
      else none

/-- The least reduced cost of any route, or zero if none is below. -/
def least : Int :=
  let rows := p.rows p.capacity
  let middle := p.capacity / 2
  let home := fun r j => ((rows.getD r []).get j).best
  (p.values middle (p.sweep home (-1) middle)).foldl min 0

theorem beats_iff (a b : Label) : p.beats a b = true ↔ a.last = b.last ∧ a.load ≤ b.load ∧ (∀ v ∈ a.memory, v ∈ b.memory) ∧
    a.cost + only p.subsets a.opened b.opened ≤ b.cost := by
  simp [beats, and_assoc]

theorem beats_self (a : Label) : p.beats a a = true := by
  rw [beats_iff]; exact ⟨rfl, Nat.le_refl _, fun _ h => h, by rw [only_self]; omega⟩

/-- A label that is no worse than the partial route `j :: x`. -/
structure Covers (l : Label) (j : Nat) (x : List Nat) : Prop where
  last : l.last = j
  load : l.load ≤ p.weight (j :: x)
  memory : ∀ v ∈ l.memory, v ∈ j :: x
  cost : l.cost + only p.subsets l.opened (opens p.subsets (j :: x)) ≤ p.walk (j :: x) + charged p.subsets (j :: x)

theorem start_covers (j : Nat) : p.Covers (p.start j) j [] := by
  refine ⟨rfl, by simp [start, weight], by simp [start], ?_⟩
  simp only [start, next_nil, only_self, walk, charged, owed_empty]; omega

theorem beats_covers {a l : Label} {j : Nat} {x : List Nat} (h : p.beats a l = true) (c : p.Covers l j x) : p.Covers a j x := by
  obtain ⟨h₁, h₂, h₃, h₄⟩ := (p.beats_iff a l).mp h
  have := only_trans p.subsets a.opened l.opened (opens p.subsets (j :: x))
  exact ⟨h₁.trans c.last, Nat.le_trans h₂ c.load, fun v hv => c.memory v (h₃ v hv), by have := c.cost; omega⟩

theorem extend_covers {l : Label} {j : Nat} {x : List Nat} (c : p.Covers l j x) (k : Nat) : p.Covers (p.extend l k) k (j :: x) := by
  refine ⟨rfl, ?_, ?_, ?_⟩
  · have := c.load; simp only [extend, weight, List.map_cons, List.sum_cons] at *; omega
  · intro v hv
    simp only [extend, List.mem_cons, List.mem_filter] at hv
    rcases hv with rfl | ⟨hv, _⟩
    · simp
    · exact List.mem_cons_of_mem _ (c.memory v hv)
  · have := only_next p.subsets l.opened (opens p.subsets (j :: x)) k
    have := c.cost
    rw [next_opens] at *
    simp only [extend, c.last, walk, charged] at *
    omega

/-- What the sweep leaves behind. -/
structure Table (home : Nat → Nat → Int) (gap : Int) (reach : Nat) (kept : List Label) : Prop where
  starts : ∀ j ∈ p.customers, p.load j ≤ p.capacity → ∃ a ∈ kept, p.beats a (p.start j) = true
  steps : ∀ l ∈ kept, l.load ≤ reach → ∀ k ∈ p.customers, p.allowed home gap l k = true →
    ∃ a ∈ kept, p.beats a (p.extend l k) = true

theorem sweep_table (positive : ∀ v ∈ p.customers, 0 < p.load v) (home : Nat → Nat → Int) (gap : Int) (reach : Nat) :
    p.Table home gap reach (p.sweep home gap reach) := by
  obtain ⟨starts, steps⟩ := Sweep.run_table Label.load p.beats Label.cost
    (fun l => (p.customers.filter (p.allowed home gap l)).map (p.extend l)) reach p.beats_self
    (by
      intro l m hm
      simp only [List.mem_map, List.mem_filter] at hm
      obtain ⟨k, ⟨hk, _⟩, rfl⟩ := hm
      have := positive k hk; simp only [extend]; omega)
    (p.customers.map p.start) (p.capacity + 1)
  constructor
  · intro j hj fits
    exact starts _ (List.mem_map.mpr ⟨j, hj, rfl⟩) (by simp only [start]; omega)
  · intro l hl small k hk ok
    refine steps l hl small _ (List.mem_map.mpr ⟨k, List.mem_filter.mpr ⟨hk, ok⟩, rfl⟩) ?_
    simp only [allowed, Bool.and_eq_true, decide_eq_true_eq] at ok
    simp only [extend]; omega

section Search

variable {p} {home : Nat → Nat → Int} {gap : Int} {reach : Nat} {kept : List Label}

theorem weight_append (a b : List Nat) : p.weight (a ++ b) = p.weight a + p.weight b := by simp [weight]
theorem weight_reverse (a : List Nat) : p.weight a.reverse = p.weight a := by simp [weight]

/-- The next customer of a route up to `gap` is a step that the table has made. -/
theorem step_covered (t : p.Table home gap reach kept)
    (below : ∀ j ∈ p.customers, ∀ t : List Nat, (∀ v ∈ t, v ∈ p.customers) → (j :: t).Nodup → ∀ r, r ≤ p.capacity →
      p.weight t ≤ r → home r j ≤ p.rest j t)
    {l : Label} (hl : l ∈ kept) (small : l.load ≤ reach) {j : Nat} {x : List Nat} (c : p.Covers l j x) (k : Nat) (r : List Nat)
    (members : ∀ v ∈ r.reverse ++ k :: j :: x, v ∈ p.customers) (nodup : (r.reverse ++ k :: j :: x).Nodup)
    (fits : p.weight (r.reverse ++ k :: j :: x) ≤ p.capacity) (good : p.closed (r.reverse ++ k :: j :: x) ≤ gap) :
    ∃ a ∈ kept, p.Covers a k (j :: x) := by
  have hk : k ∈ p.customers := members k (by simp)
  have e := p.extend_covers c k
  obtain ⟨nr, nx, apart⟩ := List.nodup_append.mp nodup
  have fresh := (List.nodup_cons.mp nx).1
  have room : p.weight r + (l.load + p.load k) ≤ p.capacity := by
    have := e.load
    rw [weight_append, weight_reverse] at fits
    simp only [extend] at this; omega
  have way := below k hk r (fun v hv => members v (by simp [hv]))
    (List.nodup_cons.mpr ⟨fun h => apart k (by simp [h]) k (by simp) rfl, (List.reverse_perm _).nodup_iff.mp nr⟩)
    (p.capacity - (l.load + p.load k)) (by omega) (by omega)
  have total := p.walk_rest r k (j :: x)
  have := charged_append p.subsets r.reverse (k :: j :: x)
  have cost := e.cost
  have pay := only_nonneg p.subsets
  have := pay (p.extend l k).opened (opens p.subsets (k :: j :: x))
  have ok : p.allowed home gap l k = true := by
    simp only [allowed, Bool.and_eq_true, decide_eq_true_eq, Bool.not_eq_true', bne_iff_ne, ne_eq]
    refine ⟨⟨⟨?_, ?_⟩, by omega⟩, by omega⟩
    · have : k ∉ l.memory := fun h => fresh (c.memory k h)
      simpa using this
    · rw [c.last]; intro h; exact fresh (by simp [h])
  obtain ⟨a, ha, hb⟩ := t.steps l hl small k hk ok
  exact ⟨a, ha, p.beats_covers hb e⟩

/-- Every partial route within the reach, of a route up to `gap`, is covered. -/
theorem short_covered (t : p.Table home gap reach kept)
    (below : ∀ j ∈ p.customers, ∀ t : List Nat, (∀ v ∈ t, v ∈ p.customers) → (j :: t).Nodup → ∀ r, r ≤ p.capacity →
      p.weight t ≤ r → home r j ≤ p.rest j t) (x : List Nat) (j : Nat) (r : List Nat)
    (members : ∀ v ∈ r.reverse ++ j :: x, v ∈ p.customers) (nodup : (r.reverse ++ j :: x).Nodup)
    (fits : p.weight (r.reverse ++ j :: x) ≤ p.capacity) (good : p.closed (r.reverse ++ j :: x) ≤ gap)
    (small : p.weight x ≤ reach) : ∃ a ∈ kept, p.Covers a j x := by
  induction x generalizing j r with
  | nil =>
    obtain ⟨a, ha, hb⟩ := t.starts j (members j (by simp)) (by
      rw [weight_append] at fits; simp [weight] at fits; omega)
    exact ⟨a, ha, p.beats_covers hb (p.start_covers j)⟩
  | cons i x ih =>
    have shape : (j :: r).reverse ++ i :: x = r.reverse ++ j :: i :: x := by simp
    have less : p.weight x ≤ p.weight (i :: x) := by simp [weight]
    obtain ⟨l, hl, c⟩ := ih i (j :: r) (by rw [shape]; exact members) (by rw [shape]; exact nodup)
      (by rw [shape]; exact fits) (by rw [shape]; exact good) (by omega)
    exact step_covered t below hl (by have := c.load; omega) c j r members nodup fits good

/-- **The program looks at a value no higher than the cost of any route up to `gap`.** The label may still be
below half the capacity when the route itself is not. It then follows the route until it passes the half as well. -/
theorem route_covered (sym : ∀ a b, p.edge a b = p.edge b a)
    (inner : ∀ v ∈ p.customers, ∀ c ∈ p.subsets, c.set v = true → c.memory v = true) (half : p.capacity ≤ 2 * reach + 1)
    (t : p.Table home gap reach kept)
    (below : ∀ j ∈ p.customers, ∀ t : List Nat, (∀ v ∈ t, v ∈ p.customers) → (j :: t).Nodup → ∀ r, r ≤ p.capacity →
      p.weight t ≤ r → home r j ≤ p.rest j t) (r : List Nat) (j : Nat) (x : List Nat) (l : Label) (hl : l ∈ kept)
    (c : p.Covers l j x)
    (members : ∀ v ∈ r.reverse ++ j :: x, v ∈ p.customers) (nodup : (r.reverse ++ j :: x).Nodup)
    (fits : p.weight (r.reverse ++ j :: x) ≤ p.capacity) (good : p.closed (r.reverse ++ j :: x) ≤ gap) :
    ∃ v ∈ p.values reach kept, v ≤ p.closed (r.reverse ++ j :: x) := by
  have pay := only_nonneg p.subsets
  induction r generalizing j x l with
  | nil =>
    refine ⟨l.cost + p.out l.last, ?_, ?_⟩
    · simp only [values, List.mem_append, List.mem_map]; exact Or.inl ⟨l, hl, rfl⟩
    · have := c.cost
      have := pay l.opened (opens p.subsets (j :: x))
      simp only [List.reverse_nil, List.nil_append, closed, c.last]; omega
  | cons k r ih =>
    have shape : (k :: r).reverse ++ j :: x = r.reverse ++ k :: j :: x := by simp
    rw [shape] at members nodup fits good ⊢
    by_cases small : l.load ≤ reach
    · obtain ⟨a, ha, c'⟩ := step_covered t below hl small c k r members nodup fits good
      exact ih k (j :: x) a ha c' members nodup fits good
    · -- The other partial route comes from the end of the route.
      have cut := p.joined_closed sym r j x k fun v hv => inner v (members v (by
        rcases List.mem_cons.mp hv with rfl | hv <;> simp [*]))
      have turned := p.joined_closed sym x k r j fun v hv => inner v (members v (by
        rcases List.mem_cons.mp hv with rfl | hv <;> simp [*]))
      rw [p.joined_comm sym] at turned
      have flip : ((j :: x).reverse ++ k :: r) = (r.reverse ++ k :: j :: x).reverse := by simp
      have same : x.reverse ++ j :: k :: r = (j :: x).reverse ++ k :: r := by simp
      have load := c.load
      have fits' := fits
      rw [weight_append, weight_reverse] at fits'
      have parts : p.weight (k :: j :: x) = p.load k + p.weight (j :: x) := by simp [weight]
      have parts' : p.weight (k :: r) = p.load k + p.weight r := by simp [weight]
      obtain ⟨b, hb, d⟩ := short_covered t below r k (j :: x)
        (by rw [flip]; intro v hv; exact members v (List.mem_reverse.mp hv))
        (by rw [flip]; exact (List.reverse_perm _).nodup_iff.mpr nodup)
        (by rw [flip, weight_reverse]; exact fits)
        (by rw [← same, ← turned, cut]; exact good) (by omega)
      obtain ⟨_, nx, apart⟩ := List.nodup_append.mp nodup
      have kx := (List.nodup_cons.mp nx).1
      have separate : ∀ v ∈ j :: x, v ∉ k :: r := by
        intro v hv h
        rcases List.mem_cons.mp h with rfl | h
        · exact kx hv
        · exact apart v (by simp [h]) v (List.mem_cons_of_mem _ hv) rfl
      refine ⟨l.cost + p.edge l.last b.last + b.cost + both p.subsets l.opened b.opened, ?_, ?_⟩
      · simp only [values, List.mem_append, List.mem_flatMap, List.mem_filterMap, List.mem_filter, decide_eq_true_eq]
        refine Or.inr ⟨l, ⟨hl, by omega⟩, b, ⟨hb, by have := d.load; omega⟩, ?_⟩
        rw [ite_eq_left]
        refine ⟨?_, by have := d.load; omega, ?_⟩
        · rw [c.last, d.last]; intro h; exact kx (by simp [h])
        · rw [List.all_eq_true]; intro v hv
          have : v ∉ b.memory := fun h => separate v (c.memory v hv) (d.memory v h)
          simpa using this
      · rw [← cut]
        have := both_le p.subsets l.opened b.opened (opens p.subsets (j :: x)) (opens p.subsets (k :: r))
        have := c.cost
        have := d.cost
        simp only [joined, c.last, d.last]; omega

end Search

theorem foldl_min (l : List Int) (a : Int) : l.foldl min a ≤ a ∧ ∀ v ∈ l, l.foldl min a ≤ v := by
  induction l generalizing a with
  | nil => simp
  | cons x l ih =>
    obtain ⟨h₁, h₂⟩ := ih (min a x)
    simp only [List.foldl_cons]
    refine ⟨by omega, ?_⟩
    intro v hv
    rcases List.mem_cons.mp hv with rfl | hv
    · omega
    · exact h₂ v hv

/-- **If the program finds nothing below zero, no route within the capacity costs less than zero.** -/
theorem least_sound (positive : ∀ v ∈ p.customers, 0 < p.load v) (sym : ∀ a b, p.edge a b = p.edge b a)
    (inner : ∀ v ∈ p.customers, ∀ c ∈ p.subsets, c.set v = true → c.memory v = true) (found : 0 ≤ p.least)
    (r : List Nat) (members : ∀ v ∈ r, v ∈ p.customers) (nodup : r.Nodup) (fits : p.weight r ≤ p.capacity) :
    0 ≤ p.closed r.reverse := by
  cases r with
  | nil => simp [closed]
  | cons j r =>
    by_cases good : p.closed (r.reverse ++ [j]) ≤ -1
    · have below : ∀ j ∈ p.customers, ∀ t : List Nat, (∀ v ∈ t, v ∈ p.customers) → (j :: t).Nodup → ∀ r, r ≤ p.capacity →
          p.weight t ≤ r → (((p.rows p.capacity).getD r []).get j).best ≤ p.rest j t :=
        fun j hj t ht nd r hr hw => (p.rows_home positive p.capacity r hr j hj t ht nd hw).1
      have table := p.sweep_table positive (fun r j => (((p.rows p.capacity).getD r []).get j).best) (-1) (p.capacity / 2)
      have members' : ∀ v ∈ r.reverse ++ [j], v ∈ p.customers := fun v hv => members v (by simpa [or_comm] using hv)
      have nodup' : (r.reverse ++ [j]).Nodup := by
        have := (List.reverse_perm _).nodup_iff.mpr nodup; simpa using this
      have fits' : p.weight (r.reverse ++ [j]) ≤ p.capacity := by
        have := weight_reverse (p := p) (j :: r); rw [List.reverse_cons] at this; omega
      obtain ⟨a, ha, hb⟩ := table.starts j (members j (by simp)) (by simp [weight] at fits; omega)
      obtain ⟨v, hv, le⟩ := route_covered sym inner (by omega) table below r j [] a ha
        (p.beats_covers hb (p.start_covers j)) members' nodup' fits' good
      have := (foldl_min _ 0).2 v hv
      unfold least at found
      simp only at found
      omega
    · rw [List.reverse_cons]; omega

end Prices

/-! ### From evidence to the program and back -/

/-- Length of the way from customer `i` along a route to the depot. -/
def way (dist : Nat → Nat → Int) (back : Nat → Int) : Nat → Route → Int
  | i, [] => back i
  | i, k :: r => dist i k + way dist back k r

def tour (dist : Nat → Nat → Int) (back : Nat → Int) : Route → Int
  | [] => 0
  | k :: r => back k + way dist back k r

/-- Prices for crossings: those of the cuts, and of the sides on the path, negative for "at most". -/
def walls (e : Evidence) (path : List Side) : List (Members × Int) :=
  e.cuts.map (fun c => (c.set, (c.price : Int))) ++
    (path.zip e.sides).map fun x => (x.1.set, if x.1.most then -(x.2 : Int) else x.2)

def toll (ws : List (Members × Int)) (a b : Nat) : Int := total (fun w => w.2 * if w.1 a = w.1 b then 0 else 1) ws
def gate (ws : List (Members × Int)) (a : Nat) : Int := total (fun w => w.2 * if w.1 a then 1 else 0) ws

/-- Loads are counted in units of their greatest common divisor. -/
def unit (customers : List Nat) (demand : Nat → Nat) : Nat := customers.foldr (fun v g => Nat.gcd (demand v) g) 0

def pricesOf (customers : List Nat) (demand : Nat → Nat) (capacity : Nat) (dist : Nat → Nat → Int) (back : Nat → Int)
    (e : Evidence) (near : Nat → Members) (path : List Side) : Prices where
  customers := customers
  capacity := capacity / unit customers demand
  load v := demand v / unit customers demand
  out a := e.scale * back a - gate (walls e path) a
  edge a b := e.scale * dist a b - toll (walls e path) a b
  price := e.price
  near := near
  subsets := e.subsets

theorem total_zero {α : Type} (f : α → Int) (l : List α) (h : ∀ a, f a = 0) : total f l = 0 := by
  induction l with
  | nil => rfl
  | cons a l ih => simp only [total, h, ih]; rfl

theorem total_map {α β : Type} (f : β → Int) (g : α → β) (l : List α) : total f (l.map g) = total (fun a => f (g a)) l := by
  induction l with
  | nil => rfl
  | cons a l ih => simp only [List.map_cons, total, ih]

theorem walls_pay (e : Evidence) (path : List Side) (r : Route) :
    total (fun w => w.2 * cross w.1 r) (walls e path) = cutsPay e.cuts r + sidesPay (path.zip e.sides) r := by
  unfold walls cutsPay sidesPay
  rw [total_append, total_map, total_map]
  congr 2
  funext x
  cases x.1.most <;> simp [Int.neg_mul]

theorem seconds_step (c : Subset) (o : Bool) (v : Nat) (r : Route) :
    c.price * seconds c.set c.memory o (v :: r) = fee c (second c o v) + c.price * seconds c.set c.memory (turn c o v) r := by
  unfold second turn fee
  simp only [seconds]
  cases c.set v <;> cases o <;> cases c.memory v <;> simp [Int.mul_add]

/-- The charges of a route are those that a plan pays for second visits. -/
theorem charged_seconds (l : List Subset) (r : Route) (x : List Nat) :
    charged l (r.reverse ++ x) = charged l x + total (fun c => c.price * seconds c.set c.memory (after c x) r) l := by
  induction r generalizing x with
  | nil => simp only [List.reverse_nil, List.nil_append, seconds, Int.mul_zero]; rw [total_zero _ _ fun _ => rfl]; omega
  | cons v r ih =>
    have h := ih (v :: x)
    have owe : owed l (opens l x) v = total (fun c => fee c (second c (after c x) v)) l := by
      clear h ih
      induction l with
      | nil => rfl
      | cons c l ih => simp only [opens, List.map_cons, owed, List.headD_cons, List.tail_cons, total] at ih ⊢; rw [ih]
    simp only [List.reverse_cons, List.append_assoc, List.cons_append, List.nil_append, h, charged, owe, seconds_step, after]
    rw [total_add]; omega

section Link

variable {customers : List Nat} {demand : Nat → Nat} {capacity : Nat} {dist : Nat → Nat → Int} {back : Nat → Int}

theorem rest_way (e : Evidence) (near : Nat → Members) (path : List Side) (r : Route) (i : Nat) :
    (pricesOf customers demand capacity dist back e near path).rest i r = e.scale * way dist back i r - total e.price r
      - total (fun w => w.2 * crossFrom w.1 (w.1 i) r) (walls e path) := by
  induction r generalizing i with
  | nil => simp only [Prices.rest, pricesOf, way, total, crossFrom, gate]; omega
  | cons k r ih =>
    have split : total (fun w => w.2 * crossFrom w.1 (w.1 i) (k :: r)) (walls e path)
        = toll (walls e path) i k + total (fun w => w.2 * crossFrom w.1 (w.1 k) r) (walls e path) := by
      unfold toll; rw [← total_add]; congr 1; funext w; simp only [crossFrom, Int.mul_add]
    simp only [Prices.rest, ih, split, way, total, Int.mul_add]
    simp only [pricesOf]; omega

/-- **The reduced cost in the program is the length of the route less what it collects.** -/
theorem closed_tour (e : Evidence) (near : Nat → Members) (path : List Side) (r : Route) :
    (pricesOf customers demand capacity dist back e near path).closed r.reverse
      = e.scale * tour dist back r - e.pay path r := by
  have pays := walls_pay e path r
  have fees := charged_seconds e.subsets r []
  unfold Evidence.pay subsetsPay
  cases r with
  | nil =>
    have : total (fun w => w.2 * cross w.1 []) (walls e path) = 0 := total_zero _ _ fun w => by simp [cross, crossFrom]
    have : total (fun c => (c.price : Int) * seconds c.set c.memory false []) e.subsets = 0 := total_zero _ _ fun c => by simp [seconds]
    simp only [List.reverse_nil, Prices.closed, tour, total]; omega
  | cons k r =>
    have h := (pricesOf customers demand capacity dist back e near path).walk_rest r k []
    have split : total (fun w => w.2 * cross w.1 (k :: r)) (walls e path)
        = gate (walls e path) k + total (fun w => w.2 * crossFrom w.1 (w.1 k) r) (walls e path) := by
      unfold gate; rw [← total_add]; congr 1; funext w
      simp only [cross, crossFrom, Int.mul_add]; cases w.1 k <;> simp
    rw [rest_way] at h
    simp only [List.reverse_cons, after, charged, List.append_nil] at h fees ⊢
    rw [h]
    simp only [Prices.walk, tour, total, Int.mul_add]
    simp only [pricesOf] at *
    omega

theorem unit_dvd (customers : List Nat) (demand : Nat → Nat) : ∀ v ∈ customers, unit customers demand ∣ demand v := by
  induction customers with
  | nil => intro v h; simp at h
  | cons a l ih =>
    intro v h
    simp only [unit, List.foldr_cons]
    rcases List.mem_cons.mp h with rfl | h
    · exact Nat.gcd_dvd_left _ _
    · exact Nat.dvd_trans (Nat.gcd_dvd_right _ _) (ih v h)

theorem weight_units (u : Nat) (r : Route) (fits : total (fun v => (demand v : Int)) r ≤ capacity) :
    (r.map fun v => demand v / u).sum ≤ capacity / u := by
  rcases Nat.eq_zero_or_pos u with rfl | pos
  · have : (r.map fun v => demand v / 0).sum = 0 := by
      clear fits
      induction r with
      | nil => rfl
      | cons a r ih => rw [List.map_cons, List.sum_cons, ih, Nat.div_zero]
    omega
  · rw [Nat.le_div_iff_mul_le pos]
    have : ((r.map fun v => demand v / u).sum * u : Nat) ≤ total (fun v => (demand v : Int)) r := by
      clear fits
      induction r with
      | nil => simp [total]
      | cons a r ih =>
        have := Nat.div_mul_le_self (demand a) u
        simp only [List.map_cons, List.sum_cons, total, Nat.add_mul]; omega
    omega

/-- All tests of the checker for one leaf. -/
def leafCheck (customers : List Nat) (demand : Nat → Nat) (capacity : Nat) (dist : Nat → Nat → Int) (back : Nat → Int)
    (e : Evidence) (near : Nat → Members) (path : List Side) : Bool :=
  decide (0 < e.scale) && customers.all (fun v => decide (0 < demand v))
    && e.cuts.all (fun c => decide (capacity * (c.need - 1) < total (load demand c.set) customers))
    && e.subsets.all (fun c => decide (total (one c.set) customers ≤ c.size) && customers.all fun v => !c.set v || c.memory v)
    && decide (0 ≤ (pricesOf customers demand capacity dist back e near path).least)

/-- **A leaf that passes is valid.** -/
theorem leaf_valid (sym : ∀ a b, dist a b = dist b a) (e : Evidence) (near : Nat → Members) (path : List Side)
    (ok : leafCheck customers demand capacity dist back e near path = true) :
    0 < e.scale ∧ e.Valid customers demand capacity (tour dist back) path := by
  simp only [leafCheck, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true, Bool.or_eq_true, Bool.not_eq_true'] at ok
  obtain ⟨⟨⟨⟨scale, positive⟩, needs⟩, subsets⟩, found⟩ := ok
  refine ⟨scale, needs, fun c hc => (subsets c hc).1, ?_⟩
  intro r fits nodup members
  have h := (pricesOf customers demand capacity dist back e near path).least_sound
    (fun v hv => Nat.div_pos (Nat.le_of_dvd (positive v hv) (unit_dvd _ _ v hv)) (Nat.pos_of_dvd_of_pos (unit_dvd _ _ v hv) (positive v hv)))
    (fun a b => by simp only [pricesOf, toll, sym a b, eq_comm])
    (fun v hv c hc hs => by rcases (subsets c hc).2 v hv with h | h
                            · rw [h] at hs; cases hs
                            · exact h)
    found r members nodup (weight_units _ r fits)
  rw [closed_tour] at h
  omega

/-- Evidence as the checker reads it: a tree of splits with prices and neighbours at the leaves. -/
inductive Steps where
  | leaf (e : Evidence) (near : Nat → Members)
  | split (set : Members) (k : Int) (low high : Steps)

def Steps.tree : Steps → Tree
  | .leaf e _ => .leaf e
  | .split s k low high => .split s k low.tree high.tree

def Steps.check (customers : List Nat) (demand : Nat → Nat) (capacity : Nat) (dist : Nat → Nat → Int) (back : Nat → Int) :
    Steps → List Side → Bool
  | .leaf e near, path => leafCheck customers demand capacity dist back e near path
  | .split s k low high, path => low.check customers demand capacity dist back (path ++ [⟨s, k, true⟩])
      && high.check customers demand capacity dist back (path ++ [⟨s, k, false⟩])

theorem steps_valid (sym : ∀ a b, dist a b = dist b a) (t : Steps) (path : List Side)
    (ok : t.check customers demand capacity dist back path = true) :
    t.tree.Valid customers demand capacity (tour dist back) path := by
  induction t generalizing path with
  | leaf e near => exact leaf_valid sym e near path ok
  | split s k low high il ih =>
    simp only [Steps.check, Bool.and_eq_true] at ok
    exact ⟨il _ ok.1, ih _ ok.2⟩

/-- **Evidence that passes the check bounds the length of every plan.** -/
theorem checked_bound (p : Plan customers demand capacity) (unique : customers.Nodup) (sym : ∀ a b, dist a b = dist b a)
    (t : Steps) (ok : t.check customers demand capacity dist back [] = true) :
    t.tree.bound customers [] ≤ total (tour dist back) p.routes :=
  tree_bound p unique _ t.tree (steps_valid sym t [] ok)

/-- A plan as long as the bound of such evidence is optimal. -/
theorem checked_optimal (p : Plan customers demand capacity) (unique : customers.Nodup) (sym : ∀ a b, dist a b = dist b a)
    (t : Steps) (ok : t.check customers demand capacity dist back [] = true)
    (tight : total (tour dist back) p.routes = t.tree.bound customers []) :
    ∀ q : Plan customers demand capacity, total (tour dist back) p.routes ≤ total (tour dist back) q.routes :=
  tree_optimal p unique _ t.tree (steps_valid sym t [] ok) tight

end Link

end OptimizeProofs.RoutePricing

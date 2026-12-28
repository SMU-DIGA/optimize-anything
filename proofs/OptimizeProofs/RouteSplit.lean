import OptimizeProofs.TourInsertion

/-!
How far a vehicle plan can be from the best one, for every input.

A tour through all customers is cut into routes by load. The cut may start at `Q` places, where `Q`
is the capacity. A customer with demand `q` is at a cut for exactly `q` of them, and then costs at
most four times its distance to the depot. So one of the places is good (iterated tour partitioning,
Haimovich and Rinnooy Kan 1985, Altinkemer and Gavish 1987, here in a simple form with a weaker
factor). With the tour by insertion the plan costs at most four times the best one.
-/

namespace OptimizeProofs.RouteSplit

open TourInsertion

variable {V : Type}

/-- A customer whose load reaches the end of the vehicle gets a route of its own. `r` is the load so far. -/
def split (q : V → Nat) (Q : Nat) : Nat → List V → List V × List (List V)
  | _, [] => ([], [])
  | r, c :: cs =>
    if r + q c < Q then (c :: (split q Q (r + q c) cs).1, (split q Q (r + q c) cs).2)
    else ([], [c] :: (split q Q (r + q c - Q) cs).1 :: (split q Q (r + q c - Q) cs).2)

def load (q : V → Nat) : List V → Nat
  | [] => 0
  | c :: cs => q c + load q cs

/-- Every route starts and ends at the depot `o`. -/
def cost (d : V → V → Rat) (o : V) : List (List V) → Rat
  | [] => 0
  | l :: ls => closed d (o :: l) + cost d o ls

theorem split_once (q : V → Nat) (Q : Nat) : ∀ (cs : List V) (r : Nat), (split q Q r cs).1 ++ (split q Q r cs).2.flatten = cs
  | [], _ => rfl
  | c :: cs, r => by
    simp only [split]
    split
    · simp [split_once q Q cs (r + q c)]
    · simpa using split_once q Q cs (r + q c - Q)

theorem split_load (q : V → Nat) (Q : Nat) : ∀ (cs : List V) (r : Nat), r < Q → (∀ c ∈ cs, q c ≤ Q) →
    r + load q (split q Q r cs).1 < Q ∧ ∀ l ∈ (split q Q r cs).2, load q l ≤ Q
  | [], r, h, _ => by simp [split, load, h]
  | c :: cs, r, h, fit => by
    have hc := fit c (by simp)
    have rest : ∀ x ∈ cs, q x ≤ Q := fun x hx => fit x (by simp [hx])
    simp only [split]
    split
    · next lt =>
      have ih := split_load q Q cs (r + q c) lt rest
      exact ⟨by simp only [load]; omega, ih.2⟩
    · next ge =>
      have ih := split_load q Q cs (r + q c - Q) (by omega) rest
      refine ⟨by simpa [load] using h, fun l hl => ?_⟩
      simp only [List.mem_cons] at hl
      rcases hl with rfl | rfl | hl
      · simpa [load] using hc
      · omega
      · exact ih.2 l hl

/-- What the customers at a cut cost more, with weight `w`. -/
def extra (q : V → Nat) (Q : Nat) (w : V → Rat) : Nat → List V → Rat
  | _, [] => 0
  | r, c :: cs => if r + q c < Q then extra q Q w (r + q c) cs else w c + extra q Q w (r + q c - Q) cs

theorem split_cost {d : V → V → Rat} {τ : Rat} {o : V} (sym : ∀ x y, d x y = d y x) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ)
    (q : V → Nat) (Q : Nat) : ∀ (cs : List V) (r : Nat) (p : V),
      len d (p :: (split q Q r cs).1 ++ [o]) + cost d o (split q Q r cs).2 ≤
        len d (p :: cs ++ [o]) + extra q Q (fun c => 4 * d o c + 2 * τ) r cs
  | [], r, p => by simp [split, cost, extra]
  | c :: cs, r, p => by
    simp only [split, extra]
    split
    · have ih := split_cost (o := o) sym tri q Q cs (r + q c) c
      simp only [List.cons_append, len] at *; grind
    · have ih := split_cost (o := o) sym tri q Q cs (r + q c - Q) o
      have skip : len d (o :: cs ++ [o]) ≤ d o c + len d (c :: cs ++ [o]) + τ := by
        cases cs with
        | nil => have := tri o c o; simp only [List.cons_append, List.nil_append, len]; grind
        | cons y cs => have := tri o c y; simp only [List.cons_append, len]; grind
      have back := tri p c o
      have := sym c o
      simp only [cost, closed, List.cons_append, List.nil_append, len] at *
      grind

/-! Averages over the places. -/

def sumTo (f : Nat → Rat) : Nat → Rat
  | 0 => 0
  | n + 1 => sumTo f n + f n

theorem sumTo_add (f : Nat → Rat) (a : Nat) : ∀ b, sumTo f (a + b) = sumTo f a + sumTo (fun i => f (a + i)) b
  | 0 => by simp [sumTo]; grind
  | b + 1 => by show sumTo f (a + b) + f (a + b) = _; rw [sumTo_add f a b]; simp only [sumTo]; grind

theorem sumTo_congr {f g : Nat → Rat} : ∀ {n : Nat}, (∀ i, i < n → f i = g i) → sumTo f n = sumTo g n
  | 0, _ => rfl
  | n + 1, h => by simp only [sumTo]; rw [sumTo_congr (fun i hi => h i (by omega)), h n (by omega)]

theorem sumTo_plus (f g : Nat → Rat) : ∀ n, sumTo (fun i => f i + g i) n = sumTo f n + sumTo g n
  | 0 => by simp [sumTo]; grind
  | n + 1 => by simp only [sumTo, sumTo_plus f g n]; grind

theorem sumTo_const (r : Rat) : ∀ n : Nat, sumTo (fun _ => r) n = n * r
  | 0 => by simp [sumTo]
  | n + 1 => by simp only [sumTo, sumTo_const r n]; push_cast; grind

theorem best_place {f : Nat → Rat} {b : Rat} : ∀ {n : Nat}, 0 < n → sumTo f n ≤ n * b → ∃ i, i < n ∧ f i ≤ b
  | 0, h, _ => by omega
  | n + 1, _, h => by
    by_cases c : f n ≤ b
    · exact ⟨n, by omega, c⟩
    · simp only [sumTo] at h
      by_cases z : n = 0
      · subst z; simp [sumTo] at h; grind
      · obtain ⟨i, hi, le⟩ := best_place (f := f) (n := n) (b := b) (by omega) (by push_cast at h; grind)
        exact ⟨i, by omega, le⟩

def weigh (q : V → Nat) (w : V → Rat) : List V → Rat
  | [] => 0
  | c :: cs => q c * w c + weigh q w cs

/-- Over all places a customer is at a cut exactly as often as its demand says. -/
theorem extra_sum {q : V → Nat} {Q : Nat} (w : V → Rat) : ∀ (cs : List V), (∀ c ∈ cs, q c ≤ Q) →
    sumTo (fun r => extra q Q w r cs) Q = weigh q w cs
  | [], _ => by simp only [extra, weigh]; rw [sumTo_const]; grind
  | c :: cs, fit => by
    have hc := fit c (by simp)
    have ih := extra_sum w cs (fun x hx => fit x (by simp [hx]))
    obtain ⟨a, ha⟩ : ∃ a, Q = a + q c := ⟨Q - q c, by omega⟩
    have first : sumTo (fun r => extra q Q w r (c :: cs)) a = sumTo (fun r => extra q Q w (q c + r) cs) a :=
      sumTo_congr (fun i hi => by
        have : i + q c < Q := by omega
        simp only [extra, this, ite_true, Nat.add_comm])
    have second : sumTo (fun r => extra q Q w (a + r) (c :: cs)) (q c) = sumTo (fun r => w c + extra q Q w r cs) (q c) :=
      sumTo_congr (fun i hi => by
        have : ¬ a + i + q c < Q := by omega
        have e : a + i + q c - Q = i := by omega
        simp only [extra, this, ite_false, e])
    have whole : sumTo (fun r => extra q Q w r cs) Q = sumTo (fun r => extra q Q w r cs) (q c) + sumTo (fun r => extra q Q w (q c + r) cs) a := by
      rw [← sumTo_add]; congr 1; omega
    have parts : sumTo (fun r => extra q Q w r (c :: cs)) Q =
        sumTo (fun r => extra q Q w r (c :: cs)) a + sumTo (fun r => extra q Q w (a + r) (c :: cs)) (q c) := by
      rw [← sumTo_add]; congr 1
    rw [parts, first, second, sumTo_plus, sumTo_const]
    simp only [weigh]; grind

/-- **Cutting a tour.** One of the `Q` places gives routes within the capacity that visit every customer once and cost at
most the tour and a share of the ways to the depot. -/
theorem split_good {d : V → V → Rat} {τ : Rat} {o : V} (sym : ∀ x y, d x y = d y x) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ)
    {q : V → Nat} {Q : Nat} (pos : 0 < Q) {cs : List V} (fit : ∀ c ∈ cs, q c ≤ Q) :
    ∃ r, r < Q ∧ (∀ l ∈ (split q Q r cs).1 :: (split q Q r cs).2, load q l ≤ Q) ∧
      ((split q Q r cs).1 :: (split q Q r cs).2).flatten = cs ∧
      Q * cost d o ((split q Q r cs).1 :: (split q Q r cs).2) ≤ Q * closed d (o :: cs) + weigh q (fun c => 4 * d o c + 2 * τ) cs := by
  have Q0 : (0 : Rat) < Q := by exact_mod_cast pos
  have e := extra_sum (fun c => 4 * d o c + 2 * τ) cs fit
  generalize hw : weigh q (fun c => 4 * d o c + 2 * τ) cs = W at *
  obtain ⟨r, hr, le⟩ := best_place (f := fun r => extra q Q (fun c => 4 * d o c + 2 * τ) r cs) (b := W * (1 / Q)) pos (by
    rw [e]; have : (Q : Rat) * (W * (1 / Q)) = W := by grind
    rw [this]; exact Rat.le_refl)
  have loads := split_load q Q cs r hr fit
  refine ⟨r, hr, fun l hl => ?_, by simpa using split_once q Q cs r, ?_⟩
  · rcases List.mem_cons.mp hl with rfl | hl
    · omega
    · exact loads.2 l hl
  · have c := split_cost (o := o) sym tri q Q cs r o
    have := Rat.mul_le_mul_of_nonneg_left (Rat.le_trans c (Rat.add_le_add_left.mpr le)) (Rat.le_of_lt Q0)
    have back : (Q : Rat) * (len d (o :: cs ++ [o]) + W * (1 / Q)) = Q * len d (o :: cs ++ [o]) + W := by grind
    rw [back] at this
    simpa [cost, closed] using this

/-! What every plan has to pay. -/

/-- The straight way is no longer than a path, up to the defect at every stop. -/
theorem direct {d : V → V → Rat} {τ : Rat} (tri : ∀ x y z, d x z ≤ d x y + d y z + τ) (y : V) :
    ∀ (a : List V) (x : V), d x y ≤ len d (x :: a ++ [y]) + τ * a.length
  | [], x => by simp [len]; grind
  | z :: a, x => by
    have := direct tri y a z
    have := tri x z y
    simp only [List.cons_append, len, List.length_cons] at *; push_cast; grind

/-- A route is at least as long as the way to any of its customers and back. -/
theorem route_far {d : V → V → Rat} {τ : Rat} {o : V} (sym : ∀ x y, d x y = d y x) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ)
    {l : List V} {c : V} (hc : c ∈ l) (nonneg : 0 ≤ τ) : 2 * d o c ≤ closed d (o :: l) + τ * l.length := by
  obtain ⟨a, b, rfl⟩ := List.append_of_mem hc
  have there := direct tri c a o
  have back := direct tri o b c
  have join : closed d (o :: (a ++ c :: b)) = len d (o :: a ++ [c]) + len d (c :: b ++ [o]) := by
    have next : ∃ y e, b ++ [o] = y :: e := by cases b <;> simp
    obtain ⟨y, e, h⟩ := next
    simp only [closed, List.cons_append, List.append_assoc]
    rw [h, ← List.cons_append, len_join, List.cons_append]
    simp only [len]; grind
  have := sym c o
  rw [join]; simp only [List.length_append, List.length_cons]; push_cast; grind

theorem weigh_le {d : V → V → Rat} {τ : Rat} {o : V} (sym : ∀ x y, d x y = d y x) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ)
    (nonneg : 0 ≤ τ) {q : V → Nat} {l : List V} : ∀ {k : List V}, (∀ c ∈ k, c ∈ l) →
      2 * weigh q (d o) k ≤ load q k * (closed d (o :: l) + τ * l.length)
  | [], _ => by simp [weigh, load]
  | c :: k, sub => by
    have ih := weigh_le (o := o) (q := q) (k := k) sym tri nonneg (fun x hx => sub x (by simp [hx]))
    have far := Rat.mul_le_mul_of_nonneg_left (route_far (o := o) sym tri (sub c (by simp)) nonneg)
      (by exact_mod_cast Nat.zero_le (q c) : (0 : Rat) ≤ q c)
    simp only [weigh, load]; push_cast; grind

theorem weigh_append (q : V → Nat) (w : V → Rat) (b : List V) : ∀ a, weigh q w (a ++ b) = weigh q w a + weigh q w b
  | [] => by simp [weigh]; grind
  | c :: a => by simp only [List.cons_append, weigh, weigh_append q w b a]; grind

theorem weigh_perm (q : V → Nat) (w : V → Rat) {a b : List V} (h : a.Perm b) : weigh q w a = weigh q w b := by
  induction h with
  | nil => rfl
  | cons x _ ih => simp only [weigh, ih]
  | swap x y l => simp only [weigh]; grind
  | trans _ _ h1 h2 => rw [h1, h2]

/-- First bound: vehicles have to bring the load to where it goes. -/
theorem far_bound {d : V → V → Rat} {τ : Rat} {o : V} (sym : ∀ x y, d x y = d y x) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ)
    (pos : ∀ x y, 0 ≤ d x y) (nonneg : 0 ≤ τ) {q : V → Nat} {Q : Nat} : ∀ {ls : List (List V)}, (∀ l ∈ ls, load q l ≤ Q) →
      2 * weigh q (d o) ls.flatten ≤ Q * (cost d o ls + τ * ls.flatten.length)
  | [], _ => by simp [weigh, cost]; grind
  | l :: ls, fit => by
    have ih := far_bound (o := o) sym tri pos nonneg (ls := ls) (fun x hx => fit x (by simp [hx]))
    have one := weigh_le (o := o) (q := q) sym tri nonneg (l := l) (k := l) (fun _ h => h)
    have room : (load q l : Rat) ≤ Q := by exact_mod_cast fit l (by simp)
    have c0 : 0 ≤ closed d (o :: l) := len_nonneg pos _
    have n0 : 0 ≤ τ * (l.length : Rat) := Rat.mul_nonneg nonneg (by exact_mod_cast Nat.zero_le _)
    have := Rat.mul_le_mul_of_nonneg_right room (Rat.add_nonneg c0 n0)
    simp only [List.flatten_cons, weigh_append, cost, List.length_append]; push_cast; grind

/-- Second bound: the routes one after the other are a tour. -/
theorem tour_bound {d : V → V → Rat} {τ : Rat} {o : V} (zero : ∀ x, d x x = 0) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ) (nonneg : 0 ≤ τ) :
    ∀ (ls : List (List V)), closed d (o :: ls.flatten) ≤ cost d o ls + τ * ls.flatten.length
  | [] => by simp [closed, len, cost, zero]
  | l :: ls => by
    have ih := tour_bound (o := o) zero tri nonneg ls
    rcases List.eq_nil_or_concat l with rfl | ⟨a, y, e⟩
    · simp only [List.flatten_cons, List.nil_append, cost]
      have : closed d [o] = 0 := by simp [closed, len, zero]; grind
      rw [this]; grind
    · have e : l = a ++ [y] := by simpa using e
      subst e
      obtain ⟨z, t, h⟩ : ∃ z t, ls.flatten ++ [o] = z :: t := by cases ls.flatten <;> simp
      have whole : closed d (o :: ((a ++ [y]) :: ls).flatten) = len d (o :: a ++ [y]) + d y z + len d (z :: t) := by
        simp only [closed, List.flatten_cons, List.cons_append, List.append_assoc, List.nil_append]
        rw [h, ← List.cons_append, len_join, List.cons_append]
      have first : closed d (o :: (a ++ [y])) = len d (o :: a ++ [y]) + d y o := by
        simp only [closed, List.cons_append, List.append_assoc, List.nil_append]
        rw [← List.cons_append, len_join]; simp only [List.cons_append, len]; grind
      have rest : closed d (o :: ls.flatten) = d o z + len d (z :: t) := by
        simp only [closed, List.cons_append]; rw [h]; simp only [len]
      have := tri y o z
      have n0 : 0 ≤ τ * (a.length : Rat) := Rat.mul_nonneg nonneg (by exact_mod_cast Nat.zero_le _)
      rw [whole]; simp only [cost, first]; rw [rest] at ih
      simp only [List.flatten_cons, List.length_append, List.length_singleton]; push_cast; grind

theorem weigh_const (q : V → Nat) (w : V → Rat) (a b : Rat) : ∀ cs, weigh q (fun c => a * w c + b) cs = a * weigh q w cs + b * load q cs
  | [] => by simp [weigh, load]; grind
  | c :: cs => by simp only [weigh, load, weigh_const q w a b cs]; push_cast; grind

theorem load_le {q : V → Nat} {Q : Nat} : ∀ {cs : List V}, (∀ c ∈ cs, q c ≤ Q) → load q cs ≤ cs.length * Q
  | [], _ => by simp [load]
  | c :: cs, fit => by
    have := load_le (q := q) (Q := Q) (cs := cs) (fun x hx => fit x (by simp [hx]))
    have := fit c (by simp)
    simp only [load, List.length_cons, Nat.add_mul]; omega

/-- **Tour and cut against every plan.** If the tour `cs` is within `α` of every tour of the same customers, up to `σ`, the
cut plan is within `α + 2` of every plan, up to the defect of rounded distances. -/
theorem plan_ratio {d : V → V → Rat} {α σ τ : Rat} {o : V} (sym : ∀ x y, d x y = d y x) (pos : ∀ x y, 0 ≤ d x y) (zero : ∀ x, d x x = 0)
    (tri : ∀ x y z, d x z ≤ d x y + d y z + τ) (nonneg : 0 ≤ τ) (hα : 0 ≤ α) {q : V → Nat} {Q : Nat} (hQ : 0 < Q) {cs : List V}
    (fit : ∀ c ∈ cs, q c ≤ Q) (short : ∀ O : List V, O.Perm cs → closed d (o :: cs) ≤ α * closed d (o :: O) + σ) :
    ∃ r, r < Q ∧
      let plan := (split q Q r cs).1 :: (split q Q r cs).2
      (∀ l ∈ plan, load q l ≤ Q) ∧ plan.flatten = cs ∧
      ∀ ls : List (List V), (∀ l ∈ ls, load q l ≤ Q) → ls.flatten.Perm cs →
        cost d o plan ≤ (α + 2) * cost d o ls + σ + (α + 4) * τ * cs.length := by
  obtain ⟨r, hr, loads, once, le⟩ := split_good (o := o) sym tri hQ fit
  refine ⟨r, hr, loads, once, fun ls ok same => ?_⟩
  have Q0 : (0 : Rat) < Q := by exact_mod_cast hQ
  have a := far_bound (o := o) sym tri pos nonneg ok
  have b := tour_bound (o := o) zero tri nonneg ls
  have c := short _ same
  rw [weigh_perm q (d o) same, same.length_eq] at a
  rw [same.length_eq] at b
  rw [weigh_const q (d o)] at le
  have n := load_le fit
  have n : (load q cs : Rat) ≤ cs.length * Q := by exact_mod_cast n
  have n := Rat.mul_le_mul_of_nonneg_left n (by grind : 0 ≤ 2 * τ)
  have b := Rat.mul_le_mul_of_nonneg_left b hα
  have T : closed d (o :: cs) ≤ α * (cost d o ls + τ * cs.length) + σ := by grind
  have T := Rat.mul_le_mul_of_nonneg_left T (Rat.le_of_lt Q0)
  refine Rat.le_of_mul_le_mul_left (c := (Q : Rat)) ?_ Q0
  refine Rat.le_trans le ?_
  grind

/-! With the tour by nearest addition from the depot. -/

theorem behind_head [DecidableEq V] (p v x : V) (t : List V) : ∃ t', behind p v (x :: t) = x :: t' := by
  simp only [behind]; split <;> exact ⟨_, rfl⟩

theorem grow_head [DecidableEq V] (d : V → V → Rat) (x : V) : ∀ (k : Nat) (p : V) (t rest : List V), ∃ t', grow d k p (x :: t) rest = x :: t'
  | 0, _, t, _ => ⟨t, rfl⟩
  | _ + 1, _, t, [] => ⟨t, rfl⟩
  | k + 1, p, t, v :: rest => by
    simp only [grow]
    generalize least d (p, v) _ = e
    obtain ⟨t', h⟩ := behind_head e.1 e.2 x t
    rw [h]; exact grow_head d x k p t' _

/-- **The guarantee.** Take the tour by nearest addition from the depot and any plan `first` that is no dearer than each of its
cuts, then any search that only takes plans that are allowed and no dearer. The result costs at most four times the best plan,
and `7 τ` more per customer if rounded distances miss the triangle inequality by up to `τ`. -/
theorem search_ratio [DecidableEq V] {d : V → V → Rat} {τ : Rat} {o : V} (sym : ∀ x y, d x y = d y x) (pos : ∀ x y, 0 ≤ d x y)
    (zero : ∀ x, d x x = 0) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ) (nonneg : 0 ≤ τ) {q : V → Nat} {Q : Nat} (hQ : 0 < Q)
    {customers : List V} (nd : (o :: customers).Nodup) (fit : ∀ c ∈ customers, q c ≤ Q)
    {first : List (List V)} (allowed : (∀ l ∈ first, load q l ≤ Q) ∧ first.flatten.Perm customers)
    (cut : ∀ cs r, tour d (o :: customers) = o :: cs → r < Q → cost d o first ≤ cost d o ((split q Q r cs).1 :: (split q Q r cs).2))
    {accept : List (List V) → Bool} (sound : ∀ ls, accept ls = true → (∀ l ∈ ls, load q l ≤ Q) ∧ ls.flatten.Perm customers)
    (next : Nat → List (List V) → List (List V)) (n : Nat) :
    let found := SafeStart.improve (cost d o) accept first next n
    ((∀ l ∈ found, load q l ≤ Q) ∧ found.flatten.Perm customers) ∧
      ∀ ls : List (List V), (∀ l ∈ ls, load q l ≤ Q) → ls.flatten.Perm customers →
        cost d o found ≤ 4 * cost d o ls + 7 * τ * customers.length := by
  intro found
  have key := SafeStart.improve_keeps (cost := cost d o) sound allowed next n
  refine ⟨key.1, fun ls ok same => ?_⟩
  obtain ⟨cs, hcs⟩ := grow_head d o customers.length o [] customers
  have hcs : tour d (o :: customers) = o :: cs := hcs
  have base := TourInsertion.search_ratio (accept := fun _ => false) sym pos zero tri (by simp) nd (by simp) (fun _ t => t) 0
  simp only [SafeStart.improve, hcs] at base
  obtain ⟨⟨nt, all⟩, short⟩ := base
  have perm : cs.Perm customers := by
    have := (List.perm_ext_iff_of_nodup nt nd).mpr (fun x => (all x).symm)
    exact (List.perm_cons o).mp this
  obtain ⟨r, hr, _, _, best⟩ := plan_ratio (o := o) (α := 2) (σ := τ * customers.length) sym pos zero tri nonneg (by decide) hQ
    (fun c hc => fit c (perm.mem_iff.mp hc)) (fun O hO => by
      have p : (o :: O).Perm (o :: cs) := (List.perm_cons o).mpr hO
      have := short (o :: O) (p.nodup_iff.mpr nt) (fun x => (p.mem_iff).trans (all x).symm)
      simpa using this)
  have b := best ls ok (same.trans perm.symm)
  rw [perm.length_eq] at b
  have := cut cs r hcs hr
  have := key.2
  grind

end OptimizeProofs.RouteSplit

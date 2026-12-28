import OptimizeProofs.SafeStart

/-!
How far a tour built by insertion can be from the shortest one, for every input.

The next city is one that is nearest to the tour, or nearly so. The sum of these least distances is
no more than the length of any path through all cities, which gives a lower bound without any
linear program. Each insertion costs at most twice its distance, so the tour is within a factor of
two (Rosenkrantz, Stearns, Lewis 1977). Rounded distances break the triangle inequality by a unit,
so a defect `τ` per insertion is part of the theorem.
-/

namespace OptimizeProofs.TourInsertion

variable {V : Type}

/-- Length of a path. -/
def len (d : V → V → Rat) : List V → Rat
  | [] => 0
  | [_] => 0
  | x :: y :: t => d x y + len d (y :: t)

/-- Length of a tour, with the way back. -/
def closed (d : V → V → Rat) : List V → Rat
  | [] => 0
  | x :: t => len d (x :: t ++ [x])

theorem len_join (d : V → V → Rat) (a : List V) (x y : V) (b : List V) :
    len d (a ++ x :: y :: b) = len d (a ++ [x]) + d x y + len d (y :: b) := by
  induction a with
  | nil => simp [len]; grind
  | cons z a ih => cases a <;> simp [len] at * <;> grind

theorem len_nonneg {d : V → V → Rat} (h : ∀ x y, 0 ≤ d x y) : ∀ l, 0 ≤ len d l
  | [] => Rat.le_refl
  | [_] => Rat.le_refl
  | x :: y :: t => by have := len_nonneg h (y :: t); have := h x y; simp only [len]; grind

/-- Tours that grow by insertion. `M` adds up the lower bounds `m` on the distance between the tour and the cities outside.
An insertion may take any city and any place, if it costs at most `α * m + τ`. -/
inductive Built (d : V → V → Rat) (C : List V) (α τ : Rat) : List V → Rat → Prop
  | one {r} (h : r ∈ C) : Built d C α τ [r] 0
  | add {a b M v m} (rest : Built d C α τ (a ++ b) M) (new : v ∈ C) (out : v ∉ a ++ b)
      (near : ∀ p ∈ a ++ b, ∀ u ∈ C, u ∉ a ++ b → m ≤ d p u)
      (cheap : closed d (a ++ v :: b) ≤ closed d (a ++ b) + α * m + τ) : Built d C α τ (a ++ v :: b) (M + m)

/-- Exactly one place of the piece is in the tour. -/
def Sole (S : V → Prop) (l : List V) : Prop :=
  ∃ pre s post, l = pre ++ s :: post ∧ S s ∧ (∀ x ∈ pre, ¬S x) ∧ ∀ x ∈ post, ¬S x

def lens (d : V → V → Rat) : List (List V) → Rat
  | [] => 0
  | l :: ls => len d l + lens d ls

theorem lens_append (d : V → V → Rat) (a b : List (List V)) : lens d (a ++ b) = lens d a + lens d b := by
  induction a with
  | nil => simp [lens]; grind
  | cons l a ih => simp only [List.cons_append, lens, ih]; grind

theorem sole_new {S : V → Prop} {v : V} {l : List V} (hv : v ∈ l) (nd : l.Nodup) (none : ∀ x ∈ l, ¬S x) :
    Sole (fun x => x = v ∨ S x) l := by
  obtain ⟨p, q, rfl⟩ := List.append_of_mem hv
  refine ⟨p, v, q, rfl, .inl rfl, fun x hx => ?_, fun x hx => ?_⟩
  · have := none x (by simp [hx]); grind
  · have := none x (by simp [hx]); grind

theorem sole_old {S : V → Prop} {v : V} {l : List V} (hv : v ∉ l) (h : Sole S l) : Sole (fun x => x = v ∨ S x) l := by
  obtain ⟨p, s, q, rfl, hs, hp, hq⟩ := h
  refine ⟨p, s, q, rfl, .inr hs, fun x hx => ?_, fun x hx => ?_⟩
  · have := hp x hx; grind
  · have := hq x hx; grind

/-- A piece that also holds the new city `v` falls into two, and the way between them was no shorter than `m`. -/
theorem sole_cut {d : V → V → Rat} (sym : ∀ x y, d x y = d y x) {S : V → Prop} {v : V} {m : Rat} {l : List V} (nd : l.Nodup)
    (hv : v ∈ l) (out : ¬S v) (near : ∀ p, S p → ∀ u ∈ l, ¬S u → m ≤ d p u) (h : Sole S l) :
    ∃ a b, l = a ++ b ∧ len d a + len d b + m ≤ len d l ∧ Sole (fun x => x = v ∨ S x) a ∧ Sole (fun x => x = v ∨ S x) b := by
  obtain ⟨p, s, q, rfl, hs, hp, hq⟩ := h
  have side : v ∈ p ∨ v ∈ q := by
    rcases List.mem_append.mp hv with h | h
    · exact .inl h
    · rcases List.mem_cons.mp h with rfl | h
      · exact absurd hs out
      · exact .inr h
  rcases side with h | h
  · obtain ⟨p, y, rfl⟩ : ∃ p' y, p = p' ++ [y] := by
      rcases List.eq_nil_or_concat p with rfl | ⟨p', y, e⟩
      · cases h
      · exact ⟨p', y, by simpa using e⟩
    refine ⟨p ++ [y], s :: q, by simp, ?_, sole_new h (by grind) hp, sole_old (by grind) ⟨[], s, q, rfl, hs, by simp, hq⟩⟩
    have e := len_join d p y s q
    have := near s hs y (by simp) (hp y (by simp))
    rw [sym] at this
    simp only [List.append_assoc, List.singleton_append] at *
    rw [e]; grind
  · obtain ⟨y, q, rfl⟩ : ∃ y q', q = y :: q' := by
      cases q with
      | nil => cases h
      | cons y q => exact ⟨y, q, rfl⟩
    refine ⟨p ++ [s], y :: q, by simp, ?_, sole_old (by grind) ⟨p, s, [], rfl, hs, hp, by simp⟩, sole_new h (by grind) hq⟩
    have := near s hs y (by simp) (hq y (by simp))
    rw [len_join]; grind

/-- The path `O` in pieces with one city of the tour each. What was cut out pays for `M`. -/
theorem pieces {d : V → V → Rat} (sym : ∀ x y, d x y = d y x) {C O t : List V} {α τ M : Rat} (nd : O.Nodup)
    (same : ∀ x, x ∈ O ↔ x ∈ C) (h : Built d C α τ t M) :
    ∃ ls : List (List V), ls.flatten = O ∧ (∀ l ∈ ls, Sole (· ∈ t) l) ∧ M + lens d ls ≤ len d O := by
  induction h with
  | @one r hr =>
    refine ⟨[O], by simp, ?_, by simp [lens]; grind⟩
    simp only [List.mem_singleton, forall_eq]
    have := sole_new (S := fun _ => False) ((same r).mpr hr) nd (by simp)
    simpa using this
  | @add a b M v m rest new out near cheap ih =>
    obtain ⟨ls, e, sole, paid⟩ := ih
    have vo : v ∈ ls.flatten := by rw [e]; exact (same v).mpr new
    obtain ⟨l, hl, hv⟩ := List.mem_flatten.mp vo
    obtain ⟨L, R, rfl⟩ := List.append_of_mem hl
    have nd' : (L ++ l :: R).flatten.Nodup := by rw [e]; exact nd
    simp only [List.flatten_append, List.flatten_cons] at nd'
    have inC : ∀ u ∈ l, u ∈ C := fun u hu => (same u).mp (by rw [← e]; exact List.mem_flatten.mpr ⟨l, hl, hu⟩)
    obtain ⟨x, y, exy, cost, sx, sy⟩ := sole_cut (m := m) sym (S := (· ∈ a ++ b)) (by grind) hv out
      (fun p hp u hu hn => near p hp u (inC u hu) hn) (sole l hl)
    have grow : ∀ {l' : List V}, Sole (fun x => x = v ∨ x ∈ a ++ b) l' → Sole (· ∈ a ++ v :: b) l' := by
      rintro l' ⟨p, s, q, e, hs, hp, hq⟩
      exact ⟨p, s, q, e, by grind, fun x hx => by have := hp x hx; grind, fun x hx => by have := hq x hx; grind⟩
    refine ⟨L ++ x :: y :: R, ?_, ?_, ?_⟩
    · rw [← e, exy]; simp
    · intro l' h'
      have old : ∀ {l'}, l' ∈ L ∨ l' ∈ R → Sole (· ∈ a ++ v :: b) l' := by
        intro l' h'
        refine grow (sole_old (fun hv' => ?_) (sole l' (by grind)))
        rcases h' with h' | h'
        · have : v ∈ L.flatten := List.mem_flatten.mpr ⟨l', h', hv'⟩
          grind
        · have : v ∈ R.flatten := List.mem_flatten.mpr ⟨l', h', hv'⟩
          grind
      simp only [List.mem_append, List.mem_cons] at h'
      rcases h' with h' | rfl | rfl | h'
      · exact old (.inl h')
      · exact grow sx
      · exact grow sy
      · exact old (.inr h')
    · simp only [lens_append, lens] at *; grind

/-- The least distances add up to a lower bound on every path through all cities. -/
theorem lower {d : V → V → Rat} (sym : ∀ x y, d x y = d y x) (pos : ∀ x y, 0 ≤ d x y) {C O t : List V} {α τ M : Rat} (nd : O.Nodup)
    (same : ∀ x, x ∈ O ↔ x ∈ C) (h : Built d C α τ t M) : M ≤ len d O := by
  obtain ⟨ls, _, _, paid⟩ := pieces sym nd same h
  have : ∀ ls, 0 ≤ lens d ls := by
    intro ls
    induction ls with
    | nil => exact Rat.le_refl
    | cons l ls ih => have := len_nonneg pos l; simp only [lens]; grind
  have := this ls; grind

theorem upper {d : V → V → Rat} (zero : ∀ x, d x x = 0) {C t : List V} {α τ M : Rat} (h : Built d C α τ t M) :
    closed d t ≤ α * M + τ * (t.length - 1 : Nat) := by
  induction h with
  | one _ => simp [closed, len, zero]
  | @add a b M v m rest new out near cheap ih =>
    have pos : 0 < (a ++ b).length := by
      generalize hl : a ++ b = l at rest
      cases rest with
      | one => simp
      | add => simp; omega
    have e : ((a ++ v :: b).length - 1 : Nat) = ((a ++ b).length - 1) + 1 := by simp at *; omega
    rw [e]; push_cast; grind

/-- A path is no longer than the tour that closes it. -/
theorem open_le {d : V → V → Rat} (pos : ∀ x y, 0 ≤ d x y) (O : List V) : len d O ≤ closed d O := by
  cases O with
  | nil => exact Rat.le_refl
  | cons x t =>
    rcases List.eq_nil_or_concat (x :: t) with h | ⟨a, y, h⟩
    · cases h
    · simp only [closed]
      have h : x :: t = a ++ [y] := by simpa using h
      have := pos y x
      rw [h, List.append_assoc]; simp only [List.singleton_append]
      rw [len_join]; simp only [len]; grind

/-- **The insertion tour against every tour through the same cities.** -/
theorem ratio {d : V → V → Rat} (sym : ∀ x y, d x y = d y x) (pos : ∀ x y, 0 ≤ d x y) (zero : ∀ x, d x x = 0) {C O t : List V}
    {α τ M : Rat} (hα : 0 ≤ α) (nd : O.Nodup) (same : ∀ x, x ∈ O ↔ x ∈ C) (h : Built d C α τ t M) :
    closed d t ≤ α * closed d O + τ * (t.length - 1 : Nat) := by
  have a := upper zero h
  have b := Rat.mul_le_mul_of_nonneg_left (Rat.le_trans (lower sym pos nd same h) (open_le pos O)) hα
  grind

/-! The method: the nearest city goes behind its neighbour in the tour. -/

theorem len_insert {d : V → V → Rat} {τ : Rat} (sym : ∀ x y, d x y = d y x) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ)
    (a : List V) (p v q : V) (b : List V) : len d (a ++ p :: v :: q :: b) ≤ len d (a ++ p :: q :: b) + 2 * d p v + τ := by
  rw [len_join, len_join]
  have := tri v p q
  rw [sym v p] at this
  simp only [len]; grind

theorem closed_insert {d : V → V → Rat} {τ : Rat} (sym : ∀ x y, d x y = d y x) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ)
    (a : List V) (p v : V) (b : List V) : closed d (a ++ p :: v :: b) ≤ closed d (a ++ p :: b) + 2 * d p v + τ := by
  have next : ∀ h : V, ∃ q c, b ++ [h] = q :: c := fun h => by cases b <;> simp
  cases a with
  | nil =>
    obtain ⟨q, c, e⟩ := next p
    have := len_insert sym tri [] p v q c
    simpa [closed, e] using this
  | cons z a =>
    obtain ⟨q, c, e⟩ := next z
    have := len_insert sym tri (z :: a) p v q c
    simpa [closed, e] using this

variable [DecidableEq V]

def behind (p v : V) : List V → List V
  | [] => []
  | x :: t => if x = p then x :: v :: t else x :: behind p v t

theorem behind_eq {p v : V} : ∀ {t : List V}, p ∈ t → ∃ a b, t = a ++ p :: b ∧ behind p v t = a ++ p :: v :: b
  | [], h => by cases h
  | x :: t, h => by
    by_cases e : x = p
    · exact ⟨[], t, by simp [e], by simp [behind, e]⟩
    · obtain ⟨a, b, h1, h2⟩ := behind_eq (p := p) (v := v) (t := t) (by grind)
      exact ⟨x :: a, b, by simp [h1], by simp [behind, e, h2]⟩

/-- The pair with the least distance. -/
def least (d : V → V → Rat) : V × V → List (V × V) → V × V
  | q, [] => q
  | q, x :: l => least d (if d x.1 x.2 < d q.1 q.2 then x else q) l

omit [DecidableEq V] in
theorem least_spec (d : V → V → Rat) : ∀ (l : List (V × V)) (q : V × V),
    (least d q l = q ∨ least d q l ∈ l) ∧ d (least d q l).1 (least d q l).2 ≤ d q.1 q.2 ∧
      ∀ x ∈ l, d (least d q l).1 (least d q l).2 ≤ d x.1 x.2
  | [], q => by simp [least]
  | x :: l, q => by
    have h := least_spec d l (if d x.1 x.2 < d q.1 q.2 then x else q)
    simp only [least]
    split at h
    · next c => simp only [c, ite_true]; exact ⟨by grind, by grind, by grind⟩
    · next c => simp only [c, ite_false]; exact ⟨by grind, h.2.1, by grind⟩

/-- `p` is a city of the tour `t`, `rest` holds those still to come. -/
def grow (d : V → V → Rat) : Nat → V → List V → List V → List V
  | 0, _, t, _ => t
  | _ + 1, _, t, [] => t
  | k + 1, p, t, v :: rest =>
    let q := least d (p, v) (t.flatMap fun x => (v :: rest).map fun u => (x, u))
    grow d k p (behind q.1 q.2 t) ((v :: rest).erase q.2)

theorem grow_built {d : V → V → Rat} {τ : Rat} (sym : ∀ x y, d x y = d y x) (tri : ∀ x y z, d x z ≤ d x y + d y z + τ)
    {C : List V} : ∀ (k : Nat) (p : V) (t rest : List V) (M : Rat), rest.length ≤ k → p ∈ t → rest.Nodup → t.Nodup →
      (∀ x, x ∈ C ↔ x ∈ t ∨ x ∈ rest) → (∀ x ∈ t, x ∉ rest) → Built d C 2 τ t M →
      ∃ M', Built d C 2 τ (grow d k p t rest) M' ∧ (∀ x, x ∈ C ↔ x ∈ grow d k p t rest) ∧ (grow d k p t rest).Nodup
  | 0, p, t, rest, M, hk, hp, nr, nt, all, dis, h => by
    have : rest = [] := List.length_eq_zero_iff.mp (by omega)
    subst this; exact ⟨M, h, by simpa [grow] using all, nt⟩
  | k + 1, p, t, [], M, hk, hp, nr, nt, all, dis, h => ⟨M, h, by simpa [grow] using all, nt⟩
  | k + 1, p, t, v :: rest, M, hk, hp, nr, nt, all, dis, h => by
    have spec := least_spec d (t.flatMap fun x => (v :: rest).map fun u => (x, u)) (p, v)
    simp only [grow]
    generalize least d (p, v) (t.flatMap fun x => (v :: rest).map fun u => (x, u)) = q at spec
    obtain ⟨mem, _, low⟩ := spec
    have low : ∀ x ∈ t, ∀ u ∈ v :: rest, d q.1 q.2 ≤ d x u := fun x hx u hu =>
      low (x, u) (List.mem_flatMap.mpr ⟨x, hx, List.mem_map.mpr ⟨u, hu, rfl⟩⟩)
    have inside : q.1 ∈ t ∧ q.2 ∈ v :: rest := by
      rcases mem with rfl | mem
      · exact ⟨hp, by simp⟩
      · obtain ⟨x, hx, h⟩ := List.mem_flatMap.mp mem
        obtain ⟨u, hu, rfl⟩ := List.mem_map.mp h
        exact ⟨hx, hu⟩
    obtain ⟨a, b, e, e'⟩ := behind_eq (v := q.2) inside.1
    have out : q.2 ∉ t := fun h => dis _ h inside.2
    have built : Built d C 2 τ (behind q.1 q.2 t) (M + d q.1 q.2) := by
      rw [e']
      have := Built.add (d := d) (C := C) (α := 2) (τ := τ) (a := a ++ [q.1]) (b := b) (M := M) (v := q.2) (m := d q.1 q.2)
        (by simpa [← e] using h) ((all _).mpr (.inr inside.2)) (by simpa [← e] using out)
        (fun x hx u hu hn => by
          have hx : x ∈ t := by rw [e]; simpa using hx
          have hn : u ∉ t := by rw [e]; simpa using hn
          exact low x hx u (((all u).mp hu).resolve_left hn))
        (by simpa using closed_insert sym tri a q.1 q.2 b)
      simpa using this
    have members : ∀ x, x ∈ behind q.1 q.2 t ↔ x = q.2 ∨ x ∈ t := fun x => by rw [e', e]; grind
    refine grow_built sym tri k p _ _ _ ?_ ((members p).mpr (.inr hp)) (nr.erase _) ?_ ?_ ?_ built
    · have := List.length_erase_of_mem inside.2; simp at *; omega
    · rw [e']; rw [e] at nt out; grind
    · intro x; rw [all x, members x, List.Nodup.mem_erase_iff nr]; grind
    · intro x hx; rw [List.Nodup.mem_erase_iff nr]; have := (members x).mp hx; have := dis x; grind

/-- Nearest addition from the first city. -/
def tour (d : V → V → Rat) : List V → List V
  | [] => []
  | r :: rest => grow d rest.length r [r] rest

/-- **The guarantee.** Nearest addition, then any search that only takes tours of the same cities which are no longer: within
twice the shortest tour, and `τ` more per city if the triangle inequality fails by up to `τ`. -/
theorem search_ratio {d : V → V → Rat} {τ : Rat} (sym : ∀ x y, d x y = d y x) (pos : ∀ x y, 0 ≤ d x y) (zero : ∀ x, d x x = 0)
    (tri : ∀ x y z, d x z ≤ d x y + d y z + τ) {C : List V} (some : C ≠ []) (nd : C.Nodup) {accept : List V → Bool}
    (sound : ∀ t, accept t = true → t.Nodup ∧ ∀ x, x ∈ C ↔ x ∈ t) (next : Nat → List V → List V) (n : Nat) :
    let found := SafeStart.improve (closed d) accept (tour d C) next n
    (found.Nodup ∧ ∀ x, x ∈ C ↔ x ∈ found) ∧
      ∀ O : List V, O.Nodup → (∀ x, x ∈ O ↔ x ∈ C) → closed d found ≤ 2 * closed d O + τ * (C.length - 1 : Nat) := by
  intro found
  obtain ⟨r, rest, rfl⟩ : ∃ r rest, C = r :: rest := by cases C <;> simp_all
  have nd' := List.nodup_cons.mp nd
  obtain ⟨M, built, all, nt⟩ := grow_built (C := r :: rest) sym tri rest.length r [r] rest 0 (Nat.le_refl _) (by simp) nd'.2
    (by simp) (by simp) (by simp [nd'.1]) (.one (by simp))
  have key := SafeStart.improve_keeps (cost := closed d) sound (start := tour d (r :: rest)) ⟨nt, all⟩ next n
  refine ⟨key.1, fun O hO same => ?_⟩
  have le := ratio sym pos zero (by decide) hO same built
  have size : (grow d rest.length r [r] rest).length = (r :: rest).length :=
    ((List.perm_ext_iff_of_nodup nt nd).mpr (fun x => (all x).symm)).length_eq
  rw [size] at le
  exact Rat.le_trans key.2 le

end OptimizeProofs.TourInsertion

import OptimizeProofs.TreeBound

/-!
Independent attempts keep their own cut sets and proof trees. Inside one tree
the two children cover a disjunction. Across attempts every accepted result
must hold simultaneously. A policy can use the current evidence to choose
the next attempt or stop early.
-/

namespace OptimizeProofs.Portfolio

set_option autoImplicit false

open PythonSparse (Problem Row cost)
open ResidualCover (Satisfied child added)
open TreeBound (Tree Result Prices Holds verify replay update join join_iff)

structure Certificate where
  cuts : List Row
  tree : Tree

def Certificate.Valid (p : Problem) (w : Certificate) :=
  ∀ x, PythonSparse.Feasible p x → Satisfied p.cols.length w.cuts x

structure Attempt where
  point : Option (List Rat)
  cert : Option Certificate

abbrev Plan := List Rat × Rat
abbrev Proof := Certificate × Result

structure State where
  upper : Option Plan
  lower : Option Proof

def start : State := ⟨none, none⟩

def Checked (p : Problem) (s : State) :=
  (∀ x u, s.upper = some (x,u) → FromPython.objective p x = some u) ∧
  (∀ w r, s.lower = some (w,r) → verify p w.cuts w.tree = some r ∧ w.Valid p)

theorem start_checked (p : Problem) : Checked p start := by simp [Checked, start]

def check (p : Problem) (a : Attempt) : State :=
  ⟨a.point.bind fun x => (FromPython.objective p x).map fun u => (x,u),
   a.cert.bind fun w => (verify p w.cuts w.tree).map fun r => (w,r)⟩

theorem check_checked (p : Problem) (a : Attempt)
    (valid : ∀ w, a.cert = some w → w.Valid p) : Checked p (check p a) := by
  constructor
  · intro x u h
    simp only [check, Option.bind_eq_some_iff, Option.map_eq_some_iff, Prod.mk.injEq] at h
    obtain ⟨_, _, _, ok, rfl, rfl⟩ := h
    exact ok
  · intro w r h
    simp only [check, Option.bind_eq_some_iff, Option.map_eq_some_iff, Prod.mk.injEq] at h
    obtain ⟨_, eq, _, ok, rfl, rfl⟩ := h
    exact ⟨ok, valid _ eq⟩

def pick {α : Type} (better : α → α → Bool) : Option α → Option α → Option α
  | none, b => b
  | a, none => a
  | some a, some b => if better b a then some b else some a

def cheaper (a b : Plan) := decide (a.2 < b.2)

def stronger : Result → Result → Bool
  | .empty, .finite _ => true
  | .finite a, .finite b => decide (b < a)
  | _, _ => false

def merge (s t : State) : State :=
  ⟨pick cheaper s.upper t.upper, pick (fun a b => stronger a.2 b.2) s.lower t.lower⟩

private theorem pick_mem {α : Type} {a b : Option α} {v : α} {better : α → α → Bool}
    (ok : pick better a b = some v) : a = some v ∨ b = some v := by
  cases a <;> cases b <;> simp [pick] at * <;> grind

theorem merge_checked {p : Problem} {s t : State}
    (hs : Checked p s) (ht : Checked p t) : Checked p (merge s t) := by
  constructor
  · intro x u h
    exact (pick_mem h).elim (hs.1 x u) (ht.1 x u)
  · intro w r h
    exact (pick_mem h).elim (hs.2 w r) (ht.2 w r)

def Dominates (a b : Result) := ∀ u, Holds a u → Holds b u

def Improves (s t : State) :=
  (∀ x u, s.upper = some (x,u) → ∃ y v, t.upper = some (y,v) ∧ v ≤ u) ∧
  (∀ w r, s.lower = some (w,r) → ∃ c d, t.lower = some (c,d) ∧ Dominates d r)

private theorem pick_best {α : Type} {better : α → α → Bool} (rel : α → α → Prop)
    (cmp : ∀ a b, if better a b then rel a b else rel b a)
    {a b : Option α} {v : α} (hv : a = some v ∨ b = some v) :
    ∃ w, pick better a b = some w ∧ rel w v := by
  have refl (x : α) : rel x x := by simpa using cmp x x
  cases a with
  | none =>
    have h : b = some v := hv.resolve_left (by simp)
    exact ⟨v,h,refl _⟩
  | some a =>
    cases b with
    | none =>
      have h : some a = some v := hv.resolve_right (by simp)
      exact ⟨v,h,refl _⟩
    | some b =>
      have h := cmp b a
      simp only [pick, Option.some.injEq] at *
      split <;> simp_all <;> grind

private theorem best (s t r : State) (h : s = r ∨ t = r) : Improves r (merge s t) := by
  constructor
  · intro x u hu
    have eq : s.upper = some (x,u) ∨ t.upper = some (x,u) := by grind
    obtain ⟨⟨y,v⟩, ok, le⟩ := pick_best (better := cheaper) (fun a b => a.2 ≤ b.2)
      (by intro a b; simp [cheaper]; grind) eq
    exact ⟨y,v,ok,le⟩
  · intro w result hw
    have eq : s.lower = some (w,result) ∨ t.lower = some (w,result) := by grind
    obtain ⟨⟨c,d⟩, ok, le⟩ := pick_best (better := fun a b => stronger a.2 b.2)
      (fun a b => Dominates a.2 b.2) (by
        rintro ⟨_,a⟩ ⟨_,b⟩
        cases a <;> cases b <;> simp [stronger, Dominates, Holds] <;> grind) eq
    exact ⟨c,d,ok,le⟩

/-- Every update is at least as good as both inputs, including refutations. -/
theorem merge_best (s t : State) : Improves s (merge s t) ∧ Improves t (merge s t) :=
  ⟨best s t s (.inl rfl), best s t t (.inr rfl)⟩

theorem Improves.refl (s : State) : Improves s s :=
  ⟨fun x u h => ⟨x,u,h,Rat.le_refl⟩, fun w r h => ⟨w,r,h,fun _ a => a⟩⟩

theorem Improves.trans {s t r : State} (a : Improves s t) (b : Improves t r) : Improves s r := by
  constructor
  · intro x u hx
    obtain ⟨y,v,hy,le⟩ := a.1 x u hx
    obtain ⟨z,w,hz,le'⟩ := b.1 y v hy
    exact ⟨z,w,hz,Rat.le_trans le' le⟩
  · intro w result hw
    obtain ⟨c,d,hc,h⟩ := a.2 w result hw
    obtain ⟨e,f,he,h'⟩ := b.2 c d hc
    exact ⟨e,f,he,fun v hv => h v (h' v hv)⟩

abbrev Policy := Nat → State → Option Attempt

def Valid (p : Problem) (π : Policy) :=
  ∀ i s a, π i s = some a → ∀ w, a.cert = some w → w.Valid p

def run (p : Problem) (π : Policy) (i : Nat) (s : State) : Nat → State
  | 0 => s
  | n+1 => match π i s with
    | none => s
    | some a => run p π (i+1) (merge s (check p a)) n

theorem run_checked {p : Problem} {π : Policy} {s : State} (i fuel : Nat)
    (valid : Valid p π) (hs : Checked p s) : Checked p (run p π i s fuel) := by
  induction fuel generalizing i s with
  | zero => exact hs
  | succ n ih =>
    rw [run]
    split
    · exact hs
    · rename_i a h
      exact ih _ (merge_checked hs (check_checked p a (valid i s a h)))

theorem run_improves (p : Problem) (π : Policy) (i fuel : Nat) (s : State) :
    Improves s (run p π i s fuel) := by
  induction fuel generalizing i s with
  | zero => exact .refl s
  | succ n ih =>
    rw [run]
    split
    · exact .refl s
    · exact (merge_best _ _).1.trans (ih _ _)

/-- More fuel on the same adaptive schedule preserves both endpoints. -/
theorem prefix_improves (p : Problem) (π : Policy) (i n extra : Nat) (s : State) :
    Improves (run p π i s n) (run p π i s (n+extra)) := by
  induction n generalizing i s with
  | zero => simpa [run] using run_improves p π i extra s
  | succ n ih =>
    rw [Nat.succ_add, run, run]
    split
    · exact .refl s
    · exact ih _ _

/-- One accepted proof, possibly from a different attempt than the plan. -/
theorem lower_sound {p : Problem} {s : State} {w : Certificate} {r : Result}
    (ok : Checked p s) (claim : s.lower = some (w,r)) :
    ∀ z, PythonSparse.Feasible p z → Holds r (cost p z) := by
  obtain ⟨tree, valid⟩ := ok.2 w r claim
  exact fun z hz => TreeBound.verify_sound tree hz (valid z hz)

theorem infeasible {p : Problem} {s : State} {w : Certificate}
    (ok : Checked p s) (claim : s.lower = some (w,.empty)) : ¬ ∃ x, PythonSparse.Feasible p x := by
  rintro ⟨x, hx⟩
  exact lower_sound ok claim x hx

theorem optimal {p : Problem} {s : State} {x : List Rat} {w : Certificate} {u : Rat}
    (well : PythonSparse.WellFormed p) (ok : Checked p s)
    (plan : s.upper = some (x,u)) (claim : s.lower = some (w,.finite u)) :
    PythonSparse.Feasible p x ∧ ∀ z, PythonSparse.Feasible p z → cost p x ≤ cost p z := by
  obtain ⟨tree, valid⟩ := ok.2 w _ claim
  exact TreeBound.optimal well (ok.1 x u plan) tree valid

theorem gap_mono {p : Problem} {s t : State} {x : List Rat} {w : Certificate} {l u : Rat}
    (well : PythonSparse.WellFormed p) (ok : Checked p t) (better : Improves s t)
    (plan : s.upper = some (x,u)) (claim : s.lower = some (w,.finite l)) :
    ∃ y c v b, t.upper = some (y,v) ∧ t.lower = some (c,.finite b) ∧
      l ≤ b ∧ b ≤ v ∧ v ≤ u ∧ v - b ≤ u - l := by
  obtain ⟨y,v,hy,hv⟩ := better.1 x u plan
  obtain ⟨c,r,hc,hr⟩ := better.2 w _ claim
  have sol := ok.1 y v hy
  rw [PythonEquivalence.objective_eq] at sol
  obtain ⟨feas, eq⟩ := (PythonSparse.objective_iff well y v).mp sol
  have bound := lower_sound ok hc y feas
  rw [eq] at bound
  cases r with
  | empty => exact False.elim bound
  | finite b =>
    have le : l ≤ b := hr b Rat.le_refl
    have hb : b ≤ v := bound
    exact ⟨y,c,v,b,hy,hc,le,hb,hv,by grind⟩

/-! Targeted proof extraction. Stop at the first sufficient price on a
path and erase weaker internal prices. A proof of emptiness must keep
both children of each split until the refutations are reached. -/

def reaches : Result → Option Rat → Bool
  | .finite t, some b => decide (t ≤ b)
  | _, _ => false

def compact (p : Problem) (target : Result) : Tree → Tree
  | .stop y => .stop y
  | .ray y => .ray y
  | .split y j k a b =>
    if reaches target (update p none y).join then .stop y
    else .split none j k (compact (child p j k true) target a)
      (compact (child p j k false) target b)

private theorem advance {p : Problem} {old now : Option Rat} {y : Option Prices} {t : Result}
    (h : update p old y = some now) (low : reaches t old = false) :
    (reaches t (update p none y).join = false ∧ reaches t now = false) ∨
    (reaches t (update p none y).join = true ∧
      ∃ v, now = some v ∧ update p none y = some (some v) ∧ Dominates (.finite v) t) := by
  cases y with
  | none =>
    simp only [update, Option.some.injEq] at h
    subst now
    exact .inl ⟨by cases t <;> rfl, low⟩
  | some y =>
    cases hb : FromPython.bound p y with
    | none => simp [update, hb] at h
    | some v =>
      simp [update, hb] at h
      subst now
      cases t <;> cases old <;>
        simp [update, hb, reaches, Dominates, Holds, Rat.max_def] at * <;> grind

theorem replay_compact {p : Problem} {old : Option Rat} {tree : Tree} {t r : Result}
    (ok : replay p old tree = some r) (low : reaches t old = false) (enough : Dominates r t) :
    ∃ b, replay p none (compact p t tree) = some b ∧ Dominates r b ∧ Dominates b t := by
  induction tree generalizing p old r with
  | stop y =>
    simp only [replay, Option.bind_eq_some_iff, Option.map_eq_some_iff] at ok
    obtain ⟨now,h,v,hv,rfl⟩ := ok
    rcases advance h low with ⟨_,weak⟩ | ⟨_,z,hz,price,dominates⟩
    · have meets := enough v Rat.le_refl
      cases t <;> simp [Holds, hv, reaches] at meets weak <;> grind
    · rw [hv] at hz
      cases hz
      exact ⟨.finite v, by simp [compact, replay, price], fun _ hu => hu, dominates⟩
  | ray y => exact ⟨r, ok, fun _ hu => hu, enough⟩
  | split y j k a b ia ib =>
    rw [replay] at ok
    split at ok
    · rename_i flag
      simp only [Option.bind_eq_some_iff, Option.map_eq_some_iff] at ok
      obtain ⟨now,h,l,hl,r,hr,rfl⟩ := ok
      rcases advance h low with ⟨miss,weak⟩ | ⟨hit,z,hz,price,dominates⟩
      · obtain ⟨l',hl',dl,lt⟩ := ia hl weak (fun u hu =>
          enough u ((join_iff ..).mpr (.inl hu)))
        obtain ⟨r',hr',dr,rt⟩ := ib hr weak (fun u hu =>
          enough u ((join_iff ..).mpr (.inr hu)))
        refine ⟨join l' r', by rw [compact, miss]; simp [replay, flag, update, hl', hr'], ?_, ?_⟩
        · intro u hu
          exact (join_iff ..).mpr (((join_iff ..).mp hu).imp (dl u) (dr u))
        · intro u hu
          exact ((join_iff ..).mp hu).elim (lt u) (rt u)
      · refine ⟨.finite z, by rw [compact, hit]; simp [replay, price], ?_, dominates⟩
        intro u hu
        rcases (join_iff ..).mp hu with left | right
        · exact TreeBound.replay_retains hl u left z hz
        · exact TreeBound.replay_retains hr u right z hz
    contradiction

/-- Exact equality of the result, even for an infeasible model. -/
theorem compact_eq {p : Problem} {cuts : List Row} {tree : Tree} {r : Result}
    (ok : verify p cuts tree = some r) :
    verify p cuts (compact (added p cuts) r tree) = some r := by
  obtain ⟨b,eq,h,k⟩ := replay_compact (t := r) (p := added p cuts) ok
    (by cases r <;> rfl) (fun _ hu => hu)
  have same : b = r := by
    cases b with
    | finite v =>
      have le := k v Rat.le_refl
      cases r with
      | finite u => exact congrArg Result.finite (Rat.le_antisymm (h u Rat.le_refl) le)
      | empty => exact False.elim le
    | empty =>
      cases r with
      | finite u => exact False.elim (h u Rat.le_refl)
      | empty => rfl
  subst b
  exact eq

/-! Appending shared global cuts to a tree that was generated before them.
Zero extension changes neither a checked result nor a rejection. -/

def pad (cuts : List Row) (y : Prices) := y ++ List.replicate cuts.length (0 : Rat)

private theorem inactive (cuts : List Row) :
    TreeBound.active ((List.replicate cuts.length (0 : Rat)).zip cuts) = [] := by
  unfold TreeBound.active
  induction cuts with
  | nil => rfl
  | cons r rs ih => rw [List.length_cons, List.replicate_succ, List.zip_cons_cons, List.filter_cons, ih]; rfl

theorem bound_pad (p : Problem) (cuts : List Row) (y : Prices) :
    FromPython.bound (added p cuts) (pad cuts y) = FromPython.bound p y := by
  by_cases dim : y.length = p.rows.length
  · have now : (pad cuts y).length = (added p cuts).rows.length := by simp [added, pad, dim]
    rw [← TreeBound.sparse_eq now, ← TreeBound.sparse_eq dim]
    have keep : TreeBound.active ((pad cuts y).zip (added p cuts).rows) =
        TreeBound.active (y.zip p.rows) := by
      have tail := inactive cuts
      unfold TreeBound.active at *
      simp only [pad, added, List.zip_append dim, List.filter_append, tail, List.append_nil]
    rw [keep]
    rfl
  · simp [FromPython.bound, pad, added, dim]

def extendTree (cuts : List Row) : Tree → Tree
  | .stop y => .stop (y.map (pad cuts))
  | .ray y => .ray (pad cuts y)
  | .split y j k a b => .split (y.map (pad cuts)) j k (extendTree cuts a) (extendTree cuts b)

private theorem update_pad (p : Problem) (cuts : List Row) (old : Option Rat) (y : Option Prices) :
    update (added p cuts) old (y.map (pad cuts)) = update p old y := by
  cases y <;> simp [update, bound_pad]

theorem replay_pad (tree : Tree) (p : Problem) (old : Option Rat) (cuts : List Row) :
    replay (added p cuts) old (extendTree cuts tree) = replay p old tree := by
  induction tree generalizing p old with
  | stop y => simp only [extendTree, replay, update_pad]
  | ray y =>
    have zero : TreeBound.zeroCost (added p cuts) = added (TreeBound.zeroCost p) cuts := rfl
    simp only [extendTree, replay, zero, bound_pad]
  | split y j k a b ia ib =>
    have flag : TreeBound.allowed (added p cuts) j k = TreeBound.allowed p j k := rfl
    have box (side : Bool) : child (added p cuts) j k side = added (child p j k side) cuts := rfl
    simp only [extendTree, replay, flag, update_pad, box, ia, ib]

theorem verify_pad (p : Problem) (cuts more : List Row) (tree : Tree) :
    verify p (cuts ++ more) (extendTree more tree) = verify p cuts tree := by
  have eq : added p (cuts ++ more) = added (added p cuts) more := by
    simp [added, List.append_assoc]
  rw [verify, eq, replay_pad]
  rfl

/-! A bounded-search counterexample. Minimize u + v, with two binary
switches x and y. The cut u ≥ 8 - 2x is valid at both integer values.
The root relaxation improves, yet a most-fractional policy spends its
only split on the less valuable variable. -/

namespace Switches

def binary (x : Rat) := x = 0 ∨ x = 1

def relaxation (cut : Bool) (x y u v : Rat) :=
  0 ≤ x ∧ x ≤ 1 ∧ 0 ≤ y ∧ y ≤ 1 ∧
  8*x ≤ u ∧ 8*(1-x) ≤ u ∧ 3*y ≤ v ∧ 2*(1-y) ≤ v ∧
  (cut = true → 8 - 2*x ≤ u)

def root (cut : Bool) (a b val : Rat) :=
  (∃ u v, relaxation cut a b u v ∧ u + v = val) ∧
  ∀ x y u v, relaxation cut x y u v →
    val ≤ u+v ∧ (u+v = val → x = a ∧ y = b)

def splitBound (cut first : Bool) (val : Rat) :=
  (∃ x y u v, relaxation cut x y u v ∧ binary (if first then x else y) ∧ u + v = val) ∧
  ∀ x y u v, relaxation cut x y u v → binary (if first then x else y) → val ≤ u+v

def chooseFirst (x y : Rat) := decide (min y (1-y) < min x (1-x))

theorem cut_valid (x y u v : Rat) (h : binary x) :
    relaxation false x y u v ↔ relaxation true x y u v := by
  simp [binary, relaxation] at *
  grind

theorem weaker_after_split :
    root false (1/2) (2/5) (26/5) ∧ root true (4/5) (2/5) (38/5) ∧
    (26/5 : Rat) < 38/5 ∧
    splitBound false (chooseFirst (1/2) (2/5)) (46/5) ∧
    splitBound true (chooseFirst (4/5) (2/5)) (42/5) ∧
    (42/5 : Rat) < 46/5 := by
  have a : chooseFirst (1/2) (2/5) = true := by simp [chooseFirst, Rat.min_def]; split <;> split <;> grind
  have b : chooseFirst (4/5) (2/5) = false := by simp [chooseFirst, Rat.min_def]; split <;> split <;> grind
  rw [a, b]
  refine ⟨⟨⟨4,6/5,?_⟩,?_⟩, ⟨⟨32/5,6/5,?_⟩,?_⟩, by grind,
    ⟨⟨0,2/5,8,6/5,?_⟩,?_⟩, ⟨⟨4/5,0,32/5,2,?_⟩,?_⟩, by grind⟩
  all_goals simp [relaxation, binary] <;> grind

end Switches
end OptimizeProofs.Portfolio

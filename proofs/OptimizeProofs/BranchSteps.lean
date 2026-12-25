/-!
How many steps branch and bound needs, for every instance and every choice of its rules.

The node order, the bounds, the splits and the search for points are arbitrary functions, so a
better rule needs no new proof. A step takes one open node. It closes the node, or splits it into
two whose sizes add up to no more. A node of size `s` is then finished after at most `2 s - 1`
steps, together with everything below it. On integer boxes the size is the number of points. With
a depth `D` at which all nodes close, the size is `2 ^ (D - depth)`.
-/

namespace OptimizeProofs.BranchSteps

/-- What the method knows of a problem over points `P`, and its rules. -/
structure Rules (P Node : Type) where
  cost : P → Rat
  feasible : P → Bool
  /-- Lower bound of a node. `none` says that it holds no feasible point. -/
  bound : Node → Option Rat
  /-- Any search for points. What it returns is checked. -/
  propose : Node → Option P
  split : Node → Node × Node
  /-- Position of the next node. Any number will do. -/
  choose : List Node → Option P → Nat
  /-- Gap that is good enough. -/
  slack : Rat

variable {P Node : Type} (r : Rules P Node)

/-- The better of the best point so far and a proposal. -/
def update (best : Option P) (new : Option P) : Option P :=
  match new with
  | none => best
  | some x => if r.feasible x then
      match best with
      | none => some x
      | some b => if r.cost x < r.cost b then some x else some b
    else best

/-- No point below is better than the best one by more than the slack. -/
def closes (best : Option P) (n : Node) : Bool :=
  match r.bound n, best with
  | none, _ => true
  | some v, some b => decide (r.cost b ≤ v + r.slack)
  | some _, none => false

structure State (P Node : Type) where
  nodes : List Node
  best : Option P

def step (s : State P Node) : State P Node :=
  match s.nodes[r.choose s.nodes s.best % s.nodes.length]? with
  | none => s
  | some n =>
    let rest := s.nodes.eraseIdx (r.choose s.nodes s.best % s.nodes.length)
    let best := update r s.best (r.propose n)
    if closes r best n then ⟨rest, best⟩ else ⟨(r.split n).1 :: (r.split n).2 :: rest, best⟩

def run : Nat → State P Node → State P Node
  | 0, s => s
  | k + 1, s => run k (step r s)

/-- What the rules have to satisfy. `Mem n x` says that the point `x` belongs to the node `n`. -/
structure Valid (Mem : Node → P → Prop) (size : Node → Nat) : Prop where
  positive : ∀ n, 0 < size n
  /-- Bounds are right. -/
  sound : ∀ n x, Mem n x → r.feasible x = true → ∃ v, r.bound n = some v ∧ v ≤ r.cost x
  /-- A split loses no feasible point, and sizes do not grow. -/
  covers : ∀ n x, Mem n x → r.feasible x = true → Mem (r.split n).1 x ∨ Mem (r.split n).2 x
  shrinks : ∀ n, 1 < size n → size (r.split n).1 + size (r.split n).2 ≤ size n
  /-- The smallest nodes close at once. -/
  closed : ∀ n best, size n = 1 → closes r (update r best (r.propose n)) n = true

/-- Steps that are still needed at most. -/
def budget (size : Node → Nat) : List Node → Nat
  | [] => 0
  | n :: ns => (2 * size n - 1) + budget size ns

variable {r} {Mem : Node → P → Prop} {size : Node → Nat}

theorem budget_erase {n : Node} : ∀ {ns : List Node} {i : Nat}, ns[i]? = some n →
    budget size ns = (2 * size n - 1) + budget size (ns.eraseIdx i)
  | [], i, h => by simp at h
  | m :: ns, 0, h => by simp at h; subst h; simp [budget]
  | m :: ns, i + 1, h => by
    simp only [List.getElem?_cons_succ] at h
    simp only [budget, List.eraseIdx_cons_succ, budget_erase h]; omega

/-- Every step uses up at least one of the budget. -/
theorem step_budget (ok : Valid r Mem size) (s : State P Node) (h : s.nodes ≠ []) :
    budget size (step r s).nodes + 1 ≤ budget size s.nodes := by
  have len : 0 < s.nodes.length := List.length_pos_iff.mpr h
  have lt := Nat.mod_lt (r.choose s.nodes s.best) len
  unfold step
  rw [List.getElem?_eq_getElem lt]
  generalize hn : s.nodes[r.choose s.nodes s.best % s.nodes.length] = n
  have e := budget_erase (size := size) ((List.getElem?_eq_getElem lt).trans (congrArg some hn))
  have p := ok.positive n
  simp only
  split
  · simp only; omega
  · next c =>
    have big : 1 < size n := by
      have : size n ≠ 1 := fun h => c (ok.closed n s.best h)
      omega
    have := ok.shrinks n big
    have := ok.positive (r.split n).1
    have := ok.positive (r.split n).2
    simp only [budget]; omega

theorem run_done (ok : Valid r Mem size) : ∀ (k : Nat) (s : State P Node), budget size s.nodes ≤ k → (run r k s).nodes = []
  | 0, s, h => by
    cases e : s.nodes with
    | nil => simpa [run] using e
    | cons n ns => have := ok.positive n; simp [e, budget] at h; omega
  | k + 1, s, h => by
    by_cases e : s.nodes = []
    · have : step r s = s := by unfold step; simp [e]
      rw [run, this]; exact run_done ok k s (by simp [e, budget])
    · exact run_done ok k _ (by have := step_budget ok s e; omega)

/-- `b` is at least as good as `x`, up to the slack. -/
def Good (r : Rules P Node) (best : Option P) (x : P) : Prop := ∃ b, best = some b ∧ r.cost b ≤ r.cost x + r.slack

/-- Nothing is lost: the best point is feasible, and every feasible point is matched or still in an open node. -/
structure Safe (r : Rules P Node) (Mem : Node → P → Prop) (All : P → Prop) (s : State P Node) : Prop where
  real : ∀ b, s.best = some b → r.feasible b = true
  kept : ∀ x, All x → r.feasible x = true → Good r s.best x ∨ ∃ n ∈ s.nodes, Mem n x

theorem update_real {best new : Option P} (h : ∀ b, best = some b → r.feasible b = true) :
    ∀ b, update r best new = some b → r.feasible b = true := by
  intro b hb
  unfold update at hb
  split at hb
  · exact h b hb
  · split at hb
    · split at hb
      · simp_all
      · split at hb <;> simp_all
    · exact h b hb

theorem update_good {best new : Option P} {x : P} (h : Good r best x) : Good r (update r best new) x := by
  obtain ⟨b, rfl, le⟩ := h
  unfold update
  split
  · exact ⟨b, rfl, le⟩
  · next y =>
    split
    · by_cases c : r.cost y < r.cost b
      · exact ⟨y, by simp [c], by grind⟩
      · exact ⟨b, by simp [c], le⟩
    · exact ⟨b, rfl, le⟩

theorem step_safe (ok : Valid r Mem size) {All : P → Prop} {s : State P Node} (safe : Safe r Mem All s) : Safe r Mem All (step r s) := by
  unfold step
  split
  · exact safe
  · next n hn =>
    simp only
    have real := update_real (new := r.propose n) safe.real
    have other : ∀ {x m}, m ∈ s.nodes → Mem m x → m = n ∨ m ∈ s.nodes.eraseIdx (r.choose s.nodes s.best % s.nodes.length) := by
      intro x m hm _
      obtain ⟨j, hj, rfl⟩ := List.mem_iff_getElem.mp hm
      by_cases e : j = r.choose s.nodes s.best % s.nodes.length
      · left; subst e; rw [List.getElem?_eq_getElem hj] at hn; exact Option.some.inj hn
      · right; exact List.mem_eraseIdx_iff_getElem.mpr ⟨j, hj, e, rfl⟩
    split
    · next c =>
      refine ⟨real, fun x hx fx => ?_⟩
      rcases safe.kept x hx fx with g | ⟨m, hm, mx⟩
      · exact .inl (update_good g)
      · rcases other hm mx with rfl | hm'
        · obtain ⟨v, hv, le⟩ := ok.sound _ x mx fx
          cases eb : update r s.best (r.propose m) with
          | none => simp [closes, hv, eb] at c
          | some b =>
            simp only [closes, hv, eb, decide_eq_true_eq] at c
            exact .inl ⟨b, rfl, by grind⟩
        · exact .inr ⟨m, hm', mx⟩
    · refine ⟨real, fun x hx fx => ?_⟩
      rcases safe.kept x hx fx with g | ⟨m, hm, mx⟩
      · exact .inl (update_good g)
      · rcases other hm mx with rfl | hm'
        · rcases ok.covers _ x mx fx with h | h
          · exact .inr ⟨_, by simp, h⟩
          · exact .inr ⟨_, List.mem_cons_of_mem _ (List.mem_cons_self ..), h⟩
        · exact .inr ⟨m, by simp [hm'], mx⟩

theorem run_safe (ok : Valid r Mem size) {All : P → Prop} : ∀ (k : Nat) {s : State P Node}, Safe r Mem All s → Safe r Mem All (run r k s)
  | 0, _, h => h
  | k + 1, _, h => run_safe ok k (step_safe ok h)

/-- **Convergence.** From a root of size `N`, after `2 N - 1` steps no node is open. The method then holds a feasible
point within the slack of every other one, or there is no feasible point. -/
theorem converges (ok : Valid r Mem size) (root : Node) {k : Nat} (enough : 2 * size root - 1 ≤ k) :
    let s := run r k ⟨[root], none⟩
    s.nodes = [] ∧
      match s.best with
      | some b => r.feasible b = true ∧ ∀ x, Mem root x → r.feasible x = true → r.cost b ≤ r.cost x + r.slack
      | none => ∀ x, Mem root x → r.feasible x = false := by
  intro s
  have done : s.nodes = [] := run_done ok k _ (by simpa [budget] using enough)
  have safe : Safe r Mem (Mem root) s := run_safe ok k ⟨by simp, fun x hx _ => .inr ⟨root, by simp, hx⟩⟩
  refine ⟨done, ?_⟩
  have none_left : ∀ x, Mem root x → r.feasible x = true → Good r s.best x := by
    intro x hx fx
    rcases safe.kept x hx fx with g | ⟨n, hn, _⟩
    · exact g
    · rw [done] at hn; cases hn
  split
  · next b eb =>
    refine ⟨safe.real b eb, fun x hx fx => ?_⟩
    obtain ⟨c, hc, le⟩ := none_left x hx fx
    rw [eb] at hc; cases hc; exact le
  · next eb =>
    intro x hx
    cases fx : r.feasible x with
    | false => rfl
    | true => obtain ⟨c, hc, _⟩ := none_left x hx fx; rw [eb] at hc; cases hc

/-- **Convergence by depth**, for problems without a finite number of points. If the bound of every node at depth `D` is
within the slack, `2 ^ (D + 1) - 1` steps are enough. Halving the longest side of a box in `n` dimensions `n` times halves
all sides, so for a bound whose error is at most `L` times the longest side `W`, `D = n * log2 (L * W / slack)` will do. -/
theorem depth_converges (depth : Node → Nat) (D : Nat)
    (sound : ∀ n x, Mem n x → r.feasible x = true → ∃ v, r.bound n = some v ∧ v ≤ r.cost x)
    (covers : ∀ n x, Mem n x → r.feasible x = true → Mem (r.split n).1 x ∨ Mem (r.split n).2 x)
    (deeper : ∀ n, depth (r.split n).1 = depth n + 1 ∧ depth (r.split n).2 = depth n + 1)
    (tight : ∀ n best, D ≤ depth n → closes r (update r best (r.propose n)) n = true)
    (root : Node) (top : depth root = 0) {k : Nat} (enough : 2 ^ (D + 1) - 1 ≤ k) :
    let s := run r k ⟨[root], none⟩
    s.nodes = [] ∧
      match s.best with
      | some b => r.feasible b = true ∧ ∀ x, Mem root x → r.feasible x = true → r.cost b ≤ r.cost x + r.slack
      | none => ∀ x, Mem root x → r.feasible x = false := by
  have ok : Valid r Mem (fun n => 2 ^ (D - depth n)) := {
    positive := fun n => Nat.two_pow_pos _
    sound := sound
    covers := covers
    shrinks := fun n big => by
      have ⟨a, b⟩ := deeper n
      have lt : depth n < D := by
        apply Nat.lt_of_not_le; intro h
        rw [Nat.sub_eq_zero_of_le h] at big; simp at big
      have e : D - depth n = (D - (depth n + 1)) + 1 := by omega
      simp only [a, b]; rw [e, Nat.pow_succ]; omega
    closed := fun n best one => tight n best (by
      apply Nat.le_of_not_lt; intro h
      have := Nat.pow_lt_pow_right (a := 2) (by decide) (Nat.sub_pos_of_lt h)
      omega) }
  refine converges ok root ?_
  simp only [top, Nat.sub_zero]
  rw [Nat.pow_succ] at enough; omega

/-! What the bounds are worth. Once the best point is known, only bounds and splits decide how long the proof takes. -/

/-- Number of nodes of the tree in which `b` closes everything that it can: one for a node that closes, otherwise one more
than both halves have. -/
def Count (r : Rules P Node) (b : P) (c : Node → Nat) : Prop :=
  ∀ n, c n = if closes r (some b) n then 1 else c (r.split n).1 + c (r.split n).2 + 1

def sum (c : Node → Nat) : List Node → Nat
  | [] => 0
  | n :: ns => c n + sum c ns

theorem sum_erase {c : Node → Nat} {n : Node} : ∀ {ns : List Node} {i : Nat}, ns[i]? = some n → sum c ns = c n + sum c (ns.eraseIdx i)
  | [], i, h => by simp at h
  | m :: ns, 0, h => by simp at h; subst h; simp [sum]
  | m :: ns, i + 1, h => by
    simp only [List.getElem?_cons_succ] at h
    simp only [sum, List.eraseIdx_cons_succ, sum_erase h]; omega

/-- Nothing replaces an optimal point. -/
theorem update_best {b : P} (best : ∀ x, r.feasible x = true → r.cost b ≤ r.cost x) (new : Option P) : update r (some b) new = some b := by
  unfold update
  split
  · rfl
  · next x =>
    split
    · next h => simp [Rat.not_lt.mpr (best x h)]
    · rfl

theorem step_count {b : P} (best : ∀ x, r.feasible x = true → r.cost b ≤ r.cost x) {c : Node → Nat} (hc : Count r b c)
    {ns : List Node} (h : ns ≠ []) :
    (step r ⟨ns, some b⟩).best = some b ∧ sum c (step r ⟨ns, some b⟩).nodes + 1 = sum c ns := by
  have lt := Nat.mod_lt (r.choose ns (some b)) (List.length_pos_iff.mpr h)
  unfold step
  simp only [List.getElem?_eq_getElem lt, update_best best]
  generalize hn : ns[r.choose ns (some b) % ns.length] = n
  have e := sum_erase (c := c) ((List.getElem?_eq_getElem lt).trans (congrArg some hn))
  have k := hc n
  split
  · next d => rw [ite_eq_left d] at k; exact ⟨rfl, by simp only; omega⟩
  · next d => rw [ite_eq_right d] at k; exact ⟨rfl, by simp only [sum]; omega⟩

theorem count_positive {b : P} {c : Node → Nat} (hc : Count r b c) (n : Node) : 0 < c n := by
  rw [hc n]; split <;> omega

/-- **The number of steps is exact.** With an optimal point in hand the method needs as many steps as the tree has nodes, in
every order of the nodes and with every search for points. -/
theorem exact_steps {b : P} (best : ∀ x, r.feasible x = true → r.cost b ≤ r.cost x) {c : Node → Nat} (hc : Count r b c) :
    ∀ (k : Nat) (ns : List Node), (run r k ⟨ns, some b⟩).nodes = [] ↔ sum c ns ≤ k
  | 0, ns => by
    cases ns with
    | nil => simp [run, sum]
    | cons n ns => have := count_positive hc n; simp [run, sum]; omega
  | k + 1, ns => by
    by_cases h : ns = []
    · subst h
      have : step r ⟨[], some b⟩ = ⟨[], some b⟩ := by unfold step; simp
      rw [run, this]; simpa [sum] using exact_steps best hc k []
    · have ⟨e, n⟩ := step_count best hc h
      have : step r ⟨ns, some b⟩ = ⟨(step r ⟨ns, some b⟩).nodes, some b⟩ := by
        generalize step r ⟨ns, some b⟩ = s at e
        cases s; simp only at e; rw [e]
      rw [run, this, exact_steps best hc k _]; omega

/-- **Tighter bounds never cost steps.** With the same splits, rules that close every node which others close need no more. -/
theorem tighter {r' : Rules P Node} {b : P} (split : r'.split = r.split) (more : ∀ n, closes r (some b) n = true → closes r' (some b) n = true)
    {c c' : Node → Nat} (hc : Count r b c) (hc' : Count r' b c') : ∀ n, c' n ≤ c n := by
  intro n
  induction k : c n using Nat.strongRecOn generalizing n with
  | _ k ih =>
    subst k
    rw [hc' n]
    split
    · exact count_positive hc n
    · next d =>
      have open' : closes r (some b) n ≠ true := fun h => d (more n h)
      have e := hc n
      rw [ite_eq_right open'] at e
      rw [split]
      have := ih _ (by omega) (r.split n).1 rfl
      have := ih _ (by omega) (r.split n).2 rfl
      omega

/-! Boxes of integers. -/

abbrev Box := List (Int × Int)

def Inside : Box → List Int → Prop
  | [], [] => True
  | (lo, hi) :: b, v :: x => lo ≤ v ∧ v ≤ hi ∧ Inside b x
  | _, _ => False

def width (e : Int × Int) : Nat := (e.2 - e.1 + 1).toNat

/-- Number of integer points in a box. -/
def points : Box → Nat
  | [] => 1
  | e :: b => width e * points b

/-- Cuts coordinate `j` into `lo..m` and `m+1..hi`. -/
def cut (m : Int) : Nat → Box → Box × Box
  | _, [] => ([], [])
  | 0, (lo, hi) :: b => ((lo, m) :: b, (m + 1, hi) :: b)
  | j + 1, e :: b => (e :: (cut m j b).1, e :: (cut m j b).2)

/-- The cut goes through the box. -/
def Through (m : Int) : Nat → Box → Prop
  | _, [] => False
  | 0, (lo, hi) :: _ => lo ≤ m ∧ m < hi
  | j + 1, _ :: b => Through m j b

theorem cut_covers (m : Int) : ∀ (j : Nat) (b : Box) (x : List Int), Inside b x → Inside (cut m j b).1 x ∨ Inside (cut m j b).2 x
  | _, [], x, h => by cases x <;> simp [cut, Inside] at *
  | 0, (lo, hi) :: b, [], h => by simp [Inside] at h
  | 0, (lo, hi) :: b, v :: x, h => by
    simp only [cut, Inside] at *
    by_cases c : v ≤ m
    · exact .inl ⟨h.1, c, h.2.2⟩
    · exact .inr ⟨by omega, h.2⟩
  | j + 1, e :: b, [], h => by simp [Inside] at h
  | j + 1, (lo, hi) :: b, v :: x, h => by
    simp only [cut, Inside] at *
    rcases cut_covers m j b x h.2.2 with g | g
    · exact .inl ⟨h.1, h.2.1, g⟩
    · exact .inr ⟨h.1, h.2.1, g⟩

theorem cut_points (m : Int) : ∀ (j : Nat) (b : Box), Through m j b → points (cut m j b).1 + points (cut m j b).2 = points b
  | _, [], h => by simp [Through] at h
  | 0, (lo, hi) :: b, h => by
    simp only [Through] at h
    simp only [cut, points, width, ← Nat.add_mul]
    congr 1; omega
  | j + 1, e :: b, h => by
    simp only [Through] at h
    simp only [cut, points, ← Nat.mul_add, cut_points m j b h]

theorem cut_positive (m : Int) : ∀ (j : Nat) (b : Box), Through m j b → 0 < points b → 0 < points (cut m j b).1 ∧ 0 < points (cut m j b).2
  | _, [], h, _ => by simp [Through] at h
  | 0, (lo, hi) :: b, h, p => by
    simp only [Through] at h
    simp only [cut, points, width] at *
    have := Nat.pos_of_mul_pos_left p
    exact ⟨Nat.mul_pos (by omega) this, Nat.mul_pos (by omega) this⟩
  | j + 1, e :: b, h, p => by
    simp only [Through] at h
    simp only [cut, points] at *
    have a := Nat.pos_of_mul_pos_left p
    have c := Nat.pos_of_mul_pos_right p
    have := cut_positive m j b h a
    exact ⟨Nat.mul_pos c this.1, Nat.mul_pos c this.2⟩

/-- Bounded pure integer programs. Everything but `cost` and `feasible` may come from a heuristic. -/
structure Program where
  cost : List Int → Rat
  feasible : List Int → Bool
  bound : Box → Option Rat
  propose : Box → Option (List Int)
  /-- Coordinate and place of the split. A split that misses the box is replaced. -/
  pick : Box → Nat × Int
  choose : List { b : Box // 0 < points b } → Option (List Int) → Nat
  slack : Rat

instance through (m : Int) : ∀ (j : Nat) (b : Box), Decidable (Through m j b)
  | _, [] => isFalse (by simp [Through])
  | 0, (lo, hi) :: _ => inferInstanceAs (Decidable (lo ≤ m ∧ m < hi))
  | j + 1, _ :: b => through m j b

def fallback : Box → Nat × Int
  | [] => (0, 0)
  | (lo, hi) :: b => if lo < hi then (0, lo) else ((fallback b).1 + 1, (fallback b).2)

theorem fallback_through : ∀ (b : Box), 1 < points b → Through (fallback b).2 (fallback b).1 b
  | [], h => by simp [points] at h
  | (lo, hi) :: b, h => by
    simp only [fallback]
    split
    · next c => simp only [Through]; omega
    · next c =>
      simp only [Through]
      refine fallback_through b ?_
      simp only [points, width] at h
      have le : (hi - lo + 1).toNat ≤ 1 := by omega
      have := Nat.mul_le_mul_right (points b) le
      omega

def halves (p : Program) (n : { b : Box // 0 < points b }) : { b : Box // 0 < points b } × { b : Box // 0 < points b } :=
  if h : Through (p.pick n.1).2 (p.pick n.1).1 n.1 then
    (⟨_, (cut_positive _ _ _ h n.2).1⟩, ⟨_, (cut_positive _ _ _ h n.2).2⟩)
  else if h : Through (fallback n.1).2 (fallback n.1).1 n.1 then
    (⟨_, (cut_positive _ _ _ h n.2).1⟩, ⟨_, (cut_positive _ _ _ h n.2).2⟩)
  else (n, n)

def corner (b : Box) : List Int := b.map (·.1)

theorem corner_only : ∀ (b : Box) (x : List Int), points b = 1 → Inside b x → x = corner b
  | [], [], _, _ => rfl
  | [], _ :: _, _, h => by simp [Inside] at h
  | _ :: _, [], _, h => by simp [Inside] at h
  | (lo, hi) :: b, v :: x, one, h => by
    simp only [points, width] at one
    have a : (hi - lo + 1).toNat = 1 := Nat.dvd_one.mp ⟨_, one.symm⟩
    have c : points b = 1 := by rw [a, Nat.one_mul] at one; exact one
    simp only [Inside] at h
    simp only [corner, List.map_cons]
    rw [corner_only b x c h.2.2]
    congr 1; omega

/-- The rules as they run: a box with one point is evaluated. -/
def rules (p : Program) : Rules (List Int) { b : Box // 0 < points b } where
  cost := p.cost
  feasible := p.feasible
  bound n := if points n.1 = 1 then (if p.feasible (corner n.1) then some (p.cost (corner n.1)) else none) else p.bound n.1
  propose n := if points n.1 = 1 then some (corner n.1) else p.propose n.1
  split := halves p
  choose := p.choose
  slack := p.slack

theorem rules_valid (p : Program) (slack : 0 ≤ p.slack)
    (sound : ∀ b x, Inside b x → p.feasible x = true → ∃ v, p.bound b = some v ∧ v ≤ p.cost x) :
    Valid (rules p) (fun n x => Inside n.1 x) (fun n => points n.1) where
  positive n := n.2
  sound n x hx fx := by
    by_cases one : points n.1 = 1
    · have e := corner_only n.1 x one hx
      subst e
      exact ⟨p.cost (corner n.1), by simp only [rules] at *; simp [one, fx], Rat.le_refl⟩
    · obtain ⟨v, hv, le⟩ := sound n.1 x hx fx
      exact ⟨v, by simp [rules, one, hv], le⟩
  covers n x hx _ := by
    simp only [rules, halves]
    split
    · exact cut_covers _ _ _ _ hx
    · split
      · exact cut_covers _ _ _ _ hx
      · exact .inl hx
  shrinks n big := by
    simp only [rules, halves]
    split
    · next h => exact Nat.le_of_eq (cut_points _ _ _ h)
    · split
      · next h => exact Nat.le_of_eq (cut_points _ _ _ h)
      · next h => exact absurd (fallback_through n.1 big) h
  closed n best one := by
    cases fx : p.feasible (corner n.1) with
    | false => simp [closes, rules, one, fx]
    | true =>
      have : ∃ b, update (rules p) best (some (corner n.1)) = some b ∧ p.cost b ≤ p.cost (corner n.1) := by
        cases best with
        | none => exact ⟨corner n.1, by simp [update, rules, fx], Rat.le_refl⟩
        | some b =>
          by_cases c : p.cost (corner n.1) < p.cost b
          · exact ⟨corner n.1, by simp [update, rules, fx, c], Rat.le_refl⟩
          · exact ⟨b, by simp [update, rules, fx, c], Rat.not_lt.mp c⟩
      obtain ⟨b, hb, le⟩ := this
      have e : (rules p).propose n = some (corner n.1) := by simp [rules, one]
      have v : (rules p).bound n = some (p.cost (corner n.1)) := by simp [rules, one, fx]
      simp only [closes, e, hb, v, decide_eq_true_eq]
      show p.cost b ≤ p.cost (corner n.1) + p.slack
      grind

/-- **Branch and bound on a box with `N` integer points needs at most `2 N - 1` steps**, whatever chooses the nodes, the
splits, the bounds and the points. It ends with a feasible point within the slack of the optimum, or knows that none exists. -/
theorem integer_converges (p : Program) (slack : 0 ≤ p.slack)
    (sound : ∀ b x, Inside b x → p.feasible x = true → ∃ v, p.bound b = some v ∧ v ≤ p.cost x)
    (root : Box) (pos : 0 < points root) {k : Nat} (enough : 2 * points root - 1 ≤ k) :
    let s := run (rules p) k ⟨[⟨root, pos⟩], none⟩
    s.nodes = [] ∧
      match s.best with
      | some b => p.feasible b = true ∧ ∀ x, Inside root x → p.feasible x = true → p.cost b ≤ p.cost x + p.slack
      | none => ∀ x, Inside root x → p.feasible x = false := by
  have h := converges (rules_valid p slack sound) ⟨root, pos⟩ enough
  refine ⟨h.1, ?_⟩
  have g := h.2
  split
  · next b eb => rw [eb] at g; exact g
  · next eb => rw [eb] at g; exact g

/-- For `n` yes-or-no decisions this is `2 ^ (n + 1) - 1`. -/
theorem points_binary : ∀ n : Nat, points (List.replicate n (0, 1)) = 2 ^ n
  | 0 => rfl
  | n + 1 => by
    have : width (0, 1) = 2 := rfl
    simp only [List.replicate_succ, points, points_binary n, this, Nat.pow_succ]; omega

end OptimizeProofs.BranchSteps

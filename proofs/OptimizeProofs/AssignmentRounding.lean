import OptimizeProofs.WarehouseRounding

/-!
What can be promised for assignment. Every job takes one of its options, and an option uses capacity of one agent.

Finding any plan within the capacities is hard already, so no fast method can promise a plan that fits and costs at most a
fixed multiple. Rounding the relaxation promises something else: a plan that costs no more than the best one and overloads
every agent by at most its largest job (Shmoys and Tardos 1993). With capacities that are smaller by the largest job, the
plan fits. The proof follows iterative relaxation (Lau, Ravi, Singh, Iterative Methods in Combinatorial Optimization): as
long as shares remain, either the capacity of an agent can be dropped, or the shares can move at no cost.
-/

set_option linter.unusedSectionVars false

namespace OptimizeProofs.AssignmentRounding

open KnapsackGreedy (tot tot_nonneg)
open WarehouseRounding (tot_congr tot_mono tot_add tot_mul tot_const tot_swap tot_term tot_one count count_le count_lt)

variable {E A J : Type}

/-! Tools. -/

section
variable {I : Type}

theorem tot_filter (f : I → Rat) (p : I → Bool) : ∀ l, tot f (l.filter p) = tot (fun a => if p a then f a else 0) l
  | [] => rfl
  | a :: l => by simp only [List.filter_cons]; cases h : p a <;> simp [tot, h, tot_filter f p l, Rat.zero_add]

theorem tot_pick [DecidableEq I] (k : I) (r : Rat) : ∀ {l : List I}, l.Nodup → tot (fun i => if k = i then r else 0) l = if k ∈ l then r else 0
  | [], _ => by simp [tot]
  | a :: l, nd => by
    have ⟨out, nd⟩ := List.nodup_cons.mp nd
    simp only [tot, tot_pick k r nd, List.mem_cons]
    by_cases e : k = a
    · subst e; simp [out, Rat.add_zero]
    · simp [e, Rat.zero_add]

theorem tot_zero {f : I → Rat} {l : List I} (h : ∀ a ∈ l, f a = 0) : tot f l = 0 := by
  rw [tot_congr (g := fun _ => 0) h, tot_const]; grind

/-- A homogeneous system with more unknowns than rows has a solution that is not zero. -/
theorem null [DecidableEq I] : ∀ (rows : List (I → Rat)) (vars : List I), vars.Nodup → rows.length < vars.length →
    ∃ z : I → Rat, (∃ v ∈ vars, z v ≠ 0) ∧ (∀ v, v ∉ vars → z v = 0) ∧ ∀ a ∈ rows, tot (fun v => a v * z v) vars = 0
  | [], [], _, h => by simp at h
  | [], v :: vars, _, _ => ⟨fun u => if u = v then 1 else 0, ⟨v, by simp, by simp⟩, fun u hu => by simp at hu; simp [hu.1], by simp⟩
  | a :: rows, vars, nd, h => by
    by_cases c : ∃ p ∈ vars, a p ≠ 0
    · obtain ⟨p, hp, ap⟩ := c
      have len := List.length_erase_of_mem hp
      obtain ⟨z, ⟨v, hv, zv⟩, out, sol⟩ := null (rows.map (fun b u => b u - b p / a p * a u)) (vars.erase p) (nd.erase p) (by
        simp only [List.length_map, List.length_cons] at *; omega)
      have pout : p ∉ vars.erase p := fun h => (List.Nodup.mem_erase_iff nd).mp h |>.1 rfl
      let r := tot (fun u => a u * z u) (vars.erase p)
      have split : ∀ b : I → Rat, tot (fun u => b u * (if u = p then -r / a p else z u)) vars = b p * (-r / a p) + tot (fun u => b u * z u) (vars.erase p) := by
        intro b
        rw [KnapsackGreedy.tot_perm _ (List.perm_cons_erase hp)]
        simp only [tot, ite_true]
        rw [tot_congr (f := fun u => b u * (if u = p then -r / a p else z u)) (g := fun u => b u * z u) (fun u hu => by
          have : u ≠ p := fun e => pout (e ▸ hu)
          simp [this])]
      refine ⟨fun u => if u = p then -r / a p else z u, ⟨v, List.mem_of_mem_erase hv, ?_⟩, fun u hu => ?_, fun b hb => ?_⟩
      · have : v ≠ p := fun e => pout (e ▸ hv)
        simpa [this] using zv
      · have : u ≠ p := fun e => hu (e ▸ hp)
        simp only [this, ite_false]
        exact out u (fun h => hu (List.mem_of_mem_erase h))
      · rw [split b]
        rcases List.mem_cons.mp hb with rfl | hb
        · show b p * (-r / b p) + r = 0; grind
        · have s := sol _ (List.mem_map.mpr ⟨b, hb, rfl⟩)
          have : tot (fun u => (b u - b p / a p * a u) * z u) (vars.erase p) = tot (fun u => b u * z u) (vars.erase p) - b p / a p * r := by
            rw [← KnapsackGreedy.tot_linear]; exact tot_congr (fun u _ => by grind)
          rw [this] at s; grind
    · obtain ⟨z, some, out, sol⟩ := null rows vars nd (by simp only [List.length_cons] at h; omega)
      refine ⟨z, some, out, fun b hb => ?_⟩
      rcases List.mem_cons.mp hb with rfl | hb
      · exact tot_zero (fun v hv => by
          have : b v = 0 := Classical.byContradiction fun h => c ⟨v, hv, h⟩
          rw [this]; grind)
      · exact sol b hb
termination_by rows => rows.length

/-- The longest step that keeps every reserve `a` with rate `b` from going below zero uses one of them up. -/
theorem longest : ∀ (l : List (Rat × Rat)), (∀ q ∈ l, 0 < q.1) → (∃ q ∈ l, 0 < q.2) →
    ∃ t : Rat, 0 < t ∧ (∀ q ∈ l, 0 ≤ q.1 - t * q.2) ∧ ∃ q ∈ l, 0 < q.2 ∧ q.1 - t * q.2 = 0
  | [], _, h => by simp at h
  | (a, b) :: l, pos, h => by
    have a0 : 0 < a := pos (a, b) (by simp)
    have rest : ∀ q ∈ l, 0 < q.1 := fun q hq => pos q (by simp [hq])
    by_cases more : ∃ q ∈ l, 0 < q.2
    · obtain ⟨t, t0, ok, q, hq, q0, e⟩ := longest l rest more
      by_cases c : 0 ≤ a - t * b
      · exact ⟨t, t0, fun p hp => by rcases List.mem_cons.mp hp with rfl | hp; exact c; exact ok p hp, q, by simp [hq], q0, e⟩
      · have b0 : 0 < b := by
          apply Classical.byContradiction; intro n
          have := Rat.mul_nonneg (Rat.le_of_lt t0) (by grind : 0 ≤ -b); grind
        have s0 : 0 < a / b := by rw [Rat.div_def]; exact Rat.mul_pos a0 (Rat.inv_pos.mpr b0)
        have full : a / b * b = a := by grind
        have less : a / b ≤ t := by
          refine Rat.le_of_mul_le_mul_right (c := b) ?_ b0; grind
        refine ⟨a / b, s0, fun p hp => ?_, (a, b), by simp, b0, by grind⟩
        rcases List.mem_cons.mp hp with rfl | hp
        · simp only; grind
        · have := ok p hp; have := rest p hp
          by_cases n : 0 ≤ p.2
          · have := Rat.mul_le_mul_of_nonneg_right less n; grind
          · have := Rat.mul_nonneg (Rat.le_of_lt s0) (by grind : 0 ≤ -p.2); grind
    · have b0 : 0 < b := by
        obtain ⟨q, hq, q0⟩ := h
        rcases List.mem_cons.mp hq with rfl | hq
        · exact q0
        · exact absurd ⟨q, hq, q0⟩ more
      have s0 : 0 < a / b := by rw [Rat.div_def]; exact Rat.mul_pos a0 (Rat.inv_pos.mpr b0)
      refine ⟨a / b, s0, fun p hp => ?_, (a, b), by simp, b0, by grind⟩
      rcases List.mem_cons.mp hp with rfl | hp
      · have full : a / b * b = a := by grind
        show 0 ≤ a - a / b * b
        rw [full]; grind
      · have := rest p hp
        have : ¬0 < p.2 := fun h => more ⟨p, hp, h⟩
        have := Rat.mul_nonneg (Rat.le_of_lt s0) (by grind : 0 ≤ -p.2); grind
end

/-! The problem. -/

structure Tasks (E A J : Type) where
  options : List E
  jobs : List J
  agents : List A
  job : E → J
  agent : E → A
  cost : E → Rat
  weight : E → Rat
  capacity : A → Rat
  /-- The largest job of an agent. -/
  largest : A → Rat

structure Valid (p : Tasks E A J) : Prop where
  options : p.options.Nodup
  jobs : p.jobs.Nodup
  agents : p.agents.Nodup
  job : ∀ e ∈ p.options, p.job e ∈ p.jobs
  agent : ∀ e ∈ p.options, p.agent e ∈ p.agents
  weight : ∀ e ∈ p.options, 0 ≤ p.weight e ∧ p.weight e ≤ p.largest (p.agent e)
  largest : ∀ a ∈ p.agents, 0 ≤ p.largest a

variable [DecidableEq E] [DecidableEq A] [DecidableEq J] (p : Tasks E A J)

def part (x : E → Rat) (j : J) : Rat := tot (fun e => if p.job e = j then x e else 0) p.options
def load (x : E → Rat) (a : A) : Rat := tot (fun e => if p.agent e = a then p.weight e * x e else 0) p.options
def price (x : E → Rat) : Rat := tot (fun e => p.cost e * x e) p.options

/-- Shares of options that serve every job once. -/
structure Shares (x : E → Rat) : Prop where
  nonneg : ∀ e ∈ p.options, 0 ≤ x e
  served : ∀ j ∈ p.jobs, part p x j = 1

def split (x : E → Rat) (e : E) : Bool := decide (0 < x e ∧ x e < 1)

/-- What the load of an agent can become when shares grow to whole jobs. -/
def worst (x : E → Rat) (a : A) : Rat := tot (fun e => if p.agent e = a then (if 0 < x e then p.weight e else 0) else 0) p.options

/-- Room for the shares of an agent to grow. -/
def growth (x : E → Rat) (a : A) : Rat := tot (fun e => if p.agent e = a then (if split x e then 1 - x e else 0) else 0) p.options

variable {p}

theorem part_move (x z : E → Rat) (t : Rat) (j : J) : part p (fun e => x e + t * z e) j = part p x j + t * part p z j := by
  unfold part; rw [← tot_mul, ← tot_add]; exact tot_congr (fun e _ => by grind)

theorem load_move (x z : E → Rat) (t : Rat) (a : A) : load p (fun e => x e + t * z e) a = load p x a + t * load p z a := by
  unfold load; rw [← tot_mul, ← tot_add]; exact tot_congr (fun e _ => by grind)

theorem price_move (x z : E → Rat) (t : Rat) : price p (fun e => x e + t * z e) = price p x + t * price p z := by
  unfold price; rw [← tot_mul, ← tot_add]; exact tot_congr (fun e _ => by grind)

theorem share_le_one (v : Valid p) {x : E → Rat} (h : Shares p x) {e : E} (he : e ∈ p.options) : x e ≤ 1 := by
  have s := h.served _ (v.job e he)
  have := tot_term (f := fun d => if p.job d = p.job e then x d else 0) (l := p.options) (fun d hd => by
    have := h.nonneg d hd; split <;> grind) e he
  unfold part at s; simp only [ite_true] at this; grind

/-- **When a capacity can be dropped.** If the shares of an agent can grow by at most one job in total, it ends up with at most
one job too much, whatever happens to them. -/
theorem drop (v : Valid p) {x : E → Rat} (h : Shares p x) {a : A} (ha : a ∈ p.agents) (fits : load p x a ≤ p.capacity a) (g : growth p x a ≤ 1) :
    worst p x a ≤ p.capacity a + p.largest a := by
  have W := v.largest a ha
  have : worst p x a ≤ load p x a + p.largest a * growth p x a := by
    unfold worst load growth
    rw [← tot_mul, ← tot_add]
    refine tot_mono (fun e he => ?_)
    have x0 := h.nonneg e he
    have x1 := share_le_one v h he
    have ⟨w0, w1⟩ := v.weight e he
    by_cases o : p.agent e = a
    · rw [o] at w1
      simp only [o, ite_true, split]
      by_cases z : 0 < x e
      · by_cases u : x e < 1
        · have := Rat.mul_le_mul_of_nonneg_right w1 (by grind : 0 ≤ 1 - x e)
          simp [z, u]; grind
        · have : x e = 1 := by grind
          simp [this]; grind
      · have : x e = 0 := by grind
        simp [this]; grind
    · simp [o]; grind
  have := Rat.mul_le_mul_of_nonneg_left g W
  grind

/-- State of the method: which capacities still count, and what the others can become. -/
structure State (p : Tasks E A J) (x : E → Rat) (act : A → Bool) : Prop where
  shares : Shares p x
  kept : ∀ a ∈ p.agents, act a = true → load p x a ≤ p.capacity a
  dropped : ∀ a ∈ p.agents, act a = false → worst p x a ≤ p.capacity a + p.largest a

def Whole (p : Tasks E A J) (x : E → Rat) : Prop := ∀ e ∈ p.options, x e = 0 ∨ x e = 1

def open' (p : Tasks E A J) (x : E → Rat) (act : A → Bool) (a : A) : Bool := act a && decide (load p x a < p.capacity a)

/-- Shares, capacities that count, and those with room left. No step makes one of them more, and every step makes one less. -/
def size (p : Tasks E A J) (x : E → Rat) (act : A → Bool) : Nat :=
  count (fun e => if split x e then 1 else 0) p.options +
    count (fun a => (if act a then 1 else 0) + (if open' p x act a then 1 else 0)) p.agents

/-- If no capacity can be dropped, there are more shares than rows that bind them. -/
theorem many (v : Valid p) {x : E → Rat} {act : A → Bool} (s : State p x act) (some : ∃ e ∈ p.options, split x e = true)
    (none : ∀ a ∈ p.agents, act a = true → ¬growth p x a ≤ 1) :
    (p.jobs.filter fun j => p.options.any fun e => split x e && decide (p.job e = j)).length +
      (p.agents.filter fun a => act a && !open' p x act a).length < (p.options.filter (split x)).length := by
  generalize hJ : (p.jobs.filter fun j => p.options.any fun e => split x e && decide (p.job e = j)) = K
  generalize hT : (p.agents.filter fun a => act a && !open' p x act a) = T
  have ndK : K.Nodup := hJ ▸ v.jobs.filter _
  have ndT : T.Nodup := hT ▸ v.agents.filter _
  -- The shares of one job sum to one.
  have jobs : tot (fun e => if split x e then x e else 0) p.options = K.length := by
    have : (K.length : Rat) = tot (fun _ => (1 : Rat)) K := by rw [tot_const]; grind
    rw [this]
    have each : ∀ j ∈ K, (1 : Rat) = tot (fun e => if p.job e = j then (if split x e then x e else 0) else 0) p.options := by
      intro j hj
      rw [← hJ] at hj
      have ⟨hj, any⟩ := List.mem_filter.mp hj
      obtain ⟨d, hd, both⟩ := List.any_eq_true.mp any
      have ⟨sd, jd⟩ := Bool.and_eq_true_iff.mp both
      have jd := of_decide_eq_true jd
      rw [← s.shares.served j hj]
      refine tot_congr (fun e he => ?_)
      by_cases o : p.job e = j
      · simp only [o, ite_true]
        by_cases f : split x e = true
        · simp [f]
        · -- A whole job next to a share would be too much.
          have x0 := s.shares.nonneg e he
          have ne : e ≠ d := fun h => f (h ▸ sd)
          have sd' := of_decide_eq_true sd
          have total := s.shares.served j hj
          have one := tot_one (f := fun c => if p.job c = j then x c else 0) (g := fun c => if c = d then 0 else if p.job c = j then x c else 0)
            (a := d) v.options hd (fun b _ h => by simp [h])
          have term := tot_term (f := fun c => if c = d then 0 else if p.job c = j then x c else 0) (l := p.options) (fun c hc => by
            have := s.shares.nonneg c hc; split <;> (try split) <;> grind) e he
          unfold part at total
          rw [total] at one
          simp only [ite_true, jd, ne, ite_false, o] at one term
          have : x e < 1 := by grind
          have : ¬0 < x e := fun h => f (decide_eq_true ⟨h, this⟩)
          simp [f]; grind
      · simp [o]
    rw [tot_congr each, ← tot_swap (fun e j => if p.job e = j then (if split x e then x e else 0) else 0)]
    refine tot_congr (fun e he => ?_)
    rw [tot_pick _ _ ndK]
    by_cases f : split x e = true
    · have : p.job e ∈ K := by
        rw [← hJ]; refine List.mem_filter.mpr ⟨v.job e he, List.any_eq_true.mpr ⟨e, he, by simp [f]⟩⟩
      simp [this]
    · simp [f]
  have number : ((p.options.filter (split x)).length : Rat) = tot (fun e => if split x e then 1 else 0) p.options := by
    rw [← tot_filter, tot_const]; grind
  have room : tot (fun e => if split x e then 1 - x e else 0) p.options = (p.options.filter (split x)).length - K.length := by
    rw [number, ← jobs]
    have := KnapsackGreedy.tot_linear (fun e => if split x e then (1 : Rat) else 0) (fun e => if split x e then x e else 0) 1 p.options
    rw [Rat.one_mul] at this
    rw [← this]; exact tot_congr (fun e _ => by grind)
  have pos : ∀ e ∈ p.options, 0 ≤ (if split x e then 1 - x e else 0) := by
    intro e _
    by_cases f : split x e = true
    · have := of_decide_eq_true f; simp [f]; grind
    · simp [f]
  have groups : tot (growth p x) T ≤ tot (fun e => if split x e then 1 - x e else 0) p.options := by
    unfold growth
    rw [← tot_swap (fun e a => if p.agent e = a then (if split x e then 1 - x e else 0) else 0)]
    refine tot_mono (fun e he => ?_)
    rw [tot_pick _ _ ndT]
    have := pos e he
    split <;> grind
  have strict : (T.length : Rat) < tot (fun e => if split x e then 1 - x e else 0) p.options := by
    cases hc : T with
    | nil =>
      obtain ⟨e, he, f⟩ := some
      have := tot_term pos e he
      have := of_decide_eq_true f
      simp only [f, ite_true] at *; simp; grind
    | cons a T' =>
      have big : ∀ b ∈ T, 1 < growth p x b := fun b hb => by
        rw [← hT] at hb
        have ⟨hb, c⟩ := List.mem_filter.mp hb
        exact Rat.not_le.mp (none b hb (Bool.and_eq_true_iff.mp c).1)
      rw [hc] at groups big
      have first := big a (by simp)
      have rest := tot_mono (f := fun _ => (1 : Rat)) (g := growth p x) (l := T') (fun b hb => Rat.le_of_lt (big b (by simp [hb])))
      rw [tot_const] at rest
      simp only [tot] at groups
      simp only [List.length_cons]; push_cast; grind
  rw [room] at strict
  have : ((K.length + T.length : Nat) : Rat) < ((p.options.filter (split x)).length : Nat) := by push_cast; grind
  exact_mod_cast this

theorem not_split {x : E → Rat} (v : Valid p) (h : Shares p x) {e : E} (he : e ∈ p.options) (f : ¬split x e = true) : x e = 0 ∨ x e = 1 := by
  have := h.nonneg e he; have := share_le_one v h he
  have : ¬(0 < x e ∧ x e < 1) := fun h => f (decide_eq_true h)
  grind

/-- A direction that changes shares only, keeps every job and every full agent, and costs nothing. -/
theorem direction (v : Valid p) {x : E → Rat} {act : A → Bool} (s : State p x act) (some : ∃ e ∈ p.options, split x e = true)
    (none : ∀ a ∈ p.agents, act a = true → ¬growth p x a ≤ 1) :
    ∃ z : E → Rat, (∃ e ∈ p.options, z e < 0) ∧ (∀ e, ¬(e ∈ p.options ∧ split x e = true) → z e = 0) ∧ (∀ j ∈ p.jobs, part p z j = 0) ∧
      (∀ a ∈ p.agents, act a = true → open' p x act a = false → load p z a = 0) ∧ price p z ≤ 0 := by
  have more := many v s some none
  generalize hJ : (p.jobs.filter fun j => p.options.any fun e => split x e && decide (p.job e = j)) = K at more
  generalize hT : (p.agents.filter fun a => act a && !open' p x act a) = T at more
  obtain ⟨z, ⟨u, hu, zu⟩, out, sol⟩ := null (K.map (fun j e => if p.job e = j then (1 : Rat) else 0) ++ T.map (fun a e => if p.agent e = a then p.weight e else 0))
    (p.options.filter (split x)) (v.options.filter _) (by simpa using more)
  have out : ∀ e, ¬(e ∈ p.options ∧ split x e = true) → z e = 0 := fun e h => out e (fun m => h (List.mem_filter.mp m))
  have whole : ∀ f : E → Rat, tot (fun e => f e * z e) (p.options.filter (split x)) = tot (fun e => f e * z e) p.options := by
    intro f
    rw [tot_filter]
    refine tot_congr (fun e he => ?_)
    by_cases h : split x e = true
    · simp [h]
    · rw [out e (fun m => h m.2)]; simp
  have parts : ∀ j ∈ p.jobs, part p z j = 0 := by
    intro j hj
    by_cases h : j ∈ K
    · have := sol _ (List.mem_append_left _ (List.mem_map.mpr ⟨j, h, rfl⟩))
      rw [whole] at this
      rw [← this]; unfold part
      exact tot_congr (fun e _ => by split <;> grind)
    · refine tot_zero (fun e he => ?_)
      by_cases o : p.job e = j
      · have : ¬split x e = true := fun f => h (hJ ▸ List.mem_filter.mpr ⟨hj, List.any_eq_true.mpr ⟨e, he, by simp [f, o]⟩⟩)
        simp [o, out e (fun m => this m.2)]
      · simp [o]
  have loads : ∀ a ∈ p.agents, act a = true → open' p x act a = false → load p z a = 0 := by
    intro a ha on full
    have h : a ∈ T := hT ▸ List.mem_filter.mpr ⟨ha, by simp [on, full]⟩
    have := sol _ (List.mem_append_right _ (List.mem_map.mpr ⟨a, h, rfl⟩))
    rw [whole] at this
    rw [← this]; unfold load
    exact tot_congr (fun e _ => by split <;> grind)
  -- With a change, some share goes down, in both directions.
  have down : ∀ y : E → Rat, y u ≠ 0 → (∀ j ∈ p.jobs, part p y j = 0) → ∃ e ∈ p.options, y e < 0 := by
    intro y yu py
    apply Classical.byContradiction; intro no
    have hu' := (List.mem_filter.mp hu).1
    have all : ∀ e ∈ p.options, 0 ≤ y e := fun e he => Rat.not_lt.mp (fun h => no ⟨e, he, h⟩)
    have := tot_term (f := fun d => if p.job d = p.job u then y d else 0) (l := p.options) (fun d hd => by
      have := all d hd; split <;> grind) u hu'
    have := py _ (v.job u hu')
    have := all u hu'
    unfold part at *; simp only [ite_true] at *; grind
  by_cases c : price p z ≤ 0
  · exact ⟨z, down z zu parts, out, parts, loads, c⟩
  · have neg := fun f : E → Rat => tot_mul f (-1) p.options
    have parts' : ∀ j ∈ p.jobs, part p (fun e => -z e) j = 0 := by
      intro j hj
      have := parts j hj; have n := neg (fun e => if p.job e = j then z e else 0)
      unfold part at *; rw [this] at n
      rw [tot_congr (g := fun e => -1 * (if p.job e = j then z e else 0)) (fun e _ => by split <;> grind), n]; grind
    refine ⟨fun e => -z e, down _ (by grind) parts', fun e h => by simp [out e h], parts', fun a ha on full => ?_, ?_⟩
    · have := loads a ha on full; have n := neg (fun e => if p.agent e = a then p.weight e * z e else 0)
      unfold load at *; rw [this] at n
      rw [tot_congr (g := fun e => -1 * (if p.agent e = a then p.weight e * z e else 0)) (fun e _ => by split <;> grind), n]; grind
    · have n := neg (fun e => p.cost e * z e)
      unfold price at *
      rw [tot_congr (g := fun e => -1 * (p.cost e * z e)) (fun e _ => by grind), n]; grind

/-- **One step.** While shares remain, a capacity is dropped or the shares move, at no cost. -/
theorem step (v : Valid p) {x : E → Rat} {act : A → Bool} (s : State p x act) (some : ∃ e ∈ p.options, split x e = true) :
    ∃ y act', State p y act' ∧ price p y ≤ price p x ∧ size p y act' < size p x act := by
  by_cases can : ∃ a ∈ p.agents, act a = true ∧ growth p x a ≤ 1
  · obtain ⟨a, ha, on, g⟩ := can
    refine ⟨x, fun b => act b && !decide (b = a), ⟨s.shares, fun b hb h => ?_, fun b hb h => ?_⟩, Rat.le_refl, ?_⟩
    · exact s.kept b hb (Bool.and_eq_true_iff.mp h).1
    · by_cases e : b = a
      · subst e; exact drop v s.shares hb (s.kept b hb on) g
      · exact s.dropped b hb (by simpa [e] using h)
    · refine Nat.add_lt_add_left (count_lt (a := a) ?_ ha (fun b _ => ?_)) _
      · simp [on, open']; omega
      · by_cases e : b = a
        · subst e; simp [open']
        · simp [e, open']
  · obtain ⟨z, ⟨d, hd, zd⟩, out, parts, loads, cheap⟩ := direction v s some (fun a ha on g => can ⟨a, ha, on, g⟩)
    have still : ∀ e ∈ p.options, ¬split x e = true → z e = 0 := fun e _ f => out e (fun m => f m.2)
    have sd : split x d = true := Classical.byContradiction fun f => by have := still d hd f; grind
    obtain ⟨t, t0, ok, q, hq, q0, hit⟩ := longest
      ((p.options.filter (split x)).map (fun e => (x e, -z e)) ++
        (p.agents.filter (open' p x act)).map (fun a => (p.capacity a - load p x a, load p z a)))
      (fun q hq => by
        rcases List.mem_append.mp hq with hq | hq <;> obtain ⟨e, he, rfl⟩ := List.mem_map.mp hq <;> have ⟨_, f⟩ := List.mem_filter.mp he
        · exact (of_decide_eq_true f).1
        · have := of_decide_eq_true (Bool.and_eq_true_iff.mp f).2; simp only; grind)
      ⟨(x d, -z d), List.mem_append_left _ (List.mem_map.mpr ⟨d, List.mem_filter.mpr ⟨hd, sd⟩, rfl⟩), by simp only; grind⟩
    have shares : ∀ e ∈ p.options, split x e = true → 0 ≤ x e - t * -z e := fun e he f =>
      ok (x e, -z e) (List.mem_append_left _ (List.mem_map.mpr ⟨e, List.mem_filter.mpr ⟨he, f⟩, rfl⟩))
    have rooms : ∀ a ∈ p.agents, open' p x act a = true → 0 ≤ p.capacity a - load p x a - t * load p z a := fun a ha f =>
      ok (p.capacity a - load p x a, load p z a) (List.mem_append_right _ (List.mem_map.mpr ⟨a, List.mem_filter.mpr ⟨ha, f⟩, rfl⟩))
    have fewer : ∀ e ∈ p.options, (if split (fun e => x e + t * z e) e then 1 else 0) ≤ (if split x e then 1 else 0) := by
      intro e he
      by_cases f : split x e = true
      · simp only [f, ite_true]; split <;> omega
      · have : split (fun e => x e + t * z e) e = split x e := by unfold split; simp [still e he f, Rat.add_zero]
        rw [this]; exact Nat.le_refl _
    have flags : ∀ a ∈ p.agents, (if act a then 1 else 0) + (if open' p (fun e => x e + t * z e) act a then 1 else 0) ≤
        (if act a then 1 else 0) + (if open' p x act a then 1 else 0) := by
      intro a ha
      by_cases f : open' p x act a = true
      · simp only [f, ite_true]; split <;> split <;> omega
      · by_cases on : act a = true
        · have : open' p (fun e => x e + t * z e) act a = open' p x act a := by
            unfold open'; rw [load_move, loads a ha on (by simpa using f)]; simp [Rat.add_zero]
          rw [this]; exact Nat.le_refl _
        · simp [open', on]
    refine ⟨fun e => x e + t * z e, act, ⟨⟨fun e he => ?_, fun j hj => ?_⟩, fun a ha on => ?_, fun a ha off => ?_⟩, ?_, ?_⟩
    · by_cases f : split x e = true
      · have := shares e he f; grind
      · have := s.shares.nonneg e he; simp only [still e he f]; grind
    · rw [part_move, parts j hj, s.shares.served j hj]; grind
    · rw [load_move]
      by_cases f : open' p x act a = true
      · have := rooms a ha f; grind
      · rw [loads a ha on (by simpa using f)]; have := s.kept a ha on; grind
    · refine Rat.le_trans (tot_mono (fun e he => ?_)) (s.dropped a ha off)
      have ⟨w0, _⟩ := v.weight e he
      have x0 := s.shares.nonneg e he
      by_cases pos : 0 < x e
      · simp only [pos, ite_true]; split <;> (try split) <;> grind
      · have : x e = 0 := by grind
        have := still e he (fun f => pos (of_decide_eq_true f).1)
        simp_all [Rat.add_zero, Rat.lt_irrefl]
    · rw [price_move]
      have := Rat.mul_nonneg (Rat.le_of_lt t0) (by grind : 0 ≤ -price p z); grind
    · rcases List.mem_append.mp hq with hq | hq <;> obtain ⟨e, he, rfl⟩ := List.mem_map.mp hq <;> have ⟨he, f⟩ := List.mem_filter.mp he
      · refine Nat.add_lt_add_of_lt_of_le (count_lt (a := e) ?_ he fewer) (count_le flags)
        have : x e + t * z e = 0 := by simp only at hit; grind
        have : split (fun e => x e + t * z e) e = false := by simp [split, this]
        simp [f, this]
      · refine Nat.add_lt_add_of_le_of_lt (count_le fewer) (count_lt (a := e) ?_ he flags)
        have : ¬load p x e + t * load p z e < p.capacity e := by simp only at hit; grind
        have : open' p (fun e => x e + t * z e) act e = false := by unfold open'; rw [load_move]; simp [this]
        simp [f, this]

/-- **Rounding.** Shares within the capacities become whole jobs that cost no more, with at most one job too much per agent. -/
theorem rounding (v : Valid p) : ∀ (n : Nat) (x : E → Rat) (act : A → Bool), size p x act ≤ n → State p x act →
    ∃ y, Shares p y ∧ Whole p y ∧ price p y ≤ price p x ∧ ∀ a ∈ p.agents, load p y a ≤ p.capacity a + p.largest a := by
  have ready : ∀ (x : E → Rat) (act : A → Bool), State p x act → (¬∃ e ∈ p.options, split x e = true) →
      ∃ y, Shares p y ∧ Whole p y ∧ price p y ≤ price p x ∧ ∀ a ∈ p.agents, load p y a ≤ p.capacity a + p.largest a := by
    intro x act s no
    refine ⟨x, s.shares, fun e he => not_split v s.shares he (fun f => no ⟨e, he, f⟩), Rat.le_refl, fun a ha => ?_⟩
    cases on : act a with
    | true => have := s.kept a ha on; have := v.largest a ha; grind
    | false =>
      refine Rat.le_trans (tot_mono (fun e he => ?_)) (s.dropped a ha on)
      have ⟨w0, _⟩ := v.weight e he
      rcases not_split v s.shares he (fun f => no ⟨e, he, f⟩) with h | h <;> simp only [h] <;> split <;> grind
  intro n
  induction n with
  | zero =>
    intro x act small s
    by_cases some : ∃ e ∈ p.options, split x e = true
    · obtain ⟨_, _, _, _, lt⟩ := step v s some; omega
    · exact ready x act s some
  | succ n ih =>
    intro x act small s
    by_cases some : ∃ e ∈ p.options, split x e = true
    · obtain ⟨y, act', sy, cy, lt⟩ := step v s some
      obtain ⟨w, a, b, c, d⟩ := ih y act' (by omega) sy
      exact ⟨w, a, b, Rat.le_trans c cy, d⟩
    · exact ready x act s some

/-- **The guarantee.** From cheapest shares within the capacities follows a plan of whole jobs that costs no more than any plan
within the capacities, and overloads every agent by at most its largest job. -/
theorem guarantee (v : Valid p) {x : E → Rat} (h : Shares p x) (fits : ∀ a ∈ p.agents, load p x a ≤ p.capacity a)
    (best : ∀ y, Shares p y → (∀ a ∈ p.agents, load p y a ≤ p.capacity a) → price p x ≤ price p y) :
    ∃ y, Shares p y ∧ Whole p y ∧ (∀ a ∈ p.agents, load p y a ≤ p.capacity a + p.largest a) ∧
      ∀ O, Shares p O → (∀ a ∈ p.agents, load p O a ≤ p.capacity a) → price p y ≤ price p O := by
  obtain ⟨y, sy, wy, cy, ly⟩ := rounding v _ x (fun _ => true) (Nat.le_refl _) ⟨h, fun a ha _ => fits a ha, fun _ _ h => by simp at h⟩
  exact ⟨y, sy, wy, ly, fun O hO fO => Rat.le_trans cy (best O hO fO)⟩

/-- **A plan that fits.** With shares for capacities that are smaller by the largest job, the plan fits the real capacities. It
costs no more than any plan within the smaller ones. -/
theorem fitting (v : Valid p) {x : E → Rat} (h : Shares p x) (fits : ∀ a ∈ p.agents, load p x a ≤ p.capacity a - p.largest a)
    (best : ∀ y, Shares p y → (∀ a ∈ p.agents, load p y a ≤ p.capacity a - p.largest a) → price p x ≤ price p y) :
    ∃ y, Shares p y ∧ Whole p y ∧ (∀ a ∈ p.agents, load p y a ≤ p.capacity a) ∧
      ∀ O, Shares p O → (∀ a ∈ p.agents, load p O a ≤ p.capacity a - p.largest a) → price p y ≤ price p O := by
  obtain ⟨y, sy, wy, ly, cy⟩ := guarantee (p := { p with capacity := fun a => p.capacity a - p.largest a })
    ⟨v.options, v.jobs, v.agents, v.job, v.agent, v.weight, v.largest⟩ (x := x) ⟨h.nonneg, h.served⟩ fits
    (fun y hy fy => best y ⟨hy.nonneg, hy.served⟩ fy)
  refine ⟨y, ⟨sy.nonneg, sy.served⟩, wy, fun a ha => ?_, fun O hO fO => cy O ⟨hO.nonneg, hO.served⟩ fO⟩
  have := ly a ha
  have : load { p with capacity := fun a => p.capacity a - p.largest a } y a = load p y a := rfl
  simp only at *; grind

end OptimizeProofs.AssignmentRounding

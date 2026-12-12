import Std
import Init.Data.Rat.Lemmas

/-!
Soundness of exact certificates for finite rational linear programs.
Only Lean's bundled library is used. The search algorithm is not trusted.
-/
namespace OptimizeProofs

def qsum : Nat → (Nat → Rat) → Rat
  | 0, _ => 0
  | n + 1, f => qsum n f + f n

theorem qsum_congr (n : Nat) (f g : Nat → Rat)
    (h : ∀ i, i < n → f i = g i) : qsum n f = qsum n g := by
  induction n with
  | zero => rfl
  | succ n ih =>
    simp only [qsum]
    rw [ih (fun i hi => h i (by omega)), h n (by omega)]

theorem qsum_add (n : Nat) (f g : Nat → Rat) :
    qsum n (fun i => f i + g i) = qsum n f + qsum n g := by
  induction n with
  | zero => simp [qsum, Rat.add_zero]
  | succ n ih =>
    simp only [qsum, ih]
    simp only [Rat.add_assoc, Rat.add_left_comm, Rat.add_comm]

theorem qsum_mul_left (n : Nat) (a : Rat) (f : Nat → Rat) :
    qsum n (fun i => a * f i) = a * qsum n f := by
  induction n with
  | zero => simp [qsum]
  | succ n ih => simp only [qsum, ih, Rat.mul_add]

theorem qsum_mul_right (n : Nat) (f : Nat → Rat) (a : Rat) :
    qsum n (fun i => f i * a) = qsum n f * a := by
  induction n with
  | zero => simp [qsum]
  | succ n ih => simp only [qsum, ih, Rat.add_mul]

theorem qsum_zero (n : Nat) : qsum n (fun _ => 0) = 0 := by
  induction n with
  | zero => rfl
  | succ n ih => simp only [qsum, ih, Rat.add_zero]

theorem qsum_swap (m n : Nat) (f : Nat → Nat → Rat) :
    qsum m (fun i => qsum n (fun j => f i j)) =
      qsum n (fun j => qsum m (fun i => f i j)) := by
  induction m with
  | zero => simp only [qsum, qsum_zero]
  | succ m ih => simp only [qsum, ih, qsum_add]

theorem qsum_le (n : Nat) (f g : Nat → Rat)
    (h : ∀ i, i < n → f i ≤ g i) : qsum n f ≤ qsum n g := by
  induction n with
  | zero => exact Rat.le_refl
  | succ n ih =>
    have before := ih (fun i hi => h i (by omega))
    have last := h n (by omega)
    exact Rat.le_trans (Rat.add_le_add_right.mpr before) (Rat.add_le_add_left.mpr last)

def dot (n : Nat) (a x : Nat → Rat) : Rat := qsum n (fun j => a j * x j)

def Feasible (m n : Nat) (A : Nat → Nat → Rat) (b x : Nat → Rat) : Prop :=
  ∀ i : Fin m, dot n (A i.val) x ≤ b i.val

def DualFeasible (m n : Nat) (A : Nat → Nat → Rat) (c y : Nat → Rat) : Prop :=
  (∀ i : Fin m, 0 ≤ y i.val) ∧
  (∀ j : Fin n, qsum m (fun i => y i * A i j.val) = c j.val)

def IsOptimal (m n : Nat) (A : Nat → Nat → Rat) (b c x : Nat → Rat) : Prop :=
  Feasible m n A b x ∧ ∀ z, Feasible m n A b z → dot n c z ≤ dot n c x

theorem weighted_transpose (m n : Nat) (A : Nat → Nat → Rat) (y x : Nat → Rat) :
    qsum m (fun i => y i * dot n (A i) x) =
      qsum n (fun j => (qsum m (fun i => y i * A i j)) * x j) := by
  calc
    _ = qsum m (fun i => qsum n (fun j => y i * (A i j * x j))) := by
      apply qsum_congr
      intro i _
      exact (qsum_mul_left n (y i) (fun j => A i j * x j)).symm
    _ = qsum n (fun j => qsum m (fun i => y i * (A i j * x j))) := qsum_swap m n _
    _ = _ := by
      apply qsum_congr
      intro j _
      simp only [← Rat.mul_assoc, qsum_mul_right]

/-- Weak duality over all rational assignments, including free/negative variables. -/
theorem weak_duality (m n : Nat) (A : Nat → Nat → Rat) (b c x y : Nat → Rat)
    (hx : Feasible m n A b x) (hy : DualFeasible m n A c y) :
    dot n c x ≤ dot m y b := by
  have columns : dot n c x = qsum m (fun i => y i * dot n (A i) x) := by
    rw [weighted_transpose]
    apply qsum_congr
    intro j hj
    rw [hy.2 ⟨j, hj⟩]
  rw [columns]
  exact qsum_le m _ _ (fun i hi => Rat.mul_le_mul_of_nonneg_left (hx ⟨i, hi⟩) (hy.1 ⟨i, hi⟩))

/-- Matching feasible primal/dual objectives certify a global maximum. -/
theorem optimality_sound (m n : Nat) (A : Nat → Nat → Rat) (b c x y : Nat → Rat)
    (hx : Feasible m n A b x) (hy : DualFeasible m n A c y)
    (objectives_match : dot n c x = dot m y b) : IsOptimal m n A b c x := by
  refine ⟨hx, ?_⟩
  intro z hz
  rw [objectives_match]
  exact weak_duality m n A b c z y hz hy

/-- A nonnegative zero-column multiplier with negative weighted RHS refutes feasibility. -/
theorem farkas_sound (m n : Nat) (A : Nat → Nat → Rat) (b y : Nat → Rat)
    (nonnegative : ∀ i : Fin m, 0 ≤ y i.val)
    (zero_columns : ∀ j : Fin n, qsum m (fun i => y i * A i j.val) = 0)
    (negative_rhs : dot m y b < 0) : ¬ ∃ x, Feasible m n A b x := by
  intro ⟨x, hx⟩
  have bound := weak_duality m n A b (fun _ => 0) x y hx ⟨nonnegative, zero_columns⟩
  have zero : dot n (fun _ => 0) x = 0 := by simp only [dot, Rat.zero_mul, qsum_zero]
  rw [zero] at bound
  exact Rat.not_lt.mpr bound negative_rhs

/-- The two integer branch domains cover every integer assignment. -/
theorem integer_split_covers (x k : Int) : x ≤ k ∨ k + 1 ≤ x := by omega

/-- A rational optimum that belongs to a restricted domain is also optimal there. -/
theorem restricted_optimality (m n : Nat) (A : Nat → Nat → Rat) (b c x : Nat → Rat)
    (domain : (Nat → Rat) → Prop) (optimum : IsOptimal m n A b c x) (hx : domain x) :
    (Feasible m n A b x ∧ domain x) ∧
      ∀ z, Feasible m n A b z ∧ domain z → dot n c z ≤ dot n c x := by
  exact ⟨⟨optimum.1, hx⟩, fun z hz => optimum.2 z hz.1⟩

end OptimizeProofs

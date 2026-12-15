import Std

/-!
# Integer packing bounds in RSI v8

All vectors are indexed from zero. The cost cutoff c·x ≤ incumbent − 1
is one of the rows. The other rows describe the remaining capacity after
fixing a prefix. The weighted contradiction is valid for any nonnegative
integer prices, including rounded or inexact suggestions from an LP solver.

This proves the mathematical pruning rule. It does not verify the MPS
parser, Python implementation, or correspondence of bit indices to tuples.
-/
namespace PackingV8

abbrev Vec := Nat → Int

def dot : Nat → Vec → Vec → Int
  | 0, _, _ => 0
  | k+1, u, v => dot k u v + u k * v k

private theorem append_price (n : Nat) (v row x : Vec) (price : Int) :
    dot n (fun j => v j + price * row j) x = dot n v x + price * dot n row x := by
  induction n with
  | zero => simp [dot]
  | succ n ih =>
    simp only [dot, ih, Int.add_mul, Int.mul_add, Int.mul_assoc]
    omega

theorem weighted_rows (m n : Nat) (a : Nat → Vec) (x y : Vec) :
    dot m y (fun i => dot n (a i) x) =
    dot n (fun j => dot m y (fun i => a i j)) x := by
  induction m with
  | zero =>
    simp only [dot]
    induction n with
    | zero => rfl
    | succ n ih => simp only [dot, ← ih, Int.zero_mul, Int.add_zero]
  | succ m ih => simp only [dot, ih, append_price]

def floorSum : Nat → Vec → Vec → Int
  | 0, _, _ => 0
  | k+1, w, upper => floorSum k w upper + min 0 (w k * upper k)

theorem box_floor (n : Nat) (w upper x : Vec)
    (hx : ∀ j : Fin n, 0 ≤ x j ∧ x j ≤ upper j) :
    floorSum n w upper ≤ dot n w x := by
  induction n with
  | zero => exact Int.le_refl _
  | succ n ih =>
    have prev := ih fun j => hx j.castSucc
    have last : 0 ≤ x n ∧ x n ≤ upper n := hx (Fin.last n)
    have term : min 0 (w n * upper n) ≤ w n * x n := by
      by_cases h : 0 ≤ w n
      · have pos := Int.mul_nonneg h last.1
        omega
      · have prod := Int.mul_nonneg (show 0 ≤ -w n by omega) (Int.sub_nonneg.mpr last.2)
        rw [Int.neg_mul, Int.mul_sub] at prod
        omega
    simp only [floorSum, dot]
    omega

theorem capacity (m : Nat) (loads prices rhs : Vec)
    (h : ∀ i : Fin m, loads i ≤ rhs i) (hy : ∀ i : Fin m, 0 ≤ prices i) :
    dot m prices loads ≤ dot m prices rhs := by
  induction m with
  | zero => exact Int.le_refl _
  | succ m ih =>
    have prev := ih (fun i => h i.castSucc) (fun i => hy i.castSucc)
    have last : prices m * loads m ≤ prices m * rhs m :=
      Int.mul_le_mul_of_nonneg_left (h (Fin.last m)) (hy (Fin.last m))
    simp only [dot]
    omega

/-- A strictly negative budget rules out every assignment to this suffix. -/
theorem prune (m n : Nat) (a : Nat → Vec) (rhs prices upper : Vec)
    (hy : ∀ i : Fin m, 0 ≤ prices i)
    (negative : dot m prices rhs <
        floorSum n (fun j => dot m prices (fun i => a i j)) upper) :
    ¬ ∃ x : Vec, (∀ j : Fin n, 0 ≤ x j ∧ x j ≤ upper j) ∧
                 (∀ i : Fin m, dot n (a i) x ≤ rhs i) := by
  rintro ⟨x, hx, feasible⟩
  have h := capacity m (fun i => dot n (a i) x) prices rhs feasible hy
  rw [weighted_rows] at h
  exact (Int.not_lt_of_ge (Int.le_trans (box_floor n _ _ x hx) h)) negative

/-- Any strictly cheaper feasible integer solution has to satisfy the cutoff row. -/
theorem closed (n : Nat) (cost incumbent : Vec) (feasible : Vec → Prop)
    (point : feasible incumbent)
    (excluded : ¬ ∃ x, feasible x ∧ dot n cost x ≤ dot n cost incumbent - 1) :
    feasible incumbent ∧ ∀ x, feasible x → dot n cost incumbent ≤ dot n cost x := by
  refine ⟨point, ?_⟩
  intro x hx
  have no : ¬ dot n cost x ≤ dot n cost incumbent - 1 := fun h => excluded ⟨x, hx, h⟩
  omega

end PackingV8

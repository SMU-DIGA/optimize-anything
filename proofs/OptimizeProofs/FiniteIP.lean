import OptimizeProofs.BoundedSearch

/-!
An exact integer program on finite lists of allowed values. Both pruning tests
use independent minima of remaining terms. The specification uses ordinary
dot products and quantifies over every feasible vector, including ties.
-/

namespace OptimizeProofs.FiniteIP

set_option autoImplicit false

structure Row where
  coeff : List Int
  rhs : Int

structure Model where
  domains : List (List Int)
  objective : List Int
  rows : List Row

/-- Missing coefficients count as zero. The external driver requires exact widths. -/
def dot (a x : List Int) : Int := (a.zipWith (· * ·) x).sum

def Feasible (p : Model) (x : List Int) : Prop :=
  BoundedSearch.Fits p.domains x ∧ ∀ r ∈ p.rows, dot r.coeff x ≤ r.rhs

def Optimal (p : Model) (x : List Int) : Prop :=
  Feasible p x ∧ ∀ y, Feasible p y → dot p.objective x ≤ dot p.objective y

open BoundedSearch

def term (a : List Int) (j : Nat) (x : Int) : Int := a[j]?.getD 0 * x

theorem terms_dot (a x : List Int) (i : Nat) :
    costFrom (term a) i x = dot (a.drop i) x := by
  induction x generalizing i with
  | nil => simp [costFrom, dot]
  | cons x xs ih =>
    rw [costFrom, ih, term, ← List.tail_drop, ← List.head?_drop]
    cases a.drop i <;> simp [dot]

def accepts (p : Model) (x : List Int) : Bool :=
  p.rows.all fun r => decide (dot r.coeff x ≤ r.rhs)

/-- Prune the whole branch when any row is already impossible. -/
def impossible (p : Model) (pre : List Int) (ds : List (List Int)) : Bool :=
  p.rows.any fun r =>
    decide (r.rhs < dot r.coeff pre + lower (term r.coeff) pre.length ds)

theorem impossible_safe (p : Model) (pre : List Int) (ds : List (List Int)) (x : List Int)
    (hx : Branch (accepts p) pre ds x) : impossible p pre ds = false := by
  apply List.any_eq_false.mpr
  intro r hr
  have le := branch_bound (term r.coeff) (accepts p) hx
  simp only [cost, terms_dot, List.drop_zero] at le
  obtain ⟨_, _, _, ok⟩ := hx
  have h := of_decide_eq_true (List.all_eq_true.mp ok r hr)
  exact fun bad => Int.not_lt.mpr (Int.le_trans le h) (of_decide_eq_true bad)

def cuts (p : Model) : Pruner (accepts p) := ⟨impossible p, impossible_safe p⟩

def solve (p : Model) (hint : Option (List Int)) : Option (List Int) :=
  BoundedSearch.solve (term p.objective) (accepts p) (cuts p) p.domains hint

theorem feasible_iff (p : Model) (x : List Int) :
    BoundedSearch.Feasible (accepts p) p.domains x ↔ Feasible p x := by
  simp [BoundedSearch.Feasible, Feasible, accepts, List.all_eq_true]

theorem solve_optimal (p : Model) (hint : Option (List Int)) {x : List Int}
    (found : solve p hint = some x) : Optimal p x := by
  have spec := BoundedSearch.solve_optimal (term p.objective) (accepts p) (cuts p) found
  refine ⟨(feasible_iff p x).mp spec.1, ?_⟩
  intro y hy
  simpa only [cost, terms_dot, List.drop_zero] using spec.2 y ((feasible_iff p y).mpr hy)

theorem solve_none_iff (p : Model) (hint : Option (List Int)) :
    solve p hint = none ↔ ¬ ∃ x, Feasible p x := by
  simp only [solve, BoundedSearch.solve_none_iff, feasible_iff]

/-- A feasible model always has a returned optimum, with no success premise. -/
theorem solve_complete (p : Model) (hint : Option (List Int)) (feas : ∃ x, Feasible p x) :
    ∃ x, solve p hint = some x ∧ Optimal p x := by
  cases h : solve p hint with
  | none => exact False.elim ((solve_none_iff p hint).mp h feas)
  | some x => exact ⟨x, rfl, solve_optimal p hint h⟩

end OptimizeProofs.FiniteIP

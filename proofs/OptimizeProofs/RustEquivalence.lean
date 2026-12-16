import OptimizeProofs.FromRust

/-! Compare the extracted programs with the checked machine model as functions.
These equalities include short circuits and every rejected computation. -/
namespace OptimizeProofs.RustEquivalence
open RustRational
set_option autoImplicit false

theorem create_eq : FromRust.create = new := rfl
theorem neg_eq : FromRust.neg = checkedNeg := rfl
theorem add_eq : FromRust.add = checkedAdd := rfl
theorem sub_eq : FromRust.sub = checkedSub := rfl
theorem mul_eq : FromRust.mul = checkedMul := rfl
theorem div_eq : FromRust.div = checkedDiv := rfl
theorem cmp_eq : FromRust.cmp = checkedCmp := rfl
theorem dot_eq : FromRust.dot = checkedDot := rfl

theorem floor_eq : FromRust.floor = checkedFloor := rfl
theorem ceil_eq : FromRust.ceil = checkedCeil := rfl

open RustChecker
theorem row_eq : FromRust.row = rowValue := rfl
theorem scatter_eq : FromRust.scatterRow = scatter := rfl
theorem transpose_eq : FromRust.transpose = transposeProduct := rfl
theorem passesRow_eq : FromRust.passesRow = rowOK := rfl
theorem passesColumns_eq : FromRust.passesColumns = columnsOK := rfl
theorem verify_eq : FromRust.verify = verifyInner := rfl
theorem integral_eq : FromRust.integral = integral := rfl
theorem mixed_eq : FromRust.mixed = verify := rfl
theorem farkas_eq : FromRust.farkas = checkFarkas := rfl
theorem split_eq : FromRust.split = RustSplit.checkedSplit := rfl

theorem dispatch_eq : FromRust.dispatch = RustSplit.dispatch := rfl

theorem partition {n j left right : Nat} {kinds : Nat → VariableKind} {s : Rat}
    {b : RustSplit.Box} {out : RustSplit.Box × RustSplit.Box}
    (h : FromRust.dispatch n kinds j left right s b = some out) (x : Nat → Rat)
    (domain : MixedDomain n kinds x) :
    (RustSplit.inside n b x ↔ RustSplit.inside n out.1 x ∨ RustSplit.inside n out.2 x) ∧
    ¬(RustSplit.inside n out.1 x ∧ RustSplit.inside n out.2 x) := by
  rw [dispatch_eq] at h
  exact ⟨RustSplit.coverage h x domain, RustSplit.disjoint h x⟩

theorem lp_iff {p : Model} (h : Canonical p) (version : Nat) (x y : List Rat) :
    FromRust.verify p version x y = true ↔
    version = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ Safe p x y ∧ LP p x y :=
  verifyInner_iff h version x y

theorem mixed_iff {p : Model} {kinds : List VariableKind} (h : Canonical p)
    (hk : kinds.length = p.n) (version : Nat) (x y : List Rat) :
    FromRust.mixed p kinds version x y = true ↔
      version = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ Safe p x y ∧ LP p x y ∧
        MixedDomain p.n (kindAt kinds) (PythonSparse.val x) :=
  verify_iff h hk version x y

theorem farkas_iff {p : Model} (h : Canonical p) (version : Nat) (y : List Rat) :
    FromRust.farkas p version y = true ↔
    version = 1 ∧ y.length = p.m ∧ TransSafe p y ∧ DotSafe p.rhs y ∧ Farkas p y :=
  checkFarkas_iff h version y

/-- The same normalized model and vectors are sent to the CLI in the boundary test. -/
def cap (b : Rat) : Model := ⟨[[(0,1)],[(0,-1)]],[b,0],[(limit : Rat)]⟩

theorem width_separates :
    LP (cap 2) [2] [(limit : Rat),0] ∧
    FromRust.mixed (cap 2) [.continuous] 1 [2] [(limit : Rat),0] = false := by
  constructor
  · unfold LP Feasible DualFeasible
    decide +kernel
  · decide +kernel

def Representable (p : Model) (x y : List Rat) : Prop :=
  (∀ r ∈ p.rows, ∀ t ∈ r, Fits t.2) ∧
  ∀ q ∈ p.rhs ++ p.objective ++ x ++ y, Fits q

/-- Even for valid dimensions and machine-representable inputs, removing
    intermediate overflow from the contract would make it false. -/
theorem no_total_equivalence :
    ¬ (∀ (p : Model) (x y : List Rat), Canonical p → x.length = p.n → y.length = p.m →
      Representable p x y → (FromRust.verify p 1 x y = true ↔ LP p x y)) := by
  intro total
  have canonical : Canonical (cap 2) := by
    simp [Canonical, cap, Model.m, Model.n]
  have representable : Representable (cap 2) [2] [(limit : Rat), 0] := by
    simp [Representable, cap]
    unfold Fits
    decide +kernel
  have accepted := (total (cap 2) [2] [(limit : Rat),0] canonical rfl rfl representable).mpr width_separates.1
  have rejection : FromRust.verify (cap 2) 1 [2] [(limit : Rat), 0] = false := by
    decide +kernel
  rw [rejection] at accepted
  contradiction

end OptimizeProofs.RustEquivalence

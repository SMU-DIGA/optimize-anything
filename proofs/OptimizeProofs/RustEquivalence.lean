import OptimizeProofs.FromRust
import OptimizeProofs.RustWide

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

open RustChecker RustPromotion
open PythonSparse (val Vec)

theorem ops_eq : FromRust.ops = machine := rfl

theorem accumulate_eq (s : Number) (a b : Rat) :
    (FromRust.accumulate s a b).value = s.value + a * b :=
  translate_correct s (.plus .acc (.product a b))

theorem total_eq (xs ys : List Rat) :
    (FromRust.total xs ys).value = RustWide.product xs ys :=
  translate_fold (fun ab : Rat × Rat => .plus .acc (.product ab.1 ab.2))
    (xs.zip ys) (.small 0)

theorem exactDot_eq (xs ys : List Rat) :
    (FromRust.exactDot xs ys).map Number.value =
      if xs.length = ys.length then some (dot xs.length (val xs) (val ys)) else none := by
  by_cases h : xs.length = ys.length
  · simp [FromRust.exactDot, h, total_eq, RustWide.product_spec xs ys h]
  · simp [FromRust.exactDot, h]

theorem row_eq (r : Row) (x : List Rat) :
    (FromRust.row r x).value = RustWide.row r x :=
  translate_fold (fun ja : Nat × Rat => .plus .acc (.product ja.2 (val x ja.1)))
    r (.small 0)

def readVec (s : FromRust.Register) : Vec := fun j => (s j).value

theorem scatter_eq (s : FromRust.Register) (r : Row) (v : Rat) :
    readVec (FromRust.scatterRow s r v) = RustWide.scatter (readVec s) r v := by
  unfold FromRust.scatterRow RustWide.scatter
  refine fold_correct readVec _ _ ?_ r s
  intro z ja
  funext j
  by_cases h : ja.1 = j <;> simp [readVec, update, h, accumulate_eq]

theorem transpose_eq (rows : List Row) (y : List Rat) (n : Nat) :
    readVec (FromRust.transpose rows y n) = RustWide.transpose rows y n := by
  unfold FromRust.transpose RustWide.transpose
  refine fold_correct readVec _ _ ?_ (rows.zip y) (fun _ => .small 0)
  intro s rv
  by_cases hv : rv.2.num = 0 <;> simp [hv, scatter_eq]

theorem column_eq (rows : List Row) (y : List Rat) (n j : Nat) :
    (FromRust.transpose rows y n j).value = RustWide.transpose rows y n j :=
  congrFun (transpose_eq rows y n) j

private theorem small_value (v : Rat) : (Number.small v).value = v := rfl

theorem verify_eq : FromRust.verify = RustWide.wideLP := by
  funext p v x y
  apply Bool.eq_iff_iff.mpr
  simp only [FromRust.verify, RustWide.wideLP, nonnegative, Bool.and_eq_true,
    decide_eq_true_eq, ops_eq, compare_value, le_order, eq_order,
    row_eq, column_eq, total_eq, small_value]

theorem integral_eq : FromRust.integral = integral := rfl

theorem mixed_eq : FromRust.mixed = RustWide.wideMixed := by
  funext p kinds v x y
  rw [FromRust.mixed, verify_eq]
  rfl

theorem farkas_eq : FromRust.farkas = RustWide.wideFarkas := by
  funext p v y
  apply Bool.eq_iff_iff.mpr
  simp only [FromRust.farkas, RustWide.wideFarkas, nonnegative, Bool.and_eq_true,
    decide_eq_true_eq, ops_eq, compare_value, eq_order, lt_order,
    column_eq, total_eq, small_value]

theorem dense_eq (rows : List (List Rat)) (y : List Rat) (j : Nat) :
    (FromRust.denseColumn rows y j).value = RustWide.denseColumn rows y j :=
  translate_fold (fun rv : List Rat × Rat => .plus .acc (.product (val rv.1 j) rv.2))
    (rows.zip y) (.small 0)

theorem boundLeaf_eq (rows : List (List Rat)) (rhs objective y : List Rat)
    (incumbent : Option Number) :
    FromRust.boundLeaf rows rhs objective y incumbent =
      RustWide.boundLeaf rows rhs objective y (incumbent.map Number.value) := by
  cases incumbent with
  | none => rfl
  | some v =>
    apply Bool.eq_iff_iff.mpr
    simp only [FromRust.boundLeaf, RustWide.boundLeaf, nonnegative, Option.map_some,
      Bool.and_eq_true, decide_eq_true_eq, ops_eq, compare_value, eq_order, le_order,
      dense_eq, total_eq, small_value]

theorem split_eq : FromRust.split = RustSplit.checkedSplit := by
  funext k lo hi
  simp only [FromRust.split, RustSplit.checkedSplit, add_eq, ops_eq, compare_value, small_value]

theorem dispatch_eq : FromRust.dispatch = RustSplit.dispatch := by
  funext n kinds j l r s b
  rw [FromRust.dispatch, split_eq]
  rfl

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
    version = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ LP p x y := by
  rw [verify_eq, RustWide.wideLP_iff h]

theorem mixed_iff {p : Model} {kinds : List VariableKind} (h : Canonical p)
    (hk : kinds.length = p.n) (version : Nat) (x y : List Rat) :
    FromRust.mixed p kinds version x y = true ↔
      version = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ LP p x y ∧
        MixedDomain p.n (kindAt kinds) (PythonSparse.val x) := by
  rw [mixed_eq, RustWide.wideMixed_iff h hk]

theorem farkas_iff {p : Model} (h : Canonical p) (version : Nat) (y : List Rat) :
    FromRust.farkas p version y = true ↔
    version = 1 ∧ y.length = p.m ∧ Farkas p y := by
  rw [farkas_eq, RustWide.wideFarkas_iff h]

/-- The original narrow path rejects. The promoted path accepts. The same model and vectors are sent to the CLI in the boundary test. -/
def cap (b : Rat) : Model := ⟨[[(0,1)],[(0,-1)]],[b,0],[(limit : Rat)]⟩

theorem width_separates :
    LP (cap 2) [2] [(limit : Rat),0] ∧
    verifyInner (cap 2) 1 [2] [(limit : Rat),0] = false ∧
    FromRust.mixed (cap 2) [.continuous] 1 [2] [(limit : Rat),0] = true := by
  unfold LP Feasible DualFeasible
  decide +kernel

def Representable (p : Model) (x y : List Rat) : Prop :=
  (∀ r ∈ p.rows, ∀ t ∈ r, Fits t.2) ∧
  ∀ q ∈ p.rhs ++ p.objective ++ x ++ y, Fits q

/-- Even for valid dimensions and machine-representable inputs, removing
    intermediate overflow from the contract would make it false. -/
theorem narrow_no_total_equivalence :
    ¬ (∀ (p : Model) (x y : List Rat), Canonical p → x.length = p.n → y.length = p.m →
      Representable p x y → (verifyInner p 1 x y = true ↔ LP p x y)) := by
  intro total
  have canonical : Canonical (cap 2) := by
    simp [Canonical, cap, Model.m, Model.n]
  have representable : Representable (cap 2) [2] [(limit : Rat), 0] := by
    simp [Representable, cap]
    unfold Fits
    decide +kernel
  have accepted := (total (cap 2) [2] [(limit : Rat),0] canonical rfl rfl representable).mpr width_separates.1
  have rejection := width_separates.2.1
  rw [rejection] at accepted
  contradiction

end OptimizeProofs.RustEquivalence

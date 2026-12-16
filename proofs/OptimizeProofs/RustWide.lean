import OptimizeProofs.RustChecker

/-!
Exact sparse replay on parsed rational inputs. The wide operations model
unbounded rational arithmetic, assuming sufficient resources. Widths are erased here. The numerical
interpretation is the exact value after promotion as needed. Every certificate
accepted using only checked machine operations remains accepted.
-/
namespace OptimizeProofs.RustWide

set_option autoImplicit false
open RustChecker
open PythonSparse (coeff val Vec)

def row (r : Row) (x : List Rat) : Rat :=
  r.foldl (fun s ja => s + ja.2 * val x ja.1) 0

def scatter (s : Vec) (r : Row) (v : Rat) : Vec :=
  r.foldl (fun z ja => update z ja.1 (z ja.1 + ja.2 * v)) s

def transpose (rows : List Row) (y : List Rat) (_n : Nat) : Vec :=
  (rows.zip y).foldl (fun s rv =>
    if rv.2.num = 0 then s else scatter s rv.1 rv.2) (fun _ => 0)

def product (xs ys : List Rat) : Rat :=
  (xs.zip ys).foldl (fun s ab => s + ab.1 * ab.2) 0

def wideLP (p : Model) (version : Nat) (x y : List Rat) : Bool :=
  decide (version = 1 ∧ x.length = p.n ∧ y.length = p.m) &&
  decide (∀ i : Fin p.m, row (p.rows.getD i []) x ≤ val p.rhs i) &&
  nonnegative y &&
  decide (∀ j : Fin p.n, transpose p.rows y p.n j = val p.objective j) &&
  decide (product p.objective x = product p.rhs y)

def wideFarkas (p : Model) (version : Nat) (y : List Rat) : Bool :=
  decide (version = 1 ∧ y.length = p.m) &&
  nonnegative y &&
  decide (∀ j : Fin p.n, transpose p.rows y p.n j = 0) &&
  decide (product p.rhs y < 0)

def wideMixed (p : Model) (kinds : List VariableKind) (version : Nat) (x y : List Rat) : Bool :=
  wideLP p version x y && checkIntegrality kinds x

theorem row_spec (r : Row) (x : List Rat) (n : Nat) (ok : ∀ t ∈ r, t.1 < n) :
    row r x = dot n (coeff r) (val x) :=
  PythonSparse.rowSum_eq n r (val x) ok

theorem product_spec (xs ys : List Rat) (len : xs.length = ys.length) :
    product xs ys = dot xs.length (val xs) (val ys) := by
  rw [product, RustRational.fold_dot _ _ _ len, Rat.zero_add]

theorem scatter_spec (s : Vec) (r : Row) (v : Rat) :
    scatter s r v = increment s r v := by
  induction r generalizing s with
  | nil =>
    funext j
    simp [scatter, increment, coeff, Rat.add_zero]
  | cons ja rest ih =>
    obtain ⟨j,a⟩ := ja
    rw [scatter, List.foldl_cons]
    change scatter (update s j (s j + a*v)) rest v = _
    rw [ih]
    funext k
    by_cases h : j = k
    · subst k
      simp [increment, coeff, update, Rat.mul_add, Rat.add_assoc, Rat.mul_comm a]
    · simp [increment, coeff, update, h, Rat.zero_add]

private theorem qsum_shift (n : Nat) (f : Vec) :
    qsum (n+1) f = f 0 + qsum n (fun i => f (i+1)) := by
  induction n with
  | zero => simp [qsum, Rat.add_zero, Rat.zero_add]
  | succ n ih =>
    rw [qsum, ih, Rat.add_assoc]
    rfl

private theorem total_cons (r : Row) (rs : List Row) (v : Rat) (y : List Rat) (j : Nat) :
    total (r::rs) (v::y) j = v * coeff r j + total rs y j := by
  simp only [total, List.length_cons, qsum_shift, val, List.getD_cons_zero, List.getD_cons_succ]

private theorem transpose_loop (rows : List Row) (y : List Rat) (s : Vec)
    (len : rows.length = y.length) :
    (rows.zip y).foldl (fun z rv =>
      if rv.2.num = 0 then z else scatter z rv.1 rv.2) s =
      fun j => s j + total rows y j := by
  induction rows generalizing s y with
  | nil => funext j; simp [total, qsum, Rat.add_zero]
  | cons r rs ih =>
    cases y with
    | nil => simp at len
    | cons v y =>
      simp only [List.length_cons, Nat.succ.injEq] at len
      rw [List.zip_cons_cons, List.foldl_cons, ih y _ len]
      simp only [total_cons]
      by_cases hv : v.num = 0
      · rw [ite_eq_left hv]
        simp only [Rat.num_eq_zero.mp hv, Rat.zero_mul, Rat.zero_add]
      · simp only [hv, ↓reduceIte, scatter_spec, increment, Rat.add_assoc]

theorem transpose_spec (rows : List Row) (y : List Rat) (n : Nat)
    (len : rows.length = y.length) :
    transpose rows y n = total rows y := by
  rw [transpose, transpose_loop _ _ _ len]
  simp only [Rat.zero_add]

theorem rows_iff {p : Model} (canon : Canonical p) (x : List Rat) :
    (∀ i : Fin p.m, row (p.rows.getD i []) x ≤ val p.rhs i) ↔
    Feasible p.m p.n p.A (val p.rhs) (val x) := by
  apply forall_congr'
  intro i
  have hi : i.val < p.rows.length := canon.1.symm ▸ i.isLt
  have hr : p.rows.getD i [] ∈ p.rows := by
    rw [List.getD_eq_getElem?_getD, List.getElem?_eq_getElem hi]
    exact List.getElem_mem _
  rw [row_spec _ _ p.n (canon.2 _ hr)]

theorem columns_iff {p : Model} (canon : Canonical p) (y : List Rat)
    (len : y.length = p.m) (c : Vec) :
    (∀ j : Fin p.n, transpose p.rows y p.n j = c j) ↔ Columns p y c := by
  rw [transpose_spec _ _ _ (canon.1.trans len.symm)]
  simp only [Columns, total, canon.1, Model.A]

theorem wideLP_iff {p : Model} (canon : Canonical p) (version : Nat) (x y : List Rat) :
    wideLP p version x y = true ↔
      version = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ LP p x y := by
  simp only [wideLP, Bool.and_eq_true, decide_eq_true_eq]
  by_cases hx : x.length = p.n
  · by_cases hy : y.length = p.m
    · rw [rows_iff canon, nonnegative_iff y _ hy, columns_iff canon y hy (val p.objective),
        product_spec _ _ hx.symm, product_spec _ _ hy.symm, dot_flip p.m]
      simp only [LP, DualFeasible, Columns]
      grind only
    · simp [hy]
  · simp [hx]

theorem wideFarkas_iff {p : Model} (canon : Canonical p) (version : Nat) (y : List Rat) :
    wideFarkas p version y = true ↔
      version = 1 ∧ y.length = p.m ∧ Farkas p y := by
  simp only [wideFarkas, Bool.and_eq_true, decide_eq_true_eq]
  by_cases hy : y.length = p.m
  · rw [nonnegative_iff y _ hy, columns_iff canon y hy (fun _ => 0),
      product_spec _ _ hy.symm, dot_flip p.m]
    unfold Farkas
    grind only
  · simp [hy]

theorem wideMixed_iff {p : Model} {kinds : List VariableKind} (canon : Canonical p)
    (hk : kinds.length = p.n) (version : Nat) (x y : List Rat) :
    wideMixed p kinds version x y = true ↔
      version = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ LP p x y ∧
        MixedDomain p.n (kindAt kinds) (val x) := by
  rw [wideMixed, Bool.and_eq_true, wideLP_iff canon]
  by_cases hx : x.length = p.n
  · rw [checkIntegrality_iff _ _ _ hk hx]
    simp only [and_assoc]
  · simp [hx]

theorem wideLP_optimal {p : Model} {version : Nat} {x y : List Rat}
    (canon : Canonical p) (ok : wideLP p version x y = true) :
    IsOptimal p.m p.n p.A (val p.rhs) (val p.objective) (val x) := by
  obtain ⟨_, _, _, primal, dual, same⟩ := (wideLP_iff canon _ _ _).mp ok
  exact optimality_sound _ _ _ _ _ _ _ primal dual same

theorem wideMixed_optimal {p : Model} {kinds : List VariableKind} {version : Nat} {x y : List Rat}
    (canon : Canonical p) (hk : kinds.length = p.n) (ok : wideMixed p kinds version x y = true) :
    IsMixedOptimal p.m p.n p.A (val p.rhs) (val p.objective) (kindAt kinds) (val x) := by
  have ⟨_, _, _, _, mixedOk⟩ := (wideMixed_iff canon hk _ _ _).mp ok
  rw [wideMixed, Bool.and_eq_true] at ok
  have ⟨feas, best⟩ := wideLP_optimal canon ok.1
  exact ⟨feas, mixedOk, fun z hz _ => best z hz⟩

theorem wideFarkas_sound {p : Model} {version : Nat} {y : List Rat}
    (canon : Canonical p) (ok : wideFarkas p version y = true) :
    ¬ ∃ x, Feasible p.m p.n p.A (val p.rhs) x := by
  obtain ⟨_, _, positive, cols, neg⟩ := (wideFarkas_iff canon _ _).mp ok
  exact farkas_sound _ _ _ _ _ positive cols neg

theorem preserves_lp {p : Model} {version : Nat} {x y : List Rat}
    (canon : Canonical p) (ok : verifyInner p version x y = true) :
    wideLP p version x y = true := by
  obtain ⟨v, hx, hy, _, good⟩ := (verifyInner_iff canon _ _ _).mp ok
  exact (wideLP_iff canon _ _ _).mpr ⟨v, hx, hy, good⟩

theorem preserves_mixed {p : Model} {kinds : List VariableKind} {version : Nat} {x y : List Rat}
    (canon : Canonical p) (ok : RustChecker.verify p kinds version x y = true) :
    wideMixed p kinds version x y = true := by
  rw [RustChecker.verify, Bool.and_eq_true] at ok
  rw [wideMixed, Bool.and_eq_true]
  exact ⟨preserves_lp canon ok.1, ok.2⟩

theorem preserves_farkas {p : Model} {version : Nat} {y : List Rat}
    (canon : Canonical p) (ok : checkFarkas p version y = true) :
    wideFarkas p version y = true := by
  obtain ⟨v, hy, _, _, good⟩ := (checkFarkas_iff canon _ _).mp ok
  exact (wideFarkas_iff canon _ _).mpr ⟨v, hy, good⟩

/-! A Bound node receives the dense normalized matrix produced by
`validate_model`. The incumbent is the maximization cutoff in that model. -/

def denseColumn (rows : List (List Rat)) (y : List Rat) (j : Nat) : Rat :=
  (rows.zip y).foldl (fun s rv => s + val rv.1 j * rv.2) 0

def boundLeaf (rows : List (List Rat)) (rhs objective y : List Rat)
    (incumbent : Option Rat) : Bool :=
  match incumbent with
  | none => false
  | some v =>
    decide (y.length = rhs.length) && nonnegative y &&
    decide (∀ j : Fin objective.length, denseColumn rows y j = val objective j) &&
    decide (product rhs y ≤ v)

def DenseCanonical (rows : List (List Rat)) (rhs objective : List Rat) : Prop :=
  rows.length = rhs.length ∧ ∀ r ∈ rows, r.length = objective.length

def denseMatrix (rows : List (List Rat)) (i j : Nat) : Rat :=
  val (rows.getD i []) j

theorem denseColumn_spec (rows : List (List Rat)) (y : List Rat) (j : Nat)
    (len : rows.length = y.length) :
    denseColumn rows y j =
      qsum rows.length (fun i => val y i * denseMatrix rows i j) := by
  have eq := product_spec (rows.map (fun r => val r j)) y (by rw [List.length_map, len])
  rw [product, List.zip_map_left, List.foldl_map, List.length_map, dot_flip] at eq
  refine eq.trans ?_
  apply qsum_congr
  intro i hi
  simp only [denseMatrix, val, List.getD_eq_getElem?_getD, List.getElem?_map,
    List.getElem?_eq_getElem hi, Option.map_some, Option.getD_some]

variable {rows : List (List Rat)} {rhs objective y : List Rat} {incumbent : Option Rat}

theorem boundLeaf_iff (canon : DenseCanonical rows rhs objective) (y : List Rat)
    (incumbent : Option Rat) :
    boundLeaf rows rhs objective y incumbent = true ↔
      ∃ v, incumbent = some v ∧ y.length = rhs.length ∧
        DualFeasible rhs.length objective.length (denseMatrix rows) (val objective) (val y) ∧
        dot rhs.length (val y) (val rhs) ≤ v := by
  cases incumbent with
  | none => simp [boundLeaf]
  | some v =>
    by_cases hy : y.length = rhs.length
    · simp only [boundLeaf, Bool.and_eq_true, decide_eq_true_eq, nonnegative_iff y _ hy,
        denseColumn_spec rows y _ (canon.1.trans hy.symm), canon.1, product_spec _ _ hy.symm,
        dot_flip rhs.length (val rhs), DualFeasible]
      grind only
    · simp [boundLeaf, hy]

theorem boundLeaf_reject_iff (canon : DenseCanonical rows rhs objective) (y : List Rat)
    (incumbent : Option Rat) :
    boundLeaf rows rhs objective y incumbent = false ↔
      incumbent = none ∨ y.length ≠ rhs.length ∨
      (∃ i : Fin rhs.length, val y i < 0) ∨
      (∃ j : Fin objective.length,
        qsum rhs.length (fun i => val y i * denseMatrix rows i j) ≠ val objective j) ∨
      (∃ v, incumbent = some v ∧ v < dot rhs.length (val y) (val rhs)) := by
  rw [← Bool.not_eq_true, boundLeaf_iff canon]
  cases incumbent with
  | none => simp
  | some v =>
    simp only [Option.some.injEq, DualFeasible, ne_eq, ← Rat.not_le]
    grind only

theorem boundLeaf_sound (canon : DenseCanonical rows rhs objective)
    (ok : boundLeaf rows rhs objective y incumbent = true)
    (x : Vec) (hx : Feasible rhs.length objective.length (denseMatrix rows) (val rhs) x) :
    TreeConclusion incumbent (dot objective.length (val objective) x) := by
  obtain ⟨v, rfl, _, dual, bound⟩ := (boundLeaf_iff canon _ _).mp ok
  exact Rat.le_trans (weak_duality _ _ _ _ _ _ _ hx dual) bound

theorem boundLeaf_tree (canon : DenseCanonical rows rhs objective)
    (ok : boundLeaf rows rhs objective y incumbent = true) (kinds : Nat → VariableKind) :
    CertifiedTree rhs.length objective.length (denseMatrix rows) (val objective) kinds
      (val rhs) incumbent := by
  obtain ⟨v, rfl, _, dual, bound⟩ := (boundLeaf_iff canon _ _).mp ok
  exact .boundLeaf (val y) dual bound

end OptimizeProofs.RustWide

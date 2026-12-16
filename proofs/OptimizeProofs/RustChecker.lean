import OptimizeProofs.RustRational
import OptimizeProofs.PythonSparse

/-!
Acceptance semantics of the sparse LP and Farkas checks after canonicalization
and vector parsing. The canonicalizer supplies aligned rows and valid indices.
Functional updates represent writes to the accumulator vector. Diagnostics and
the order of reporting failures are unobserved.
-/
namespace OptimizeProofs.RustChecker

set_option autoImplicit false
open RustRational
open PythonSparse (coeff val Vec)

abbrev Row := List (Nat × Rat)

structure Model where
  rows : List Row
  rhs : List Rat
  objective : List Rat

abbrev Model.n (p : Model) := p.objective.length
abbrev Model.m (p : Model) := p.rhs.length
abbrev Model.A (p : Model) (i : Nat) := coeff (p.rows.getD i [])

def Canonical (p : Model) : Prop :=
  p.rows.length = p.m ∧ ∀ r ∈ p.rows, ∀ t ∈ r, t.1 < p.n

def rowValue (r : Row) (x : List Rat) : Option Rat :=
  r.foldlM (fun s ja => do checkedAdd s (← checkedMul ja.2 (val x ja.1))) 0

def update (s : Vec) (j : Nat) (v : Rat) : Vec := fun k => if j = k then v else s k

def scatter (s : Vec) (r : Row) (v : Rat) : Option Vec :=
  r.foldlM (fun z ja => do
    let u ← checkedMul ja.2 v
    let w ← checkedAdd (z ja.1) u
    return update z ja.1 w) s

def transposeProduct (rows : List Row) (y : List Rat) (_n : Nat) : Option Vec :=
  (rows.zip y).foldlM (fun s rv =>
    if rv.2.num = 0 then some s else scatter s rv.1 rv.2) (fun _ => 0)

def rowOK (p : Model) (x : List Rat) (i : Nat) : Bool :=
  match rowValue (p.rows.getD i []) x with
  | none => false
  | some v => match checkedCmp v (val p.rhs i) with
    | none | some .gt => false
    | _ => true

def nonnegative (y : List Rat) : Bool := y.all (fun v => decide (0 ≤ v.num))

def columnsOK (p : Model) (y : List Rat) (c : Vec) : Bool :=
  match transposeProduct p.rows y p.n with
  | none => false
  | some v => decide (∀ j : Fin p.n, v j = c j)

def equalObjectives (p : Model) (x y : List Rat) : Bool :=
  match checkedDot p.objective x, checkedDot p.rhs y with
  | some u, some v => decide (u = v)
  | _, _ => false

def verifyInner (p : Model) (version : Nat) (x y : List Rat) : Bool :=
  decide (version = 1 ∧ x.length = p.n ∧ y.length = p.m) &&
  decide (∀ i : Fin p.m, rowOK p x i = true) && nonnegative y &&
  columnsOK p y (val p.objective) && equalObjectives p x y

def checkFarkas (p : Model) (version : Nat) (y : List Rat) : Bool :=
  decide (version = 1 ∧ y.length = p.m) && nonnegative y &&
  columnsOK p y (fun _ => 0) &&
  match checkedDot p.rhs y with
  | some v => decide (v.num < 0)
  | none => false


def rowSafe (r : Row) (x : List Rat) : Bool :=
  partialSafe 0 (r.map fun ja => (ja.2, val x ja.1))

theorem rowValue_spec (r : Row) (x : List Rat) (n : Nat) (ok : ∀ t ∈ r, t.1 < n) :
    rowValue r x = if rowSafe r x then some (dot n (coeff r) (val x)) else none := by
  have h := fold_spec 0 (r.map fun ja => (ja.2, val x ja.1))
  simp only [List.foldlM_map, List.foldl_map] at h
  rw [← PythonSparse.rowSum_eq n r (val x) ok]
  exact h

/-- Every intermediate product and partial sum is tested in iteration order. -/
def scatterSafe (v : Rat) : Vec → Row → Bool
  | _, [] => true
  | s, (j, a) :: ts =>
    decide (MulSafe a v ∧ AddSafe (s j) (a * v)) &&
    scatterSafe v (update s j (s j + a * v)) ts

def increment (s : Vec) (r : Row) (v : Rat) : Vec := fun j => s j + v * coeff r j

theorem scatter_spec (s : Vec) (r : Row) (v : Rat) :
    scatter s r v = if scatterSafe v s r then some (increment s r v) else none := by
  induction r generalizing s with
  | nil =>
    have eq : increment s [] v = s := by funext j; simp [increment, coeff, Rat.add_zero]
    rw [eq]
    rfl
  | cons t ts ih =>
    obtain ⟨j,a⟩ := t
    have step : (do
        let u ← checkedMul a v
        let w ← checkedAdd (s j) u
        pure (update s j w)) =
        if MulSafe a v ∧ AddSafe (s j) (a*v) then some (update s j (s j + a*v)) else none := by
      rw [checkedMul_spec]
      split
      · rename_i hm
        simp only [and_iff_right hm, Bind.bind, Option.bind, checkedAdd_spec]
        by_cases h : AddSafe (s j) (a*v)
        · rw [ite_eq_left h, ite_eq_left h]
          rfl
        · rw [ite_eq_right h, ite_eq_right h]
      · rename_i hm
        simp [hm]
    have eq : increment s ((j,a)::ts) v = increment (update s j (s j + a*v)) ts v := by
      funext k
      by_cases h : j = k
      · subst k
        simp [increment, coeff, update, Rat.mul_add, Rat.add_assoc, Rat.mul_comm a]
      · simp [increment, coeff, update, h, Rat.zero_add]
    rw [scatter, List.foldlM_cons, step, eq, scatterSafe]
    simp only [Bool.and_eq_true, decide_eq_true_eq]
    split
    · rename_i ok
      simp only [and_iff_right ok]
      exact ih _
    · rename_i bad
      simp [bad]

def transposeSafe : Vec → List (Row × Rat) → Bool
  | _, [] => true
  | s, (r,v) :: rs =>
    if v.num = 0 then transposeSafe s rs
    else scatterSafe v s r && transposeSafe (increment s r v) rs

def total (rs : List Row) (y : List Rat) (j : Nat) : Rat :=
  qsum rs.length (fun i => val y i * coeff (rs.getD i []) j)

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
    (rows.zip y).foldlM (fun z rv =>
      if rv.2.num = 0 then some z else scatter z rv.1 rv.2) s =
    if transposeSafe s (rows.zip y) then some (fun j => s j + total rows y j) else none := by
  induction rows generalizing s y with
  | nil =>
    have eq : (fun j => s j + total [] y j) = s := by funext j; simp [total, qsum, Rat.add_zero]
    rw [eq]
    rfl
  | cons r rs ih =>
    cases y with
    | nil => simp at len
    | cons v y =>
      simp only [List.length_cons, Nat.succ.injEq] at len
      rw [List.zip_cons_cons, List.foldlM_cons, transposeSafe]
      simp only [total_cons]
      by_cases hv : v.num = 0
      · simp only [Rat.num_eq_zero.mp hv, Rat.zero_mul, Rat.zero_add]
        exact ih y s len
      simp only [hv, ↓reduceIte]
      rw [scatter_spec]
      split
      · rename_i ok
        simp only [ok, Bool.true_and]
        have step := ih y (increment s r v) len
        simp only [increment, Rat.add_assoc] at step
        exact step
      · rename_i bad
        simp [bad]

theorem transposeProduct_spec (rows : List Row) (y : List Rat) (n : Nat)
    (len : rows.length = y.length) :
    transposeProduct rows y n =
      if transposeSafe (fun _ => 0) (rows.zip y) then some (total rows y) else none := by
  have h := transpose_loop rows y (fun _ => 0) len
  simp only [Rat.zero_add] at h
  exact h


private theorem in_bounds {α : Type} {xs : List α} {i : Nat} (h : i < xs.length)
    (d : α) : xs.getD i d ∈ xs := by
  rw [List.getD_eq_getElem?_getD, List.getElem?_eq_getElem h]
  exact List.getElem_mem _

def RowSafe (p : Model) (x : List Rat) (i : Nat) : Prop :=
  rowSafe (p.rows.getD i []) x = true ∧
    CmpSafe (dot p.n (p.A i) (val x)) (val p.rhs i)

theorem rowOK_iff (p : Model) (canon : Canonical p) (x : List Rat) (i : Fin p.m) :
    rowOK p x i = true ↔ RowSafe p x i ∧ dot p.n (p.A i) (val x) ≤ val p.rhs i := by
  have mem := in_bounds (show i.val < p.rows.length from canon.1.symm ▸ i.isLt) []
  rw [rowOK, rowValue_spec _ _ p.n (canon.2 _ mem)]
  simp only [RowSafe, Model.A]
  by_cases safe : rowSafe (p.rows.getD i []) x = true
  · rw [ite_eq_left safe]
    simp only [and_iff_right safe, checkedCmp_spec]
    by_cases h : CmpSafe (dot p.n (coeff (p.rows.getD i [])) (val x)) (val p.rhs i)
    · rw [and_iff_right h, ite_eq_left h]
      unfold orderOf
      by_cases lt : dot p.n (coeff (p.rows.getD i [])) (val x) < val p.rhs i
      · rw [ite_eq_left lt]
        exact iff_of_true rfl (Rat.le_of_lt lt)
      · rw [ite_eq_right lt]
        by_cases gt : val p.rhs i < dot p.n (coeff (p.rows.getD i [])) (val x)
        · rw [ite_eq_left gt]
          exact iff_of_false Bool.false_ne_true (Rat.not_le.mpr gt)
        · rw [ite_eq_right gt]
          exact iff_of_true rfl (Rat.not_lt.mp gt)
    · rw [ite_eq_right h]
      exact iff_of_false Bool.false_ne_true (fun k => h k.1)
  · rw [ite_eq_right safe]
    exact iff_of_false Bool.false_ne_true (fun k => safe k.1.1)

theorem nonnegative_iff (y : List Rat) (m : Nat) (len : y.length = m) :
    nonnegative y = true ↔ ∀ i : Fin m, 0 ≤ val y i := by
  subst m
  simp only [nonnegative, List.all_eq_true, decide_eq_true_eq, Rat.num_nonneg]
  constructor
  · exact fun h i => h _ (in_bounds i.isLt _)
  · intro h v hv
    obtain ⟨i, hi, rfl⟩ := List.mem_iff_getElem.mp hv
    simpa only [val, List.getD_eq_getElem?_getD, List.getElem?_eq_getElem hi,
      Option.getD_some] using h ⟨i,hi⟩

def TransSafe (p : Model) (y : List Rat) : Prop :=
  transposeSafe (fun _ => 0) (p.rows.zip y) = true

def Columns (p : Model) (y : List Rat) (c : Vec) : Prop :=
  ∀ j : Fin p.n, qsum p.m (fun i => val y i * p.A i j) = c j

theorem columnsOK_iff (p : Model) (canon : Canonical p) (y : List Rat) (len : y.length = p.m)
    (c : Vec) :
    columnsOK p y c = true ↔ TransSafe p y ∧ Columns p y c := by
  rw [columnsOK, transposeProduct_spec _ _ _ (canon.1.trans len.symm)]
  unfold TransSafe
  by_cases h : transposeSafe (fun _ => 0) (p.rows.zip y) = true
  · rw [ite_eq_left h, and_iff_right h]
    simp only [decide_eq_true_eq, total, canon.1, Columns, Model.A]
  · rw [ite_eq_right h]
    exact iff_of_false Bool.false_ne_true (fun k => h k.1)

theorem dot_flip (n : Nat) (x y : Vec) : dot n x y = dot n y x := by
  exact qsum_congr n _ _ (fun i _ => Rat.mul_comm _ _)

theorem equalObjectives_iff (p : Model) (x y : List Rat) :
    equalObjectives p x y = true ↔ DotSafe p.objective x ∧ DotSafe p.rhs y ∧
      dot p.n (val p.objective) (val x) = dot p.m (val y) (val p.rhs) := by
  rw [dot_flip p.m, equalObjectives, checkedDot_spec, checkedDot_spec]
  by_cases hx : DotSafe p.objective x
  · rw [ite_eq_left hx, and_iff_right hx]
    by_cases hy : DotSafe p.rhs y
    · rw [ite_eq_left hy, and_iff_right hy]
      exact decide_eq_true_iff
    · rw [ite_eq_right hy]
      exact iff_of_false Bool.false_ne_true (fun k => hy k.1)
  · rw [ite_eq_right hx]
    exact iff_of_false Bool.false_ne_true (fun k => hx k.1)

/-- Mathematical domain of the checked implementation: all actually needed
    products, sums and comparison cross-products have representable operands. -/
def Safe (p : Model) (x y : List Rat) : Prop :=
  (∀ i : Fin p.m, RowSafe p x i) ∧ TransSafe p y ∧ DotSafe p.objective x ∧ DotSafe p.rhs y

def LP (p : Model) (x y : List Rat) : Prop :=
  Feasible p.m p.n p.A (val p.rhs) (val x) ∧
  DualFeasible p.m p.n p.A (val p.objective) (val y) ∧
  dot p.n (val p.objective) (val x) = dot p.m (val y) (val p.rhs)

theorem verifyInner_iff {p : Model} (canon : Canonical p) (version : Nat) (x y : List Rat) :
    verifyInner p version x y = true ↔
      version = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ Safe p x y ∧ LP p x y := by
  simp only [verifyInner, Bool.and_eq_true, decide_eq_true_eq]
  by_cases len : y.length = p.m
  · simp only [rowOK_iff p canon, nonnegative_iff y _ len, columnsOK_iff p canon y len,
      equalObjectives_iff, Safe, LP, Feasible, DualFeasible, Columns, forall_and]
    grind only
  · simp [len]

theorem verifyInner_optimal {p : Model} {version : Nat} {x y : List Rat}
    (canon : Canonical p) (ok : verifyInner p version x y = true) :
    IsOptimal p.m p.n p.A (val p.rhs) (val p.objective) (val x) := by
  obtain ⟨_, _, _, _, primal, dual, same⟩ := (verifyInner_iff canon _ _ _).mp ok
  exact optimality_sound _ _ _ _ _ _ _ primal dual same

def Farkas (p : Model) (y : List Rat) : Prop :=
  (∀ i : Fin p.m, 0 ≤ val y i) ∧ Columns p y (fun _ => 0) ∧
  dot p.m (val y) (val p.rhs) < 0

private theorem negative_iff (v : Rat) : v.num < 0 ↔ v < 0 := by
  rw [Rat.lt_iff]
  simp

theorem checkFarkas_iff {p : Model} (canon : Canonical p) (version : Nat) (y : List Rat) :
    checkFarkas p version y = true ↔
      version = 1 ∧ y.length = p.m ∧ TransSafe p y ∧ DotSafe p.rhs y ∧ Farkas p y := by
  simp only [checkFarkas, Bool.and_eq_true, decide_eq_true_eq]
  by_cases len : y.length = p.m
  · rw [nonnegative_iff y _ len, columnsOK_iff p canon y len, checkedDot_spec]
    by_cases safe : DotSafe p.rhs y
    · rw [ite_eq_left safe]
      unfold Farkas
      rw [dot_flip p.m]
      simp only [decide_eq_true_eq, negative_iff, Model.m, val]
      grind only
    · rw [ite_eq_right safe]
      exact iff_of_false (fun h => Bool.false_ne_true h.2) (fun h => safe h.2.2.2.1)
  · simp [len]

theorem checkFarkas_sound {p : Model} {version : Nat} {y : List Rat}
    (canon : Canonical p) (ok : checkFarkas p version y = true) :
    ¬ ∃ x, Feasible p.m p.n p.A (val p.rhs) x := by
  obtain ⟨_, _, _, _, positive, cols, neg⟩ := (checkFarkas_iff canon _ _).mp ok
  exact farkas_sound _ _ _ _ _ positive cols neg


def integral (k : VariableKind) (v : Rat) : Bool :=
  if k ≠ .continuous then decide (v.den = 1 ∧ (k ≠ .binary ∨ v = 0 ∨ v = 1)) else true

def checkIntegrality (kinds : List VariableKind) (x : List Rat) : Bool :=
  (kinds.zip x).all (fun kv => integral kv.1 kv.2)

def verify (p : Model) (kinds : List VariableKind) (version : Nat) (x y : List Rat) : Bool :=
  verifyInner p version x y && checkIntegrality kinds x

abbrev kindAt (kinds : List VariableKind) (j : Nat) := kinds.getD j .continuous

theorem integral_iff (k : VariableKind) (v : Rat) :
    integral k v = true ↔ CoordinateDomain k v := by
  cases k with
  | continuous => simp [integral, CoordinateDomain]
  | integer =>
    simp only [integral, CoordinateDomain, ne_eq, reduceCtorEq, not_false_eq_true,
      ↓reduceIte, true_or, and_true, decide_eq_true_eq]
    exact ⟨fun h => Rat.ext rfl h, fun h => congrArg Rat.den h⟩
  | binary =>
    simp only [integral, CoordinateDomain, ne_eq, reduceCtorEq, not_false_eq_true,
      ↓reduceIte, not_true_eq_false, false_or, decide_eq_true_eq]
    exact ⟨And.right, fun h => ⟨by rcases h with rfl | rfl <;> rfl, h⟩⟩

theorem checkIntegrality_iff (kinds : List VariableKind) (x : List Rat) (n : Nat)
    (hk : kinds.length = n) (hx : x.length = n) :
    checkIntegrality kinds x = true ↔ MixedDomain n (kindAt kinds) (val x) := by
  have len : (kinds.zip x).length = n := by simp [hk, hx]
  have atIndex : ∀ i (h : i < (kinds.zip x).length),
      (kinds.zip x)[i] = (kindAt kinds i, val x i) := by
    intro i h
    have ik : i < kinds.length := by omega
    have ix : i < x.length := by omega
    rw [List.getElem_zip]
    simp only [kindAt, val, List.getD_eq_getElem?_getD, List.getElem?_eq_getElem ik,
      List.getElem?_eq_getElem ix, Option.getD_some]
  simp only [checkIntegrality, List.all_eq_true, integral_iff, MixedDomain]
  constructor
  · intro all j
    have hj : j.val < (kinds.zip x).length := by rw [len]; exact j.isLt
    have m := all _ (List.getElem_mem hj)
    rw [atIndex] at m
    exact m
  · intro all kv mem
    obtain ⟨i, hi, rfl⟩ := List.mem_iff_getElem.mp mem
    rw [atIndex]
    exact all ⟨i, by omega⟩

theorem verify_iff {p : Model} {kinds : List VariableKind} (canon : Canonical p)
    (hk : kinds.length = p.n) (version : Nat) (x y : List Rat) :
    verify p kinds version x y = true ↔
      version = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ Safe p x y ∧ LP p x y ∧
        MixedDomain p.n (kindAt kinds) (val x) := by
  rw [verify, Bool.and_eq_true, verifyInner_iff canon]
  by_cases hx : x.length = p.n
  · rw [checkIntegrality_iff _ _ _ hk hx]
    simp only [and_assoc]
  · simp [hx]

theorem verify_optimal {p : Model} {kinds : List VariableKind} {version : Nat} {x y : List Rat}
    (canon : Canonical p) (hk : kinds.length = p.n) (ok : verify p kinds version x y = true) :
    IsMixedOptimal p.m p.n p.A (val p.rhs) (val p.objective) (kindAt kinds) (val x) := by
  have ⟨_, _, _, _, _, mixed⟩ := (verify_iff canon hk _ _ _).mp ok
  rw [verify, Bool.and_eq_true] at ok
  have ⟨feas, best⟩ := verifyInner_optimal canon ok.1
  exact ⟨feas, mixed, fun z hz _ => best z hz⟩

end OptimizeProofs.RustChecker

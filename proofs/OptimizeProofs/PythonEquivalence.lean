import OptimizeProofs.FromPython

/-!
Equality after decoding vectors into exact rationals. Width is the observed
maximum token length, or 2049 on a caught encoding failure (including max
on an empty list). The initial zero vector bypasses the callback width check. A false live flag means no point or a missed deadline.
An event trace records callback invocations, not the numerical LP search that
generated them. Only the stored endpoints are observed here.
-/
namespace OptimizeProofs.PythonEquivalence

set_option autoImplicit false
open PythonSparse
open PythonTranslation (source sourceOp checked_eq run_read run_bin run_branch)
attribute [local simp] run_read run_bin run_branch sourceOp

theorem checkColumns_eq : FromPython.checkColumns = checkColumns := by
  funext p x js
  induction js with
  | nil => rfl
  | cons j js ih =>
    rw [FromPython.checkColumns, checkColumns, ih]
    simp [FromPython.inside, inside]

theorem objectiveResult_eq : FromPython.objectiveResult = PythonSparse.objectiveResult := by
  funext p x
  unfold FromPython.objectiveResult PythonSparse.objectiveResult
  rw [checkColumns_eq]
  simp only [FromPython.inside, inside, FromPython.rowSum, rowSum, run_bin, run_read, sourceOp]
  rfl

theorem objective_eq : FromPython.objective = objective := by
  funext p x
  rw [FromPython.objective, objectiveResult_eq, PythonSparse.objectiveResult_eq]

theorem grid_eq : FromPython.grid = grid := by
  funext cs a b
  induction cs generalizing a b with
  | nil => rfl
  | cons c cs ih => simp [FromPython.grid, grid, ih, Int.gcd]

/-- Real lattice calls never exercise the zero-divisor exception. -/
theorem rounding_eq (p : Problem) (v : Rat) (a b : Nat)
    (h : grid p.cols 0 1 = some (a,b)) (ha : a ≠ 0) :
    let unit := spacing a b
    PythonTranslation.checked (FromPython.rounding p.offset v unit) =
      some (p.offset + unit * (((v - p.offset) / unit).ceil : Rat)) := by
  have hb := (grid_spec (by decide) h).2.2.1
  have hs : 0 < spacing a b := by
    rw [spacing, Rat.divInt_eq_div, Rat.div_def, Rat.intCast_natCast, Rat.intCast_natCast]
    exact Rat.mul_pos (Rat.natCast_pos.mpr (Nat.pos_of_ne_zero ha))
      (Rat.inv_pos.mpr (Rat.natCast_pos.mpr hb))
  simp [checked_eq, FromPython.rounding, source, Rat.ne_of_gt hs]

theorem lattice_eq : FromPython.lattice = lattice := by
  funext p v
  unfold FromPython.lattice lattice
  simp only [grid_eq, run_read]
  cases h : grid p.cols 0 1 with
  | none => rfl
  | some pair =>
    rcases pair with ⟨a,b⟩
    by_cases ha : a = 0
    · simp [ha]
    · simp [ha, ← show spacing a b = Rat.divInt a b from rfl, rounding_eq p v a b h ha]

theorem scatter_eq : FromPython.scatter = scatter := by
  funext y ts c
  induction ts generalizing c with
  | nil => rfl
  | cons t ts ih => cases t; simp [FromPython.scatter, scatter, ih]

theorem rowCharge_eq : FromPython.rowCharge = charge := by
  funext v lo hi
  simp only [FromPython.rowCharge, run_branch, run_bin, run_read, sourceOp, decide_eq_true_eq]
  rfl

theorem colCharge_eq : FromPython.colCharge = charge := by
  funext v lo hi
  simp only [FromPython.colCharge, run_branch, run_bin, run_read, sourceOp, decide_eq_true_eq]
  rfl

theorem rows_eq : FromPython.rowsLoop = rowsLoop := by
  funext rs l c
  induction rs generalizing l c with
  | nil => rfl
  | cons t ts ih =>
    cases t
    simp only [FromPython.rowsLoop, rowsLoop, rowCharge_eq, scatter_eq, ih]

theorem cols_eq : FromPython.colsLoop = colsLoop := by
  funext p c js v
  induction js generalizing v with
  | nil => rfl
  | cons j js ih =>
    simp only [FromPython.colsLoop, colsLoop, colCharge_eq, ih]

theorem bound_eq : FromPython.bound = bound := by
  funext p y
  unfold FromPython.bound bound
  rw [rows_eq, cols_eq, lattice_eq]

theorem boundResult_eq : FromPython.boundResult = PythonSparse.boundResult := by
  funext p y
  unfold FromPython.boundResult PythonSparse.boundResult
  rw [bound_eq]

theorem entry_eq : FromPython.entry = PythonInventory.entry := by
  funext c t prev best j
  simp [FromPython.entry, PythonInventory.entry, Nat.shiftLeft_eq]

theorem state_eq : FromPython.state = PythonInventory.state := by
  funext c sources t
  induction t with
  | zero => rfl
  | succ t ih =>
    rw [FromPython.state, PythonInventory.state, ih]
    rfl
theorem picks_eq : FromPython.picks = PythonInventory.picks := by
  funext sources mask
  unfold FromPython.picks PythonInventory.picks
  congr 1
  funext j
  apply Bool.eq_iff_iff.mpr
  simp [bne_iff_ne, Nat.shiftLeft_eq]

theorem loop_eq : FromPython.loop = PythonInventory.loop := by
  funext blocked routes total chosen
  induction routes generalizing total chosen with
  | nil => rfl
  | cons r rs ih =>
    rw [FromPython.loop, PythonInventory.loop, state_eq, picks_eq]
    unfold PythonInventory.run
    cases (PythonInventory.state r.prices (Inventory.allowed r.sources blocked) r.periods).best with
    | none => rfl
    | some p => cases p; exact ih _ _

theorem inventory_eq (routes : List Inventory.Route) (blocked : List Nat) :
    (FromPython.loop blocked routes 0 []).1 = Inventory.independent blocked routes := by
  rw [loop_eq]
  exact PythonInventory.relaxation_value_eq routes blocked

/-- Full result including the ordered source identifiers on ties. -/
theorem inventory_plan_eq (routes : List Inventory.Route) (blocked : List Nat) :
    FromPython.loop blocked routes 0 [] = PythonInventory.listRelaxation blocked routes := by
  rw [loop_eq]
  exact PythonInventory.relaxation_eq_list routes blocked

open Anytime
abbrev Endpoints := FromPython.Endpoints

theorem offer_eq {p : Problem} (hp : WellFormed p) (s : Endpoints) (x : List Rat)
    (live : Bool) (width : Nat) :
    FromPython.offer p s x live width =
      if live ∧ width ≤ 2048 then step (model p) s (.point x) else s := by
  rw [FromPython.offer, objective_eq]
  cases live with
  | false => simp
  | true =>
    cases h : objective p x with
    | none => simp [step, model, h]
    | some v =>
      obtain ⟨_, rfl⟩ := (objective_iff hp x v).mp h
      cases hu : s.upper with
      | none =>
        by_cases hw : width ≤ 2048
        · simp [step, model, h, hu, hw, Nat.not_lt.mpr hw]
        · simp [hw, Nat.lt_of_not_ge hw]
      | some old =>
        by_cases hw : width ≤ 2048
        · by_cases improve : cost p x < old.2
          · simp [step, model, h, hu, hw, Nat.not_lt.mpr hw, improve, Rat.not_le.mpr improve]
          · simp [step, model, h, hu, hw, improve, Rat.not_lt.mp improve]
        · simp [hw, Nat.lt_of_not_ge hw]

theorem price_eq (p : Problem) (s : Endpoints) (y : List Rat) (width : Nat) :
    FromPython.price p s y width =
      if width ≤ 2048 then step (model p) s (.price y) else s := by
  rw [FromPython.price, bound_eq]
  by_cases hw : width ≤ 2048
  · cases h : bound p y <;> simp [hw, step, model, h]
  · cases bound p y <;> simp [hw]

/-- The price callback is only defined on exact vectors of the correct length.
    A failed dimension check raises before changing any stored endpoint. -/
inductive Call (p : Problem) where
  | offer (x : List Rat) (live : Bool) (width : Nat)
  | price (y : List Rat) (dimension : y.length = p.rows.length) (width : Nat)
  | timeout

variable {p : Problem}

def applyCalls : List (Call p) → Endpoints → Endpoints
  | [], s => s
  | .timeout :: _, s => s
  | .offer x live width :: rest, s => applyCalls rest (FromPython.offer p s x live width)
  | .price y _ width :: rest, s => applyCalls rest (FromPython.price p s y width)

def events : List (Call p) → List (Event (List Rat) (List Rat))
  | [] => []
  | .timeout :: rest => .timeout :: events rest
  | .offer x live width :: rest =>
    if live ∧ width ≤ 2048 then .point x :: events rest else events rest
  | .price y _ width :: rest =>
    if width ≤ 2048 then .price y :: events rest else events rest

theorem calls_eq (hp : WellFormed p) (calls : List (Call p)) (s : Endpoints) :
    applyCalls calls s = consume (model p) s (events calls) := by
  induction calls generalizing s with
  | nil => rfl
  | cons event rest ih =>
    cases event with
    | timeout => rfl
    | offer x live w =>
      rw [applyCalls, offer_eq hp, events]
      split <;> exact ih _
    | price y len w =>
      rw [applyCalls, price_eq, events]
      split <;> exact ih _

/-- The initial price vector consists of zeroes and has one-character tokens. -/
def initial (p : Problem) : Call p :=
  .price (List.replicate p.rows.length 0) (List.length_replicate) 1

theorem trace_eq (hp : WellFormed p) (calls : List (Call p)) (limit : Nat) :
    applyCalls (initial p :: calls.take limit) empty =
      run (model p) (events (initial p :: calls.take limit)) :=
  calls_eq hp _ _

theorem trace_optimal (hp : WellFormed p) (calls : List (Call p)) (limit : Nat)
    (x : List Rat) (claim : optimum (applyCalls (initial p :: calls.take limit) empty) = some x) :
    PythonSparse.Feasible p x ∧ ∀ z, PythonSparse.Feasible p z → cost p x ≤ cost p z := by
  rw [trace_eq hp] at claim
  exact optimum_sound (run_valid (model_sound hp) _) claim

end OptimizeProofs.PythonEquivalence

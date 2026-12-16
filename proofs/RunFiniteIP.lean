import Lean.Data.Json
import OptimizeProofs.FiniteIP

/-! JSON Lines adapter for the proved solver. The proof starts at the decoded Model. -/

open Lean OptimizeProofs.FiniteIP

set_option autoImplicit false

private def checkKeys (obj : Json) (keys : List String) : Except String Unit := do
  for k in (← obj.getObj?).keys do
    unless keys.contains k do throw s!"unsupported field {k}"

private def coefficients (j : Json) (n : Nat) : Except String (List Int) := do
  let a : List Int ← fromJson? j
  unless a.length == n do throw s!"expected {n} coefficients"
  return a

private def runLine (s : String) : Except String Json := do
  let obj ← Json.parse s
  checkKeys obj ["domains", "objective", "rows", "hint"]
  let ds : List (List Int) ← fromJson? (← obj.getObjVal? "domains")
  let objCost ← coefficients (← obj.getObjVal? "objective") ds.length
  let rows ← (← (← obj.getObjVal? "rows").getArr?).toList.mapM fun r => do
    checkKeys r ["coeff", "rhs"]
    let a ← coefficients (← r.getObjVal? "coeff") ds.length
    let b : Int ← fromJson? (← r.getObjVal? "rhs")
    return Row.mk a b
  let hint ← fromJson? (obj.getObjValD "hint")
  match solve ⟨ds, objCost, rows⟩ hint with
  | none => return Json.mkObj [("status", toJson "infeasible")]
  | some x => return Json.mkObj [("status", toJson "optimal"), ("x", toJson x),
      ("value", toJson (dot objCost x))]

def main : IO UInt32 := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    match runLine line with
    | .ok result => IO.println result.compress
    | .error message =>
      IO.eprintln message
      return 1
  return 0

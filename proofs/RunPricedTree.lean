import OptimizeProofs.PricedTree

/-! `priced-tree MODEL PROOF` runs the proved checker. The proof starts at the decoded model:
this file only reads the text that `written` in `tools/tracks/check/tree.py` produces. -/

open OptimizeProofs.PricedTree

set_option autoImplicit false

private def integer (word : String) : Except String Int :=
  match word.toInt? with
  | some v => .ok v
  | none => .error s!"not an integer: {word}"

private def natural (word : String) : Except String Nat :=
  match word.toNat? with
  | some v => .ok v
  | none => .error s!"not a natural number: {word}"

private def finish (word : String) : Except String (Option Int) :=
  if word == "-" then .ok none else some <$> integer word

private def entries (m : Nat) : List String → Except String (List (Nat × Int))
  | [] => .ok []
  | i :: a :: rest => do
    let i ← natural i
    unless i < m do throw "an entry in a row that does not exist"
    return (i, ← integer a) :: (← entries m rest)
  | _ => .error "a row without a coefficient"

private structure Input where
  scale : Int
  target : Int
  rows : Nat
  node : Node
  /-- Lemmas with the length of their proofs. -/
  lemmas : List (Lemma × Nat)

private def decode (text : String) : Except String Input := do
  let lines := ((text.splitOn "\n").filter (· ≠ "")).toArray
  let [n, m, rows, scale, target] := (lines.getD 0 "").splitOn " " | throw "the first line needs five numbers"
  let n ← natural n
  let m ← natural m
  unless 1 + m + n ≤ lines.size do throw "the number of lines is wrong"
  let mut sides := #[]
  for i in [0:m] do
    let [low, high] := (lines.getD (1 + i) "").splitOn " " | throw "a row needs two sides"
    sides := sides.push (← finish low, ← finish high)
  let mut free := #[]
  for j in [0:n] do
    let cost :: whole :: low :: high :: rest := (lines.getD (1 + m + j) "").splitOn " " | throw "a column needs four fields"
    let column := Column.mk (← integer cost) (← entries m rest) (whole == "1")
    free := free.push (Open.mk j column (← finish low) (← finish high))
  let rows ← natural rows
  let mut lemmas := #[]
  for line in lines[1 + m + n:] do
    let [form, scale, target, length] := line.splitOn " " | throw "a lemma needs four fields"
    lemmas := lemmas.push (Lemma.mk (rows + (← natural form)) (← integer scale) (← integer target) .empty, ← natural length)
  return ⟨← integer scale, ← integer target, rows, ⟨free.toList, sides, 0⟩, lemmas.toList⟩

/-- Gives every lemma its part of the bytes. Returns the rest for the tree. -/
private def deal (data : ByteArray) : Nat → List (Lemma × Nat) → List Lemma × ByteArray
  | pos, [] => ([], data.extract pos data.size)
  | pos, (l, k) :: ls =>
    let (done, rest) := deal data (pos + k) ls
    ({l with proof := data.extract pos (pos + k)} :: done, rest)

def main (args : List String) : IO UInt32 := do
  let [model, proof] := args | IO.eprintln "usage: priced-tree MODEL PROOF"; return 2
  match decode (← IO.FS.readFile model) with
  | .error message => IO.eprintln s!"refused: {message}"; return 1
  | .ok i =>
    let data ← IO.FS.readBinFile proof
    let (lemmas, tree) := deal data 0 i.lemmas
    if checkAll i.scale i.target i.rows lemmas tree i.node then
      IO.println s!"accepted {data.size} bytes"
      return 0
    else
      IO.eprintln "refused"
      return 1

import OptimizeProofs.Json
import OptimizeProofs.Normalization

/-!
Executable decoding of the supported optimization JSON schema. It is evaluated
by Lean's kernel for each accepted input; the Python exporter supplies only an
untrusted candidate value for that equality proof.
-/
namespace OptimizeProofs.JsonModel

open OptimizeProofs

structure InputVariable where
  name : String
  lower : Rat
  upper : Rat
  kind : VariableKind
  deriving DecidableEq

structure InputRow where
  coefficients : List Rat
  relation : RawRelation
  rhs : Rat
  deriving DecidableEq

structure InputModel where
  variables : List InputVariable
  objective : List Rat
  rows : List InputRow
  sense : ObjectiveSense
  deriving DecidableEq

structure InputWitness where
  model : InputModel
  point : Option (List Rat)
  deriving DecidableEq

def InputModel.toRaw (model : InputModel) : RawModel where
  n := model.variables.length
  rows := model.rows.map fun row =>
    { coefficients := fun j => row.coefficients.getD j 0
      relation := row.relation, rhs := row.rhs }
  lower := fun j => (model.variables.getD j ⟨"", 0, 0, .continuous⟩).lower
  upper := fun j => (model.variables.getD j ⟨"", 0, 0, .continuous⟩).upper
  objective := fun j => model.objective.getD j 0
  kinds := fun j => (model.variables.getD j ⟨"", 0, 0, .continuous⟩).kind
  sense := model.sense

private def whitespace (c : Char) : Bool :=
  c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\x0b' || c == '\x0c'

private def trim (s : String) : String :=
  String.ofList ((s.toList.dropWhile whitespace).reverse.dropWhile whitespace).reverse

private def digits (cs : List Char) : Option Nat := do
  if cs.isEmpty then none else
    cs.foldlM (fun value c =>
      if '0' ≤ c && c ≤ '9' then some (value * 10 + (c.toNat - '0'.toNat)) else none) 0

private def signed (s : String) : Option Int := do
  let cs := (trim s).toList
  match cs with
  | '-' :: rest => return -(Int.ofNat (← digits rest))
  | '+' :: rest => return Int.ofNat (← digits rest)
  | _ => return Int.ofNat (← digits cs)

/-- Exact decimal/fraction semantics; never converts through floating point. -/
def rational (value : String) : Option Rat := do
  let text := trim value
  if text.length > 160 then none else
    -- Use the kernel-reducible list splitter for these single-character separators.
    match (text.toList.splitOn '/').map String.ofList with
    | [num, den] =>
      let numerator ← signed num
      let denominator ← signed den
      if denominator == 0 then none else
        return (numerator : Rat) / (denominator : Rat)
    | [_] =>
      match (text.toList.splitOn '.').map String.ofList with
      | [whole, fraction] =>
        let frac ← digits fraction.toList
        let (negative, rest) := match whole.toList with
          | '-' :: cs => (true, cs)
          | '+' :: cs => (false, cs)
          | cs => (false, cs)
        let integral ← if rest.isEmpty then some 0 else digits rest
        let scale := 10 ^ fraction.length
        let magnitude := integral * scale + frac
        let numerator : Int := if negative then -(Int.ofNat magnitude) else Int.ofNat magnitude
        return (numerator : Rat) / (Int.ofNat scale : Rat)
      | [_] => return ((← signed text) : Rat)
      | _ => none
    | _ => none

private def object : Json.Value → Option (List (String × Json.Value))
  | .obj fields => some fields
  | _ => none

private def field (fields : List (String × Json.Value)) (key : String) : Option Json.Value :=
  (fields.find? fun item => item.1 == key).map Prod.snd

private def string : Json.Value → Option String
  | .str value => some value
  | _ => none

private def array : Json.Value → Option (List Json.Value)
  | .arr values => some values
  | _ => none

private def numeric (value : Json.Value) : Option Rat := do rational (← string value)

private def vector (value : Json.Value) : Option (List Rat) := do
  (← array value).mapM numeric

private def fieldsValid (fields : List (String × Json.Value)) (required optional : List String) : Bool :=
  let keys := fields.map Prod.fst
  required.all keys.contains && keys.all (required ++ optional).contains &&
    (keys.eraseDups.length == keys.length)

private def optionalString (fields : List (String × Json.Value)) (key : String) : Bool :=
  match field fields key with
  | none | some .null | some (.str _) => true
  | _ => false

private def kind : String → Option VariableKind
  | "continuous" => some .continuous
  | "integer" => some .integer
  | "binary" => some .binary
  | _ => none

private def decodeVariable (value : Json.Value) : Option InputVariable := do
  let fields ← object value
  if !fieldsValid fields ["name", "lower", "upper"] ["kind", "unit"] || !optionalString fields "unit" then none else
    let name ← string (← field fields "name")
    if (trim name).isEmpty then none else
      let lower ← numeric (← field fields "lower")
      let upper ← numeric (← field fields "upper")
      let variableKind ← match field fields "kind" with
        | none => some VariableKind.continuous
        | some value => do kind (← string value)
      if variableKind == .binary && !(decide (0 ≤ lower ∧ lower ≤ 1 ∧ 0 ≤ upper ∧ upper ≤ 1)) then none else
        return ⟨name, lower, upper, variableKind⟩

private def relation : String → Option RawRelation
  | "le" => some .le
  | "ge" => some .ge
  | "eq" => some .eq
  | _ => none

private def row (n : Nat) (value : Json.Value) : Option InputRow := do
  let fields ← object value
  if !fieldsValid fields ["name", "coefficients", "relation", "rhs"] [] then none else
    let _ ← string (← field fields "name")
    let coefficients ← vector (← field fields "coefficients")
    if coefficients.length != n then none else
      return ⟨coefficients, ← relation (← string (← field fields "relation")), ← numeric (← field fields "rhs")⟩

def model (value : Json.Value) : Option InputModel := do
  let fields ← object value
  if !fieldsValid fields ["name", "sense", "variables", "objective", "constraints"] ["objective_unit", "assumptions"] ||
      !optionalString fields "objective_unit" then none else
    let _ ← string (← field fields "name")
    let _ ← match field fields "assumptions" with
      | none => some []
      | some value => do (← array value).mapM string
    let sense ← match (← string (← field fields "sense")) with
      | "max" => some ObjectiveSense.maximize
      | "min" => some ObjectiveSense.minimize
      | _ => none
    let variables ← (← array (← field fields "variables")).mapM decodeVariable
    let n := variables.length
    let names := variables.map InputVariable.name
    if n == 0 || n > 64 || names.eraseDups.length != n then none else
      let objective ← vector (← field fields "objective")
      let constraints ← array (← field fields "constraints")
      if objective.length != n || constraints.length > 128 then none else
        return ⟨variables, objective, ← constraints.mapM (row n), sense⟩

private def point (name : String) (entry : Json.Value) : Option (Option (List Rat)) := do
  match name with
  | "certificate" =>
    let certificate ← object entry
    return some (← vector (← field certificate "primal"))
  | "infeasibility_certificate" => some none
  | "mip_certificate" =>
    let certificate ← object entry
    match field certificate "incumbent" with
    | none | some .null => some none
    | some value => return some (← vector value)
  | _ => none

/-- Decode precisely the model and point whose mathematical claim will be proved. -/
def witness (value : Json.Value) : Option InputWitness := do
  let fields ← object value
  if !fieldsValid fields ["schema_version", "model"]
      ["certificate", "infeasibility_certificate", "mip_certificate", "feasible_solution"] then none else
    let version ← match (← field fields "schema_version") with
      | .num "1" => some 1
      | .num "2" => some 2
      | _ => none
    let decoded ← model (← field fields "model")
    let evidence := ["certificate", "infeasibility_certificate", "mip_certificate", "feasible_solution"].filterMap
      fun name => match field fields name with
        | none | some .null => none
        | some entry => some (name, entry)
    match evidence with
    | [(name, entry)] =>
      if version == 1 && name != "certificate" then none else
        let point ← point name entry
        if point.any (fun values => values.length != decoded.variables.length) then none else
          return ⟨decoded, point⟩
    | _ => none

/-- Total raw-text entry point used by each generated kernel equality. -/
def decode (text : String) : Option InputWitness := do witness (← Json.parse text)

/-- Compute the original parser's byte limit from the same checked character
list as the parser. This avoids reducing UTF-8 arrays for a long string literal. -/
theorem byte_size (s : String) :
    s.utf8ByteSize = (s.toList.map Char.utf8Size).sum := by
  suffices h : ∀ cs, (String.ofList cs).utf8ByteSize = (cs.map Char.utf8Size).sum by
    simpa using h s.toList
  intro cs
  induction cs with
  | nil => rfl
  | cons c cs ih =>
    rw [show c :: cs = [c] ++ cs from rfl, String.ofList_append,
        String.utf8ByteSize_append, ih]
    simp only [show String.ofList [c] = String.singleton c from rfl,
      String.utf8ByteSize_singleton, List.singleton_append, List.map_cons, List.sum_cons]

end OptimizeProofs.JsonModel

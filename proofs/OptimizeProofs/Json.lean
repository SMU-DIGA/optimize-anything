import Std

/-!
A total JSON recognizer used by the concrete certificate bridge. All computation
below is reducible in Lean's kernel; no evaluation through compiled code is
needed to prove a particular parse equality. Numbers retain their exact source
token. Objects retain source order and reject duplicate *decoded* keys.

The supported JSON profile requires Unicode scalar strings: a high surrogate
escape must be followed by a low surrogate escape; isolated surrogates fail.
The source is a Lean String (already valid Unicode), not an unchecked byte array.
-/
namespace OptimizeProofs.Json

inductive Value where
  | null
  | bool (value : Bool)
  | num (token : String)
  | str (value : String)
  | arr (values : List Value)
  | obj (fields : List (String × Value))
  deriving Repr, BEq

def isWhitespace (c : Char) : Bool :=
  c == ' ' || c == '\t' || c == '\n' || c == '\r'

def skipWhitespace : List Char → List Char
  | [] => []
  | c :: cs => if isWhitespace c then skipWhitespace cs else c :: cs

def isDigit (c : Char) : Bool := '0' ≤ c && c ≤ '9'

def digits : List Char → List Char × List Char
  | [] => ([], [])
  | c :: cs =>
    if isDigit c then
      let (part, rest) := digits cs
      (c :: part, rest)
    else ([], c :: cs)

def hexDigit (c : Char) : Option Nat :=
  if '0' ≤ c && c ≤ '9' then some (c.toNat - '0'.toNat)
  else if 'a' ≤ c && c ≤ 'f' then some (c.toNat - 'a'.toNat + 10)
  else if 'A' ≤ c && c ≤ 'F' then some (c.toNat - 'A'.toNat + 10)
  else none

def hexQuad : List Char → Option (Nat × List Char)
  | a :: b :: c :: d :: rest => do
    let a ← hexDigit a
    let b ← hexDigit b
    let c ← hexDigit c
    let d ← hexDigit d
    pure (a * 4096 + b * 256 + c * 16 + d, rest)
  | _ => none

def unicodeEscape (input : List Char) : Option (Char × List Char) := do
  let (u, rest) ← hexQuad input
  if 0xD800 ≤ u && u ≤ 0xDBFF then
    match rest with
    | '\\' :: 'u' :: rest => do
      let (v, rest) ← hexQuad rest
      if 0xDC00 ≤ v && v ≤ 0xDFFF then
        pure (Char.ofNat (0x10000 + (u - 0xD800) * 1024 + v - 0xDC00), rest)
      else none
    | _ => none
  else if 0xDC00 ≤ u && u ≤ 0xDFFF then none
  else pure (Char.ofNat u, rest)

def escapedChar : List Char → Option (Char × List Char)
  | '"' :: rest => some ('"', rest)
  | '\\' :: rest => some ('\\', rest)
  | '/' :: rest => some ('/', rest)
  | 'b' :: rest => some ('\x08', rest)
  | 'f' :: rest => some ('\x0c', rest)
  | 'n' :: rest => some ('\n', rest)
  | 'r' :: rest => some ('\r', rest)
  | 't' :: rest => some ('\t', rest)
  | 'u' :: rest => unicodeEscape rest
  | _ => none

/-- Parse after the opening quote, accumulating decoded characters in reverse. -/
def stringCore : Nat → List Char → List Char → Option (String × List Char)
  | 0, _, _ => none
  | fuel + 1, input, acc =>
    match input with
    | '"' :: rest => some (String.ofList acc.reverse, rest)
    | '\\' :: rest => do
      let (c, rest) ← escapedChar rest
      stringCore fuel rest (c :: acc)
    | c :: rest =>
      if c.toNat < 0x20 then none
      else stringCore fuel rest (c :: acc)
    | [] => none

def integerPart : List Char → Option (List Char × List Char)
  | '0' :: rest => some (['0'], rest)
  | c :: rest =>
    if '1' ≤ c && c ≤ '9' then
      let (tail, rest) := digits rest
      some (c :: tail, rest)
    else none
  | [] => none

def fractionalPart : List Char → Option (List Char × List Char)
  | '.' :: rest =>
    let (part, rest) := digits rest
    if part.isEmpty then none else some ('.' :: part, rest)
  | rest => some ([], rest)

def exponentPart : List Char → Option (List Char × List Char)
  | c :: rest =>
    if c == 'e' || c == 'E' then
      let (sign, rest) := match rest with
        | '+' :: rest => (['+'], rest)
        | '-' :: rest => (['-'], rest)
        | rest => ([], rest)
      let (part, rest) := digits rest
      if part.isEmpty then none else some (c :: (sign ++ part), rest)
    else some ([], c :: rest)
  | [] => some ([], [])

def number (input : List Char) : Option (String × List Char) := do
  let (sign, input) := match input with
    | '-' :: rest => (['-'], rest)
    | rest => ([], rest)
  let (whole, input) ← integerPart input
  let (fraction, input) ← fractionalPart input
  let (exponent, input) ← exponentPart input
  pure (String.ofList (sign ++ whole ++ fraction ++ exponent), input)

mutual
  def valueCore : Nat → List Char → Option (Value × List Char)
    | 0, _ => none
    | fuel + 1, input =>
      match skipWhitespace input with
      | 'n' :: 'u' :: 'l' :: 'l' :: rest => some (.null, rest)
      | 't' :: 'r' :: 'u' :: 'e' :: rest => some (.bool true, rest)
      | 'f' :: 'a' :: 'l' :: 's' :: 'e' :: rest => some (.bool false, rest)
      | '"' :: rest => do
        let (s, rest) ← stringCore fuel rest []
        pure (.str s, rest)
      | '[' :: rest =>
        match skipWhitespace rest with
        | ']' :: rest => some (.arr [], rest)
        | rest => do
          let (values, rest) ← arrayCore fuel rest
          pure (.arr values, rest)
      | '{' :: rest =>
        match skipWhitespace rest with
        | '}' :: rest => some (.obj [], rest)
        | rest => do
          let (fields, rest) ← objectCore fuel rest
          pure (.obj fields, rest)
      | rest => do
        let (token, rest) ← number rest
        pure (.num token, rest)

  def arrayCore : Nat → List Char → Option (List Value × List Char)
    | 0, _ => none
    | fuel + 1, input => do
      let (head, input) ← valueCore fuel input
      match skipWhitespace input with
      | ']' :: rest => pure ([head], rest)
      | ',' :: rest => do
        let (tail, rest) ← arrayCore fuel rest
        pure (head :: tail, rest)
      | _ => none

  def objectCore : Nat → List Char → Option (List (String × Value) × List Char)
    | 0, _ => none
    | fuel + 1, input =>
      match skipWhitespace input with
      | '"' :: rest => do
        let (key, rest) ← stringCore fuel rest []
        match skipWhitespace rest with
        | ':' :: rest => do
          let (value, rest) ← valueCore fuel rest
          match skipWhitespace rest with
          | '}' :: rest => pure ([(key, value)], rest)
          | ',' :: rest => do
            let (tail, rest) ← objectCore fuel rest
            if tail.any (fun entry => entry.1 == key) then none
            else pure ((key, value) :: tail, rest)
          | _ => none
        | _ => none
      | _ => none
end

/-- Bounded, complete-input recognition; exhaustion always rejects. -/
def parseWithFuel (fuel : Nat) (text : String) : Option Value := do
  let (value, rest) ← valueCore fuel text.toList
  if (skipWhitespace rest).isEmpty then some value else none

/-- The input cap counts UTF-8 bytes, and fuel is derived from scalar count. -/
def parse (text : String) : Option Value :=
  if text.utf8ByteSize ≤ 8 * 1024 * 1024 then
    parseWithFuel (text.toList.length + 1) text
  else none

end OptimizeProofs.Json

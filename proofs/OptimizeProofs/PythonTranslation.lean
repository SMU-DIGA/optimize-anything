import Std
import Init.Data.Rat.Lemmas

/-!
Exact scalar fragment used by the Python extractor. Leaves are decoded
operands, including already-resolved array reads. Fraction arithmetic is
rational. Widths, masks and shift counts are natural numbers. Costs scaled
for inventory are integers. The fragment excludes float arithmetic.

The source interpreter may reject division by zero. The compiler turns
an expression into a Lean function using a success continuation and an
exception continuation. The result is proved for all expression trees,
including conditionals where only one arm is evaluated.
-/
namespace OptimizeProofs.PythonTranslation

set_option autoImplicit false

inductive OrderTest where
  | lt | le | gt | ge

inductive Op : Type → Type → Type → Type 1 where
  | add : Op Rat Rat Rat
  | sub : Op Rat Rat Rat
  | mul : Op Rat Rat Rat
  | mulInt : Op Rat Int Rat
  | iadd : Op Int Int Int
  | shift : Op Nat Nat Nat
  | bitOr : Op Nat Nat Nat
  | bitAnd : Op Nat Nat Nat
  | gcd : Op Nat Int Nat
  | lcm : Op Nat Nat Nat
  | qcmp (test : OrderTest) : Op Rat Rat Bool
  | ncmp (test : OrderTest) : Op Nat Nat Bool
  | equal : Op Nat Nat Bool

inductive Expr (partialOps : Bool) : Type → Type 1 where
  | read {α : Type} (x : α) : Expr partialOps α
  | bin {α β γ : Type} (op : Op α β γ) (x : Expr partialOps α) (y : Expr partialOps β) : Expr partialOps γ
  | branch {α : Type} (guard : Expr partialOps Bool) (yes no : Expr partialOps α) : Expr partialOps α
  | ceil (x : Expr partialOps Rat) : Expr partialOps Int
  | div (enabled : partialOps = true) (x y : Expr partialOps Rat) : Expr partialOps Rat

variable {α β γ δ : Type} {partialOps : Bool}

def sourceOp : Op α β γ → α → β → γ
  | .add, x, y => x + y
  | .sub, x, y => x - y
  | .mul, x, y => x * y
  | .mulInt, x, y => x * (y : Rat)
  | .iadd, x, y => x + y
  | .shift, x, y => x * 2 ^ y
  | .bitOr, x, y => x ||| y
  | .bitAnd, x, y => x &&& y
  | .gcd, x, y => Int.gcd x y
  | .lcm, x, y => Nat.lcm x y
  | .qcmp .lt, x, y => decide (x < y)
  | .qcmp .le, x, y => decide (x ≤ y)
  | .qcmp .gt, x, y => decide (x > y)
  | .qcmp .ge, x, y => decide (x ≥ y)
  | .ncmp .lt, x, y => decide (x < y)
  | .ncmp .le, x, y => decide (x ≤ y)
  | .ncmp .gt, x, y => decide (x > y)
  | .ncmp .ge, x, y => decide (x ≥ y)
  | .equal, x, y => decide (x = y)

def source {α : Type} : Expr partialOps α → Option α
  | .read x => some x
  | .bin op x y => do return sourceOp op (← source x) (← source y)
  | .branch g x y => do if ← source g then source x else source y
  | .ceil x => do return (← source x).ceil
  | .div _ x y => do
    let a ← source x
    let b ← source y
    if b = 0 then none else some (a / b)

/-- Flip greater-than comparisons, compile the mathematical left shift to
    a bit operation and reduce signed gcd to an unsigned magnitude. -/
def targetOp : Op α β γ → α → β → γ
  | .add => (· + ·)
  | .sub => (· - ·)
  | .mul => (· * ·)
  | .mulInt => fun a b => a * (b : Rat)
  | .iadd => (· + ·)
  | .shift => (· <<< ·)
  | .bitOr => (· ||| ·)
  | .bitAnd => (· &&& ·)
  | .gcd => fun a b => Nat.gcd a b.natAbs
  | .lcm => Nat.lcm
  | .qcmp .lt => fun x y => decide (x < y)
  | .qcmp .le => fun x y => decide (x ≤ y)
  | .qcmp .gt => fun x y => decide (y < x)
  | .qcmp .ge => fun x y => decide (y ≤ x)
  | .ncmp .lt => fun x y => decide (x < y)
  | .ncmp .le => fun x y => decide (x ≤ y)
  | .ncmp .gt => fun x y => decide (y < x)
  | .ncmp .ge => fun x y => decide (y ≤ x)
  | .equal => fun x y => x == y

theorem targetOp_eq (op : Op α β γ) (x : α) (y : β) : targetOp op x y = sourceOp op x y := by
  cases op <;> first
    | rfl
    | (rename_i t; cases t <;> rfl)
    | simp [targetOp, sourceOp, Nat.shiftLeft_eq]

def emit {α : Type} : Expr partialOps α → (α → δ) → δ → δ
  | .read x, k, _ => k x
  | .bin op x y, k, err =>
    emit x (fun a => emit y (fun b => k (targetOp op a b)) err) err
  | .branch g x y, k, err =>
    emit g (fun cond => if cond then emit x k err else emit y k err) err
  | .ceil x, k, err => emit x (fun a => k a.ceil) err
  | .div _ x y, k, err => emit x (fun a =>
    emit y (fun b => if b = 0 then err else k (a / b)) err) err

theorem emit_eq (e : Expr partialOps α) (k : α → δ) (err : δ) :
    emit e k err = (source e).elim err k := by
  induction e with
  | read => rfl
  | bin op x y hx hy =>
    rw [emit, hx, source]
    cases source x <;> cases h : source y <;> simp [hy, h, targetOp_eq]
  | branch g x y hg hx hy =>
    rw [emit, hg, source]
    cases source g with
    | none => rfl
    | some b => cases b <;> simp [hx, hy]
  | ceil x hx =>
    rw [emit, hx, source]
    cases source x <;> rfl
  | div h x y hx hy =>
    rw [emit, hx, source]
    cases source x <;> cases he : source y <;> simp [hy, he]
    split <;> simp_all

def checked (e : Expr true α) : Option α := emit e some none

theorem checked_eq (e : Expr true α) : checked e = source e := by
  rw [checked, emit_eq]
  cases source e <;> rfl

/-- Division-free terms inhabit Expr false. The proof of totality below
    ensures that the emitted code never reaches the fallback value. -/
def run [Inhabited α] (e : Expr false α) : α := emit e id default

theorem total (e : Expr false α) : ∃ v, source e = some v := by
  induction e with
  | read => exact ⟨_, rfl⟩
  | bin op x y hx hy =>
    obtain ⟨_, hx⟩ := hx
    obtain ⟨_, hy⟩ := hy
    simp [source, hx, hy]
  | branch g x y hg hx hy =>
    obtain ⟨b, hg⟩ := hg
    cases b <;> simp [source, hg, hx, hy]
  | ceil x hx =>
    obtain ⟨_, hx⟩ := hx
    simp [source, hx]
  | div h => contradiction

theorem run_eq [Inhabited α] (e : Expr false α) : source e = some (run e) := by
  obtain ⟨v, hv⟩ := total e
  rw [run, emit_eq, hv]
  rfl

theorem run_read [Inhabited α] (x : α) : run (.read x) = x := by
  apply Option.some.inj
  rw [← run_eq]
  rfl

theorem run_bin [Inhabited α] [Inhabited β] [Inhabited γ] (op : Op α β γ)
    (x : Expr false α) (y : Expr false β) :
    run (.bin op x y) = sourceOp op (run x) (run y) := by
  apply Option.some.inj
  rw [← run_eq, source, run_eq x, run_eq y]
  rfl

theorem run_branch [Inhabited α] (g : Expr false Bool) (x y : Expr false α) :
    run (.branch g x y) = if run g then run x else run y := by
  apply Option.some.inj
  rw [← run_eq, source, run_eq g, run_eq x, run_eq y]
  cases run g <;> rfl

end OptimizeProofs.PythonTranslation

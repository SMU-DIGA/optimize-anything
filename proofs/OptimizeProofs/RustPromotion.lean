import OptimizeProofs.RustRational

/-!
The two arithmetic representations used while replaying parsed certificates.
The wide library's operations are specified by the rational operations below.
The expression language is the subset accepted for scalar accumulation by
the Rust extractor. It has an explicit register for the previous accumulator.
-/
namespace OptimizeProofs.RustPromotion
open RustRational
set_option autoImplicit false

inductive Number where
  | small (q : Rat)
  | wide (q : Rat)

def Number.value : Number → Rat
  | .small q | .wide q => q

def Number.valid : Number → Prop
  | .small q => Fits q
  | .wide _ => True

def lift (q : Rat) := Rat.divInt q.num q.den

def Number.widen : Number → Rat
  | .small q => lift q
  | .wide q => q

theorem lift_value (q : Rat) : lift q = q := Rat.num_divInt_den q

theorem widen_value (q : Number) : q.widen = q.value := by
  cases q <;> simp [Number.widen, Number.value, lift_value]

/-- Operations supplied by the extracted checked arithmetic. -/
structure Ops where
  mul : Rat → Rat → Option Rat
  add : Rat → Rat → Option Rat
  cmp : Rat → Rat → Option Ordering

def machine : Ops := ⟨checkedMul, checkedAdd, checkedCmp⟩

def product (ops : Ops) (a b : Rat) : Number :=
  match ops.mul a b with
  | some q => .small q
  | none => .wide (lift a * lift b)

def plus (ops : Ops) (a b : Number) : Number :=
  let fallback := fun _ : Unit => Number.wide (a.widen + b.widen)
  match a, b with
  | .small x, .small y =>
    match ops.add x y with
    | some q => .small q
    | none => fallback ()
  | _, _ => fallback ()

def compareValue (ops : Ops) (a b : Number) : Ordering :=
  let fallback := fun _ : Unit => orderOf a.widen b.widen
  match a, b with
  | .small x, .small y => (ops.cmp x y).getD (fallback ())
  | _, _ => fallback ()

theorem product_value (a b : Rat) : (product machine a b).value = a * b := by
  simp only [product, machine, checkedMul_spec, lift_value]
  by_cases h : MulSafe a b <;> simp [h, Number.value]

theorem plus_value (a b : Number) :
    (plus machine a b).value = a.value + b.value := by
  cases a <;> cases b <;> simp only [plus, machine, checkedAdd_spec, widen_value]
  · rename_i x y
    by_cases h : AddSafe x y <;> simp [h, Number.value]
  all_goals rfl

theorem compare_value (a b : Number) :
    compareValue machine a b = orderOf a.value b.value := by
  cases a <;> cases b <;> simp only [compareValue, machine, checkedCmp_spec, widen_value]
  split <;> rfl

theorem eq_order (a b : Rat) : orderOf a b = .eq ↔ a = b := by
  unfold orderOf
  grind

theorem le_order (a b : Rat) : orderOf a b ≠ .gt ↔ a ≤ b := by
  unfold orderOf
  grind

theorem lt_order (a b : Rat) : orderOf a b = .lt ↔ a < b := by
  unfold orderOf
  grind

inductive Expr where
  | acc
  | product (a b : Rat)
  | plus (x y : Expr)

def Expr.run (ops : Ops) (s : Number) : Expr → Number
  | .acc => s
  | .product a b => RustPromotion.product ops a b
  | .plus x y => RustPromotion.plus ops (run ops s x) (run ops s y)

/-- Erase tags and lower the parsed expression to rational operations. -/
def Expr.translate (s : Rat) : Expr → Rat
  | .acc => s
  | .product a b => a * b
  | .plus x y => translate s x + translate s y

theorem translate_correct (s : Number) (e : Expr) :
    (e.run machine s).value = e.translate s.value := by
  induction e with
  | acc => rfl
  | product => exact product_value _ _
  | plus _ _ hx hy => rw [Expr.run, plus_value, hx, hy, Expr.translate]

def Expr.valid : Expr → Prop
  | .acc => True
  | .product a b => Fits a ∧ Fits b
  | .plus x y => x.valid ∧ y.valid

theorem plus_valid {a b : Number} (ha : a.valid) (hb : b.valid) :
    (plus machine a b).valid := by
  cases a <;> cases b <;> simp only [plus, machine]
  · split
    · exact checkedAdd_fits ha hb (by assumption)
    · trivial
  all_goals trivial

theorem run_valid {s : Number} {e : Expr} (hs : s.valid) (he : e.valid) :
    (e.run machine s).valid := by
  induction e with
  | acc => exact hs
  | product a b =>
    simp only [Expr.run, product, machine]
    split
    · exact checkedMul_fits he.1 he.2 (by assumption)
    · trivial
  | plus _ _ hx hy => exact plus_valid (hx he.1) (hy he.2)

/-- Any fold whose steps preserve an observation preserves it at all lengths.
In particular a vector accumulator can be observed pointwise. -/
theorem fold_correct {α β γ : Type} (observe : β → γ) (step : β → α → β)
    (translated : γ → α → γ) (preserves : ∀ s t, observe (step s t) = translated (observe s) t)
    (xs : List α) (s : β) :
    observe (xs.foldl step s) = xs.foldl translated (observe s) := by
  induction xs generalizing s with
  | nil => rfl
  | cons a xs ih => rw [List.foldl_cons, List.foldl_cons, ih, preserves]

theorem translate_fold {α : Type} (code : α → Expr) (xs : List α) (s : Number) :
    (xs.foldl (fun z t => (code t).run machine z) s).value =
    xs.foldl (fun z t => (code t).translate z) s.value :=
  fold_correct Number.value _ _ (fun z t => translate_correct z (code t)) xs s

end OptimizeProofs.RustPromotion

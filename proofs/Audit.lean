import OptimizeProofs

#print axioms OptimizeProofs.weak_duality
#print axioms OptimizeProofs.optimality_sound
#print axioms OptimizeProofs.farkas_sound
#print axioms OptimizeProofs.integer_split_covers
#print axioms OptimizeProofs.restricted_optimality

#print axioms OptimizeProofs.tree_sound
#print axioms OptimizeProofs.mip_optimality_sound
#print axioms OptimizeProofs.mip_infeasibility_sound

#print axioms OptimizeProofs.integer_value_iff

#print axioms OptimizeProofs.normalize_feasible_iff
#print axioms OptimizeProofs.normalize_mixed_feasible_iff
#print axioms OptimizeProofs.normalized_objective_value
#print axioms OptimizeProofs.normalize_objective_order
#print axioms OptimizeProofs.normalize_optimal_iff
#print axioms OptimizeProofs.normalize_mixed_optimal_iff
#print axioms OptimizeProofs.normalize_infeasible_iff
#print axioms OptimizeProofs.normalize_mixed_infeasible_iff

#print axioms OptimizeProofs.BoundedSearch.lower_le
#print axioms OptimizeProofs.BoundedSearch.branch_bound
#print axioms OptimizeProofs.BoundedSearch.search_spec
#print axioms OptimizeProofs.BoundedSearch.solve_spec
#print axioms OptimizeProofs.BoundedSearch.solve_optimal
#print axioms OptimizeProofs.BoundedSearch.solve_none_iff

#print axioms OptimizeProofs.FiniteIP.impossible_safe
#print axioms OptimizeProofs.FiniteIP.solve_optimal
#print axioms OptimizeProofs.FiniteIP.solve_complete
#print axioms OptimizeProofs.FiniteIP.solve_none_iff

#print axioms OptimizeProofs.Inventory.table_correct
#print axioms OptimizeProofs.Inventory.solve_optimal
#print axioms OptimizeProofs.Inventory.solve_complete
#print axioms OptimizeProofs.Inventory.solve_none_iff
#print axioms OptimizeProofs.Inventory.solve_value_iff
#print axioms OptimizeProofs.Inventory.root_lower_bound
#print axioms OptimizeProofs.Inventory.leftmost_intervals
#print axioms OptimizeProofs.Inventory.solve_monge_bound

#print axioms OptimizeProofs.Propagation.grid_value
#print axioms OptimizeProofs.Propagation.narrow_preserves
#print axioms OptimizeProofs.Propagation.run_preserves
#print axioms OptimizeProofs.Propagation.run_subset
#print axioms OptimizeProofs.Propagation.same_feasible_set
#print axioms OptimizeProofs.Propagation.contradiction_sound

#print axioms OptimizeProofs.CutPacking.extract_sound
#print axioms OptimizeProofs.CutPacking.pack_sound
#print axioms OptimizeProofs.CutPacking.verify_sound
#print axioms OptimizeProofs.CutPacking.verify_optimal

#print axioms OptimizeProofs.Anytime.prefix_valid
#print axioms OptimizeProofs.Anytime.prefix_monotone
#print axioms OptimizeProofs.Anytime.best_checked_point
#print axioms OptimizeProofs.Anytime.best_checked_price
#print axioms OptimizeProofs.Anytime.gap_sound
#print axioms OptimizeProofs.Anytime.gap_monotone
#print axioms OptimizeProofs.Anytime.missing_endpoint
#print axioms OptimizeProofs.Anytime.timeout_stops
#print axioms OptimizeProofs.Anytime.timeout_optimal_iff
#print axioms OptimizeProofs.Anytime.prefix_optimal
#print axioms OptimizeProofs.Anytime.linear_checker_sound
#print axioms OptimizeProofs.Anytime.linear_prefix_valid
#print axioms OptimizeProofs.Anytime.linear_optimality_sound

#print axioms OptimizeProofs.IntegerKernel.rowCheck_sound
#print axioms OptimizeProofs.IntegerKernel.enumerated
#print axioms OptimizeProofs.IntegerKernel.free_zero
#print axioms OptimizeProofs.IntegerKernel.differences_zero
#print axioms OptimizeProofs.IntegerKernel.pair_zero
#print axioms OptimizeProofs.IntegerKernel.verify_sound
#print axioms OptimizeProofs.IntegerKernel.refute_sound

#print axioms OptimizeProofs.PackingCells.slot_separated
#print axioms OptimizeProofs.PackingCells.clause_excludes_same_cell
#print axioms OptimizeProofs.PackingCells.pairwise_distinct
#print axioms OptimizeProofs.PackingCells.pigeonhole
#print axioms OptimizeProofs.PackingCells.packing_bound
#print axioms OptimizeProofs.PackingCells.check_sound

#print axioms OptimizeProofs.JsonModel.byte_size
#print axioms OptimizeProofs.Anytime.point_origin
#print axioms OptimizeProofs.Anytime.price_origin
#print axioms OptimizeProofs.PackingCells.preprocess_safe
#print axioms OptimizeProofs.PackingCells.decideInfeasible_sound

/- Keep the public contracts explicit. A proof with a stronger input
   condition or weaker result must also pass these applications. -/
namespace OptimizeProofs

open FiniteIP in
example (p : Model) (hint : Option (List Int)) :
    match solve p hint with
    | none => ¬ ∃ x, FiniteIP.Feasible p x
    | some x => FiniteIP.Feasible p x ∧
        ∀ y, FiniteIP.Feasible p y → FiniteIP.dot p.objective x ≤ FiniteIP.dot p.objective y := by
  cases h : solve p hint with
  | none => exact (solve_none_iff p hint).mp h
  | some _ => exact solve_optimal p hint h

open Inventory in
example (c : Costs) (sources : List Nat) (t : Nat) (v : Int) :
    (solve c sources t).map Result.value = some v ↔
      (∃ ys, Inventory.Feasible sources t ys ∧ cost c ys = v) ∧
      ∀ ys, Inventory.Feasible sources t ys → v ≤ cost c ys :=
  solve_value_iff v

open Propagation in
example {n : Nat} (flags : Flags n) (rows : List (Band n)) (fuel : Nat) (b : Box n) :
    match run flags rows fuel b with
    | none => ¬ ∃ x, Satisfies flags rows b x
    | some out => ∀ x, Satisfies flags rows out x ↔ Satisfies flags rows b x := by
  cases h : run flags rows fuel b with
  | none => exact contradiction_sound h
  | some _ => exact same_feasible_set h

open CutPacking in
example (q : Problem) (groups : List (List Nat)) (l : Rat) (ok : verify q groups = some l) :
    ∀ x, Solution q x → l ≤ value q x :=
  verify_sound q groups l ok

open Anytime in
example (m n : Nat) (A : Matrix) (b c : Anytime.Vector) (kinds : Nat → VariableKind)
    (offset : Rat) (events : List (Event Anytime.Vector Anytime.Vector)) (limit : Nat)
    (x : Anytime.Vector)
    (claim : optimum (snapshot (linear m n A b c kinds offset) events limit) = some x) :
    IsMixedOptimal m n A b c kinds x :=
  linear_optimality_sound m n A b c kinds offset events limit x claim

example (p : IntegerKernel.Model) (h : IntegerKernel.refute p = true) :
    ¬ ∃ x, IntegerKernel.Feasible p x := IntegerKernel.refute_sound p h

example (p : PackingCells.Problem) (h : PackingCells.check p = true) :
    ¬ ∃ x, PackingCells.Feasible p x := PackingCells.check_sound h

open PackingCells in
example (p : PackingCells.Problem) (updates : List Update)
    (ok : decideInfeasible p updates = true) :
    ¬ ∃ y, Admissible p updates y := decideInfeasible_sound ok

end OptimizeProofs

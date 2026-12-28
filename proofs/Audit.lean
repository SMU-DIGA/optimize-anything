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

#print axioms OptimizeProofs.RowSupport.range_bound
#print axioms OptimizeProofs.RowSupport.divisible
#print axioms OptimizeProofs.RowSupport.least_weight
#print axioms OptimizeProofs.RowSupport.complement
#print axioms OptimizeProofs.RowSupport.mirror_iff
#print axioms OptimizeProofs.RowSupport.merge_iff
#print axioms OptimizeProofs.RowSupport.perm_iff
#print axioms OptimizeProofs.RowSupport.step_spec
#print axioms OptimizeProofs.RowSupport.addWeight_spec
#print axioms OptimizeProofs.RowSupport.bits_iff
#print axioms OptimizeProofs.RowSupport.active_iff
#print axioms OptimizeProofs.RowSupport.scaled_iff
#print axioms OptimizeProofs.RowSupport.singleton_iff
#print axioms OptimizeProofs.RowSupport.test_preserves
#print axioms OptimizeProofs.RowSupport.test_iff
#print axioms OptimizeProofs.RowSupport.possible_preserves
#print axioms OptimizeProofs.RowSupport.possible_iff
#print axioms OptimizeProofs.RowSupport.normalize_iff
#print axioms OptimizeProofs.RowSupport.split_unit
#print axioms OptimizeProofs.RowSupport.bit_contribution
#print axioms OptimizeProofs.RowSupport.trial_preserves
#print axioms OptimizeProofs.RowSupport.trial_iff
#print axioms OptimizeProofs.RowSupport.prune_preserves
#print axioms OptimizeProofs.RowSupport.branch_covers
#print axioms OptimizeProofs.RowSupport.batch_iff
#print axioms OptimizeProofs.RowSupport.blocks_iff
#print axioms OptimizeProofs.RowSupport.pack_iff
#print axioms OptimizeProofs.RowSupport.packed_bits_iff
#print axioms OptimizeProofs.RowSupport.exclude_sound
#print axioms OptimizeProofs.RowSupport.refute_sound
#print axioms OptimizeProofs.RowSupport.separation_family
#print axioms OptimizeProofs.BlockRecourse.intersect_iff
#print axioms OptimizeProofs.BlockRecourse.rows_iff
#print axioms OptimizeProofs.BlockRecourse.bounds_iff
#print axioms OptimizeProofs.BlockRecourse.choose_optimal
#print axioms OptimizeProofs.BlockRecourse.choose_none_iff
#print axioms OptimizeProofs.BlockRecourse.fill_sound
#print axioms OptimizeProofs.BlockRecourse.fill_optimal
#print axioms OptimizeProofs.BlockRecourse.fill_none_iff
#print axioms OptimizeProofs.BlockRecourse.covers_refl
#print axioms OptimizeProofs.BlockRecourse.covers_trans
#print axioms OptimizeProofs.BlockRecourse.expand_subset
#print axioms OptimizeProofs.BlockRecourse.expand_covers
#print axioms OptimizeProofs.BlockRecourse.merge_covers
#print axioms OptimizeProofs.BlockRecourse.continuation_iff
#print axioms OptimizeProofs.BlockRecourse.run_covers
#print axioms OptimizeProofs.BlockRecourse.run_subset
#print axioms OptimizeProofs.BlockRecourse.solve_sound
#print axioms OptimizeProofs.BlockRecourse.solve_complete
#print axioms OptimizeProofs.BlockRecourse.block_optimal
#print axioms OptimizeProofs.BlockRecourse.block_none_iff
#print axioms OptimizeProofs.BlockRecourse.truncated_sound
#print axioms OptimizeProofs.BlockRecourse.splitRow_iff
#print axioms OptimizeProofs.BlockRecourse.decode_add
#print axioms OptimizeProofs.BlockRecourse.decode_le_iff
#print axioms OptimizeProofs.BlockRecourse.decode_injective
#print axioms OptimizeProofs.BlockRecourse.upper_prune
#print axioms OptimizeProofs.BlockRecourse.separation_family

#print axioms OptimizeProofs.ResidualCover.residue_range
#print axioms OptimizeProofs.ResidualCover.split_term
#print axioms OptimizeProofs.ResidualCover.split_row
#print axioms OptimizeProofs.ResidualCover.round_integer
#print axioms OptimizeProofs.ResidualCover.mir
#print axioms OptimizeProofs.ResidualCover.cap_formula
#print axioms OptimizeProofs.ResidualCover.capacity_cover
#print axioms OptimizeProofs.ResidualCover.flow_cap
#print axioms OptimizeProofs.ResidualCover.integer_term
#print axioms OptimizeProofs.ResidualCover.positive_link
#print axioms OptimizeProofs.ResidualCover.negative_link
#print axioms OptimizeProofs.ResidualCover.keep_slack
#print axioms OptimizeProofs.ResidualCover.drop_negative
#print axioms OptimizeProofs.ResidualCover.fixed_credit
#print axioms OptimizeProofs.ResidualCover.reflect_valid
#print axioms OptimizeProofs.ResidualCover.fixed_negative
#print axioms OptimizeProofs.ResidualCover.combine_valid
#print axioms OptimizeProofs.ResidualCover.projected_mir
#print axioms OptimizeProofs.ResidualCover.back_eq
#print axioms OptimizeProofs.ResidualCover.isolate
#print axioms OptimizeProofs.ResidualCover.isolate_gate
#print axioms OptimizeProofs.ResidualCover.integer_cap
#print axioms OptimizeProofs.ResidualCover.signed_row
#print axioms OptimizeProofs.ResidualCover.aggregate
#print axioms OptimizeProofs.ResidualCover.dual_bound
#print axioms OptimizeProofs.ResidualCover.separation_family
#print axioms OptimizeProofs.ResidualCover.expanded_valid
#print axioms OptimizeProofs.ResidualCover.augmented_bound
#print axioms OptimizeProofs.ResidualCover.restrict
#print axioms OptimizeProofs.ResidualCover.split_bound
#print axioms OptimizeProofs.TreeBound.join_iff
#print axioms OptimizeProofs.TreeBound.zeroCost_spec
#print axioms OptimizeProofs.TreeBound.ray_sound
#print axioms OptimizeProofs.TreeBound.update_sound
#print axioms OptimizeProofs.TreeBound.split_covers
#print axioms OptimizeProofs.TreeBound.replay_sound
#print axioms OptimizeProofs.TreeBound.verify_sound
#print axioms OptimizeProofs.TreeBound.infeasible
#print axioms OptimizeProofs.TreeBound.optimal
#print axioms OptimizeProofs.TreeBound.update_retains
#print axioms OptimizeProofs.TreeBound.replay_retains
#print axioms OptimizeProofs.TreeBound.completion
#print axioms OptimizeProofs.TreeBound.completion_le
#print axioms OptimizeProofs.TreeBound.trim_earlier
#print axioms OptimizeProofs.TreeBound.active_rows
#print axioms OptimizeProofs.TreeBound.sparse_eq
#print axioms OptimizeProofs.TreeBound.switch_min
#print axioms OptimizeProofs.TreeBound.pair_min
#print axioms OptimizeProofs.TreeBound.separation_family
#print axioms OptimizeProofs.Portfolio.start_checked
#print axioms OptimizeProofs.Portfolio.check_checked
#print axioms OptimizeProofs.Portfolio.merge_checked
#print axioms OptimizeProofs.Portfolio.merge_best
#print axioms OptimizeProofs.Portfolio.Improves.refl
#print axioms OptimizeProofs.Portfolio.Improves.trans
#print axioms OptimizeProofs.Portfolio.run_checked
#print axioms OptimizeProofs.Portfolio.run_improves
#print axioms OptimizeProofs.Portfolio.prefix_improves
#print axioms OptimizeProofs.Portfolio.lower_sound
#print axioms OptimizeProofs.Portfolio.infeasible
#print axioms OptimizeProofs.Portfolio.optimal
#print axioms OptimizeProofs.Portfolio.gap_mono
#print axioms OptimizeProofs.Portfolio.replay_compact
#print axioms OptimizeProofs.Portfolio.compact_eq
#print axioms OptimizeProofs.Portfolio.bound_pad
#print axioms OptimizeProofs.Portfolio.replay_pad
#print axioms OptimizeProofs.Portfolio.verify_pad
#print axioms OptimizeProofs.Portfolio.Switches.cut_valid
#print axioms OptimizeProofs.Portfolio.Switches.weaker_after_split

#print axioms OptimizeProofs.ReducedCore.loss_nonneg
#print axioms OptimizeProofs.ReducedCore.gap_identity
#print axioms OptimizeProofs.ReducedCore.gap_bound
#print axioms OptimizeProofs.ReducedCore.total_append
#print axioms OptimizeProofs.ReducedCore.loss_append
#print axioms OptimizeProofs.ReducedCore.tail_budget
#print axioms OptimizeProofs.ReducedCore.base_loss
#print axioms OptimizeProofs.ReducedCore.forced_suffix
#print axioms OptimizeProofs.ReducedCore.tails_iff
#print axioms OptimizeProofs.ReducedCore.raise_target
#print axioms OptimizeProofs.ReducedCore.tails_distinct
#print axioms OptimizeProofs.ReducedCore.assignments_iff
#print axioms OptimizeProofs.ReducedCore.mask_bit
#print axioms OptimizeProofs.ReducedCore.mask_and
#print axioms OptimizeProofs.ReducedCore.mask_empty
#print axioms OptimizeProofs.ReducedCore.mask_prefix
#print axioms OptimizeProofs.ReducedCore.intersect_eq
#print axioms OptimizeProofs.ReducedCore.query_iff
#print axioms OptimizeProofs.ReducedCore.replay_iff
#print axioms OptimizeProofs.ReducedCore.verify_iff
#print axioms OptimizeProofs.ReducedCore.interrupted
#print axioms OptimizeProofs.ReducedCore.transport
#print axioms OptimizeProofs.ReducedCore.orderedItems_sorted
#print axioms OptimizeProofs.ReducedCore.certify_iff
#print axioms OptimizeProofs.ReducedCore.bound
#print axioms OptimizeProofs.ReducedCore.optimal
#print axioms OptimizeProofs.BatchBound.summary_covers
#print axioms OptimizeProofs.BatchBound.slack_bound
#print axioms OptimizeProofs.BatchBound.batch_loss
#print axioms OptimizeProofs.BatchBound.prune_sound
#print axioms OptimizeProofs.BatchBound.raise_target
#print axioms OptimizeProofs.BatchBound.batch_excludes
#print axioms OptimizeProofs.BatchBound.misses_iff
#print axioms OptimizeProofs.BatchBound.leaf_iff
#print axioms OptimizeProofs.BatchBound.split_iff
#print axioms OptimizeProofs.BatchBound.query_iff
#print axioms OptimizeProofs.BatchBound.run_iff
#print axioms OptimizeProofs.BatchBound.batch_identity
#print axioms OptimizeProofs.BatchBound.skip_sound
#print axioms OptimizeProofs.BatchBound.scan_iff
#print axioms OptimizeProofs.BatchBound.replay_iff
#print axioms OptimizeProofs.BatchBound.visits_mono
#print axioms OptimizeProofs.BatchBound.boxes_mono
#print axioms OptimizeProofs.BatchBound.checkPrices_iff
#print axioms OptimizeProofs.BatchBound.verify_iff
#print axioms OptimizeProofs.BatchBound.interrupted
#print axioms OptimizeProofs.BatchBound.partition_ranks
#print axioms OptimizeProofs.BatchBound.index_complete
#print axioms OptimizeProofs.BatchBound.bound
#print axioms OptimizeProofs.BatchBound.optimal

#print axioms OptimizeProofs.Cover56.charge_identity
#print axioms OptimizeProofs.Cover56.price_identity
#print axioms OptimizeProofs.Cover56.bound_sound
#print axioms OptimizeProofs.Cover56.lower_sound
#print axioms OptimizeProofs.Cover56.prune_sound
#print axioms OptimizeProofs.Cover56.covered_iff
#print axioms OptimizeProofs.Cover56.remaining_iff
#print axioms OptimizeProofs.Cover56.candidates_iff
#print axioms OptimizeProofs.Cover56.extends_pick
#print axioms OptimizeProofs.Cover56.pick_disjoint
#print axioms OptimizeProofs.Cover56.split_unique
#print axioms OptimizeProofs.Cover56.dead_end
#print axioms OptimizeProofs.Cover56.covered_pick
#print axioms OptimizeProofs.Cover56.pick_progress
#print axioms OptimizeProofs.Cover56.pick_cost
#print axioms OptimizeProofs.Cover56.pick_premium
#print axioms OptimizeProofs.Cover56.pick_budget
#print axioms OptimizeProofs.Cover56.survivors_iff
#print axioms OptimizeProofs.Cover56.survivors_pick
#print axioms OptimizeProofs.Cover56.cheap_survives
#print axioms OptimizeProofs.Cover56.leaf_cover
#print axioms OptimizeProofs.Cover56.leaf_unique
#print axioms OptimizeProofs.Cover56.interrupted
#print axioms OptimizeProofs.Cover56.run_sound
#print axioms OptimizeProofs.Cover56.run_complete
#print axioms OptimizeProofs.Cover56.certify_iff
#print axioms OptimizeProofs.Cover56.raw_threshold_iff
#print axioms OptimizeProofs.Cover56.optimal

#print axioms OptimizeProofs.Project57.branches_iff
#print axioms OptimizeProofs.Project57.pick_compatible
#print axioms OptimizeProofs.Project57.branch_unique
#print axioms OptimizeProofs.Project57.visit_sound
#print axioms OptimizeProofs.Project57.visit_complete
#print axioms OptimizeProofs.Project57.local_iff
#print axioms OptimizeProofs.Project57.mate_involution
#print axioms OptimizeProofs.Project57.perfect_cover
#print axioms OptimizeProofs.Project57.matching_iff
#print axioms OptimizeProofs.Project57.edge_charge
#print axioms OptimizeProofs.Project57.min_matching
#print axioms OptimizeProofs.Project57.scatter_dot
#print axioms OptimizeProofs.Project57.binary_value
#print axioms OptimizeProofs.Project57.count_exact
#print axioms OptimizeProofs.Project57.count_conflict
#print axioms OptimizeProofs.Project57.no_pair
#print axioms OptimizeProofs.Project57.projection_sound
#print axioms OptimizeProofs.Project57.accept_iff
#print axioms OptimizeProofs.Project57.completion_iff
#print axioms OptimizeProofs.Project57.exclusive_group
#print axioms OptimizeProofs.Project57.exclusive_conflict
#print axioms OptimizeProofs.Project57.marginal_identity
#print axioms OptimizeProofs.Project57.penalty_identity
#print axioms OptimizeProofs.Project57.tie_bound
#print axioms OptimizeProofs.Project57.score_identity
#print axioms OptimizeProofs.Project57.strict_improvement
#print axioms OptimizeProofs.Project57.min_penalty
#print axioms OptimizeProofs.Project57.forced_zero
#print axioms OptimizeProofs.Project57.Flow.accounting
#print axioms OptimizeProofs.Project57.Flow.mass
#print axioms OptimizeProofs.Project57.Flow.conservation
#print axioms OptimizeProofs.Project57.Flow.nonnegative
#print axioms OptimizeProofs.Project57.Support.same_edge
#print axioms OptimizeProofs.Project57.Support.surviving_support
#print axioms OptimizeProofs.Project57.Support.forced_item
#print axioms OptimizeProofs.Project57.Support.half_price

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

#print axioms OptimizeProofs.RustRational.gcd_eq
#print axioms OptimizeProofs.RustRational.normalized_fields
#print axioms OptimizeProofs.RustRational.new_spec
#print axioms OptimizeProofs.RustRational.new_fits
#print axioms OptimizeProofs.RustRational.add_fraction
#print axioms OptimizeProofs.RustRational.checkedAdd_spec
#print axioms OptimizeProofs.RustRational.mul_fraction
#print axioms OptimizeProofs.RustRational.checkedMul_spec
#print axioms OptimizeProofs.RustRational.checkedNeg_spec
#print axioms OptimizeProofs.RustRational.checkedSub_spec
#print axioms OptimizeProofs.RustRational.checkedDiv_spec
#print axioms OptimizeProofs.RustRational.scaled_lt
#print axioms OptimizeProofs.RustRational.scaled_cmp
#print axioms OptimizeProofs.RustRational.opposite_cmp
#print axioms OptimizeProofs.RustRational.checkedCmp_spec
#print axioms OptimizeProofs.RustRational.fold_spec
#print axioms OptimizeProofs.RustRational.fold_dot
#print axioms OptimizeProofs.RustRational.checkedDot_spec
#print axioms OptimizeProofs.RustRational.overflow_separates
#print axioms OptimizeProofs.RustRational.checkedAdd_fits
#print axioms OptimizeProofs.RustRational.checkedMul_fits
#print axioms OptimizeProofs.RustRational.checkedDot_fits
#print axioms OptimizeProofs.RustRational.checkedFloor_spec
#print axioms OptimizeProofs.RustRational.checkedCeil_spec
#print axioms OptimizeProofs.PythonSparse.inside_iff
#print axioms OptimizeProofs.PythonSparse.rowSum_eq
#print axioms OptimizeProofs.PythonSparse.objective_iff
#print axioms OptimizeProofs.PythonSparse.grid_spec
#print axioms OptimizeProofs.PythonSparse.grid_cost
#print axioms OptimizeProofs.PythonSparse.lattice_sound
#print axioms OptimizeProofs.PythonSparse.scatter_eq
#print axioms OptimizeProofs.PythonSparse.charge_iff
#print axioms OptimizeProofs.PythonSparse.payment_le
#print axioms OptimizeProofs.PythonSparse.rows_eq
#print axioms OptimizeProofs.PythonSparse.cols_eq
#print axioms OptimizeProofs.PythonSparse.bound_iff
#print axioms OptimizeProofs.PythonSparse.missing_endpoint_iff
#print axioms OptimizeProofs.PythonSparse.dualValue_le
#print axioms OptimizeProofs.PythonSparse.bound_sound
#print axioms OptimizeProofs.PythonSparse.model_sound
#print axioms OptimizeProofs.PythonSparse.sparse_optimal
#print axioms OptimizeProofs.PythonSparse.columns_ok_iff
#print axioms OptimizeProofs.PythonSparse.objectiveResult_eq
#print axioms OptimizeProofs.PythonSparse.objectiveResult_iff
#print axioms OptimizeProofs.PythonSparse.boundResult_iff
#print axioms OptimizeProofs.PythonInventory.state_aligned
#print axioms OptimizeProofs.PythonInventory.run_value_eq
#print axioms OptimizeProofs.PythonInventory.state_realized
#print axioms OptimizeProofs.PythonInventory.run_witness
#print axioms OptimizeProofs.PythonInventory.bit_iff
#print axioms OptimizeProofs.PythonInventory.relaxation_value_eq
#print axioms OptimizeProofs.PythonInventory.relaxation_witness
#print axioms OptimizeProofs.PythonInventory.stackLoop_eq
#print axioms OptimizeProofs.PythonInventory.replayStack_eq
#print axioms OptimizeProofs.PythonInventory.replayStack_sound
#print axioms OptimizeProofs.PythonInventory.tied_sources_differ
#print axioms OptimizeProofs.PythonInventory.list_invariant
#print axioms OptimizeProofs.PythonInventory.run_eq_listSolve
#print axioms OptimizeProofs.PythonInventory.relaxation_eq_list
#print axioms OptimizeProofs.RustChecker.rowValue_spec
#print axioms OptimizeProofs.RustChecker.scatter_spec
#print axioms OptimizeProofs.RustChecker.transposeProduct_spec
#print axioms OptimizeProofs.RustChecker.rowOK_iff
#print axioms OptimizeProofs.RustChecker.nonnegative_iff
#print axioms OptimizeProofs.RustChecker.columnsOK_iff
#print axioms OptimizeProofs.RustChecker.dot_flip
#print axioms OptimizeProofs.RustChecker.equalObjectives_iff
#print axioms OptimizeProofs.RustChecker.verifyInner_iff
#print axioms OptimizeProofs.RustChecker.verifyInner_optimal
#print axioms OptimizeProofs.RustChecker.checkFarkas_iff
#print axioms OptimizeProofs.RustChecker.checkFarkas_sound
#print axioms OptimizeProofs.RustChecker.integral_iff
#print axioms OptimizeProofs.RustChecker.checkIntegrality_iff
#print axioms OptimizeProofs.RustChecker.verify_iff
#print axioms OptimizeProofs.RustChecker.verify_optimal
#print axioms OptimizeProofs.RustSplit.checkedSplit_spec
#print axioms OptimizeProofs.RustSplit.success_iff
#print axioms OptimizeProofs.RustSplit.rejected_iff
#print axioms OptimizeProofs.RustSplit.integer_cut
#print axioms OptimizeProofs.RustSplit.endpoints
#print axioms OptimizeProofs.RustSplit.endpoint_cover
#print axioms OptimizeProofs.RustSplit.dispatch_spec
#print axioms OptimizeProofs.RustSplit.unchanged
#print axioms OptimizeProofs.RustSplit.child_domains
#print axioms OptimizeProofs.RustSplit.disjoint
#print axioms OptimizeProofs.RustSplit.coverage
#print axioms OptimizeProofs.RustSplit.checkedSplit_fits
#print axioms OptimizeProofs.RustSplit.dispatch_fits
#print axioms OptimizeProofs.RustSplit.comparison_overflow
#print axioms OptimizeProofs.RustPromotion.lift_value
#print axioms OptimizeProofs.RustPromotion.widen_value
#print axioms OptimizeProofs.RustPromotion.product_value
#print axioms OptimizeProofs.RustPromotion.plus_value
#print axioms OptimizeProofs.RustPromotion.compare_value
#print axioms OptimizeProofs.RustPromotion.eq_order
#print axioms OptimizeProofs.RustPromotion.le_order
#print axioms OptimizeProofs.RustPromotion.lt_order
#print axioms OptimizeProofs.RustPromotion.translate_correct
#print axioms OptimizeProofs.RustPromotion.plus_valid
#print axioms OptimizeProofs.RustPromotion.run_valid
#print axioms OptimizeProofs.RustPromotion.fold_correct
#print axioms OptimizeProofs.RustPromotion.translate_fold
#print axioms OptimizeProofs.RustWide.row_spec
#print axioms OptimizeProofs.RustWide.product_spec
#print axioms OptimizeProofs.RustWide.scatter_spec
#print axioms OptimizeProofs.RustWide.transpose_spec
#print axioms OptimizeProofs.RustWide.rows_iff
#print axioms OptimizeProofs.RustWide.columns_iff
#print axioms OptimizeProofs.RustWide.wideLP_iff
#print axioms OptimizeProofs.RustWide.wideFarkas_iff
#print axioms OptimizeProofs.RustWide.wideMixed_iff
#print axioms OptimizeProofs.RustWide.wideLP_optimal
#print axioms OptimizeProofs.RustWide.wideMixed_optimal
#print axioms OptimizeProofs.RustWide.wideFarkas_sound
#print axioms OptimizeProofs.RustWide.preserves_lp
#print axioms OptimizeProofs.RustWide.preserves_mixed
#print axioms OptimizeProofs.RustWide.preserves_farkas
#print axioms OptimizeProofs.RustWide.denseColumn_spec
#print axioms OptimizeProofs.RustWide.boundLeaf_iff
#print axioms OptimizeProofs.RustWide.boundLeaf_reject_iff
#print axioms OptimizeProofs.RustWide.boundLeaf_sound
#print axioms OptimizeProofs.RustWide.boundLeaf_tree
#print axioms OptimizeProofs.PythonTranslation.targetOp_eq
#print axioms OptimizeProofs.PythonTranslation.emit_eq
#print axioms OptimizeProofs.PythonTranslation.checked_eq
#print axioms OptimizeProofs.PythonTranslation.total
#print axioms OptimizeProofs.PythonTranslation.run_eq
#print axioms OptimizeProofs.PythonTranslation.run_read
#print axioms OptimizeProofs.PythonTranslation.run_bin
#print axioms OptimizeProofs.PythonTranslation.run_branch
#print axioms OptimizeProofs.RustEquivalence.create_eq
#print axioms OptimizeProofs.RustEquivalence.neg_eq
#print axioms OptimizeProofs.RustEquivalence.add_eq
#print axioms OptimizeProofs.RustEquivalence.sub_eq
#print axioms OptimizeProofs.RustEquivalence.mul_eq
#print axioms OptimizeProofs.RustEquivalence.div_eq
#print axioms OptimizeProofs.RustEquivalence.cmp_eq
#print axioms OptimizeProofs.RustEquivalence.dot_eq
#print axioms OptimizeProofs.RustEquivalence.floor_eq
#print axioms OptimizeProofs.RustEquivalence.ceil_eq
#print axioms OptimizeProofs.RustEquivalence.ops_eq
#print axioms OptimizeProofs.RustEquivalence.accumulate_eq
#print axioms OptimizeProofs.RustEquivalence.total_eq
#print axioms OptimizeProofs.RustEquivalence.exactDot_eq
#print axioms OptimizeProofs.RustEquivalence.row_eq
#print axioms OptimizeProofs.RustEquivalence.scatter_eq
#print axioms OptimizeProofs.RustEquivalence.transpose_eq
#print axioms OptimizeProofs.RustEquivalence.column_eq
#print axioms OptimizeProofs.RustEquivalence.verify_eq
#print axioms OptimizeProofs.RustEquivalence.integral_eq
#print axioms OptimizeProofs.RustEquivalence.mixed_eq
#print axioms OptimizeProofs.RustEquivalence.farkas_eq
#print axioms OptimizeProofs.RustEquivalence.dense_eq
#print axioms OptimizeProofs.RustEquivalence.boundLeaf_eq
#print axioms OptimizeProofs.RustEquivalence.split_eq
#print axioms OptimizeProofs.RustEquivalence.dispatch_eq
#print axioms OptimizeProofs.RustEquivalence.partition
#print axioms OptimizeProofs.RustEquivalence.lp_iff
#print axioms OptimizeProofs.RustEquivalence.mixed_iff
#print axioms OptimizeProofs.RustEquivalence.farkas_iff
#print axioms OptimizeProofs.RustEquivalence.width_separates
#print axioms OptimizeProofs.RustEquivalence.narrow_no_total_equivalence
#print axioms OptimizeProofs.PythonEquivalence.checkColumns_eq
#print axioms OptimizeProofs.PythonEquivalence.objectiveResult_eq
#print axioms OptimizeProofs.PythonEquivalence.objective_eq
#print axioms OptimizeProofs.PythonEquivalence.grid_eq
#print axioms OptimizeProofs.PythonEquivalence.rounding_eq
#print axioms OptimizeProofs.PythonEquivalence.lattice_eq
#print axioms OptimizeProofs.PythonEquivalence.scatter_eq
#print axioms OptimizeProofs.PythonEquivalence.rowCharge_eq
#print axioms OptimizeProofs.PythonEquivalence.colCharge_eq
#print axioms OptimizeProofs.PythonEquivalence.rows_eq
#print axioms OptimizeProofs.PythonEquivalence.cols_eq
#print axioms OptimizeProofs.PythonEquivalence.bound_eq
#print axioms OptimizeProofs.PythonEquivalence.boundResult_eq
#print axioms OptimizeProofs.PythonEquivalence.entry_eq
#print axioms OptimizeProofs.PythonEquivalence.state_eq
#print axioms OptimizeProofs.PythonEquivalence.picks_eq
#print axioms OptimizeProofs.PythonEquivalence.loop_eq
#print axioms OptimizeProofs.PythonEquivalence.inventory_eq
#print axioms OptimizeProofs.PythonEquivalence.inventory_plan_eq
#print axioms OptimizeProofs.PythonEquivalence.offer_eq
#print axioms OptimizeProofs.PythonEquivalence.price_eq
#print axioms OptimizeProofs.PythonEquivalence.calls_eq
#print axioms OptimizeProofs.PythonEquivalence.trace_eq
#print axioms OptimizeProofs.PythonEquivalence.trace_optimal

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

open BlockRecourse in
example {σ : Type} [DecidableEq σ] (steps : List (Layer σ)) (start : List (Prefix σ))
    (finish : Finish σ) (p : Plan σ) (ok : solve (run merge steps start) finish = some p) :
    BlockRecourse.Feasible (run id steps start) finish p ∧
      ∀ q, BlockRecourse.Feasible (run id steps start) finish q → p.cost ≤ q.cost :=
  block_optimal steps start finish ok

open TreeBound in
example {p : PythonSparse.Problem} {cuts : List PythonSparse.Row} {t : Tree} {l : Rat}
    (ok : verify p cuts t = some (.finite l)) (x : List Rat) (hx : PythonSparse.Feasible p x)
    (valid : ResidualCover.Satisfied p.cols.length cuts x) : l ≤ PythonSparse.cost p x :=
  verify_sound ok hx valid

open TreeBound in
example {p : PythonSparse.Problem} {cuts : List PythonSparse.Row} {t : Tree} {a b : Rat}
    (d : Nat) (early : verify p cuts (trim d t) = some (.finite a))
    (full : verify p cuts t = some (.finite b)) : a ≤ b :=
  completion_le (trim_earlier d t) early full

open Portfolio in
example (p : PythonSparse.Problem) (π : Policy) (n k : Nat) (valid : Valid p π) :
    Checked p (run p π 0 start n) ∧ Improves (run p π 0 start n) (run p π 0 start (n+k)) :=
  ⟨run_checked _ _ valid (start_checked p), prefix_improves ..⟩

open Portfolio TreeBound in
example {p : PythonSparse.Problem} {cuts : List PythonSparse.Row} {tree : Tree} {r : Result}
    (ok : verify p cuts tree = some r) (more : List PythonSparse.Row) :
    verify p (cuts ++ more) (extendTree more (compact (ResidualCover.added p cuts) r tree)) =
      some r := by
  rw [verify_pad, compact_eq ok]

open ReducedCore in
example (p : Prices) (as : List Item) (t : Int) (w n : Nat) (off : Rat) (x : Bits)
    (ok : certify p as t w n = true) (feas : ReducedCore.Feasible p as x) :
    off - ((t - 1 : Int) : Rat) ≤ ReducedCore.cost off as x :=
  ReducedCore.bound ok off feas

open ReducedCore in
example (p : Prices) (extra : List ReducedCore.Vector) (as : List Item) (t : Int)
    (w d n m : Nat) (off : Rat) (x : Bits)
    (ok : BatchBound.certify p extra as t w d n m = true) (feas : ReducedCore.Feasible p as x) :
    off - ((t - 1 : Int) : Rat) ≤ ReducedCore.cost off as x :=
  BatchBound.bound ok off feas

open Cover56 in
example (p : Problem) (supp : Supported p) (y : Prices) (t : Rat) (policy : Policy p) :
    certify p y t policy = true ↔ ∀ x, Cover p x → t ≤ objective p x :=
  certify_iff supp policy y t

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

open RustChecker in
example (p : Model) (h : Canonical p) (kinds : List VariableKind) (hk : kinds.length = p.n)
    (v : Nat) (x y : List Rat) :
    FromRust.mixed p kinds v x y = true ↔
      v = 1 ∧ x.length = p.n ∧ y.length = p.m ∧ LP p x y ∧
        MixedDomain p.n (kindAt kinds) (PythonSparse.val x) :=
  RustEquivalence.mixed_iff h hk v x y

open PythonSparse in
example (p : Problem) (h : WellFormed p) (xs : List Rat) (u : Rat) :
    FromPython.objectiveResult p xs = .ok u ↔ PythonSparse.Feasible p xs ∧ cost p xs = u := by
  rw [PythonEquivalence.objectiveResult_eq]
  exact objectiveResult_iff h xs u

example (routes : List Inventory.Route) (blocked : List Nat) :
    FromPython.loop blocked routes 0 [] = PythonInventory.listRelaxation blocked routes :=
  PythonEquivalence.inventory_plan_eq routes blocked

open RustWide in
open PythonSparse (val) in
example (rows : List (List Rat)) (rhs c y : List Rat)
    (best : Option RustPromotion.Number) (kinds : Nat → VariableKind)
    (h : DenseCanonical rows rhs c)
    (ok : FromRust.boundLeaf rows rhs c y best = true) :
    CertifiedTree rhs.length c.length (denseMatrix rows) (val c) kinds
      (val rhs) (best.map RustPromotion.Number.value) := by
  rw [RustEquivalence.boundLeaf_eq] at ok
  exact boundLeaf_tree h ok kinds

example {α δ : Type} (e : PythonTranslation.Expr true α) (k : α → δ) (err : δ) :
    PythonTranslation.emit e k err = (PythonTranslation.source e).elim err k :=
  PythonTranslation.emit_eq e k err

end OptimizeProofs

#print axioms OptimizeProofs.RouteBound.total_perm
#print axioms OptimizeProofs.RouteBound.visits
#print axioms OptimizeProofs.RouteBound.crossFrom_even
#print axioms OptimizeProofs.RouteBound.touch_cross
#print axioms OptimizeProofs.RouteBound.cross_even
#print axioms OptimizeProofs.RouteBound.load_touch
#print axioms OptimizeProofs.RouteBound.enough_routes
#print axioms OptimizeProofs.RouteBound.capacity_cut
#print axioms OptimizeProofs.RouteBound.split_covers
#print axioms OptimizeProofs.RouteBound.seconds_half
#print axioms OptimizeProofs.RouteBound.subset_row
#print axioms OptimizeProofs.RouteBound.rank_one
#print axioms OptimizeProofs.RouteBound.same_route
#print axioms OptimizeProofs.RouteBound.pair_split
#print axioms OptimizeProofs.RouteBound.collects
#print axioms OptimizeProofs.RouteBound.price_bound
#print axioms OptimizeProofs.RouteBound.within_gap
#print axioms OptimizeProofs.RouteBound.tree_bound
#print axioms OptimizeProofs.RouteBound.tree_optimal
#print axioms OptimizeProofs.RoutePricing.only_next
#print axioms OptimizeProofs.RoutePricing.both_le
#print axioms OptimizeProofs.RoutePricing.both_shift
#print axioms OptimizeProofs.RoutePricing.Prices.walk_rest
#print axioms OptimizeProofs.RoutePricing.Prices.joined_closed
#print axioms OptimizeProofs.RoutePricing.End.offer_keeps
#print axioms OptimizeProofs.RoutePricing.End.offer_below
#print axioms OptimizeProofs.RoutePricing.Prices.rows_home
#print axioms OptimizeProofs.RoutePricing.Prices.sweep_table
#print axioms OptimizeProofs.RoutePricing.Prices.beats_covers
#print axioms OptimizeProofs.RoutePricing.Prices.extend_covers
#print axioms OptimizeProofs.RoutePricing.Prices.step_covered
#print axioms OptimizeProofs.RoutePricing.Prices.short_covered
#print axioms OptimizeProofs.RoutePricing.Prices.route_covered
#print axioms OptimizeProofs.RoutePricing.Prices.least_sound
#print axioms OptimizeProofs.RoutePricing.charged_seconds
#print axioms OptimizeProofs.RoutePricing.rest_way
#print axioms OptimizeProofs.RoutePricing.closed_tour
#print axioms OptimizeProofs.RoutePricing.weight_units
#print axioms OptimizeProofs.RoutePricing.leaf_valid
#print axioms OptimizeProofs.RoutePricing.steps_valid
#print axioms OptimizeProofs.RoutePricing.checked_bound
#print axioms OptimizeProofs.RoutePricing.checked_optimal
#print axioms OptimizeProofs.RoutePricing.Sweep.sift_keeps
#print axioms OptimizeProofs.RoutePricing.Sweep.sift_beats
#print axioms OptimizeProofs.RoutePricing.Sweep.sift_from
#print axioms OptimizeProofs.RoutePricing.Sweep.run_from
#print axioms OptimizeProofs.RoutePricing.Sweep.round_seen
#print axioms OptimizeProofs.RoutePricing.Sweep.run_inv
#print axioms OptimizeProofs.RoutePricing.Sweep.run_table
#print axioms OptimizeProofs.RouteList.both_nonneg
#print axioms OptimizeProofs.RouteList.charged_none
#print axioms OptimizeProofs.RouteList.plain_tour
#print axioms OptimizeProofs.RouteList.short_of
#print axioms OptimizeProofs.RouteList.shorter_self
#print axioms OptimizeProofs.RouteList.Ahead.trans
#print axioms OptimizeProofs.RouteList.walk_cons
#print axioms OptimizeProofs.RouteList.Ahead.cons
#print axioms OptimizeProofs.RouteList.Short.trans
#print axioms OptimizeProofs.RouteList.Short.cons
#print axioms OptimizeProofs.RouteList.Short.append
#print axioms OptimizeProofs.RouteList.closed_spent
#print axioms OptimizeProofs.RouteList.closed_reverse
#print axioms OptimizeProofs.RouteList.Good.replace
#print axioms OptimizeProofs.RouteList.Good.reverse
#print axioms OptimizeProofs.RouteList.foldl_min_le
#print axioms OptimizeProofs.RouteList.home_within
#print axioms OptimizeProofs.RouteList.paths_real
#print axioms OptimizeProofs.RouteList.weight_perm
#print axioms OptimizeProofs.RouteList.path_step
#print axioms OptimizeProofs.RouteList.members_perm
#print axioms OptimizeProofs.RouteList.path_short
#print axioms OptimizeProofs.RouteList.join_found
#print axioms OptimizeProofs.RouteList.listed_found
#print axioms OptimizeProofs.RouteList.step_collects
#print axioms OptimizeProofs.RouteList.pool_sound
#print axioms OptimizeProofs.RouteList.exchange
#print axioms OptimizeProofs.RouteList.exchange_plan
#print axioms OptimizeProofs.RouteList.tour_nonneg
#print axioms OptimizeProofs.RouteList.shortest_order
#print axioms OptimizeProofs.RouteList.settle
#print axioms OptimizeProofs.RouteList.claim_sound
#print axioms OptimizeProofs.RouteList.listed_plan
#print axioms OptimizeProofs.RouteList.value_bound
#print axioms OptimizeProofs.RouteList.proof_bound
#print axioms OptimizeProofs.RouteList.proof_optimal
#print axioms OptimizeProofs.PricedTree.total_add
#print axioms OptimizeProofs.PricedTree.total_mul
#print axioms OptimizeProofs.PricedTree.total_congr
#print axioms OptimizeProofs.PricedTree.shift_within
#print axioms OptimizeProofs.PricedTree.shift_shift
#print axioms OptimizeProofs.PricedTree.shift_zero
#print axioms OptimizeProofs.PricedTree.side_modify
#print axioms OptimizeProofs.PricedTree.settle_side
#print axioms OptimizeProofs.PricedTree.rowSum_add
#print axioms OptimizeProofs.PricedTree.rowSum_single
#print axioms OptimizeProofs.PricedTree.mul_le
#print axioms OptimizeProofs.PricedTree.rowPay_le
#print axioms OptimizeProofs.PricedTree.reduced_eq
#print axioms OptimizeProofs.PricedTree.rowSum_coef
#print axioms OptimizeProofs.PricedTree.exchange
#print axioms OptimizeProofs.PricedTree.cost_split
#print axioms OptimizeProofs.PricedTree.boxPay_eq
#print axioms OptimizeProofs.PricedTree.le_total
#print axioms OptimizeProofs.PricedTree.small_room
#print axioms OptimizeProofs.PricedTree.narrow_keeps
#print axioms OptimizeProofs.PricedTree.Covers.feasible
#print axioms OptimizeProofs.PricedTree.place_covers
#print axioms OptimizeProofs.PricedTree.tighten_covers
#print axioms OptimizeProofs.PricedTree.total_erase
#print axioms OptimizeProofs.PricedTree.total_set
#print axioms OptimizeProofs.PricedTree.rebox_covers
#print axioms OptimizeProofs.PricedTree.activity_whole
#print axioms OptimizeProofs.PricedTree.cap_feasible
#print axioms OptimizeProofs.PricedTree.raise_feasible
#print axioms OptimizeProofs.PricedTree.Node.Feasible.point
#print axioms OptimizeProofs.PricedTree.two_sides
#print axioms OptimizeProofs.PricedTree.replay_sound
#print axioms OptimizeProofs.PricedTree.check_sound
#print axioms OptimizeProofs.PricedTree.costs_total
#print axioms OptimizeProofs.PricedTree.costs_feasible
#print axioms OptimizeProofs.PricedTree.learn_sound
#print axioms OptimizeProofs.PricedTree.checkAll_sound
#print axioms OptimizeProofs.PricedTree.check_optimal
#print axioms OptimizeProofs.SafeStart.improve_keeps
#print axioms OptimizeProofs.GreedyCover.sum_split
#print axioms OptimizeProofs.GreedyCover.sum_congr
#print axioms OptimizeProofs.GreedyCover.sum_const
#print axioms OptimizeProofs.GreedyCover.mem_hit
#print axioms OptimizeProofs.GreedyCover.mem_left
#print axioms OptimizeProofs.GreedyCover.price_total
#print axioms OptimizeProofs.GreedyCover.recip_pos
#print axioms OptimizeProofs.GreedyCover.recip_le
#print axioms OptimizeProofs.GreedyCover.H_nonneg
#print axioms OptimizeProofs.GreedyCover.H_mono
#print axioms OptimizeProofs.GreedyCover.H_gap
#print axioms OptimizeProofs.GreedyCover.length_split
#print axioms OptimizeProofs.GreedyCover.swap_left
#print axioms OptimizeProofs.GreedyCover.price_bound
#print axioms OptimizeProofs.GreedyCover.price_nonneg
#print axioms OptimizeProofs.GreedyCover.sum_weight
#print axioms OptimizeProofs.GreedyCover.duality
#print axioms OptimizeProofs.GreedyCover.greedy_fractional
#print axioms OptimizeProofs.GreedyCover.run_covers
#print axioms OptimizeProofs.GreedyCover.whole
#print axioms OptimizeProofs.GreedyCover.greedy_ratio
#print axioms OptimizeProofs.GreedyCover.pick_none
#print axioms OptimizeProofs.GreedyCover.pick_some
#print axioms OptimizeProofs.GreedyCover.greedy_run
#print axioms OptimizeProofs.GreedyCover.search_ratio
#print axioms OptimizeProofs.GreedyCover.relaxation_gap
#print axioms OptimizeProofs.TourInsertion.len_join
#print axioms OptimizeProofs.TourInsertion.len_nonneg
#print axioms OptimizeProofs.TourInsertion.lens_append
#print axioms OptimizeProofs.TourInsertion.sole_new
#print axioms OptimizeProofs.TourInsertion.sole_old
#print axioms OptimizeProofs.TourInsertion.sole_cut
#print axioms OptimizeProofs.TourInsertion.pieces
#print axioms OptimizeProofs.TourInsertion.lower
#print axioms OptimizeProofs.TourInsertion.upper
#print axioms OptimizeProofs.TourInsertion.open_le
#print axioms OptimizeProofs.TourInsertion.ratio
#print axioms OptimizeProofs.TourInsertion.len_insert
#print axioms OptimizeProofs.TourInsertion.closed_insert
#print axioms OptimizeProofs.TourInsertion.behind_eq
#print axioms OptimizeProofs.TourInsertion.least_spec
#print axioms OptimizeProofs.TourInsertion.grow_built
#print axioms OptimizeProofs.TourInsertion.search_ratio
#print axioms OptimizeProofs.RouteSplit.split_once
#print axioms OptimizeProofs.RouteSplit.split_load
#print axioms OptimizeProofs.RouteSplit.split_cost
#print axioms OptimizeProofs.RouteSplit.sumTo_add
#print axioms OptimizeProofs.RouteSplit.sumTo_congr
#print axioms OptimizeProofs.RouteSplit.sumTo_plus
#print axioms OptimizeProofs.RouteSplit.sumTo_const
#print axioms OptimizeProofs.RouteSplit.best_place
#print axioms OptimizeProofs.RouteSplit.extra_sum
#print axioms OptimizeProofs.RouteSplit.split_good
#print axioms OptimizeProofs.RouteSplit.direct
#print axioms OptimizeProofs.RouteSplit.route_far
#print axioms OptimizeProofs.RouteSplit.weigh_le
#print axioms OptimizeProofs.RouteSplit.weigh_append
#print axioms OptimizeProofs.RouteSplit.weigh_perm
#print axioms OptimizeProofs.RouteSplit.far_bound
#print axioms OptimizeProofs.RouteSplit.tour_bound
#print axioms OptimizeProofs.RouteSplit.weigh_const
#print axioms OptimizeProofs.RouteSplit.load_le
#print axioms OptimizeProofs.RouteSplit.plan_ratio
#print axioms OptimizeProofs.RouteSplit.behind_head
#print axioms OptimizeProofs.RouteSplit.grow_head
#print axioms OptimizeProofs.RouteSplit.search_ratio
#print axioms OptimizeProofs.KnapsackGreedy.tot_append
#print axioms OptimizeProofs.KnapsackGreedy.tot_perm
#print axioms OptimizeProofs.KnapsackGreedy.tot_nonneg
#print axioms OptimizeProofs.KnapsackGreedy.tot_linear
#print axioms OptimizeProofs.KnapsackGreedy.tot_nonpos
#print axioms OptimizeProofs.KnapsackGreedy.tot_best
#print axioms OptimizeProofs.KnapsackGreedy.upTo_nonneg
#print axioms OptimizeProofs.KnapsackGreedy.upTo_mono
#print axioms OptimizeProofs.KnapsackGreedy.upTo_term
#print axioms OptimizeProofs.KnapsackGreedy.upTo_add
#print axioms OptimizeProofs.KnapsackGreedy.size_tot
#print axioms OptimizeProofs.KnapsackGreedy.prefix_ratio
#print axioms OptimizeProofs.KnapsackGreedy.fill_spec
#print axioms OptimizeProofs.KnapsackGreedy.search_ratio
#print axioms OptimizeProofs.WarehouseRounding.tot_congr
#print axioms OptimizeProofs.WarehouseRounding.tot_mono
#print axioms OptimizeProofs.WarehouseRounding.tot_add
#print axioms OptimizeProofs.WarehouseRounding.tot_mul
#print axioms OptimizeProofs.WarehouseRounding.tot_const
#print axioms OptimizeProofs.WarehouseRounding.tot_swap
#print axioms OptimizeProofs.WarehouseRounding.tot_term
#print axioms OptimizeProofs.WarehouseRounding.tot_one
#print axioms OptimizeProofs.WarehouseRounding.tot_two
#print axioms OptimizeProofs.WarehouseRounding.count_le
#print axioms OptimizeProofs.WarehouseRounding.count_lt
#print axioms OptimizeProofs.WarehouseRounding.partners
#print axioms OptimizeProofs.WarehouseRounding.relaxed_split
#print axioms OptimizeProofs.WarehouseRounding.rent_full
#print axioms OptimizeProofs.WarehouseRounding.rent_nonneg
#print axioms OptimizeProofs.WarehouseRounding.lower
#print axioms OptimizeProofs.WarehouseRounding.shift_row
#print axioms OptimizeProofs.WarehouseRounding.shift_load
#print axioms OptimizeProofs.WarehouseRounding.shift_flow
#print axioms OptimizeProofs.WarehouseRounding.shift_cost
#print axioms OptimizeProofs.WarehouseRounding.settle
#print axioms OptimizeProofs.WarehouseRounding.load_nonneg
#print axioms OptimizeProofs.WarehouseRounding.open_allowed
#print axioms OptimizeProofs.WarehouseRounding.rounding
#print axioms OptimizeProofs.WarehouseRounding.search_gap
#print axioms OptimizeProofs.WarehouseRounding.demand_bound
#print axioms OptimizeProofs.WarehouseRounding.search_ratio
#print axioms OptimizeProofs.AssignmentRounding.tot_filter
#print axioms OptimizeProofs.AssignmentRounding.tot_pick
#print axioms OptimizeProofs.AssignmentRounding.tot_zero
#print axioms OptimizeProofs.AssignmentRounding.null
#print axioms OptimizeProofs.AssignmentRounding.longest
#print axioms OptimizeProofs.AssignmentRounding.part_move
#print axioms OptimizeProofs.AssignmentRounding.load_move
#print axioms OptimizeProofs.AssignmentRounding.price_move
#print axioms OptimizeProofs.AssignmentRounding.share_le_one
#print axioms OptimizeProofs.AssignmentRounding.drop
#print axioms OptimizeProofs.AssignmentRounding.many
#print axioms OptimizeProofs.AssignmentRounding.not_split
#print axioms OptimizeProofs.AssignmentRounding.direction
#print axioms OptimizeProofs.AssignmentRounding.step
#print axioms OptimizeProofs.AssignmentRounding.rounding
#print axioms OptimizeProofs.AssignmentRounding.guarantee
#print axioms OptimizeProofs.AssignmentRounding.fitting
#print axioms OptimizeProofs.BranchSteps.budget_erase
#print axioms OptimizeProofs.BranchSteps.step_budget
#print axioms OptimizeProofs.BranchSteps.run_done
#print axioms OptimizeProofs.BranchSteps.update_real
#print axioms OptimizeProofs.BranchSteps.update_good
#print axioms OptimizeProofs.BranchSteps.step_safe
#print axioms OptimizeProofs.BranchSteps.run_safe
#print axioms OptimizeProofs.BranchSteps.converges
#print axioms OptimizeProofs.BranchSteps.depth_converges
#print axioms OptimizeProofs.BranchSteps.sum_erase
#print axioms OptimizeProofs.BranchSteps.update_best
#print axioms OptimizeProofs.BranchSteps.step_count
#print axioms OptimizeProofs.BranchSteps.count_positive
#print axioms OptimizeProofs.BranchSteps.exact_steps
#print axioms OptimizeProofs.BranchSteps.tighter
#print axioms OptimizeProofs.BranchSteps.cut_covers
#print axioms OptimizeProofs.BranchSteps.cut_points
#print axioms OptimizeProofs.BranchSteps.cut_positive
#print axioms OptimizeProofs.BranchSteps.fallback_through
#print axioms OptimizeProofs.BranchSteps.corner_only
#print axioms OptimizeProofs.BranchSteps.rules_valid
#print axioms OptimizeProofs.BranchSteps.integer_converges
#print axioms OptimizeProofs.BranchSteps.points_binary
#print axioms OptimizeProofs.TreeDriver.narrower_points
#print axioms OptimizeProofs.TreeDriver.through
#print axioms OptimizeProofs.TreeDriver.counting_faithful
#print axioms OptimizeProofs.TreeDriver.nodes
#print axioms OptimizeProofs.TreeDriver.counting_same
#print axioms OptimizeProofs.TreeDriver.more_fuel
#print axioms OptimizeProofs.TreeDriver.root_nodes
#print axioms OptimizeProofs.TreeDriver.nothing_lost
#print axioms OptimizeProofs.TreeDriver.closed_empty
#print axioms OptimizeProofs.TreeDriver.closed_none
#print axioms OptimizeProofs.TreeDriver.steer_same
#print axioms OptimizeProofs.TreeDriver.steered_faithful
#print axioms OptimizeProofs.TreeDriver.steered_honest

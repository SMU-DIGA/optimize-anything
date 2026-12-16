#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root/proofs"
python3 - <<'PY'
from pathlib import Path
import re
import subprocess
for path in [Path('OptimizeProofs.lean'), Path('Audit.lean'), *Path('OptimizeProofs').rglob('*.lean')]:
    if re.search(r'\b(sorry|admit|axiom|opaque|unsafe|native_decide)\b', path.read_text()):
        raise SystemExit(f'Unapproved proof escape in {path}')
subprocess.run(['lake', 'build'], check=True)
result = subprocess.run(['lake', 'env', 'lean', '-DautoImplicit=false', 'Audit.lean'],
                        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
print(result.stdout, end='')
result.check_returncode()
expected = {
    'weak_duality', 'optimality_sound', 'farkas_sound', 'integer_split_covers',
    'restricted_optimality', 'tree_sound', 'mip_optimality_sound',
    'mip_infeasibility_sound', 'integer_value_iff',
    'normalize_feasible_iff', 'normalize_mixed_feasible_iff',
    'normalized_objective_value', 'normalize_objective_order',
    'normalize_optimal_iff', 'normalize_mixed_optimal_iff',
    'normalize_infeasible_iff', 'normalize_mixed_infeasible_iff',
    'BoundedSearch.lower_le',
    'BoundedSearch.branch_bound',
    'BoundedSearch.search_spec',
    'BoundedSearch.solve_spec',
    'BoundedSearch.solve_optimal',
    'BoundedSearch.solve_none_iff',
    'FiniteIP.impossible_safe',
    'FiniteIP.solve_optimal',
    'FiniteIP.solve_complete',
    'FiniteIP.solve_none_iff',
    'Inventory.table_correct',
    'Inventory.solve_optimal',
    'Inventory.solve_complete',
    'Inventory.solve_none_iff',
    'Inventory.solve_value_iff',
    'Inventory.root_lower_bound',
    'Inventory.leftmost_intervals',
    'Inventory.solve_monge_bound',
    'Propagation.grid_value',
    'Propagation.narrow_preserves',
    'Propagation.run_preserves',
    'Propagation.run_subset',
    'Propagation.same_feasible_set',
    'Propagation.contradiction_sound',
    'CutPacking.extract_sound',
    'CutPacking.pack_sound',
    'CutPacking.verify_sound',
    'CutPacking.verify_optimal',
    'Anytime.prefix_valid',
    'Anytime.prefix_monotone',
    'Anytime.best_checked_point',
    'Anytime.best_checked_price',
    'Anytime.gap_sound',
    'Anytime.gap_monotone',
    'Anytime.missing_endpoint',
    'Anytime.timeout_stops',
    'Anytime.timeout_optimal_iff',
    'Anytime.prefix_optimal',
    'Anytime.linear_checker_sound',
    'Anytime.linear_prefix_valid',
    'Anytime.linear_optimality_sound',
    'IntegerKernel.rowCheck_sound',
    'IntegerKernel.enumerated',
    'IntegerKernel.free_zero',
    'IntegerKernel.differences_zero',
    'IntegerKernel.pair_zero',
    'IntegerKernel.verify_sound',
    'IntegerKernel.refute_sound',
    'PackingCells.slot_separated',
    'PackingCells.clause_excludes_same_cell',
    'PackingCells.pairwise_distinct',
    'PackingCells.pigeonhole',
    'PackingCells.packing_bound',
    'PackingCells.check_sound',
    'JsonModel.byte_size',
    'Anytime.point_origin',
    'Anytime.price_origin',
    'PackingCells.preprocess_safe',
    'PackingCells.decideInfeasible_sound',
}
seen = set()
for name, axioms in re.findall(r"'OptimizeProofs\.([^']+)' depends on axioms: \[([^\]]*)\]", result.stdout):
    seen.add(name)
    unexpected = set(filter(None, map(str.strip, axioms.split(',')))) - {'propext', 'Classical.choice', 'Quot.sound'}
    if unexpected:
        raise SystemExit(f'Unexpected axioms for {name}: {unexpected}')
seen.update(re.findall(r"'OptimizeProofs\.([^']+)' does not depend on any axioms", result.stdout))
if seen != expected:
    raise SystemExit(f'Theorem audit mismatch: missing {expected - seen}, extra {seen - expected}')
print(f'PASS: {len(seen)} universal theorems audited')
PY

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
result = subprocess.run(['lake', 'env', 'lean', 'Audit.lean'], check=True, text=True, capture_output=True)
print(result.stdout, end='')
expected = {
    'weak_duality', 'optimality_sound', 'farkas_sound', 'integer_split_covers',
    'restricted_optimality', 'tree_sound', 'mip_optimality_sound',
    'mip_infeasibility_sound', 'integer_value_iff',
    'normalize_feasible_iff', 'normalize_mixed_feasible_iff',
    'normalized_objective_value', 'normalize_objective_order',
    'normalize_optimal_iff', 'normalize_mixed_optimal_iff',
    'normalize_infeasible_iff', 'normalize_mixed_infeasible_iff',
}
seen = set()
for name, axioms in re.findall(r"'OptimizeProofs\.([^']+)' depends on axioms: \[([^\]]*)\]", result.stdout):
    seen.add(name)
    unexpected = set(filter(None, map(str.strip, axioms.split(',')))) - {'propext', 'Classical.choice', 'Quot.sound'}
    if unexpected:
        raise SystemExit(f'Unexpected axioms for {name}: {unexpected}')
seen.update(re.findall(r"'OptimizeProofs\.([^']+)' does not depend on any axioms", result.stdout))
if seen != expected:
    raise SystemExit(f'Missing theorem audit: {expected - seen}')
PY

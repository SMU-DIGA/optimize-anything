#!/usr/bin/env python3
"""Optional Lean replay of the archived v37 network cuts, using the cached MPS."""
from gzip import open as read_gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from milp.model import parse

ARCHIVE = ROOT / 'docs/rsi-v38/default'
MODEL = ROOT / 'artifacts/benchmarks/mip/sp150x300d.mps.gz'
PROOFS = ROOT / 'proofs'


def archived():
    with read_gzip(MODEL, 'rb') as stream:
        raw = stream.read()
    digest = sha256(raw).hexdigest()
    with read_gzip(ARCHIVE / 'trials.jsonl.gz', 'rb') as stream:
        trial = next(json.loads(line) for line in stream if b'"name":"sp150x300d"' in line)
    if trial['sha256'] != digest:
        raise ValueError('Cached MPS digest does not match the archived trial')
    stage = trial['stages']['37']
    with read_gzip(ARCHIVE / 'proofs.jsonl.gz', 'rb') as stream:
        bundle = next(json.loads(line) for line in stream
                      if sha256(line.strip()).hexdigest() == stage['witness'])
    cuts = bundle['evidence']['cuts']
    if bundle['sha256'] != digest or cuts['kind'] != 'sharpen' or cuts['rule'] != 'cuts':
        raise ValueError('Unexpected certificate')
    groups = cuts['groups']
    if not groups or any(not group or any(str(int(i)) != i or int(i) < 0 for i in group)
                         for group in groups):
        raise ValueError('Invalid archived cut')
    return parse(raw), groups, int(stage['global_bound'])


def matrix_source(p, groups, expected):
    """Encode small integer tables as strings to avoid large Lean syntax trees."""
    def token(v):
        if v is None:
            return '*'
        if v.denominator != 1:
            raise ValueError('This archive replay expects integral MPS coefficients')
        return str(int(v))

    def vector(values):
        return '"' + ' '.join(token(v) for v in values) + '"'

    data = ';'.join(' '.join(f'{j},{token(v)}' for j, v in row.items())
                    for _, row, _ in p['rows'])
    cuts = ';'.join(' '.join(group) for group in groups)
    return f'''
namespace OptimizeProofs.CutPacking

def numbers (s : String) : Array (Option Rat) :=
  ((s.splitOn " ").map fun v =>
    if v == "*" then none else some (v.toInt! : Rat)).toArray

def matrix : Array (List (Nat × Rat)) :=
  (("{data}".splitOn ";").map fun row =>
    (row.splitOn " ").map fun cell =>
      let pair := cell.splitOn ","
      (pair[0]!.toNat!, (pair[1]!.toInt! : Rat))).toArray

def problem : Problem :=
  let lo := numbers {vector(l for l, _, _ in p['rows'])}
  let hi := numbers {vector(h for _, _, h in p['rows'])}
  let lower := numbers {vector(p['lower'])}
  let upper := numbers {vector(p['upper'])}
  let kinds := numbers {vector(p['integer'])}
  let costs := numbers {vector(p['cost'])}
  {{ cols := {len(p['cost'])}
    rows := {len(p['rows'])}
    coeff := fun i j => (matrix[i]!.lookup j).getD 0
    lo := fun i => lo[i]!
    hi := fun i => hi[i]!
    lower := fun j => lower[j]!
    upper := fun j => upper[j]!
    integral := fun j => kinds[j]! == some 1
    cost := fun j => costs[j]!.get!
    offset := {token(p['offset'])} }}

def archivedCuts : List (List Nat) :=
  ("{cuts}".splitOn ";").map fun row => (row.splitOn " ").map String.toNat!

#guard verify problem archivedCuts == some ({expected} : Rat)
#guard verify problem [archivedCuts.head!, archivedCuts.head!] == none
end OptimizeProofs.CutPacking
'''


def main():
    p, groups, expected = archived()
    source = (PROOFS / 'OptimizeProofs/CutPacking.lean').read_text()
    subprocess.run(['lean', '--stdin'], cwd=PROOFS, check=True, timeout=60,
                   text=True, input=source + matrix_source(p, groups, expected))
    print(f'Lean replayed {len(groups)} cuts with lower bound {expected} and rejected a duplicate.')


if __name__ == '__main__':
    main()

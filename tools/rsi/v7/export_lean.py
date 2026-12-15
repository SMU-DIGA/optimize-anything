"""Export both ends of a nonzero, independently checkable integer optimality gap."""
import argparse
from fractions import Fraction as F

from audit import records, replay_proof, validate
from design import (PUBLIC, ROOT, digest, encode, frozen, inputs, parse, read, require,
                    schedule)

NAME = 'packing-20-3104'
SOURCE = ROOT/'docs/project/IntegerV7.lean'
OUTPUT = PUBLIC/'example.lean'


def witness():
    data = inputs(public=False)
    models = frozen(data)
    journal = PUBLIC/'trials.jsonl.gz'
    archive = PUBLIC/'proofs.jsonl.gz'
    files = read(PUBLIC/'summary.json')['files']
    for f in (journal,archive):
        require(digest(f.read_bytes()) == files[f.name],'Changed archive')
    trials = []
    for slot,record in zip(schedule(models),records(journal),strict=True):
        if slot[0]==NAME and slot[3]=='v7':
            validate(record,slot,models[NAME])
            require(record['claim']=='certified_interval','Expected an open interval')
            trials.append(record)
    key = trials[0]['proof_sha256']
    proof, = (p for p in records(archive) if digest(encode(p))==key)
    raw = data[NAME]
    require(len(trials)==4,'Expected four attempts')
    for r in trials:
        require(r['proof_sha256']==key,'Non-identical proof')
        replay_proof(proof,r,raw,None)
    return parse(raw),proof,trials[0]


def vector(xs):
    return '['+', '.join(str(F(x)) for x in xs)+']'


def render():
    p,proof,r = witness()
    rows, names = p['rows'],p['names']
    n,m = len(names),len(rows)
    require(all(p['integer']) and all(u==3 for u in p['upper']) and all(k=='L' for k,_,_ in rows)
            and all(c.denominator==1 for c in p['cost']), 'Wrong packing structure')
    matrix = ',\n  '.join(vector(a) for _,a,_ in rows)
    return f"""-- Exported by tools/rsi/v7/export_lean.py from {NAME}. Variables and rows in input order.
-- MPS SHA-256 {r['mps_sha256']}
-- Certificate SHA-256 {r['proof_sha256']}
{SOURCE.read_text().rstrip()}

namespace V7Replay
open IntegerV7

def vec (xs : List Rat) : Vec := fun j => xs.getD j 0

def matrix : List (List Rat) := [
  {matrix}]

def model : LP where
  m := {m}
  n := {n}
  A i := vec (matrix.getD i [])
  sense _ := .L
  b := vec {vector(b for _,_,b in rows)}
  c := vec {vector(p['cost'])}
  upper _ := some 3

def integer (_ : Nat) := true
def incumbent := vec {vector(proof['point'])}
def dual := vec {vector(proof['dual'])}
def lo : Rat := {F(r['lower'])}
def hi : Rat := {F(r['objective'])}

/-- The upper end is attainable. Every feasible integer assignment costs at least lo. -/
theorem confirmed :
    Feasible model incumbent ∧ IntegralAt model.n integer incumbent ∧
    dot model.n model.c incumbent = hi ∧
    ∀ x, Feasible model x → IntegralAt model.n integer x → lo ≤ dot model.n model.c x :=
  ⟨by decide +kernel, by decide +kernel, by decide +kernel,
   lattice_sound model integer dual 1 lo (by decide +kernel)⟩

#print axioms V7Replay.confirmed
end V7Replay
"""


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    source = render().encode()
    if args.check:
        require(OUTPUT.read_bytes()==source,'Stale v7 Lean example')
    else:
        OUTPUT.write_bytes(source)

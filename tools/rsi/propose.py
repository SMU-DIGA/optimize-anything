#!/usr/bin/env python3
"""Minimal finite proposer; replace with a trusted agent adapter for code search.

This example proposes a real Dantzig pivot policy, reads previous experiment
feedback, and stops after its one available alternative has been evaluated.
"""
import argparse
import json
from pathlib import Path
import sys

parser = argparse.ArgumentParser()
parser.add_argument('--solver', default=str(Path(__file__).resolve().parents[2] / 'target/release/oa-solver-lab'))
args = parser.parse_args()
context = json.load(sys.stdin)
seen = {row.get('candidate', {}).get('proposal_name') for row in context.get('previous_rounds', [])}
proposal = ({'stop': True} if 'dantzig-pivot-policy' in seen else
            {'name': 'dantzig-pivot-policy', 'command': [str(Path(args.solver).resolve()), '--rule', 'dantzig']})
print(json.dumps(proposal))

"""Trains the small network that picks the splits of cover proofs (`solver-tracks/src/mip/structured/advice.rs`).

python3 -m tools.tracks.learn_branching FOLDER   needs numpy and a program built with `--features learn`:
cargo build --release --manifest-path solver-tracks/Cargo.toml --features learn --target-dir FOLDER/target

At up to 40 nodes of each random model, the program solves both sides of every fractional column to the end and writes
what is gained, next to the facts that the network sees. The network learns to rank the columns by the product of the
two gains. Every fourth model is held out. The runs depend on the clock, so new weights differ a little from the
ones in the repository. The weights never decide whether a proof is right.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import subprocess
import sys

import numpy as np

from tools.tracks.structured_random import cover, mps

FACTS, HIDDEN, MODELS = 14, 16, 96


def collect(folder, k):
    rng = random.Random(f'plan{k}')
    m = rng.choice([150, 200, 300, 400])
    n, density = m*rng.choice([5, 8, 10]), rng.choice([.02, .03, .05, .08])
    model, log = folder/f'{k}.mps', folder/f'{k}.txt'
    raw = mps(*cover(random.Random(f'train{k}'), m, n, density))
    model.write_bytes(raw if isinstance(raw, bytes) else raw.encode())
    log.unlink(missing_ok=True)
    subprocess.run([folder/'target/release/oa-tracks', 'mip', model, '--time', '16', '--seed', '1'], check=True, stdout=subprocess.DEVNULL,
                   env=dict(os.environ, OA_LEARN=str(log), OA_LEARN_EVERY=str(1 + k % 4)))
    blocks = log.read_text().split('\n\n') if log.exists() else []
    nodes = [np.array([line.split() for line in b.splitlines()], float) for b in blocks if b.count('\n')]
    return k, nodes


def worth(gains):
    return np.maximum(gains, 1e-6).prod(1)


def forward(net, facts):
    hidden = np.tanh(facts@net[0][:, :-1].T + net[0][:, -1])
    return hidden, 1/(1 + np.exp(-np.clip(hidden@net[1][:, :-1].T + net[1][:, -1], -30, 30)))


def fit(nodes, seed=0, steps=6000, rate=3e-3, batch=16):
    rng = np.random.default_rng(seed)
    net = [np.c_[rng.normal(0, .5, (HIDDEN, FACTS)), rng.normal(0, .5, HIDDEN)], np.c_[rng.normal(0, .1, (2, HIDDEN)), [-2., -2.]]]
    mean, square = [np.zeros_like(p) for p in net], [np.zeros_like(p) for p in net]
    for t in range(1, steps + 1):
        slope = [1e-5*p*batch for p in net]
        for k in rng.integers(len(nodes), size=batch):
            facts, gains = nodes[k][:, :FACTS], nodes[k][:, FACTS:]
            hidden, guess = forward(net, facts)
            # Ranks the columns of the node like the true gains, and keeps the guesses near them.
            target = np.exp(6*(worth(gains)/worth(gains).max() - 1))
            chance = np.maximum(guess, 1e-9).prod(1)
            error = (chance/chance.sum() - target/target.sum())[:, None]*(1 - guess) + 2*(guess - gains)/len(gains)
            back = (error@net[1][:, :-1])*(1 - hidden*hidden)
            slope[1] += np.c_[error.T@hidden, error.sum(0)]
            slope[0] += np.c_[back.T@facts, back.sum(0)]
        for p, g, m, s in zip(net, slope, mean, square):
            g = g/batch
            m += .1*(g - m)
            s += .001*(g*g - s)
            p -= rate*min(1, 3*(1 - t/(steps + 1)))*(m/(1 - .9**t))/(np.sqrt(s/(1 - .999**t)) + 1e-8)
    return net


def quality(nodes, pick):
    """Mean worth of the picked column as a share of the best one."""
    return np.mean([worth(a[:, FACTS:])[pick(a)]/worth(a[:, FACTS:]).max() for a in nodes])


def main(folder):
    folder = Path(folder).resolve()
    with ThreadPoolExecutor(8) as pool:
        logs = dict(pool.map(lambda k: collect(folder, k), range(MODELS)))
    train = [a for k, nodes in logs.items() if k % 4 for a in nodes]
    held = [a for k, nodes in logs.items() if k % 4 == 0 for a in nodes]
    net = fit(train)
    print(f'{len(train)} nodes to learn from, {len(held)} held out')
    print(f'nearest to one half {quality(held, lambda a: a[:, 1].argmin()):.3f}')
    print(f'network {quality(held, lambda a: forward(net, a[:, :FACTS])[1].prod(1).argmax()):.3f}')
    (folder/'advice.txt').write_text('\n--\n'.join('\n'.join(' '.join(f'{v:.7g}' for v in row) for row in p) for p in net) + '\n')


if __name__ == '__main__':
    main(sys.argv[1])

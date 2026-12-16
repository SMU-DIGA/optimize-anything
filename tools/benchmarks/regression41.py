"""Cold v41 regression runs. Use a new output directory for each panel.

    python3 -S -m tools.benchmarks.regression41 apps20 CLI OUTPUT

The v40 synthetic panel is now development data. Reuse each panel's frozen
schedule. The CLI gets generic MPS paths and no reference or incumbent.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from . import fresh39, gap_cli, gap_witnesses, regression40, transfer40
from .peers import ROOT, digest, encode, require, table

PUBLIC = ROOT/'docs/rsi-v41'
PANELS = {'prior42': 42, 'dev55': 55, 'apps20': 20}
BASELINE = {'regression.csv': '0000d7967cef8ad2c98ae6f6f9b65e761c20a4966008a019d61c654074fa6fc6',
            'transfer.csv': 'cc8d7d71b3dbe388332770510b18103578de8f5717d9af690b62c24872e88db7'}


@lru_cache(maxsize=1)
def synthetic():
    transfer40.frozen()
    return {row['name']: raw for row, raw, _ in transfer40.generate()}


def original(panel, item):
    if panel == 'apps20':
        return fresh39.checked(synthetic()[item['name']], item['sha256'])
    return fresh39.original(regression40.PANELS[panel][1], item)


def plan(panel, binary_sha):
    name = 'transfer.csv' if panel == 'apps20' else 'regression.csv'
    path = transfer40.PUBLIC/name
    fresh39.checked(path.read_bytes(), BASELINE[name])
    models = [m for m in table(path) if m.get('panel', 'apps20') == panel]
    require(len({m['sha256'] for m in models}) == len({m['name'] for m in models})
            == len(models) == PANELS[panel], 'Invalid regression panel')
    protocol = transfer40 if panel == 'apps20' else fresh39
    order = list(protocol.schedule(models))
    require(len(order) == protocol.REPEATS * len(models), 'Invalid trial count')
    spec = dict(binary=binary_sha, baseline=BASELINE[name], schedule=digest(encode(order)),
                collector=digest(Path(__file__).read_bytes()), runner=digest(Path(gap_cli.__file__).read_bytes()),
                repeats=protocol.REPEATS, queues=protocol.QUEUES)
    return models, order, spec


def run(panel, binary, directory):
    binary = binary.resolve()
    mark = digest(binary.read_bytes())
    _, tasks, spec = plan(panel, mark)
    directory.mkdir(parents=True, exist_ok=False)
    (directory/'run.json').write_bytes(encode(spec))
    queues = spec['queues']

    def queue(i):
        with (directory/f'q{i}.jsonl').open('xb') as stream:
            for task in tasks[i::queues]:
                require(task['queue'] == i, 'Invalid queue')
                raw = original(panel, task)
                with TemporaryDirectory() as folder:
                    path = Path(folder).resolve()/'input.mps'
                    path.write_bytes(raw)
                    state, elapsed, proof, info = gap_cli.attempt(binary, path, path.with_suffix('.json'))
                    require(raw == path.read_bytes(), 'Input changed')
                upper, lower = info if proof is not None else (None, None)
                result = dict(status=state, elapsed_s=elapsed, objective=upper, bound=lower,
                              reason=gap_witnesses.rejection(info) if state == 'rejected' else None)
                gap_witnesses.validate(dict(family='mip'), result, proof)
                record = dict(task, panel=panel, binary=mark, result=result, proof=proof,
                              proof_sha256=digest(encode(proof)) if proof is not None else None)
                stream.write(encode(record)+b'\n')
                stream.flush()
                print(panel, i, task['repeat'], task['name'], state, flush=True)

    with ThreadPoolExecutor(max_workers=queues) as pool:
        list(pool.map(queue, range(queues)))
    require(digest(binary.read_bytes()) == mark, 'Binary changed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('panel', choices=PANELS)
    parser.add_argument('binary', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    run(args.panel, args.binary, args.output)

"""Run one frozen default CLI on both previous panels. No model names enter the CLI."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory

from . import development39, fresh39, gap_cli, gap_witnesses, peers
from .peers import ROOT, decode, digest, encode, require

PUBLIC = ROOT / 'docs/rsi-v40'
PREV = ROOT / 'docs/rsi-v39'
PANELS = {'prior42': ('results.csv', fresh39.CACHE, 42),
          'dev55': ('development.csv', development39.PREVIOUS, 55)}
BINARY = '00388d84c50169974e85f2869fa966f44a46f8a7a8339eca3f5daaf8a53027eb'


def models(panel):
    filename, _, n = PANELS[panel]
    data = peers.table(PREV / filename)
    require(len({r['sha256'] for r in data}) == len(data) == n, 'Invalid population')
    return data


def run(panel, binary, directory):
    binary = binary.resolve()
    mark = digest(binary.read_bytes())
    order = list(fresh39.schedule(models(panel)))
    directory.mkdir(parents=True, exist_ok=False)
    spec = dict(binary=mark, schedule=digest(encode(order)), collector=digest(Path(__file__).read_bytes()))
    (directory / 'run.json').write_bytes(encode(spec))

    def queue(i):
        for index in range(i, len(order), 3):
            item = order[index]
            require(item['queue'] == i, 'Invalid schedule')
            raw = fresh39.original(PANELS[panel][1], item)
            with TemporaryDirectory() as tmp:
                path = Path(tmp).resolve() / 'input.mps'
                path.write_bytes(raw)
                state, elapsed, proof, info = gap_cli.attempt(binary, path, path.with_suffix('.json'))
                require(raw == path.read_bytes(), 'Input changed')
            upper, lower = info if proof is not None else (None, None)
            reason = gap_witnesses.rejection(info) if state == 'rejected' else None
            result = dict(status=state, elapsed_s=round(elapsed, 6),
                          objective=upper, bound=lower, reason=reason)
            gap_witnesses.validate(dict(family='mip'), result, proof)
            record = dict(item, result=result, proof=proof, binary=mark)
            (directory / f'{index:03}.gz').write_bytes(gzip.compress(encode(record), mtime=0))
            print(panel, index, state, flush=True)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(queue, range(3)))
    require(digest(binary.read_bytes()) == mark, 'Binary changed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('panel', choices=PANELS)
    parser.add_argument('binary', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    run(args.panel, args.binary, args.output)

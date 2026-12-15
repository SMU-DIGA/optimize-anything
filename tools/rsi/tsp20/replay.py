"""Check the v20 and v21 archives or replay all TSP evidence on the official inputs."""
import argparse
import csv
import gzip
import io
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsp20.panel import (CACHE, HASHES, HERE, PUBLIC, ROOT, URL, catalog, digest, encode,
                         models, originals, parse, references, require)
from tsp20.verify import check

REPEATS, WALL = 3, 10
STAGES = ('base', 'v20', 'v21')
SPLITS = ('regression', 'related', 'held_out')
FILES = ('run.json','trials.jsonl.gz','proofs.jsonl.gz')
SIZES = ((15,50), (51,100), (101,150))


def schedule(panel):
    """Reconstruct the order independently from the recorded protocol."""
    tasks = [dict(name=n, repeat=r) for n in panel for r in range(REPEATS)]
    return sorted(tasks, key=lambda t:(t['repeat'], digest(encode([t['repeat'], t['name']]))))


def check_metadata(meta, steps):
    # Never load the proposal algorithms or the runner to verify the archive.
    protocol = (PUBLIC/'protocol.json').read_bytes()
    rules = json.loads(protocol)
    feedback = (PUBLIC/'feedback.json').read_bytes()
    require(meta['protocol'] == digest(protocol) ==
            '12b477786f0fa8f4acbe58a6383ee133abe65c85e26f7a3157b3c8944a6f0929'
            and meta['highspy'] == '1.10.0' and meta['schedule'] == digest(encode(steps))
            and rules['limits'] == dict(threads=1, seconds=WALL, repeats=REPEATS)
            and rules['source_sha256'] == HASHES and rules['upstream'] == URL
            and rules['feedback_sha256'] == digest(feedback)
            and rules['instances_sha256'] == digest((PUBLIC/'instances.csv').read_bytes())
            and json.loads(feedback)['prior_track_sha256'] == digest((ROOT/'docs/rsi-tracks/results.csv').read_bytes()),
            'Changed protocol, schedule, data or feedback')
    baseline = HERE.parent/'track_combinatorial.py'
    files = [baseline, *(HERE/(f+'.py') for f in ('panel','worker','paired','verify','search20','search21'))]
    require(meta['source'] == {str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in files}
            and rules['baseline_source'] == digest(baseline.read_bytes()), 'Changed sources')


def read_proofs(path):
    proofs = {}
    with gzip.open(path, 'rb') as stream:
        for line in stream:
            record = json.loads(line)
            key = digest(encode(record))
            require(key not in proofs and set(record) == {'model','stage','witness'}
                    and encode(record)+b'\n' == line, 'Invalid proof archive')
            proofs[key] = record
    return proofs


def check_trial(row, spec, proofs, used, matrix):
    wall = row['wall_s']
    require(type(wall) is float and isfinite(wall) and wall > 0, 'Invalid wall time')
    if row['status'] != 'ok':
        require(row['status'] in ('timeout','error') and set(row) == {'status','wall_s'},
                'Invalid failed trial')
        return {v:dict(cost=None, lower=None, seconds=wall, proof_sha256=None) for v in STAGES}
    require(set(row) == {'input_sha256','matrix_sha256','wall_s','status','stages'}
            and all(row[k] == spec[k] for k in ('matrix_sha256','input_sha256'))
            and row['stages'].keys() == set(STAGES) and wall <= WALL, 'Wrong input or stages')
    when, prior = 0, None
    for stage in STAGES:
        item = row['stages'][stage]
        require(set(item) == {'cost','lower','seconds','proof_sha256'}, 'Unexpected claim')
        seconds = item['seconds']
        require(type(seconds) is float and 0 < seconds <= wall and seconds >= when, 'Invalid timing')
        when = seconds
        pair = item['cost'], item['lower']
        require(all(type(x) is int for x in pair) and 0 < pair[1] <= pair[0], 'Invalid endpoints')
        key = item['proof_sha256']
        require(key in proofs and proofs[key]['model'] == spec['matrix_sha256']
                and proofs[key]['stage'] == stage, 'Wrong model or stage for evidence')
        used.add(key)
        if matrix is not None:
            require(check(matrix, stage, proofs[key]['witness'], prior) == pair, 'Unverified endpoint')
        prior = pair
    return row['stages']


def load(directory, panel, matrices):
    meta = json.loads((directory/'run.json').read_bytes())
    steps = schedule(panel)
    check_metadata(meta, steps)
    proofs, used = read_proofs(directory/'proofs.jsonl.gz'), set()
    trials = {name:[] for name in panel}
    with gzip.open(directory/'trials.jsonl.gz', 'rb') as stream:
        for line, step in zip(stream, steps, strict=True):
            row = json.loads(line)
            require(encode(row)+b'\n' == line and row.pop('repeat') == step['repeat']
                    and row.pop('name') == step['name'], 'Unexpected trial order')
            name = step['name']
            stages = check_trial(row, panel[name], proofs, used, matrices.get(name))
            trials[name].append(stages)
    require(used == proofs.keys(), 'Unused proof')
    return trials


def decision(panel, trials, old, new, history):
    lost, failures = [], []
    all_wins = {k:[] for k in ('gains','tour_gains','bound_gains','new_proofs')}
    for name, runs in trials.items():
        require(len(runs) == REPEATS, 'Incomplete repetitions')
        if any(r[new]['cost'] is None for r in runs):
            failures.append([name, 'worker'])
            continue
        if any(len({(r[v]['cost'], r[v]['lower']) for r in runs}) != 1 for v in (old,new)):
            failures.append([name, 'unstable'])
        shorter, stronger, closed = [], [], []
        for i, r in enumerate(runs):
            a, b = r[old], r[new]
            if a['cost'] < b['cost'] or a['lower'] > b['lower']:
                lost.append([name, i, 'paired'])
            if name in history:
                prior = history[name]
                if prior['cost'] < b['cost'] or prior['lower'] > b['lower']:
                    lost.append([name, i, 'archived'])
            shorter.append(b['cost'] < a['cost'])
            stronger.append(b['lower'] > a['lower'])
            closed.append(a['cost'] > a['lower'] and b['cost'] == b['lower'])
        for key, win in [('gains', all(shorter) or all(stronger)), ('tour_gains', all(shorter)),
                         ('bound_gains', all(stronger)), ('new_proofs', all(closed))]:
            if win:
                all_wins[key].append(name)
    held = {key:[n for n in names if panel[n]['split']=='held_out'] for key,names in all_wins.items()}
    passed = (len(held['gains']) >= 4 and held['tour_gains'] and held['bound_gains']
              if new == 'v20' else held['new_proofs'])
    return dict(**held, all=all_wins, lost_endpoints=lost, failures=failures,
                passed=bool(passed and not lost and not failures))


def summary_row(spec, runs, engine, ref):
    records = [r[engine] for r in runs]
    endpoints = {(s['cost'], s['lower']) for s in records}
    ok = all(s['cost'] is not None for s in records)
    cost = max(s['cost'] for s in records) if ok else None
    lower = min(s['lower'] for s in records) if ok else None
    require(type(ref) is int and ref > 0 and all(s['cost'] is None or
            s['lower'] <= ref <= s['cost'] for s in records), 'Contradicts published optimum')

    def target(test):
        times = [next((r[v]['seconds'] for v in STAGES[:STAGES.index(engine)+1]
                       if r[v]['cost'] is not None and test(r[v]['cost'],r[v]['lower'])), None) for r in runs]
        return None if None in times else round(1000*median(times),3)

    return dict(name=spec['name'], series=spec['series'], split=spec['split'], cities=spec['cities'],
                engine=engine, reference=ref, cost=cost, lower=lower, feasible=int(ok),
                matched=int(cost == ref), optimal=int(ok and cost == lower),
                within_1pct=int(ok and 100*(cost-ref) <= ref),
                certified_1pct=int(ok and 100*(cost-lower) <= cost),
                stable=int(ok and len(endpoints)==1),
                same_witness=int(ok and len({s['proof_sha256'] for s in records})==1),
                error_pct=round(100*(cost-ref)/ref,8) if ok else None,
                gap_pct=round(100*(cost-lower)/cost,8) if ok else None,
                median_ms=round(1000*median(s['seconds'] for s in records),3),
                first_ms=target(lambda u,l:True), target_ms=target(lambda u,l:100*(u-l) <= u),
                proof_ms=target(lambda u,l:u==l))


def describe(rows):
    counts = {k:sum(r[k] for r in rows) for k in
              ('feasible','matched','optimal','within_1pct','certified_1pct','stable','same_witness')}

    def middle(key):
        vals = [r[key] for r in rows]
        return None if None in vals else round(median(vals),6)

    return dict(n=len(rows), **counts, median_ms=middle('median_ms'),
                median_error_pct=middle('error_pct'), median_gap_pct=middle('gap_pct'))


def aggregate(panel, trials, refs):
    rows = [summary_row(spec, trials[name], v, refs[name]) for name,spec in panel.items() for v in STAGES]
    history = json.loads((PUBLIC/'feedback.json').read_bytes())['regression']
    for row in rows:
        if row['engine'] == 'base' and row['name'] in history and row['feasible']:
            require(all(row[k] == x for k,x in history[row['name']].items()), 'Baseline differs from archive')

    def group(arr):
        return {v:describe([r for r in arr if r['engine'] == v]) for v in STAGES}

    summary = dict(total=group(rows), attempts=sum(map(len,trials.values())),
                   by_split={s:group([r for r in rows if r['split']==s]) for s in SPLITS},
                   by_size={f'{a}-{b}':group([r for r in rows if a<=r['cities']<=b]) for a,b in SIZES})
    for a,b in zip(STAGES,STAGES[1:]):
        summary[b] = decision(panel, trials, a, b, history)
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return summary, output.getvalue().encode()


def replay(directory, cache, full, write, crosscheck):
    require(full or not (write or crosscheck), '--write and --crosscheck require --full')
    panel = models()
    matrices = {}
    if full:
        raw = originals(cache)
        require(catalog(raw) == (PUBLIC/'instances.csv').read_bytes(), 'Wrong inputs')
        matrices = {name:parse(blob)[2] for name,blob in raw.items()}
        refs = references(cache)
        if crosscheck:
            from tsp20.cross import crosscheck as verify_inputs
            print('Independent input checks. Published tours:', verify_inputs(cache, matrices, refs))
    else:
        with (directory/'results.csv').open() as stream:
            refs = {r['name']:int(r['reference']) for r in csv.DictReader(stream)}
    trials = load(directory, panel, matrices)
    summary, results = aggregate(panel, trials, refs)
    summary['archive'] = {file:digest((directory/file).read_bytes()) for file in FILES}
    for name, blob in [('results.csv',results),
                       ('summary.json',(json.dumps(summary, indent=2, sort_keys=True)+'\n').encode())]:
        if write:
            (directory/name).write_bytes(blob)
        else:
            require((directory/name).read_bytes()==blob, 'Changed '+name)
    print(summary['attempts'], 'processes.', {v:summary[v]['passed'] for v in STAGES[1:]})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=PUBLIC)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--full', action='store_true', help='Verify all certificates on original inputs')
    parser.add_argument('--crosscheck', action='store_true', help='Independently check matrices and official tours')
    parser.add_argument('--write', action='store_true')
    replay(**vars(parser.parse_args()))

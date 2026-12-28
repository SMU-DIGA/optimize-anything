"""Does an agent improve a solver more when it sees the earlier rounds? A controlled experiment on knapsacks.

    python3 -m tools.tracks.control register HOME        # development inputs, start version, registration
    python3 -m tools.tracks.control run HOME             # all agent sessions, then the final versions
    python3 -m tools.tracks.control test HOME            # new inputs from public randomness, all final versions
    python3 -m tools.tracks.control report HOME

Two arms get the same model, prompt, time per session, tools, checks and number of sessions.

- `with`: each session starts from the best version of its chain so far and can read the source, the report and
  the development results of all earlier rounds of the chain.
- `without`: each session starts from the original version and learns nothing of the other sessions.

In both arms the final version of a repeat is the one with the best development score, the original included.
A session works in a folder of its own, can change one file and can run one check script. The final versions
are fixed before the seed of the test inputs exists. All sessions are kept, failed ones too.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
from fractions import Fraction as F
import hashlib
import json
from math import comb
import multiprocessing
import os
from pathlib import Path
import random
import re
import shutil
import signal
from statistics import fmean
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/'solver-tracks'
FILE = 'src/mip/structured/mkp.rs'
CHAIN, GENESIS, PERIOD = '52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971', 1692803367, 3
SET = dict(model='claude-opus-5-6', effort='high', session_seconds=600, repeats=3, rounds=4, parallel_sessions=3,
           run_seconds=10, late_seconds=3, sizes=[250, 500], rows=[5, 10, 30], tightness=[0.25, 0.5, 0.75],
           dev_seed='control-dev-1', dev_per_class=2, dev_run_seed=1, quick=8, test_per_class=5, test_run_seeds=[1, 2],
           externals=['base:highs', 'base:scip'])
RULE = ('Score of a version: mean over the inputs of 100*(R - v)/R, v the checked profit, R the best checked profit known for the input. '
        'A run without a plan, or that is not over 3 s after its limit, counts as v = 0. '
        'Main question: the arm `with` is better if each of its three final versions has a lower mean on the test than each of the three '
        'of `without` (chance 1/20 if the arms are equal). It is worse if the reverse holds. Otherwise the result is open. '
        'Second question: a final version is better than the original if it has more profit on more test inputs (both seeds added) with a two-sided '
        'exact sign test below 0.01, ties left out, and a lower mean. A session that ends by an error of the service is repeated, at most twice.')
BANNED = re.compile(r'std\s*::\s*(fs|process|net|env|os|path|io|thread)\b|\bunsafe\b|\binclude(_str|_bytes)?\s*!|\bextern\b|\basm!|\benv!|std\s*::\s*\{')
PROMPT = '''You improve the search of a solver for the multidimensional knapsack problem, max p'x, Wx <= b, x binary.

Goal: more profit within {run_seconds} seconds on one thread, on inputs that you have not seen. The inputs are random: weights uniform on
1..1000, capacity = tightness (0.25, 0.5 or 0.75) times the sum of the row, profits correlated with the weights, 5 to 30 rows, 250 or 500
items. The score is the mean gap in percent to the best known profit, lower is better.

- You may change only `{file}`. Everything else here is for reading. `results.txt` has the development results of the version you start from.
- `./check.sh` builds your version and runs it on {quick} development inputs. It takes about 75 seconds and is the only command that you can run.
- You have {minutes} minutes of wall time in total, including the checks. The session is stopped then. The last version that passed
  `./check.sh` counts if the file at the end does not build. So check early, and keep the file working.
- Keep the interface of the file, its exact handling of the input, the row prices for the bound and the time limit. The result has to depend
  only on the input, the seed and the time. Files, processes, threads, environment, network, `unsafe` and grouped imports from `std` are refused.
- Do not tune to single inputs. Other random inputs of the same kind decide.
{history}
Prefer one well-founded change of the algorithm over many small ones. Finish with a short report: what you changed, why it should help on other
inputs, what you measured, and what did not work.'''
HISTORY = '''- This is round {round} of {rounds}. `history/` has every earlier round: the source, the report of its author and the development results.
  You start from the best version so far. Build on what worked, and do not repeat what failed.
'''
FIRST = '- This is round 1 of {rounds}. Later rounds will read your source, your report and your results.\n'
LOCK = threading.Lock()
SPAWN = multiprocessing.get_context('spawn')  # A fork of a program with threads can hang.


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def generate(m, n, tightness, rng):
    """The recipe of Chu and Beasley (1998), as MPS text."""
    weight = [[rng.randint(1, 1000) for _ in range(n)] for _ in range(m)]
    capacity = [int(tightness*sum(row)) for row in weight]
    profit = [int(sum(row[j] for row in weight)/m + 500*rng.random()) for j in range(n)]
    lines = ['NAME          INPUT', 'ROWS', ' N  COST', *(f' L  R{i}' for i in range(m)), 'COLUMNS',
             "    M0        'MARKER'                 'INTORG'"]
    for j in range(n):
        lines.append(f'    X{j:<8} COST      {-profit[j]:>12}')
        lines += [f'    X{j:<8} R{i:<8} {weight[i][j]:>12}' for i in range(m)]
    lines += ["    M1        'MARKER'                 'INTEND'", 'RHS', *(f'    RHS       R{i:<8} {capacity[i]:>12}' for i in range(m)),
              'BOUNDS', *(f' BV BND       X{j}' for j in range(n)), 'ENDATA']
    return '\n'.join(lines) + '\n'


def inputs(folder, seed, each):
    rng, out = random.Random(seed), []
    folder.mkdir(parents=True, exist_ok=True)
    for k in range(each):
        for m in SET['rows']:
            for n in SET['sizes']:
                for a in SET['tightness']:
                    path = folder/f'm{m}-n{n}-t{int(100*a)}-{k}.mps'
                    text = generate(m, n, a, rng)
                    if path.exists() and path.read_text() != text:
                        raise SystemExit(f'{path} differs from its seed')
                    path.write_text(text)
                    out.append(path)
    return out


def solve(command, path, cwd=None):
    """Checked profit of one run, 0 if there is none."""
    from tools.tracks.check import mip
    start = time.monotonic()
    single = {k: '1' for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'RAYON_NUM_THREADS')}
    limit = float(command[command.index('--time') + 1])
    row = dict(input=path.stem, profit=0, bound=None, note='')
    try:
        # The baselines need a few seconds to load Python, so only the solver under test is held to its limit.
        done = subprocess.run(command, capture_output=True, cwd=cwd, env=os.environ | single,
                              timeout=limit + (10 if cwd else SET['late_seconds']))
        if done.returncode:
            return row | dict(note=done.stderr.decode('utf-8', 'replace')[-200:], seconds=time.monotonic() - start)
        row['seconds'] = time.monotonic() - start
        verdict = mip.check(path.read_bytes(), json.loads(done.stdout))
        if verdict.get('objective') is not None:
            row['profit'] = -int(F(verdict['objective']))
        if verdict.get('bound') is not None:
            row['bound'] = float(-F(verdict['bound']))
    except subprocess.TimeoutExpired:
        row |= dict(note='too late', seconds=time.monotonic() - start)
    except Exception as e:  # A plan that cannot be checked is no plan.
        row |= dict(note=f'{type(e).__name__}: {e}'[:200])
    return row


def native(binary, path, seconds, seed):
    return [str(binary), 'mip', str(path), '--time', str(seconds), '--seed', str(seed)]


def score(rows, best):
    return fmean(100*(best[r['input']] - r['profit'])/best[r['input']] for r in rows)


def table(rows, best):
    lines = [f'mean gap {score(rows, best):.5f} % over {len(rows)} inputs', f'{"input":18}{"profit":>9}{"best known":>12}{"gap %":>10}{"LP bound":>12}']
    for r in rows:
        b = best[r['input']]
        bound = 'none' if r['bound'] is None else f'{r["bound"]:.1f}'
        lines.append(f'{r["input"]:18}{r["profit"]:9}{b:12}{100*(b - r["profit"])/b:10.4f}{bound:>12} {r["note"][:60]}')
    return '\n'.join(lines) + '\n'


def build(folder, target, jobs=2):
    """Error text, empty if the version is admissible and builds."""
    text = (folder/FILE).read_text()
    if found := BANNED.search(text):
        return f'Not allowed in {FILE}: {found.group(0)}'
    done = subprocess.run(['cargo', 'build', '--release', '--offline', '--locked', '--no-default-features', '--features', 'mip', '--bin',
                           'oa-tracks', '-j', str(jobs)], cwd=folder, capture_output=True, text=True, env=os.environ | {'CARGO_TARGET_DIR': str(target)})
    return '' if done.returncode == 0 else done.stderr[-6000:]


def plain(source, folder):
    """A copy of the crate without its documents, whose results belong to other tracks."""
    folder.mkdir(parents=True)
    for name in ('Cargo.toml', 'Cargo.lock'):
        shutil.copyfile(source/name, folder/name)
    for name in ('src', 'examples'):
        shutil.copytree(source/name, folder/name)


def register(args):
    home = args.home
    if (home/'registration.json').exists():
        raise SystemExit('Already registered')
    home.mkdir(parents=True, exist_ok=True)
    plain(SOURCE, home/'original/source')
    if error := build(home/'original/source', home/'original/target', 6):
        raise SystemExit(error)
    shutil.copy2(home/'original/target/release/oa-tracks', home/'original/oa-tracks')
    paths = inputs(home/'dev', SET['dev_seed'], SET['dev_per_class'])
    with ProcessPoolExecutor(8, SPAWN) as pool:
        jobs = [pool.submit(solve, native(home/'original/oa-tracks', p, s, k), p) for s, k in ((SET['run_seconds'], SET['dev_run_seed']), (60, 2)) for p in paths]
        rows = [j.result() for j in jobs]
    first, long = rows[:len(paths)], rows[len(paths):]
    best = {a['input']: max(a['profit'], b['profit']) for a, b in zip(first, long)}
    (home/'dev-best.json').write_text(json.dumps(best, indent=1) + '\n')
    (home/'original/dev.json').write_text(json.dumps(first, indent=1) + '\n')
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    data = dict(time=now(), source_commit=commit, settings=SET, rule=RULE, prompt=PROMPT, history=HISTORY, first=FIRST,
                program=digest(__file__), checker=digest(ROOT/'tools/tracks/check/mip.py'), original=digest(SOURCE/FILE),
                original_binary=digest(home/'original/oa-tracks'), dev_best=digest(home/'dev-best.json'),
                claude=subprocess.run(['claude', '--version'], capture_output=True, text=True).stdout.strip(),
                beacon=dict(chain=CHAIN, rule='The first drand round at least 60 s after finals.json was written. finals.json has the hashes of all final versions.'))
    (home/'registration.json').write_text(json.dumps(data, indent=1) + '\n')
    print(f'development gap of the original {score(first, best):.5f} %')


def check(args):
    """The script of a session. The folder beside the workspace is out of reach for the agent."""
    work = Path.cwd()
    desk = work.parent
    home = desk.parents[1]
    left = SET['session_seconds'] - (time.time() - float((desk/'begun').read_text()))
    if error := build(work, desk/'target'):
        print('The build failed.\n' + error + f'\n{left:.0f} s were left at the start of this check.')
        return 1
    best = json.loads((home/'dev-best.json').read_text())
    paths = sorted((home/'dev').glob('*.mps'))
    # The larger classes, where runs differ, spread over the rows.
    paths = [p for p in paths if '-n500-' in p.stem or '-n250-t50' in p.stem][::max(1, 24//SET['quick'])][:SET['quick']]
    with ProcessPoolExecutor(2, SPAWN) as pool:
        rows = list(pool.map(solve, [native(desk/'target/release/oa-tracks', p, SET['run_seconds'], SET['dev_run_seed']) for p in paths], paths))
    start = {r['input']: r for r in json.loads((desk/'start.json').read_text())}
    print('Your version:\n' + table(rows, best) + 'The version you started from, on the same inputs:\n' + table([start[r['input']] for r in rows], best))
    if all(r['profit'] for r in rows):
        shutil.copyfile(work/FILE, desk/'passed.rs')
    with (desk/'checks.jsonl').open('a') as f:
        f.write(json.dumps(dict(time=now(), left=left, version=digest(work/FILE), rows=rows)) + '\n')
    print(f'About {SET["session_seconds"] - (time.time() - float((desk/"begun").read_text())):.0f} s of the session are left.')
    return 0


def session(home, arm, repeat, number, start, chain):
    """One agent session and the development score of its version."""
    label = f'{arm}-{repeat}-{number}'
    # The name of the folder says nothing about the arm.
    desk = home/'desks'/hashlib.sha256(label.encode()).hexdigest()[:8]
    if (desk/'result.json').exists():
        return json.loads((desk/'result.json').read_text())
    for attempt in range(3):
        if desk.exists():
            desk.rename(desk.with_name(f'{desk.name}-stopped-{int(time.time())}'))
        work = desk/'work'
        plain(home/'original/source', work)
        shutil.copyfile(start['file'], work/FILE)
        best = json.loads((home/'dev-best.json').read_text())
        (work/'results.txt').write_text(table(start['rows'], best))
        (desk/'start.json').write_text(json.dumps(start['rows']))
        text = ''
        if arm == 'with':
            text = (HISTORY if chain else FIRST).format(round=number, rounds=SET['rounds'])
            for old in chain:
                place = work/'history'/f'round-{old["round"]}'
                place.mkdir(parents=True)
                shutil.copyfile(old['file'], place/'mkp.rs')
                note = '' if old['ok'] else 'This round has no valid version. The source is the one it started from.\n'
                (place/'results.txt').write_text(note + (table(old['rows'], best)))
                (place/'report.md').write_text(old['report'] + '\n')
        prompt = PROMPT.format(run_seconds=SET['run_seconds'], file=FILE, quick=SET['quick'], minutes=SET['session_seconds']//60, history=text)
        (desk/'prompt.txt').write_text(prompt)
        script = work/'check.sh'
        script.write_text(f'#!/bin/sh\nPYTHONPATH={ROOT} exec python3 {Path(__file__).resolve()} check\n')
        script.chmod(0o755)
        (desk/'begun').write_text(str(time.time()))
        env = {k: v for k, v in os.environ.items() if k == 'CLAUDE_CONFIG_DIR' or not k.startswith(('GIT_', 'CLAUDE'))} | {
            'GIT_CEILING_DIRECTORIES': str(desk), 'BASH_DEFAULT_TIMEOUT_MS': '300000', 'BASH_MAX_TIMEOUT_MS': '300000'}
        command = ['claude', '-p', '--model', SET['model'], '--effort', SET['effort'], '--safe-mode', '--strict-mcp-config', '--no-session-persistence',
                   '--permission-mode', 'default', '--permission-prompts', 'none', '--tools', 'Read,Edit,Write,Grep,Glob,Bash',
                   '--allowedTools', f'Edit(/{FILE})', f'Write(/{FILE})', 'Bash(./check.sh)', '--output-format', 'stream-json', '--verbose']
        began = time.monotonic()
        with (desk/'session.jsonl').open('wb') as out, (desk/'session.err').open('wb') as err:
            child = subprocess.Popen(command, cwd=work, env=env, stdin=subprocess.PIPE, stdout=out, stderr=err, start_new_session=True)
            child.stdin.write(prompt.encode())
            child.stdin.close()
            cut = False
            try:
                code = child.wait(SET['session_seconds'])
            except subprocess.TimeoutExpired:
                cut, code = True, None
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(10)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
        used = time.monotonic() - began
        events = []
        for line in (desk/'session.jsonl').read_text(errors='replace').splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass  # The last line of a stopped session can be cut.
        end = next((e for e in events if e.get('type') == 'result'), {})
        if cut or (code == 0 and not end.get('is_error')):
            break
        with LOCK, (home/'log.jsonl').open('a') as f:
            f.write(json.dumps(dict(time=now(), session=label, attempt=attempt, service_error=str(end.get('result'))[:300], code=code)) + '\n')
        time.sleep(60)
    else:
        raise RuntimeError(f'{label}: the service failed three times')
    texts = [b['text'] for e in events if e.get('type') == 'assistant' for b in e['message']['content'] if b.get('type') == 'text' and b['text'].strip()]
    report = end.get('result') or ('The session was stopped at its time limit. Its last words:\n' + '\n'.join(texts[-2:]))
    # A session can end with a file that does not build. Then its last checked version counts.
    ok, kept = False, 'none'
    for kept, version in (('last file', work/FILE), ('last checked', desk/'passed.rs')):
        if version.exists() and digest(version) != digest(start['file']):
            shutil.copyfile(version, desk/'final.rs')
            shutil.copyfile(desk/'final.rs', work/FILE)
            if not build(work, desk/'target'):
                ok = True
                break
    rows = start['rows']
    file = str(start['file'])
    if ok:
        file = str(desk/'final.rs')
        shutil.copy2(desk/'target/release/oa-tracks', desk/'oa-tracks')
        paths = sorted((home/'dev').glob('*.mps'))
        with ProcessPoolExecutor(2, SPAWN) as pool:
            rows = list(pool.map(solve, [native(desk/'oa-tracks', p, SET['run_seconds'], SET['dev_run_seed']) for p in paths], paths))
    usage = end.get('modelUsage') or {}
    result = dict(arm=arm, repeat=repeat, round=number, desk=desk.name, ok=ok, kept=kept if ok else 'none', cut=cut, seconds=round(used, 1),
                  score=score(rows, best), start_score=score(start['rows'], best), rows=rows, file=file, sha256=digest(file), report=report,
                  binary=str(desk/'oa-tracks') if ok else start['binary'], usage=usage, cost=end.get('total_cost_usd'),
                  checks=len((desk/'checks.jsonl').read_text().splitlines()) if (desk/'checks.jsonl').exists() else 0, time=now())
    shutil.rmtree(desk/'target', ignore_errors=True)
    (desk/'result.json').write_text(json.dumps(result, indent=1) + '\n')
    with LOCK, (home/'log.jsonl').open('a') as f:
        f.write(json.dumps({k: result[k] for k in ('time', 'arm', 'repeat', 'round', 'ok', 'kept', 'cut', 'seconds', 'checks', 'score', 'start_score', 'cost')}) + '\n')
    return result


def registered(home):
    data = json.loads((home/'registration.json').read_text())
    if (data['program'], data['checker'], data['original_binary'], data['dev_best']) != (
            digest(__file__), digest(ROOT/'tools/tracks/check/mip.py'), digest(home/'original/oa-tracks'), digest(home/'dev-best.json')):
        raise SystemExit('Not the registered state')
    return data


def run(args):
    home = args.home
    registered(home)
    if (home/'finals.json').exists():
        raise SystemExit('The final versions are fixed')
    first = json.loads((home/'original/dev.json').read_text())
    best = json.loads((home/'dev-best.json').read_text())
    original = dict(file=str(home/'original/source'/FILE), rows=first, score=score(first, best), binary=str(home/'original/oa-tracks'))

    def lane(repeat):
        chain, alone = [], []
        for number in range(1, SET['rounds'] + 1):
            # The arms take turns, so that the load of the shared host falls on both.
            for arm in ('with', 'without') if (repeat + number) % 2 else ('without', 'with'):
                if arm == 'with':
                    start = min([original, *(c for c in chain if c['ok'])], key=lambda v: v['score'])
                    chain.append(session(home, arm, repeat, number, start, chain))
                else:
                    alone.append(session(home, arm, repeat, number, original, []))
        return [(arm, repeat, min([original, *(v for v in all_ if v['ok'])], key=lambda v: v['score'])) for arm, all_ in (('with', chain), ('without', alone))]

    with ThreadPoolExecutor(SET['parallel_sessions']) as pool:
        finals = [v for lane_ in pool.map(lane, range(1, SET['repeats'] + 1)) for v in lane_]
    versions = {'original': dict(binary=original['binary'], score=original['score'])}
    versions |= {f'{arm}-{k}': dict(binary=v['binary'], score=v['score'], round=v.get('round', 0)) for arm, k, v in finals}
    for v in versions.values():
        v['sha256'] = digest(v['binary'])
    (home/'finals.json').write_text(json.dumps(dict(time=now(), versions=versions), indent=1) + '\n')
    print(json.dumps(versions, indent=1))


def test(args):
    home = args.home
    registered(home)
    finals = json.loads((home/'finals.json').read_text())
    if any(digest(v['binary']) != v['sha256'] for v in finals['versions'].values()):
        raise SystemExit('A final version has changed')
    due = datetime.fromisoformat(finals['time']).timestamp() + 60
    number = int((due - GENESIS)//PERIOD) + 2
    time.sleep(max(0.0, GENESIS + (number - 1)*PERIOD + 10 - time.time()))
    with urllib.request.urlopen(f'https://api.drand.sh/{CHAIN}/public/{number}', timeout=30) as answer:
        beacon = json.load(answer)
    if beacon['round'] != number:
        raise SystemExit('Not the round of the rule')
    (home/'beacon.json').write_text(json.dumps(beacon) + '\n')
    paths = inputs(home/'test', beacon['randomness'], SET['test_per_class'])
    out = home/'test.jsonl'
    seen = {(r['version'], r['input'], r['seed']) for r in map(json.loads, out.read_text().splitlines())} if out.exists() else set()
    jobs = []
    # All versions on one input come after each other, in turn order, under about the same load.
    for k, p in enumerate(paths):
        for seed in SET['test_run_seeds']:
            names = list(finals['versions'])
            random.Random(f'{k}/{seed}').shuffle(names)
            jobs += [(name, p, seed, native(finals['versions'][name]['binary'], p, SET['run_seconds'], seed), None) for name in names]
            if seed == SET['test_run_seeds'][0]:
                jobs += [(e, p, seed, [str(args.tracks/'artifacts/tracks/env/bin/python'), '-m', 'tools.tracks.baselines.mip', e.split(':')[1], str(p.resolve()),
                                       '--time', str(SET['run_seconds']), '--seed', str(seed)], args.tracks) for e in SET['externals']]
    jobs = [j for j in jobs if (j[0], j[1].stem, j[2]) not in seen]
    with ProcessPoolExecutor(8, SPAWN) as pool, out.open('a') as f:
        for (name, _, seed, _, _), row in zip(jobs, pool.map(solve, [j[3] for j in jobs], [j[1] for j in jobs], [j[4] for j in jobs])):
            f.write(json.dumps(dict(version=name, seed=seed) | row) + '\n')
            f.flush()


def sign(better, worse):
    n, k = better + worse, min(better, worse)
    return 1.0 if n == 0 else min(1.0, 2*sum(comb(n, i) for i in range(k + 1))/2**n)


def report(args):
    home = args.home
    log = [json.loads(l) for l in (home/'log.jsonl').read_text().splitlines()]
    print('Sessions, development score before and after:')
    for r in sorted((r for r in log if 'arm' in r), key=lambda r: (r['arm'], r['repeat'], r['round'])):
        print(f"  {r['arm']:8}{r['repeat']}-{r['round']}  {r['start_score']:.5f} -> {r['score']:.5f} %  valid {r['ok']}  checks {r['checks']}  {r['seconds']:.0f} s")
    rows = [json.loads(l) for l in (home/'test.jsonl').read_text().splitlines()]
    best = {}
    for r in rows:
        best[r['input']] = max(best.get(r['input'], 0), r['profit'])
    finals = json.loads((home/'finals.json').read_text())['versions']
    total = {}
    for r in rows:
        total.setdefault(r['version'], {}).setdefault(r['input'], {})[r['seed']] = r['profit']
    mean = {v: score([r for r in rows if r['version'] == v], best) for v in total}
    print(f'\nTest, {len(best)} new inputs. Mean gap to the best profit of all runs, inputs better/worse than the original:')
    for v in [*finals, *SET['externals']]:
        seeds = SET['test_run_seeds'] if v in finals else SET['test_run_seeds'][:1]
        pairs = [(sum(total[v][i][s] for s in seeds), sum(total['original'][i][s] for s in seeds)) for i in best]
        up, down = sum(a > b for a, b in pairs), sum(a < b for a, b in pairs)
        missing = sum(not p for i in best for p in total[v][i].values())
        print(f"  {v:12} test {mean[v]:.5f} %  dev {finals[v]['score']:.5f} %  round {finals[v].get('round', '-')}  {up}/{down}  p {sign(up, down):.2g}  without a plan {missing}"
              if v in finals else f'  {v:12} test {mean[v]:.5f} %  {up}/{down}  p {sign(up, down):.2g}  without a plan {missing}')
    a, b = ([mean[f'{arm}-{k}'] for k in range(1, SET['repeats'] + 1)] for arm in ('with', 'without'))
    print(f'\nwith {fmean(a):.5f} %, without {fmean(b):.5f} %.', 'With earlier rounds is better.' if max(a) < min(b) else 'With earlier rounds is worse.' if min(a) > max(b) else 'The result is open.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('step', choices=['register', 'run', 'test', 'report', 'check'])
    parser.add_argument('home', type=Path, nargs='?')
    parser.add_argument('--tracks', type=Path, default=ROOT, help='Checkout with artifacts/tracks/env for the external solvers')
    args = parser.parse_args()
    if args.step != 'check' and args.home is None:
        parser.error('HOME is missing')
    args.home = args.home and args.home.resolve()
    return dict(register=register, run=run, test=test, report=report, check=check)[args.step](args)


if __name__ == '__main__':
    sys.exit(main())

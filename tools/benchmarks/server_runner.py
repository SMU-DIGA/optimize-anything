"""Blocked collector for rsi-final-4 on a shared host.

A block is one model and one repeat: sentinel, every arm back to back on one
logical CPU, sentinel. Only the sentinels decide whether a block counts. The
journal is append-only and hash chained, and a stopped session resumes from it.
Rules: docs/benchmarks/server/protocol.json.
"""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import permutations
from math import ceil
import os
from pathlib import Path
import platform
import random
import shutil
from statistics import median
import subprocess
import sys
import threading
import time

from . import final_catalog as c
from .final_runner import HIGHS, file_sha
from .peers import decode, digest, encode, require

HERE = Path(__file__).resolve().parent
PUBLIC = c.ROOT/'docs/benchmarks/server'
PROTOCOL = PUBLIC/'protocol.json'
HOST = PUBLIC/'host.json'
SENTINEL_SOURCE = HERE/'server_sentinel.c'
SENTINEL_SUM = '0e710038591e1ba5'
SOURCES = ('server_runner.py', 'server_arm.py', 'server_sentinel.c', 'final_runner.py', 'final_worker.py')
# The closing drift check covers every pool core, so spare cores the workers never
# need only add ways to fail. The protocol allows at most 32.
# A rolling tier starts with the first admitted core. A core joins the pool with its
# first block, and every sentinel is judged against the pilot median of this host.
TIERS = {
    'acceptance': dict(wall=30, arms=('candidate', 'baseline', 'baseline_twin', 'highs'),
                       repeats=3, workers=8, one_node=True, pool=32, rolling=False),
    'long': dict(wall=600, arms=('candidate', 'highs'), repeats=1, workers=12, one_node=False, pool=32, rolling=True),
}
BUSY = 0.05
WINDOW = 10
ADMISSION_WINDOWS = 60
ADMISSION_SHARE = 0.8
REFERENCE_RUNS = 30
SPACING = 30 * 60
RETRIES = 3
BACKOFF = 10 * 60
INVALID_SHARE = 0.25
PILOT_PAIRS = 500
TOLERANCE_FLOOR, TOLERANCE_UNFIT = 0.05, 0.15
REGRESSION = {'lp': ('milp',), 'milp': ('knapsack', 'assignment', 'facility', 'set-cover')}
ZERO = '0' * 64


# Host

def topology():
    """Physical cores as (first logical CPU, sibling CPUs, NUMA node)."""
    cores = {}
    for path in Path('/sys/devices/system/cpu').glob('cpu[0-9]*'):
        text = (path/'topology/thread_siblings_list').read_text().strip()
        siblings = []
        for part in text.split(','):
            low, _, high = part.partition('-')
            siblings.extend(range(int(low), int(high or low) + 1))
        node = int(next(path.glob('node[0-9]*')).name[4:])
        cores[min(siblings)] = (tuple(sorted(siblings)), node)
    return cores


def ticks():
    out = {}
    for line in Path('/proc/stat').read_text().splitlines():
        if line.startswith('cpu') and line[3].isdigit():
            parts = line.split()
            values = [int(x) for x in parts[1:9]]
            out[int(parts[0][3:])] = (sum(values), values[3] + values[4])
    return out


def busy(seconds):
    before = ticks()
    time.sleep(seconds)
    after = ticks()
    return {cpu: 1 - (after[cpu][1] - before[cpu][1]) / max(1, after[cpu][0] - before[cpu][0])
            for cpu in before}


def quiet(core, cores, share):
    return all(share[cpu] < BUSY for cpu in cores[core][0])


def choose_pool(one_node, limit, log=print):
    """Cores whose siblings stayed quiet in the required share of the admission windows."""
    cores = topology()
    misses = dict.fromkeys(cores, 0)
    allowed = ADMISSION_WINDOWS - ceil(ADMISSION_SHARE * ADMISSION_WINDOWS - 1e-9)
    alive = set(cores)
    for i in range(ADMISSION_WINDOWS):
        share = busy(WINDOW)
        for core in alive:
            misses[core] += not quiet(core, cores, share)
        alive = {core for core in alive if misses[core] <= allowed}
        if not alive:
            log(f'admission {i + 1}/{ADMISSION_WINDOWS}: no core is left')
            break
        if i % 6 == 5:
            log(f'admission {i + 1}/{ADMISSION_WINDOWS}: {len(alive)} cores still admissible')
    # Quietest first, so a pool cut at the limit keeps the best cores.
    nodes = {}
    for core in sorted(alive, key=lambda core: (misses[core], core)):
        nodes.setdefault(cores[core][1], []).append(core)
    if one_node:
        chosen = max(nodes.values(), key=len, default=[])
    else:
        chosen = sorted(alive, key=lambda core: (misses[core], core))
    return [dict(cpu=core, siblings=list(cores[core][0]), node=cores[core][1])
            for core in chosen[:limit]]


class Watch(threading.Thread):
    """Admission as a sliding window over every core, for a rolling pool."""

    def __init__(self, cores):
        super().__init__(daemon=True)
        self.cores, self.lock, self.stopped = cores, threading.Lock(), threading.Event()
        self.history = {core: deque(maxlen=ADMISSION_WINDOWS) for core in cores}

    def run(self):
        while not self.stopped.is_set():
            self.observe(busy(WINDOW))

    def observe(self, share):
        with self.lock:
            for core, seen in self.history.items():
                seen.append(quiet(core, self.cores, share))

    def candidates(self, pool, occupied, limit):
        """Free cores quiet in the last window: pool cores first, then admitted ones, quietest first."""
        with self.lock:
            free = {core: sum(seen) for core, seen in self.history.items()
                    if core not in occupied and seen and seen[-1]}
            full = {core for core, seen in self.history.items() if len(seen) == ADMISSION_WINDOWS}
        inside = [core for core in pool if core in free]
        if len(set(pool) | set(occupied)) >= limit:
            return inside
        need = ceil(ADMISSION_SHARE * ADMISSION_WINDOWS - 1e-9)
        return inside + sorted((core for core in free if core in full and core not in pool and free[core] >= need),
                               key=lambda core: (-free[core], core))


def admitted(one_node, need, limit, wait, log=print):
    """A pool of at least `need` cores. With `wait`, admission repeats until the host is quiet enough."""
    while True:
        pool = choose_pool(one_node, limit, log=log)
        if len(pool) >= need or not wait:
            require(len(pool) >= need, f'Only {len(pool)} cores passed admission, {need} needed')
            return pool
        log(f'only {len(pool)} cores passed admission, {need} needed; trying again')


def sentinel_binary(directory):
    """Build the sentinel from its pinned source. The checksum fixes the work."""
    directory.mkdir(parents=True, exist_ok=True)
    binary = directory/'sentinel'
    subprocess.run(['gcc', '-O2', '-o', str(binary), str(SENTINEL_SOURCE)], check=True)
    return binary


def pinned(core):
    return ['numactl', f'--physcpubind={core["cpu"]}', f'--membind={core["node"]}']


def sentinel(binary, core):
    out = subprocess.run([*pinned(core), str(binary)], capture_output=True, check=True, timeout=120)
    elapsed, checksum = out.stdout.split()
    require(checksum.decode() == SENTINEL_SUM, 'Sentinel computed a different result')
    return int(elapsed)


def reference(binary, pool, workers):
    """Median of the reference runs on every pool core, a few cores at a time."""
    def one(core):
        return core['cpu'], [sentinel(binary, core) for _ in range(REFERENCE_RUNS)]
    with ThreadPoolExecutor(workers) as executor:
        runs = dict(executor.map(one, pool))
    return {str(cpu): dict(median_ns=int(median(values)), runs_ns=values) for cpu, values in runs.items()}


def host_reference(host):
    """One reference for every core: the median of the core medians of the pilot."""
    return int(median(core['median_ns'] for core in host['reference'].values()))


def drifted(ref, closing, tolerance):
    """Cores whose closing median left the tolerance."""
    shift = {cpu: closing[cpu]['median_ns'] / ref(cpu) - 1 for cpu in closing}
    return {cpu: x for cpu, x in shift.items() if abs(x) > tolerance}


def environment(python, sentinel_path):
    def read(path):
        try:
            return Path(path).read_text().strip()
        except OSError:
            return None
    def run(*cmd):
        try:
            return subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT, timeout=60).strip()
        except (OSError, subprocess.SubprocessError):
            return None
    microcode = None
    for line in Path('/proc/cpuinfo').read_text().splitlines():
        if line.startswith('microcode'):
            microcode = line.split(':')[1].strip()
            break
    packages = run(str(python), '-I', '-m', 'pip', 'freeze')
    return dict(kernel=platform.release(), machine=platform.machine(), microcode=microcode,
                governor=read('/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor'),
                boost=read('/sys/devices/system/cpu/cpufreq/boost'),
                smt=read('/sys/devices/system/cpu/smt/active'),
                rustc=run(str(Path.home()/'.cargo/bin/rustc'), '--version'),
                gcc=(run('gcc', '--version') or '').splitlines()[0] if run('gcc', '--version') else None,
                python=run(str(python), '-I', '-c', 'import sys; print(sys.version.split()[0])'),
                packages=packages.splitlines() if packages else None,
                cargo_lock_sha256=file_sha(c.ROOT/'Cargo.lock'),
                sentinel_sha256=file_sha(sentinel_path),
                sources={name: file_sha(HERE/name) for name in SOURCES})


def lock_digest(env):
    """What must not change between registration and the session."""
    keys = ('rustc', 'gcc', 'python', 'packages', 'cargo_lock_sha256', 'sentinel_sha256', 'sources')
    return digest(encode({k: env[k] for k in keys}))


# Pilot

def pilot(args):
    """Solver-free pairs fix the tolerance of this host. See validity.tolerance."""
    require(not HOST.exists(), 'This host already has a tolerance. Repeat only after a hardware or kernel change.')
    binary = sentinel_binary(args.work/'bin')
    workers = TIERS['acceptance']['workers']
    pool = admitted(True, workers, TIERS['acceptance']['pool'], args.wait)
    ref = reference(binary, pool, workers)
    lock = threading.Lock()
    pairs = []

    def pair(i):
        core = pool[i % len(pool)]
        with locks[core['cpu']]:
            first = sentinel(binary, core)
            time.sleep(2)
            second = sentinel(binary, core)
        base = ref[str(core['cpu'])]['median_ns']
        with lock:
            pairs.append(dict(cpu=core['cpu'], ns=[first, second],
                              deviation=max(abs(first/base - 1), abs(second/base - 1))))

    locks = {core['cpu']: threading.Lock() for core in pool}
    with ThreadPoolExecutor(workers) as executor:
        list(executor.map(pair, range(PILOT_PAIRS)))
    values = sorted(p['deviation'] for p in pairs)
    p90 = values[ceil(0.9 * len(values)) - 1]
    tolerance = max(TOLERANCE_FLOOR, ceil(p90 * 100 - 1e-9) / 100)
    result = dict(date=time.strftime('%Y-%m-%d'), protocol_sha256=file_sha(PROTOCOL), pairs=len(pairs),
                  concurrent=workers, pool=pool, reference=ref, percentile_90=p90,
                  median_deviation=values[len(values)//2], max_deviation=values[-1],
                  tolerance=tolerance, fit=tolerance <= TOLERANCE_UNFIT,
                  environment=environment(args.python, binary), data=pairs)
    HOST.write_bytes(c.formatted(result))
    return {k: result[k] for k in ('pairs', 'percentile_90', 'median_deviation', 'max_deviation',
                                   'tolerance', 'fit')} | dict(pool=len(pool))


# Population

def population(track, tier='acceptance'):
    """Track rows in catalog order, then the regression panel of the changed class.

    The panel guards acceptance. The long tier decides nothing and has no baseline
    arm to lose a claim against, so it runs the track alone.
    """
    rows = [dict(row, role='track') for row in c.catalog(track)]
    panel = []
    if tier == 'acceptance' and track in REGRESSION:
        from . import feedback_mps_v2
        for case, row in feedback_mps_v2._selected():
            if case['track'] in REGRESSION[track]:
                panel.append(dict(row, role='panel'))
    return rows, panel


def stage(track, rows, panel, directory):
    """Copy every input to the memory file system, checking each digest."""
    from .final_linear import stage as copy
    directory.mkdir(parents=True, exist_ok=True)
    wanted = {(r['suite'], r['name']): i for i, r in enumerate(rows)}
    for row, source in c.sources(track):
        i = wanted[row['suite'], row['name']]
        dest = directory/f'{i:05}.mps'
        if dest.exists():
            continue
        temp = dest.with_suffix('.tmp')
        temp.unlink(missing_ok=True)
        if isinstance(source, Path):
            copy(row, source, temp)
        else:
            temp.write_bytes(source)
        temp.rename(dest)
    if panel:
        from . import feedback_mps
        for j, row in enumerate(panel):
            dest = directory/f'{len(rows) + j:05}.mps'
            if not dest.exists():
                plain = {k: v for k, v in row.items() if k != 'role'}
                dest.write_bytes(feedback_mps._read(plain))
    for i, row in enumerate(rows + panel):
        path = directory/f'{i:05}.mps'
        require(path.stat().st_size == int(row['bytes']) and file_sha(path) == row['sha256'],
                'Staged input differs: ' + row['name'])


# Registration

def register(args):
    tier = TIERS[args.tier]
    require(bool(args.primary) == (args.tier == 'acceptance'), 'Primary metrics belong to the acceptance tier')
    rows, panel = population(args.track, args.tier)
    require(HOST.is_file(), 'Run the tolerance pilot first')
    host = decode(HOST.read_bytes())
    require(host['fit'], 'Host is unfit')
    binary = sentinel_binary(args.work/'bin')
    env = environment(args.python, binary)
    protocol_sha = file_sha(PROTOCOL)
    population_sha = digest(encode([{k: v for k, v in r.items() if k != 'role'} for r in rows]))
    seed = digest((protocol_sha + population_sha + args.candidate_commit).encode())
    registration = dict(
        protocol='rsi-final-4', protocol_sha256=protocol_sha, track=args.track, tier=args.tier,
        solver_class=args.track, wall_seconds=tier['wall'], arms=list(tier['arms']), repeats=tier['repeats'],
        candidate=args.candidate_name, candidate_commit=args.candidate_commit,
        candidate_binary_sha256=file_sha(args.candidate),
        baseline=args.baseline_name, baseline_commit=args.baseline_commit,
        baseline_binary_sha256=file_sha(args.baseline),
        highs=HIGHS, environment_lock_sha256=lock_digest(env), environment=env,
        population_sha256=population_sha, models=len(rows),
        regression_panel=[r['name'] for r in panel],
        regression_sha256=digest(encode([{k: v for k, v in r.items() if k != 'role'} for r in panel])),
        order_seed=seed, tolerance=host['tolerance'], host_sha256=file_sha(HOST),
        acceptance=args.acceptance, primary_metrics=args.primary, exposure=args.exposure)
    if tier['rolling']:
        registration['reference_ns'] = host_reference(host)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('xb') as stream:
        stream.write(c.formatted(registration))
    return dict(registration=str(args.output), sha256=file_sha(args.output), order_seed=seed)


# Journal

class Journal:
    """Append-only records. Each carries the digest of the line before it."""

    def __init__(self, path):
        self.path, self.last, self.records = path, ZERO, []
        if path.exists():
            for line in path.read_bytes().splitlines(keepends=True):
                require(line.endswith(b'\n'), 'Truncated journal record')
                record = decode(line)
                require(record['prev'] == self.last and line == encode(record) + b'\n', 'Broken journal chain')
                self.last = digest(line)
                self.records.append(record)
        self.stream = path.open('ab')

    def append(self, record):
        line = encode(dict(record, prev=self.last)) + b'\n'
        self.stream.write(line)
        self.stream.flush()
        os.fsync(self.stream.fileno())
        self.last = digest(line)
        self.records.append(dict(record, prev=None))


def plan(seed, models, arms, repeats):
    """Seeded model order per repeat and a balanced arm order per block."""
    rng = random.Random(int(seed, 16))
    orders = []
    for _ in range(repeats):
        order = list(range(models))
        rng.shuffle(order)
        orders.append(order)
    every = list(permutations(arms))
    blocks = models * repeats
    arm_orders = (every * ceil(blocks / len(every)))[:blocks]
    rng.shuffle(arm_orders)
    return orders, {(m, r): list(arm_orders[r * models + m]) for r in range(repeats) for m in range(models)}


# Session

def run_arm(arm, engine, model, binary, python, wall, core):
    cmd = [*pinned(core), sys.executable, '-S', '-m', 'tools.benchmarks.server_arm',
           engine, str(model), str(binary), str(python), str(wall)]
    failed = dict(run=dict(status='error', objective=None, bound=None, proof=None, elapsed_ns=None),
                  diagnostics=None)
    try:
        out = subprocess.run(cmd, cwd=c.ROOT, capture_output=True, timeout=wall + 180, start_new_session=True)
        answer = decode(out.stdout) if out.returncode == 0 else dict(failed, stderr=out.stderr[-2000:].decode('utf-8', 'replace'))
    except subprocess.TimeoutExpired:
        answer = dict(failed, stderr='arm wrapper timeout')
    except ValueError:
        answer = dict(failed, stderr='unreadable arm output')
    return dict(answer, arm=arm, engine=engine)


def close(journal, pool, measure, base_ns, tolerance, log=print, sleep=time.sleep):
    """Closing check of a rolling pool. A core outside the tolerance is measured again
    after the back-off of a block, at most RETRIES times. Every round is journaled."""
    rounds = [r for r in journal.records if r['kind'] == 'closing']
    while True:
        closing = {cpu: values for r in rounds for cpu, values in r['reference'].items()}
        drift = drifted(base_ns, closing, tolerance)
        left = [core for core in pool if str(core['cpu']) not in closing or str(core['cpu']) in drift]
        if not left or len(rounds) > RETRIES:
            return closing, drift
        if rounds:
            sleep(max(0, rounds[-1]['at'] + BACKOFF - time.time()))
        journal.append(dict(kind='closing', at=time.time(), round=len(rounds), reference=measure(left)))
        rounds.append(journal.records[-1])
        log(f'closing check {len(rounds)}: {len(left)} cores measured')


def session(args):
    registration = decode(args.registration.read_bytes())
    tier = TIERS[registration['tier']]
    track = registration['track']
    python = args.python.absolute()
    binaries = dict(candidate=args.candidate.resolve(strict=True), baseline=args.baseline.resolve(strict=True))
    require(registration['protocol_sha256'] == file_sha(PROTOCOL), 'Protocol changed since registration')
    require(registration['candidate_binary_sha256'] == file_sha(binaries['candidate'])
            and registration['baseline_binary_sha256'] == file_sha(binaries['baseline']), 'Binary differs from registration')
    require(registration['host_sha256'] == file_sha(HOST), 'Host record changed since registration')
    tolerance = registration['tolerance']
    rows, panel = population(track, registration['tier'])
    require(registration['population_sha256'] ==
            digest(encode([{k: v for k, v in r.items() if k != 'role'} for r in rows]))
            and registration['regression_panel'] == [r['name'] for r in panel], 'Population differs from registration')
    models = rows + panel
    binary = sentinel_binary(args.work/'bin')
    env = environment(python, binary)
    require(registration['environment_lock_sha256'] == lock_digest(env), 'Environment differs from registration')
    inputs = args.memory/'inputs'
    stage(track, rows, panel, inputs)
    args.output.mkdir(parents=True, exist_ok=True)
    journal = Journal(args.output/'journal.jsonl')
    log_lock = threading.Lock()
    cores = topology()
    rolling = tier['rolling']
    if rolling:
        require(registration['reference_ns'] == host_reference(decode(HOST.read_bytes())),
                'Reference differs from the host record')

    def log(*parts):
        with log_lock:
            print(time.strftime('%H:%M:%S'), *parts, flush=True)

    registration_sha = file_sha(args.registration)
    if journal.records:
        head = journal.records[0]
        require(head['kind'] == 'session' and head['registration_sha256'] == registration_sha, 'Journal belongs to another registration')
        require(not any(r['kind'] == 'end' for r in journal.records), 'Session already ended')
        pool, ref = head['pool'] + [r['core'] for r in journal.records if r['kind'] == 'join'], head['reference']
        journal.append(dict(kind='resume', at=time.time(), environment=env))
    elif rolling:
        pool, ref = [], None
        journal.append(dict(kind='session', at=time.time(), registration_sha256=registration_sha,
                            registration=registration, pool=[], reference=None, environment=env))
        log('rolling pool, first cores after', ADMISSION_WINDOWS * WINDOW, 'seconds of admission')
    else:
        pool = admitted(tier['one_node'], tier['workers'], tier['pool'], args.wait, log)
        log('pool', [core['cpu'] for core in pool])
        ref = reference(binary, pool, min(tier['workers'], len(pool)))
        journal.append(dict(kind='session', at=time.time(), registration_sha256=registration_sha,
                            registration=registration, pool=pool, reference=ref, environment=env))
    workers = tier['workers'] if rolling else min(tier['workers'], len(pool))

    def base_ns(cpu):
        return registration['reference_ns'] if rolling else ref[str(cpu)]['median_ns']

    arms, repeats, wall = tier['arms'], tier['repeats'], tier['wall']
    orders, arm_orders = plan(registration['order_seed'], len(models), arms, repeats)
    tasks = [(m, r) for r in range(repeats) for m in orders[r]]

    lock = threading.Lock()
    done, attempts, invalid, used, held = {}, {}, {}, {}, {}
    for record in journal.records:
        if record['kind'] == 'block':
            key = record['model'], record['repeat']
            attempts[key] = attempts.get(key, 0) + 1
            if record['valid']:
                done[key] = record['ended']
                used.setdefault(record['model'], set()).add(record['cpu'])
            else:
                invalid[key] = invalid.get(key, 0) + 1
                held[key] = record['ended'] + BACKOFF
    running, occupied = set(), set()
    state = dict(failure=None)

    def eligible(key, cpu, now):
        m, r = key
        # An invalid block waits before it is queued again, so one burst of interference
        # does not spend all its attempts.
        if key in done or key in running or cpu in used.get(m, ()) or now < held.get(key, 0):
            return False
        return r == 0 or ((m, r - 1) in done and now - done[m, r - 1] >= SPACING)

    def block(key, core):
        m, r = key
        row = models[m]
        directory = args.memory/'blocks'/f'{m:05}-{r}-{attempts.get(key, 0)}'
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True)
        model = directory/'input.mps'
        os.link(inputs/f'{m:05}.mps', model)
        with model.open('rb') as stream:
            while stream.read(1 << 22):
                pass
        started = time.time()
        first = sentinel(binary, core)
        results = []
        for arm in arm_orders[key]:
            engine = 'highs' if arm == 'highs' else 'oa'
            which = binaries['candidate' if arm in ('candidate', 'highs') else 'baseline']
            results.append(run_arm(arm, engine, model, which, python, wall, core))
        second = sentinel(binary, core)
        require(file_sha(model) == row['sha256'], 'A solver changed its input: ' + row['name'])
        shutil.rmtree(directory, ignore_errors=True)
        base = base_ns(core['cpu'])
        deviation = [first/base - 1, second/base - 1]
        return dict(kind='block', model=m, role=row['role'], suite=row['suite'], name=row['name'],
                    sha256=row['sha256'], repeat=r, attempt=attempts.get(key, 0), cpu=core['cpu'],
                    node=core['node'], order=arm_orders[key], sentinel_ns=[first, second],
                    reference_ns=base, valid=all(abs(d) <= tolerance for d in deviation),
                    started=started, ended=time.time(), arms=results)

    def worker(index):
        core = pool[index]
        with lock:
            occupied.add(core['cpu'])
        while True:
            with lock:
                if state['failure'] or len(done) == len(tasks):
                    return
            share = busy(WINDOW)
            if not quiet(core['cpu'], cores, share):
                with lock:
                    free = [x for x in pool if x['cpu'] not in occupied and quiet(x['cpu'], cores, share)]
                    if free:
                        occupied.discard(core['cpu'])
                        core = free[0]
                        occupied.add(core['cpu'])
                continue
            with lock:
                if state['failure']:
                    return
                now = time.time()
                key = next((k for k in tasks if eligible(k, core['cpu'], now)), None)
                if key:
                    running.add(key)
                else:
                    # Another core may still be allowed for the models left to this one.
                    free = [x for x in pool if x['cpu'] not in occupied
                            and any(eligible(k, x['cpu'], now) for k in tasks)]
                    if free:
                        occupied.discard(core['cpu'])
                        core = free[0]
                        occupied.add(core['cpu'])
            if not key:
                time.sleep(5)
                continue
            settle(key, core)

    def rolling_worker(index):
        while True:
            with lock:
                if state['failure'] or len(done) == len(tasks):
                    return
                if not watch.is_alive():
                    state['failure'] = 'collector error: the core watch stopped'
                    return
                inside = [x['cpu'] for x in pool]
                cpu = next(iter(watch.candidates(inside, occupied, tier['pool'])), None)
                if cpu is not None:
                    occupied.add(cpu)
            if cpu is None:
                time.sleep(5)
                continue
            try:
                if not quiet(cpu, cores, busy(WINDOW)):
                    continue
                with lock:
                    if state['failure']:
                        return
                    now = time.time()
                    key = next((k for k in tasks if eligible(k, cpu, now)), None)
                    if key:
                        running.add(key)
                        core = next((x for x in pool if x['cpu'] == cpu), None)
                        if core is None:
                            core = dict(cpu=cpu, siblings=list(cores[cpu][0]), node=cores[cpu][1])
                            journal.append(dict(kind='join', at=now, core=core))
                            pool.append(core)
                            log(f'cpu{cpu} joins, pool of {len(pool)}')
                if key:
                    settle(key, core)
                else:
                    time.sleep(5)
            except Exception as exc:
                with lock:
                    state['failure'] = state['failure'] or f'collector error on cpu{cpu}: {exc!r}'
                return
            finally:
                with lock:
                    occupied.discard(cpu)

    def settle(key, core):
        """Run one block and record it."""
        try:
            record = block(key, core)
        except Exception as exc:
            with lock:
                state['failure'] = f'collector error on {models[key[0]]["name"]}: {exc!r}'
            return
        with lock:
            journal.append(record)
            running.discard(key)
            attempts[key] = attempts.get(key, 0) + 1
            if record['valid']:
                done[key] = record['ended']
                used.setdefault(key[0], set()).add(record['cpu'])
            else:
                invalid[key] = invalid.get(key, 0) + 1
                held[key] = record['ended'] + BACKOFF
                if invalid[key] > RETRIES:
                    state['failure'] = 'environment unfit: block invalid more than 3 times: ' + record['name']
            statuses = ' '.join(f"{a['arm']}={a['run']['status']}" for a in record['arms'])
            log(f'{len(done)}/{len(tasks)}', record['name'], f'r{key[1]}', f'cpu{record["cpu"]}',
                'valid' if record['valid'] else 'INVALID',
                '%+.1f%% %+.1f%%' % tuple(100 * (x/record['reference_ns'] - 1) for x in record['sentinel_ns']),
                statuses)

    if rolling:
        watch = Watch(cores)
        watch.start()
    with ThreadPoolExecutor(workers) as executor:
        list(executor.map(rolling_worker if rolling else worker, range(workers)))
    if rolling:
        watch.stopped.set()
        watch.join()

    verdict = state['failure']
    total = sum(attempts.values())
    bad = sum(invalid.values())
    if not verdict and len(done) < len(tasks):
        verdict = 'stopped'
    closing = None
    if not verdict:
        if rolling:
            closing, drift = close(journal, pool, lambda cores: reference(binary, cores, workers),
                                   base_ns, tolerance, log)
        else:
            closing = reference(binary, pool, workers)
            drift = drifted(base_ns, closing, tolerance)
        if bad > INVALID_SHARE * total:
            verdict = f'environment unfit: {bad} of {total} block attempts invalid'
        elif drift:
            verdict = 'environment unfit: reference drift ' + ', '.join(
                f'cpu{cpu} {100*x:+.1f}%' for cpu, x in drift.items())
        else:
            verdict = 'complete'
    if verdict != 'stopped' and not verdict.startswith('collector error'):
        journal.append(dict(kind='end', at=time.time(), verdict=verdict, attempts=total, invalid=bad,
                            closing_reference=closing))
    return dict(verdict=verdict, blocks=len(done), of=len(tasks), attempts=total, invalid=bad,
                journal=str(args.output/'journal.jsonl'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('pilot', 'register', 'run'):
        sub = commands.add_parser(name)
        sub.add_argument('--python', type=Path, required=True, help='Python with the pinned highspy')
        sub.add_argument('--work', type=Path, default=c.ROOT/'artifacts/server')
        sub.add_argument('--wait', action='store_true', help='Repeat admission until enough cores are quiet')
        if name == 'pilot':
            continue
        sub.add_argument('--candidate', type=Path, required=True)
        sub.add_argument('--baseline', type=Path, required=True)
        if name == 'register':
            sub.add_argument('--track', required=True, choices=c.MPS)
            sub.add_argument('--tier', choices=tuple(TIERS), default='acceptance')
            for key in ('candidate-name', 'candidate-commit', 'baseline-name', 'baseline-commit',
                        'acceptance', 'exposure'):
                sub.add_argument('--' + key, required=True)
            sub.add_argument('--primary', nargs='*', default=[], help='Empty for the long tier, which decides nothing')
            sub.add_argument('--output', type=Path, required=True)
        else:
            sub.add_argument('--registration', type=Path, required=True)
            sub.add_argument('--output', type=Path, required=True)
            sub.add_argument('--memory', type=Path, required=True, help='Directory on a memory file system')
    args = parser.parse_args(argv)
    result = dict(pilot=pilot, register=register, run=session)[args.command](args)
    print(c.formatted(result).decode(), end='')


if __name__ == '__main__':
    main()

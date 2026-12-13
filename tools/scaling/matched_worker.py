"""One fresh process per attempt. Only the parent sees the reference values."""
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic


def remaining(end):
    seconds = end - monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def oa(path, binary, end, *, positive_cost_box=False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rsi'))
    from benchmark_mps import load_mps
    lp = path.stem.startswith('netlib-')
    try:
        options = {'positive_cost_box': True} if positive_cost_box else {}
        model = load_mps(path.read_bytes(), path.stem, expanded_lp=lp, **options)
    except ValueError as exc:
        return dict(status='import_error', reason=str(exc))
    model_file = path.parent / 'input.json'
    model_file.write_text(json.dumps(model, sort_keys=True, separators=(',', ':')))
    try:
        p = subprocess.run([binary, 'solve', model_file, '--json'], capture_output=True,
                           timeout=remaining(end))
    except subprocess.TimeoutExpired:
        return dict(status='time_limit')
    if p.returncode not in (0, 1) or not p.stdout:
        raise ValueError(f'CLI failure {p.returncode}: {p.stderr[:200]!r}')
    reply = json.loads(p.stdout)
    r = reply['result']
    record = dict(status=r['status'], nodes=r.get('nodes_explored'),
                  iterations=r.get('lp_iterations'), bound=r.get('global_bound'))
    if reply.get('bundle') is not None:
        if not reply['verification']['accepted'] or reply['bundle']['model'] != model or p.returncode:
            raise ValueError('CLI did not verify the original converted model')
        record.update(objective=r['objective'], claim=reply['verification']['claim'],
                      point=dict(zip([v['name'] for v in model['variables']], r['solution'], strict=True)),
                      bundle=reply['bundle'])
    elif r.get('objective') is not None or reply.get('verification', {}).get('accepted'):
        raise ValueError('Missing evidence')
    return record


def copt(path, end):
    import coptpy as cp
    env = cp.Envr()
    m = env.createModel()
    m.setParam('Logging', 0)
    m.read(str(path))
    for option, value in [('Threads', 1), ('FeasTol', 1e-6), ('IntTol', 1e-6),
                          ('RelGap', 0.0), ('AbsGap', 0.0), ('TimeLimit', remaining(end))]:
        m.setParam(option, value)
        if m.getParam(option) != value:
            raise ValueError(f'COPT ignored {option}')
    m.solve()
    status = {cp.COPT.OPTIMAL: 'optimal', cp.COPT.TIMEOUT: 'time_limit'}.get(m.Status, f'copt_{m.Status}')
    result = dict(status=status, cols=m.Cols, rows=m.Rows)
    # Binary-only MIPs have zero general integer columns.
    if m.IsMIP:
        result.update(bound=m.BestBnd, nodes=m.NodeCnt)
    if m.HasSol:
        result.update(objective=m.ObjVal, point={v.getName(): v.x for v in m.getVars()})
    return result


def highs(path, end):
    import highspy as hp
    h = hp.Highs()
    h.setOptionValue('output_flag', False)
    if h.readModel(str(path)) == hp.HighsStatus.kError:
        return dict(status='import_error')
    for key, value in [('threads', 1), ('primal_feasibility_tolerance', 1e-6),
                       ('mip_feasibility_tolerance', 1e-6), ('mip_rel_gap', 0.0),
                       ('mip_abs_gap', 0.0), ('time_limit', remaining(end))]:
        if h.setOptionValue(key, value) != hp.HighsStatus.kOk or h.getOptionValue(key)[1] != value:
            raise ValueError(f'HiGHS ignored {key}')
    h.run()
    s = h.getModelStatus()
    status = {hp.HighsModelStatus.kOptimal: 'optimal', hp.HighsModelStatus.kTimeLimit: 'time_limit'}
    result = dict(status=status.get(s, h.modelStatusToString(s)), cols=h.getNumCol(), rows=h.getNumRow())
    info = h.getInfo()
    lp = h.getLp()
    if lp.integrality_:
        result.update(bound=info.mip_dual_bound, nodes=info.mip_node_count)
    if info.primal_solution_status == hp.SolutionStatus.kSolutionStatusFeasible:
        result.update(objective=h.getObjectiveValue(),
                      point=dict(zip(lp.col_names_, h.getSolution().col_value, strict=True)))
    return result


if __name__ == '__main__':
    _, engine, filename, deadline, binary = sys.argv
    path, end = Path(filename), float(deadline)
    try:
        if engine in ('product', 'v3', 'v4'):
            answer = oa(path, binary, end, positive_cost_box=engine == 'v4')
        else:
            answer = {'copt': copt, 'highs': highs}[engine](path, end)
    except TimeoutError:
        answer = dict(status='time_limit')
    (path.parent / 'result.json').write_text(json.dumps(answer, allow_nan=False))

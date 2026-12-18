"""Optional sparse MPS backend. Only original bytes and run options enter the worker."""
from contextlib import suppress
from fractions import Fraction
from hashlib import sha256
import json
import sys
from time import monotonic
from advance import check, clock


def solve(raw, start, hybrid=False, trace=False, joint=False, tree=False, adaptive=False):
    p = check.read(raw)
    discrete = any(p['integer'])
    end = start + 8.7
    stages = {}
    tree_result = dict(ran=False)
    hybrid_result = dict(ran=False)
    early, adaptive_result = None, dict(ran=False)
    core, core_stats = None, dict(ran=False)
    joint_result = dict(ran=False, before=None, improved_objective=None)
    restart_result = dict(ran=False)
    def record(stage, proof):
        if trace:
            stages[str(stage)] = (round(monotonic() - start, 6), proof)
    from advance import search56
    sparse_stats = dict(ran=False)
    initial = []
    special = search56.solve(p, end, sparse_stats, hybrid, hybrid_result, initial=initial)
    system = root_conflict = None
    if discrete and special is None:
        from advance import search40, support40
        if search40.eligible(p):
            cutoff = min(end, monotonic() + 0.22)
            system = support40.System(p, cutoff)
            proposal = system.contradiction(cutoff)
            if not system.rows:
                system = None
            if proposal is not None:
                # The search may abandon a row or run out of time. Only the
                # separate, bounded replay can authorize an infeasibility claim.
                from advance import rowproof40
                with suppress(ValueError, ArithmeticError):
                    if rowproof40.verify(p, proposal) is True:
                        root_conflict = proposal
    if adaptive and discrete and root_conflict is None and special is None:
        from advance import adaptive53, search43, scan54, scan55, core54
        if core54.eligible(p) and monotonic()+0.4 < end:
            # Search never receives a reference objective. Rebuild the
            # exclusion test before allowing the early exit or later merge.
            with suppress(ValueError, ArithmeticError, RuntimeError):
                batch = scan55.eligible(p)
                if batch:
                    stop = min(end-0.25, monotonic()+(1.8 if hybrid else 3.95))
                    proposal = scan55.propose(p, stop, core_stats)
                else:
                    stop = min(end-0.25, monotonic()+(0.85 if hybrid else 2.1))
                    proposal = scan54.propose(p, stop, core_stats)
                if proposal:
                    core_report = check.report(p, proposal)
                    core_cost = Fraction(core_report['objective'])
                    lower = core_report['global_bound']
                    core_bound = Fraction(lower) if lower is not None else None
                    core = proposal
                    record(55 if batch else 54, core)
                    if core_cost == core_bound or (batch and not hybrid and core_bound is not None
                                                   and core_stats['profit'] > 0
                                                   and 100*(core_cost-core_bound) <= core_stats['profit']):
                        early = core
                        adaptive_result.update(ran=True, lp_calls=core_stats.get('lp_calls',1),
                                               stopped='complete' if core_cost == core_bound else 'partial')
            if core_stats['ran'] and core is None:
                core_stats['stopped'] = 'rejected'
        if early is None and search43.eligible(p) and monotonic()+0.25 < end:
            # v53. Try closing a small tree before paying for the legacy
            # stages. An incomplete proof remains useful at the final merge.
            with suppress(ValueError, ArithmeticError, RuntimeError):
                stop = min(end-0.25, monotonic()+(0.6 if hybrid else 1.2))
                candidate, cert = adaptive53.portfolio(p, None, stop, adaptive_result,
                                                       calls=255-core_stats.get('lp_calls',int(core_stats['ran'])))
                early = adaptive53.merge(p, None, candidate, cert)
                record(53, early)
    checked = None
    if special is not None:
        proof, checked = special
        if (sparse_stats.get('method') in ('pattern_prices', 'difference_constraints', 'repeated_blocks')
                or 'single_price' in sparse_stats or 'construction' in sparse_stats):
            record(61, proof)
        elif sparse_stats.get('method') == 'equitable_partition':
            record(60, proof)
        else:
            record(59 if 'recovery' in sparse_stats else 57 if 'projection' in sparse_stats else 56, proof)
    elif early and (early is core or adaptive53.closed(p, early)):
        proof = early
        if early is not core:
            tree_result = {k:adaptive_result[k] for k in ('ran','nodes','cuts','depth','stopped')}
        adaptive_result['early_exit'] = True
    elif not discrete:
        from advance import lp
        proof = lp.solve(p, end, 60, record)
    elif root_conflict is not None:
        proof = dict(contradiction=root_conflict)
        record(40, proof)
        if hybrid:
            record('hybrid', proof)
    else:
        from advance import mip, packing, cuts, restore, intensify, distance
        expanded = len(p['cost']) > 3072 or len(p['rows']) > 6144
        if expanded:
            from advance import large
            # Leave room for final exact replay and the exported assignment.
            nnz = sum(len(row) for _, row, _ in p['rows'])
            end -= min(2.0, nnz * 0.000004)
            # Leave a first-point dive for models with discrete equalities.
            limit = 5.35 if system is not None else 7.5
            proof = large.solve(p, min(end, start + (4.8 if hybrid else limit)))
        else:
            proof = mip.solve(p, end, 28, record)
            if all(v is None for v in proof.values()):
                proof = None
            record(28, proof)
        point = list(map(Fraction, proof['point'])) if proof and proof['point'] is not None else None
        def offer(candidate):
            nonlocal proof, point
            from milp.verify import objective
            if candidate is None:
                return
            try:
                value = objective(p, candidate)
            except ValueError:
                return
            # The incumbent has already passed the original rational rows.
            if point is not None and value >= p['offset'] + sum(
                    c*x for c, x in zip(p['cost'], point, strict=True)):
                return
            tokens = list(map(str, candidate))
            if max(map(len, tokens)) <= 2048:
                proof = dict(proof or {'prices': None}, point=tokens)
                point = candidate
                return value

        for seed in initial:
            if offer(seed) is not None:
                record(61, proof)
        closed = False

        def strengthen(cert):
            nonlocal proof, closed
            if cert is None:
                return
            upper, lower = check.canonical(p, proof) if proof else (None, None)
            value = cuts.replay(p, cert)
            if (lower is None or value > lower) and (upper is None or value <= upper):
                proof = dict(proof or {'point': None, 'prices': None}, cuts=cert)
                closed = upper == value

        def prove_empty():
            from advance import propagate, contradiction
            if point is not None or monotonic() >= end:
                return proof
            cert = (contradiction.propose(p, min(end, monotonic()+1.8)) or
                    propagate.propose(p, min(end, monotonic()+0.5)))
            if cert is not None and propagate.verify(p, cert) is True:
                return dict(contradiction=cert)
            return proof

        if expanded:
            proof = prove_empty()
            record(38, proof)
        else:
            offer(packing.improve(p, point, min(end, monotonic()+1.1)))
            record(29, proof)
            proof = cuts.improve(p, proof, min(end, monotonic()+0.75))
            record(30, proof)
            if point is None:
                offer(restore.restore(p, min(end, monotonic()+1.0)))
            record(32, proof)
            offer(intensify.improve(p, point, min(end, monotonic()+1.3)))
            record(33, proof)
            cert = distance.propose(p, min(end, monotonic()+0.65))
            if cert is not None:
                _, bound = check.canonical(p, proof) if proof else (None, None)
                stronger = distance.verify(p, cert)
                if bound is None or stronger > bound:
                    proof = dict(proof or {'point': None, 'prices': None}, cuts=cert)
                if point is None or check.canonical(p, proof)[0] > stronger:
                    offer(distance.point(p, cert, end))
            record(34, proof)
            from advance import sharpen, stockbound
            if monotonic() < end:
                strengthen(stockbound.propose(p, min(end, monotonic()+1.3)))
            record(35, proof)
            proof = prove_empty()
            record(36, proof)
            if not closed and not (proof and 'contradiction' in proof) and monotonic() < end:
                strengthen(sharpen.propose(p, point, min(end, monotonic()+1.4)))
            record(37, proof)
        # Keep the original dual witness. The two primal searches get only
        # unspent time, with room for exact acceptance and final export.
        until = end - (0.25 if expanded else 0.12)
        if hybrid:
            until -= 3.8
        if (point is None and not (proof and 'contradiction' in proof)
                and monotonic() + 0.08 < until):
            from advance import project57
            project57.attempt(p, min(until, monotonic()+0.8), sparse_stats,
                              lambda candidate: offer(candidate) is not None)
            if 'projection' in sparse_stats:
                record(57, proof)
        if (not closed and not (proof and 'contradiction' in proof)
                and monotonic() + 0.08 < until):
            from advance import flip39, dive39
            if point is not None:
                upper, lower = check.canonical(p, proof)
                closed = upper == lower
            else:
                lower = None
            if not closed:
                now = monotonic()
                # Give sparse binary moves a head start. Mixed models that
                # cannot project onto bits return the time to the LP dives.
                with suppress(ValueError, ArithmeticError, RuntimeError):
                    value = offer(flip39.improve(p, point, min(now + 1.7, now + 0.45*(until-now))))
                    closed = value is not None and value == lower
                if not closed and monotonic() < until and (point is not None or system is None):
                    with suppress(ValueError, ArithmeticError, RuntimeError):
                        offer(dive39.improve(p, point, until))
        record(39, proof)
        if (system is not None and point is None and not (proof and 'contradiction' in proof)
                and monotonic() + 0.08 < until):
            from advance import dive39
            with suppress(ValueError, ArithmeticError, RuntimeError):
                offer(search40.first(p, min(until, monotonic() + 2.8), system=system))
            # Spend the remaining time improving the new point, or keep the
            # previous fallback if the new dive did not deliver a solution.
            if monotonic() < until:
                with suppress(ValueError, ArithmeticError, RuntimeError):
                    offer(dive39.improve(p, point, until))
        record(40, proof)
        # Joint integer moves and response refits are primal proposals only.
        # Preserve earlier witnesses and the time reserved for optional hybrid.
        if (joint and not all(p['integer']) and not closed and not (proof and 'contradiction' in proof)
                and monotonic() + 0.10 < until):
            from advance import block41, refit41
            for search, allowance in ((block41.improve, 2.1), (refit41.improve, 1.25)):
                if monotonic() + 0.08 >= until:
                    break
                if point is not None:
                    upper, lower = check.canonical(p, proof)
                    if upper == lower:
                        closed = True
                        break
                    if not joint_result['ran']:
                        joint_result['before'] = str(upper)
                joint_result['ran'] = True
                with suppress(ValueError, ArithmeticError, RuntimeError):
                    improved = offer(search(p, point, min(until, monotonic() + allowance)))
                    if improved is not None:
                        joint_result['improved_objective'] = str(improved)
        if joint:
            record(41, proof)
        # Do not displace a feasible point or the budget reserved for hybrid.
        if (not closed and not (proof and 'contradiction' in proof)
                and not all(p['integer']) and len(p['cost']) <= 1024
                and len(p['rows']) <= 2048 and monotonic()+0.15 < until):
            with suppress(ValueError, ArithmeticError, RuntimeError):
                from advance import separate42
                upper, lower = check.canonical(p, proof) if proof else (None, None)
                if upper is None or lower != upper:
                    strengthen(separate42.propose(p, min(until, monotonic()+1.25)))
                    record(42, proof)
        if (tree and not closed and not (proof and 'contradiction' in proof)
                and monotonic()+0.20 < until):
            from advance import search43, tree43
            upper, lower = check.canonical(p, proof) if proof else (None, None)
            if search43.eligible(p) and (upper is None or upper != lower):
                old = (proof or {}).get('cuts', {})
                initial = old['rows'] if old.get('kind') == 'residual_cover' else ()
                # Reserve time for replay, including the final bundle check.
                deadline = min(until-0.12, monotonic()+2.0)
                try:
                    candidate, cert = search43.search(p, point, deadline, tree_result, initial=initial)
                    offer(candidate)
                    if cert is not None:
                        value = tree43.verify(p, cert)
                        if value is None and point is None:
                            proof = dict(contradiction=cert)
                            closed = True
                        elif value is not None and (lower is None or value > lower):
                            cost = check.canonical(p, proof)[0] if point is not None else None
                            if cost is None or value <= cost:
                                proof = dict(proof or {'point': None, 'prices': None}, cuts=cert)
                                closed = cost == value
                except (ValueError, ArithmeticError, RuntimeError):
                    tree_result['stopped'] = 'rejected'
                record(43, proof)
        if early and not closed and not (proof and 'contradiction' in proof):
            with suppress(ValueError, ArithmeticError, RuntimeError):
                candidate = list(map(Fraction,early['point'])) if early.get('point') else None
                proof = adaptive53.merge(p, proof, candidate, early.get('cuts'))
                point = list(map(Fraction,proof['point'])) if proof and proof.get('point') else None
                closed = adaptive53.closed(p, proof)
                record('merged', proof)
        # v58. A longer limit spends what the schedule left on random rounding dives.
        if (clock.SCALE > 1 and not hybrid and not closed and not (proof and 'contradiction' in proof)
                and monotonic() + 0.3 < until):
            from advance import sparse56
            with suppress(ValueError, ArithmeticError, RuntimeError):
                upper, lower = check.canonical(p, proof) if proof else (None, None)
                if upper is None or upper != lower:
                    sparse56.restart(p, until, restart_result, lambda x: offer(x) is not None, upper)
            record(58, proof)
        if hybrid:
            from advance import hybrid as extra
            if not closed and not (proof and 'contradiction' in proof):
                if expanded:
                    # The final report does the exact evaluation of the large price vector.
                    offer(extra.improve(p, point, end, stats=hybrid_result))
                else:
                    incumbent, bound = check.canonical(p, proof) if proof else (None, None)
                    if incumbent is None or incumbent != bound:
                        offer(extra.improve(p, point, end, stats=hybrid_result))
            record('hybrid', proof)
    if core and proof is not core and not (proof and 'contradiction' in proof):
        upper, lower = check.canonical(p, proof) if proof else (None, None)
        if upper is None or core_cost < upper:
            proof = dict(proof or {'prices': None}, point=core['point'])
        if core_bound is not None and (lower is None or core_bound > lower):
            proof = dict(point=proof['point'], prices=None, cuts=core['cuts'])
        record('combined', proof)
    if proof is not None:
        # The untouched early witness has already passed full replay.
        status = core_report if proof is core else checked or check.report(p, proof)
        bundle = dict(format=check.SCHEMA, sha256=sha256(raw).hexdigest(), evidence=check.wire(proof))
    else:
        status = dict(accepted=False, claim='no_claim', kernel_formally_verified=False)
        bundle = None
    proposal = 'continuous_lp'
    if hybrid_result['ran']:
        proposal = 'highs_mip'
    elif sparse_stats.get('method') in ('supported_matching', 'difference_constraints'):
        proposal = sparse_stats['method']
    elif sparse_stats.get('construction') == 'implications' and not sparse_stats.get('lp_calls'):
        proposal = 'implications'
    answer = dict(result=dict(status=status['claim'], algorithm='sparse_mps',
                              proposal=proposal,
                              **{k:v for k,v in status.items() if k not in ('accepted','claim')}),
                  verification={k:status[k] for k in ('accepted','claim','kernel_formally_verified')},
                  bundle=bundle)
    if special is not None or 'projection' in sparse_stats:
        answer['sparse'] = sparse_stats
    if adaptive:
        adaptive_result.setdefault('early_exit', False)
        if core_stats['ran']:
            if early is not core:
                adaptive_result['lp_calls'] = adaptive_result.get('lp_calls', 0) + core_stats.get('lp_calls',1)
                adaptive_result['ran'] = True
            adaptive_result['binary_core'] = core_stats
        answer['adaptive'] = adaptive_result
    if tree:
        answer['tree'] = tree_result
    if restart_result['ran']:
        answer['restart'] = restart_result
    if joint:
        answer['joint'] = joint_result
    if trace:
        # Reuse the final witness by reference instead of copying long rationals.
        answer['stages'] = {k:[t, 'final' if v == proof else check.wire(v)] for k,(t,v) in stages.items()}
    return answer


def main(start):
    from advance import batch55
    batch55.EXECUTABLE = sys.argv[7]
    operation, mode, trace = sys.argv[1:4]
    stream = sys.stdin.buffer
    cert = None
    if operation == 'verify':
        size = int(stream.readline())
        cert = json.loads(stream.read(size), object_pairs_hook=check.unique)
    raw = stream.read()
    if operation == 'verify':
        answer = check.replay(raw, cert)
    else:
        answer = solve(raw, start, mode == 'hybrid', trace == 'trace', sys.argv[4:5] == ['joint'],
                       sys.argv[5:6] == ['tree'], sys.argv[6:7] == ['adaptive'])
    print(json.dumps(answer, allow_nan=False, separators=(',', ':')))

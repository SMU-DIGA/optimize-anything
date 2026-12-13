#!/usr/bin/env python3
"""Internal release gate for RSI candidates; never a user-side solver loader.

`attest` authenticates trusted CI regression results. `prepare` checks the signed
receipt, frozen artifacts and complete experiment again, then emits an internal
release manifest. Neither command runs a candidate, test, model, or proof tool.
HMAC establishes CI provenance, not mathematical correctness. Keep its key out of
candidate jobs; the signing/release stage must use a separate trusted environment.
"""
import argparse
import hashlib
import hmac
import json
import math
from pathlib import Path
import re
import statistics
import sys
from fractions import Fraction
from protocol import (EXACT, GAP, OBJECTIVE_CLAIMS, better_guarantee, family as problem_family,
                      no_weaker, objective_sense)
from public_benchmarks import manifest_digest, reference_error, validate_public_manifest

LIMIT = 8 * 1024 * 1024
SUPPORTED = {'linear_program', 'mixed_integer_linear', 'convex_quadratic', 'bounded_polynomial', 'combinatorial'}
PROVEN = EXACT
CLAIMS = PROVEN | {'exact_feasible', GAP}
REQUIRED_SUITES = {'solver-core', 'solver-mip', 'solver-checker', 'solver-lab', 'solver-quadratic',
                   'solver-global', 'prototype-api', 'protocol-regression'}
POLICY = {'version': 2, 'minimum_repeats': 5, 'minimum_cases_per_split': 3,
          'minimum_speedup': 0.05, 'maximum_holdout_slowdown': 0.10,
          'certificate_checker_required': True, 'formal_verification': False}
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')
HASH = re.compile(r'[0-9a-f]{64}\Z')
NUMBER = re.compile(r'[+-]?(?:[0-9]+|[0-9]*\.[0-9]+|[0-9]+/[+-]?[0-9]+)\Z')
NATIVE = (b'\x7fELF', b'\xcf\xfa\xed\xfe', b'\xfe\xed\xfa\xcf', b'\xca\xfe\xba\xbe')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), f'missing regular artifact: {path}')
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, f'duplicate JSON key: {key}')
        result[key] = value
    return result


def load(path):
    with Path(path).open('rb') as stream:
        data = stream.read(LIMIT + 1)
    require(len(data) <= LIMIT, f'JSON exceeds 8 MiB: {path}')
    return json.loads(data, object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f'invalid number: {value}')))


def key_bytes(path):
    with Path(path).open('rb') as stream:
        key = stream.read(4097)
    require(32 <= len(key) <= 4096, 'CI receipt key must contain 32–4096 bytes')
    return key


def sign(payload, key):
    return {'payload': payload, 'authentication': {'algorithm': 'hmac-sha256',
            'tag': hmac.new(key, encoded(payload), hashlib.sha256).hexdigest()}}


def authenticated(document, key, kind):
    require(isinstance(document, dict) and set(document) == {'payload', 'authentication'}, 'invalid signed document')
    auth = document['authentication']
    require(isinstance(auth, dict) and set(auth) == {'algorithm', 'tag'} and
            auth['algorithm'] == 'hmac-sha256' and isinstance(auth['tag'], str), 'invalid CI authentication')
    expected = hmac.new(key, encoded(document['payload']), hashlib.sha256).hexdigest()
    require(hmac.compare_digest(expected, auth['tag']), 'CI authentication failed')
    payload = document['payload']
    require(isinstance(payload, dict) and payload.get('schema_version') == 1 and payload.get('kind') == kind,
            'wrong signed document kind/version')
    return payload


def file_hashes(files):
    require(isinstance(files, dict) and files and len(files) <= 4096, 'missing or excessive artifact hashes')
    for path, expected in files.items():
        require(isinstance(path, str) and Path(path).is_absolute(), 'artifact paths must be absolute')
        require(isinstance(expected, str) and HASH.fullmatch(expected), 'invalid SHA-256')
        require(digest(path) == expected, f'artifact changed: {path}')
    return files


def candidate_identity(candidate):
    require(isinstance(candidate, dict), 'missing candidate')
    command, files = candidate.get('command'), candidate.get('files')
    require(isinstance(command, list) and command and all(isinstance(arg, str) and arg for arg in command),
            'candidate command must be a nonempty argv list')
    file_hashes(files)
    require(command[0] in files, 'candidate executable is not frozen')
    with Path(command[0]).open('rb') as stream:
        require(stream.read(4) in NATIVE, 'release gate accepts frozen native candidates only')
    return {'binary_sha256': files[command[0]], 'arguments': command[1:]}


def rational(token):
    require(isinstance(token, str) and len(token) <= 256 and NUMBER.fullmatch(token), 'invalid rational model token')
    try:
        return str(Fraction(token))
    except ZeroDivisionError as error:
        raise ValueError('invalid rational denominator') from error


def model_scope(model):
    """Derive scope from actual problem structure, not a requested family label."""
    if isinstance(model, dict) and 'kind' in model:
        require(set(model) == {'kind', 'model'} and isinstance(model['model'], dict), 'invalid extended problem')
        body, kind = model['model'], model['kind']
        if kind == 'quadratic':
            require(set(body) == {'linear', 'quadratic'}, 'unsupported quadratic protocol')
            # The quadratic fallback must still fit the polynomial domain.
            # Check before classifying convexity or normalizing the linear part.
            linear = body['linear']
            require(isinstance(linear, dict) and isinstance(linear.get('variables'), list) and
                    1 <= len(linear['variables']) <= 8 and isinstance(linear.get('constraints'), list) and
                    len(linear['constraints']) <= 64, 'quadratic dimensions outside supported scope')
            n, matrix = len(linear['variables']), body['quadratic']
            require(isinstance(matrix, list) and len(matrix) == n and
                    all(isinstance(row, list) and len(row) == n for row in matrix), 'invalid quadratic matrix')
            _, linear_hash = model_scope(linear)
            semantic = {'kind': kind, 'linear': linear_hash, 'quadratic': [list(map(rational, row)) for row in matrix]}
        elif kind == 'polynomial':
            require(set(body) == {'name', 'sense', 'variables', 'objective', 'constraints'}, 'unsupported polynomial protocol')
            n = len(body['variables'])
            require(1 <= n <= 8, 'polynomial dimension outside supported scope')
            base = {'name': body['name'], 'sense': body['sense'], 'variables': body['variables'],
                    'objective': ['0'] * n, 'constraints': []}
            _, domain_hash = model_scope(base)
            def polynomial(terms):
                require(isinstance(terms, list) and len(terms) <= 128, 'invalid polynomial terms')
                combined = {}
                for term in terms:
                    require(isinstance(term, dict) and set(term) == {'coefficient', 'powers'} and
                            isinstance(term['powers'], list) and len(term['powers']) == n and
                            all(type(power) is int and 0 <= power <= 8 for power in term['powers']) and
                            sum(term['powers']) <= 8, 'invalid polynomial powers')
                    powers = tuple(term['powers'])
                    combined[powers] = combined.get(powers, Fraction(0)) + Fraction(rational(term['coefficient']))
                return [[list(powers), str(value)] for powers, value in sorted(combined.items()) if value]
            constraints = []
            require(isinstance(body['constraints'], list) and len(body['constraints']) <= 64, 'invalid polynomial constraints')
            for row in body['constraints']:
                require(isinstance(row, dict) and set(row) == {'name', 'polynomial', 'relation', 'rhs'} and
                        row['relation'] in ('le', 'ge', 'eq'), 'invalid polynomial constraint')
                constraints.append({'polynomial': polynomial(row['polynomial']), 'relation': row['relation'],
                                    'rhs': rational(row['rhs'])})
            semantic = {'kind': kind, 'domain': domain_hash, 'objective': polynomial(body['objective']), 'constraints': constraints}
        elif kind == 'combinatorial':
            subtype = body.get('type')
            if subtype == 'knapsack':
                require(set(body) == {'name', 'type', 'items', 'capacity'} and isinstance(body['items'], list) and
                        1 <= len(body['items']) <= 64, 'invalid knapsack protocol')
                items = []
                for item in body['items']:
                    require(isinstance(item, dict) and set(item) == {'name', 'value', 'weight'}, 'invalid knapsack item')
                    items.append([rational(item['value']), rational(item['weight'])])
                semantic = {'type': subtype, 'items': items, 'capacity': rational(body['capacity'])}
            elif subtype in ('assignment', 'traveling_salesperson'):
                matrix_key = 'costs' if subtype == 'assignment' else 'distances'
                labels = ('workers', 'jobs') if subtype == 'assignment' else ('cities',)
                require(set(body) == {'name', 'type', matrix_key, *labels}, 'invalid combinatorial matrix protocol')
                dimensions = [len(body[label]) for label in labels]
                rows, columns = (dimensions * 2)[:2] if len(dimensions) == 1 else dimensions
                matrix = body[matrix_key]
                require(isinstance(matrix, list) and len(matrix) == rows and all(len(row) == columns for row in matrix),
                        'invalid combinatorial matrix dimensions')
                semantic = {'type': subtype, 'dimensions': dimensions, 'matrix': [list(map(rational, row)) for row in matrix]}
            else:
                raise ValueError('unsupported combinatorial problem type')
        else:
            raise ValueError('unsupported extended problem')
        return problem_family(model), hashlib.sha256(encoded(semantic)).hexdigest()
    require(isinstance(model, dict) and not set(model) -
            {'name', 'sense', 'variables', 'objective', 'constraints', 'objective_unit', 'assumptions'},
            'unsupported model protocol')
    variables, objective, rows = model.get('variables'), model.get('objective'), model.get('constraints')
    require(model.get('sense') in ('min', 'max') and isinstance(variables, list) and 1 <= len(variables) <= 1024,
            'invalid bounded linear model')
    require(isinstance(objective, list) and len(objective) == len(variables) and
            isinstance(rows, list) and len(rows) <= 2048, 'invalid linear dimensions')
    normalized_variables = []
    for variable in variables:
        require(isinstance(variable, dict) and not set(variable) - {'name', 'kind', 'lower', 'upper', 'unit'},
                'unsupported variable protocol')
        kind = variable.get('kind', 'continuous')
        require(kind in ('continuous', 'integer', 'binary'), 'unsupported variable domain')
        lower, upper = rational(variable.get('lower')), rational(variable.get('upper'))
        require(Fraction(lower) <= Fraction(upper), 'reversed variable bounds')
        if kind == 'binary':
            require(0 <= Fraction(lower) <= Fraction(upper) <= 1, 'binary bounds must remain within 0/1')
        normalized_variables.append({'kind': kind, 'lower': lower, 'upper': upper})
    mixed = any(v['kind'] != 'continuous' for v in normalized_variables)
    require(not mixed or (len(variables) <= 64 and len(rows) <= 128), 'invalid mixed-integer linear dimensions')
    normalized_rows = []
    for row in rows:
        require(isinstance(row, dict) and not set(row) - {'name', 'coefficients', 'relation', 'rhs'},
                'unsupported constraint protocol')
        require(row.get('relation') in ('le', 'ge', 'eq') and isinstance(row.get('coefficients'), list) and
                len(row['coefficients']) == len(variables), 'invalid linear constraint')
        normalized_rows.append({'coefficients': list(map(rational, row['coefficients'])),
                                'relation': row['relation'], 'rhs': rational(row.get('rhs'))})
    semantic = {'sense': model['sense'], 'variables': normalized_variables,
                'objective': list(map(rational, objective)), 'constraints': normalized_rows}
    family = 'mixed_integer_linear' if mixed else 'linear_program'
    return family, hashlib.sha256(encoded(semantic)).hexdigest()


def monotonic(old, new):
    return no_weaker({'claim': old}, {'claim': new})


def checked_score(score, models, repeats, *, legacy=False):
    require(isinstance(score, dict) and score.get('eligible') is True and not score.get('rejection'), 'ineligible evaluation')
    cases = score.get('cases')
    require(isinstance(cases, list) and len(cases) == len(models), 'incomplete evaluation cases')
    checked = {}
    for case in cases:
        require(isinstance(case, dict) and case.get('name') in models and case['name'] not in checked,
                'duplicate or mismatched case name')
        model = models[case['name']]
        claim = case.get('claim')
        allowed = ({'exact_integer_optimal', 'exact_integer_infeasible'} if model['family'] in
                   {'mixed_integer_linear', 'combinatorial'} else {'exact_optimal', 'exact_infeasible'})
        if model['family'] in {'convex_quadratic', 'bounded_polynomial'}:
            allowed.add(GAP)
        if model['family'] == 'convex_quadratic':
            allowed.add('exact_convex_quadratic_optimal')
        allowed |= {'exact_feasible', 'no_claim'}
        require(claim in allowed, 'claim does not match problem family')
        gap = None
        if claim == GAP:
            gap = rational(case.get('absolute_gap'))
            require(Fraction(gap) > 0, 'bounded-gap evidence requires a positive exact gap')
        samples = case.get('samples_seconds')
        require(isinstance(samples, list) and len(samples) == repeats and
                all(type(value) in (int, float) and math.isfinite(value) and value > 0 for value in samples),
                'missing, invalid or insufficient timing samples')
        median = statistics.median(samples)
        require(type(case.get('median_seconds')) in (int, float) and
                math.isclose(case['median_seconds'], median, rel_tol=1e-9, abs_tol=1e-12), 'inconsistent case median')
        checked[case['name']] = {**model, 'claim': claim, 'absolute_gap': gap, 'median_seconds': median}
        if not legacy or 'sense' in case:
            require(case.get('sense') == model['sense'], 'objective direction differs from the frozen model')
        objective = None
        if claim not in OBJECTIVE_CLAIMS:
            require(case.get('checked_objective') is None, 'claim without a solution cannot carry an objective')
        elif not legacy or 'reference' in model or 'checked_objective' in case:
            objective = rational(case.get('checked_objective'))
        if not legacy or 'objective_samples' in case:
            values = case.get('objective_samples')
            require(isinstance(values, list) and len(values) == repeats and
                    all((v is None if objective is None else rational(v) == objective) for v in values),
                    'missing or inconsistent checked objective samples')
        checked[case['name']]['checked_objective'] = objective
        if 'reference' in model:
            reference = model['reference']
            require(case.get('reference_minimum') == reference['minimum'], 'published minimum changed')
            error = None
            if claim != 'no_claim':
                evidence = dict(claim=claim, objective=objective)
                if claim == GAP:
                    evidence['global_bound'] = str(Fraction(objective) - Fraction(gap))
                error = reference_error(reference, evidence)
            require(case.get('reference_error') == error, 'inconsistent reference error')
            checked[case['name']]['reference_error'] = error
    total = sum(case['median_seconds'] for case in checked.values())
    proven = sum(case['claim'] in PROVEN for case in checked.values())
    require(type(score.get('proven')) is int and score['proven'] == proven, 'inconsistent coverage count')
    require(type(score.get('median_total_seconds')) in (int, float) and
            math.isclose(score['median_total_seconds'], total, rel_tol=1e-9, abs_tol=1e-12), 'inconsistent total median')
    return {'cases': checked, 'proven': proven, 'seconds': total}


def check_manifest(report, models):
    corpus = report['config'].get('corpus', 'builtin')
    require(corpus in ('builtin', 'public', 'combined'), 'unrecognized corpus')
    if corpus == 'builtin' and 'corpus_sha256' not in report:
        return  # Legacy reports predate public benchmarks.
    manifest = report.get('corpus_manifest')
    require(isinstance(manifest, list) and all(isinstance(row, dict) for row in manifest)
            and manifest_digest(manifest) == report.get('corpus_sha256'), 'invalid corpus manifest')
    if corpus != 'builtin':
        validate_public_manifest(manifest)
    expected = {(split, name): model for split, items in models.items() for name, model in items.items()}
    for row in manifest:
        split, name = row.get('split'), row.get('name')
        require(isinstance(split, str) and isinstance(name, str), 'invalid corpus entry')
        model = expected.pop((split, name), None)
        require(model and model['semantic_sha256'] == row.get('semantic_sha256'), 'corpus model mismatch')
        if row.get('reference') is not None:
            require(corpus != 'builtin', 'unexpected benchmark reference')
            model['reference'] = row['reference']
        else:
            require(corpus != 'public', 'missing benchmark reference')
    require(not expected, 'incomplete corpus manifest')


def inspect_report(path, *, for_release=False):
    path = Path(path).resolve()
    report = load(path)
    require(isinstance(report, dict) and report.get('schema_version') in (1, 2) and report.get('status') == 'completed' and
            report.get('production_modified') is False, 'report is not a completed unpromoted experiment')
    legacy = report['schema_version'] == 1
    require(isinstance(report.get('config'), dict), 'missing experiment config')
    repeats = report['config'].get('repeats')
    require(type(repeats) is int and POLICY['minimum_repeats'] <= repeats <= 20,
            'release requires at least five repetitions; lightweight development runs cannot publish')
    retained, baseline = report.get('retained'), report.get('baseline')
    require(isinstance(baseline, dict), 'missing baseline evaluation')
    identity = candidate_identity(retained)
    baseline_identity = candidate_identity(baseline.get('candidate'))
    require(identity != baseline_identity, 'baseline retained; no improved candidate to publish')
    rounds = report.get('rounds')
    require(isinstance(rounds, list) and all(isinstance(row, dict) for row in rounds), 'invalid candidate rounds')
    selected = [row for row in rounds if row.get('candidate') == retained and row.get('selected_on_train') is True]
    require(len(selected) == 1, 'retained candidate has no unique selected training evaluation')
    protected = report.get('protected_inputs_sha256')
    require(isinstance(protected, dict), 'missing frozen experiment inputs')
    checker = path.parent / 'executables' / 'oa-check'
    checker_sha = report.get('checker_sha256')
    require(protected.get(str(checker)) == checker_sha and digest(checker) == checker_sha, 'checker hash mismatch')
    models = {}
    for split in ('train', 'holdout'):
        frozen = {name: expected for name, expected in protected.items()
                  if Path(name).parent == path.parent / split and Path(name).suffix == '.json'}
        require(len(frozen) >= POLICY['minimum_cases_per_split'], f'incomplete {split} corpus')
        file_hashes(frozen)
        models[split] = {}
        for filename, expected in frozen.items():
            name = Path(filename).stem
            require(NAME.fullmatch(name), 'invalid case name')
            problem = load(filename)
            family, semantic_hash = model_scope(problem)
            models[split][name] = {'family': family, 'sense': objective_sense(problem),
                                   'model_sha256': expected, 'semantic_sha256': semantic_hash}
    check_manifest(report, models)
    train_hashes = {value['semantic_sha256'] for value in models['train'].values()}
    holdout_hashes = {value['semantic_sha256'] for value in models['holdout'].values()}
    require(len(train_hashes) == len(models['train']) and len(holdout_hashes) == len(models['holdout']) and
            not train_hashes & holdout_hashes, 'training/holdout cases must be distinct mathematical models')
    comparisons = {}
    for split, before, after in (
        ('train', baseline.get('train'), selected[0].get('train')),
        ('holdout', report.get('baseline_holdout'), report.get('finalist_holdout')),
    ):
        before = checked_score(before, models[split], repeats, legacy=legacy)
        after = checked_score(after, models[split], repeats, legacy=legacy)
        # Keep old reports readable for historical analyses. They did not
        # record non-public incumbent values, so cannot justify that promotion.
        if legacy and for_release:
            require(all(row['claim'] not in ('exact_feasible', GAP) or 'reference' in row
                        for score in (before, after) for row in score['cases'].values()),
                    'legacy report lacks checked objective history for release; rerun the experiment')
        require(all(no_weaker(before['cases'][name], row) for name, row in after['cases'].items()),
                f'{split} certificate guarantee regressed or contradicted the baseline')
        comparisons[split] = {'baseline': before, 'candidate': after}
    train, holdout = comparisons['train'], comparisons['holdout']
    require(any(better_guarantee(train['baseline']['cases'][name], row) for name, row in train['candidate']['cases'].items()) or
            train['candidate']['seconds'] <= train['baseline']['seconds'] * (1 - POLICY['minimum_speedup']),
            'candidate does not pass the fixed training improvement gate')
    require(holdout['candidate']['seconds'] <= holdout['baseline']['seconds'] * (1 + POLICY['maximum_holdout_slowdown']),
            'candidate exceeds the fixed holdout slowdown gate')
    return {'report': {'path': str(path), 'sha256': digest(path)}, 'candidate': identity,
            'candidate_artifacts': retained['files'], 'development_command': retained['command'],
            'baseline': baseline_identity, 'checker': {'path': str(checker), 'sha256': checker_sha},
            'evaluations': comparisons}


def checked_regressions(results, experiment):
    require(isinstance(results, dict) and results.get('schema_version') == 1, 'invalid CI regression record')
    for name, expected in (('report_sha256', experiment['report']['sha256']), ('candidate', experiment['candidate']),
                           ('checker_sha256', experiment['checker']['sha256'])):
        require(results.get(name) == expected, f'regression record is not bound to the evaluated {name}')
    suites = results.get('suites')
    require(isinstance(suites, list), 'missing independent regression suites')
    names = set()
    for suite in suites:
        require(isinstance(suite, dict) and isinstance(suite.get('name'), str) and suite['name'] not in names,
                'duplicate or malformed regression suite')
        names.add(suite['name'])
        require(suite.get('status') == 'passed' and type(suite.get('exit_code')) is int and suite['exit_code'] == 0 and
                type(suite.get('passed')) is int and suite['passed'] > 0 and
                type(suite.get('failed')) is int and suite['failed'] == 0, 'regression suite did not pass')
        command = suite.get('command')
        require(isinstance(command, list) and command and all(isinstance(arg, str) and arg for arg in command),
                'missing regression command')
        file_hashes(suite.get('test_sources'))
        log = suite.get('log')
        require(isinstance(log, dict) and set(log) == {'path', 'sha256'}, 'missing regression log')
        file_hashes({log['path']: log['sha256']})
    require(REQUIRED_SUITES <= names, 'required independent regression suites are missing')
    return suites


def attest(report_path, regressions_path, key):
    experiment = inspect_report(report_path, for_release=True)
    results = load(regressions_path)
    suites = checked_regressions(results, experiment)
    return sign({'schema_version': 1, 'kind': 'rsi-regression-receipt',
                 'report_sha256': experiment['report']['sha256'], 'candidate': experiment['candidate'],
                 'checker_sha256': experiment['checker']['sha256'], 'suites': suites,
                 'regression_record': {'path': str(Path(regressions_path).resolve()), 'sha256': digest(regressions_path)}}, key)


def prepare(report_path, receipt_path, key, *, solver_id, families, claims, previous_path=None):
    require(isinstance(solver_id, str) and NAME.fullmatch(solver_id), 'invalid internal solver id')
    families, claims = set(families), set(claims)
    require(families and families <= SUPPORTED, 'unsupported release family; a label cannot extend measured scope')
    require(claims and claims <= CLAIMS, 'unsupported release claim')
    experiment = inspect_report(report_path, for_release=True)
    receipt = authenticated(load(receipt_path), key, 'rsi-regression-receipt')
    checked_regressions(receipt, experiment)
    record = receipt['regression_record']
    require(digest(record['path']) == record['sha256'], 'authenticated regression record changed')
    scope = {}
    guarantees = {}
    for split, comparison in experiment['evaluations'].items():
        rows = comparison['candidate']['cases']
        require(families <= {row['family'] for row in rows.values()}, f'{split} does not cover requested families')
        observed = {row['claim'] for row in rows.values() if row['family'] in families}
        require(claims <= observed, f'{split} does not support requested claims')
        guarantees[split] = {row['semantic_sha256']: {key: row[key] for key in
                             ('family', 'claim', 'sense', 'checked_objective', 'absolute_gap', 'reference_error') if key in row}
                             for row in rows.values() if row['family'] in families}
    for family in sorted(families):
        observed = []
        for split in ('train', 'holdout'):
            observed.append({row['claim'] for row in experiment['evaluations'][split]['candidate']['cases'].values()
                             if row['family'] == family})
        scope[family] = sorted(claims & observed[0] & observed[1])
        require(scope[family], f'no supported release claims for {family}')
    previous = None
    if previous_path is not None:
        previous = authenticated(load(previous_path), key, 'rsi-release-manifest')
        require(previous.get('solver_id') == solver_id, 'previous manifest belongs to another solver')
        require(previous.get('assurance') == 'independent_exact_certificate_checker' and
                previous.get('formal_verification') is False, 'cannot silently downgrade the previous assurance level')
        require(previous.get('checker_sha256') == experiment['checker']['sha256'], 'checker upgrades require separate release governance')
        require(previous.get('candidate') == experiment['baseline'], 'experiment baseline is not the previous released candidate')
        require(set(previous['scope']) <= families and all(set(old) <= set(scope[family]) for family, old in previous['scope'].items()),
                'release scope or accepted claims would shrink')
        for split, old_cases in previous['case_guarantees'].items():
            for model_hash, old in old_cases.items():
                new = guarantees.get(split, {}).get(model_hash)
                require(new is not None and new['family'] == old['family'] and no_weaker(old, new),
                        'previous release case guarantee was removed or weakened')
    payload = {'schema_version': 1, 'kind': 'rsi-release-manifest', 'solver_id': solver_id,
               'sequence': previous['sequence'] + 1 if previous is not None else 1,
               'scope': scope, 'candidate': experiment['candidate'], 'candidate_artifacts': experiment['candidate_artifacts'],
               'development_command': experiment['development_command'], 'checker_sha256': experiment['checker']['sha256'],
               'report': experiment['report'], 'regression_receipt': {'path': str(Path(receipt_path).resolve()), 'sha256': digest(receipt_path)},
               'previous_manifest_sha256': digest(previous_path) if previous_path is not None else None,
               'case_guarantees': guarantees, 'release_policy': POLICY,
               'assurance': 'independent_exact_certificate_checker', 'formal_verification': False,
               'distribution': 'reviewed_implementation_compiled_into_product_release',
               'runtime_dynamic_loading': False, 'production_modified': False}
    return sign(payload, key)


def write_new(path, document):
    # Refuse to overwrite an existing receipt/manifest, including a symlink.
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(document, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write('\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    for name in ('attest', 'prepare'):
        command = commands.add_parser(name)
        command.add_argument('--report', type=Path, required=True)
        command.add_argument('--key-file', type=Path, required=True)
        command.add_argument('--output', type=Path, required=True)
        if name == 'attest':
            command.add_argument('--regressions', type=Path, required=True)
        else:
            command.add_argument('--receipt', type=Path, required=True)
            command.add_argument('--solver-id', required=True)
            command.add_argument('--family', action='append', choices=sorted(SUPPORTED), required=True)
            command.add_argument('--claim', action='append', choices=sorted(CLAIMS), required=True)
            command.add_argument('--previous', type=Path)
    args = parser.parse_args(argv)
    key = key_bytes(args.key_file)
    if args.action == 'attest':
        result = attest(args.report, args.regressions, key)
    else:
        result = prepare(args.report, args.receipt, key, solver_id=args.solver_id,
                         families=args.family, claims=args.claim, previous_path=args.previous)
    write_new(args.output, result)
    print(json.dumps({'status': 'prepared', 'kind': result['payload']['kind'], 'output': str(args.output),
                      'production_modified': False}))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as error:
        print(f'Release gate rejected: {error}', file=sys.stderr)
        raise SystemExit(1)

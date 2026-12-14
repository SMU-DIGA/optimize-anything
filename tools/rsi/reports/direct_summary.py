"""Validate the direct default-policy measurements and render the shared chart and tables."""
import csv
from dataclasses import dataclass
from html import escape
import json
import math
from pathlib import Path
import re
from statistics import median

from . import history_path

if __package__ == 'reports':  # Invoked by tools/rsi/html_report.py
    from protocol import EXACT, no_weaker
else:
    from ..protocol import EXACT, no_weaker

FIELDS = ('build entry stage order split name family claim sense checked_objective absolute_gap '
          'reference_error median_seconds samples_seconds semantic_sha256 binary_sha256 checker_sha256').split()
STAGES = ('product', 'v2', 'v3')
V4_STAGES = ('product', 'v3', 'v4')
ENTRIES = ('oa', 'oa-solver-lab')
BUILDS = ('1', '2')
TRIM = {'miplib3-markshare1', 'miplib3-flugpl'}
QUALITY = ('claim', 'checked_objective', 'absolute_gap', 'reference_error')
REFERENCE = Path(__file__).resolve().parents[3] / 'docs/scaling/expanded/cross-family.csv'


def load(path, stages=STAGES):
    # The product regression fixture pins each original input and checked result
    # without requiring the private benchmark cache on the documentation runner.
    with REFERENCE.open(newline='') as f:
        fixtures = {row['name']: row for row in csv.DictReader(f)}
    if len(fixtures) != 45 or not TRIM <= fixtures.keys():
        raise ValueError('Expected the 45-case product regression fixture')
    order = {name: i for i, name in enumerate(fixtures)}
    timings, results, binaries, checkers = {}, {}, {}, {}
    with Path(path).open(newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError('Unexpected direct comparison columns')
        for row in reader:
            if None in row or None in row.values():
                raise ValueError('Malformed direct comparison row')
            build, entry, stage, name = (row[k] for k in ('build', 'entry', 'stage', 'name'))
            key = build, entry, stage, name
            case = fixtures.get(name)
            if (key in timings or build not in BUILDS or entry not in ENTRIES or stage not in stages
                    or not case or any(row[k] != case[k] for k in ('semantic_sha256', 'family', 'split', 'sense'))):
                raise ValueError(f'Unexpected or duplicate measurement {key}')
            position = (stages.index(stage) - order[name]) % 3
            if row['order'] != str(position + 1 if build == '1' else 3 - position):
                raise ValueError(f'Unexpected execution order {key}')
            for store, identity, digest in [(binaries, key[:3], row['binary_sha256']),
                                            (checkers, build, row['checker_sha256'])]:
                if not re.fullmatch('[a-f0-9]{64}', digest) or store.setdefault(identity, digest) != digest:
                    raise ValueError(f'Inconsistent executable identity {key}')
            times = json.loads(row['samples_seconds'])
            if (not isinstance(times, list) or len(times) != 5
                    or any(type(t) not in (float, int) or not 0 < t <= 30 for t in times)
                    or not math.isclose(median(times), float(row['median_seconds']), rel_tol=1e-12)):
                raise ValueError(f'Invalid timing data {key}')
            timings[key] = 1000 * median(times)
            result = {k: row[k] or None for k in (*QUALITY, 'sense')}
            if results.setdefault((name, stage), result) != result:
                raise ValueError(f'CLI, lab or rebuild results disagree for {name} {stage}')
    if len(timings) != 2 * 2 * 3 * 45:
        raise ValueError('Incomplete direct comparison')
    for build in BUILDS:
        hashes = {sha for (b, _, _), sha in binaries.items() if b == build}
        if len(hashes) != 6 or checkers[build] in hashes:
            raise ValueError(f'Expected six distinct solvers and an independent checker in build {build}')
    for name, case in fixtures.items():
        a, b, c = (results[name, stage] for stage in stages)
        if (any((a[k] or '') != case['candidate_' + k] for k in QUALITY)
                or not (a['claim'] == b['claim'] == c['claim'])
                or not no_weaker(a, b) or not no_weaker(b, c)):
            raise ValueError(f'Review changed evidence or objective on {name}')
    return timings, fixtures


@dataclass(frozen=True)
class CliChange:
    before: float
    after: float
    faster: int
    slower: int
    median_reduction: float

    @property
    def saved(self):
        return self.before - self.after

    @property
    def reduction(self):
        return self.saved / self.before


def cli_changes(times, cases, candidate='v3', baseline='product'):
    """Compare CLI builds directly, keeping each build separate."""
    legacy = {name for name in cases if name.startswith('miplib3-')}
    if len(legacy) != 4 or len(cases) != 45:
        raise ValueError('Review the CLI workload split')

    def measure(build, names):
        pairs = [(times[build, 'oa', baseline, n], times[build, 'oa', candidate, n]) for n in names]
        return CliChange(sum(a for a, b in pairs), sum(b for a, b in pairs),
                         sum(a > b for a, b in pairs), sum(a < b for a, b in pairs),
                         median(1 - b / a for a, b in pairs))

    return {key: [measure(build, names) for build in BUILDS] for key, names in (
        ('all', cases), ('miplib3', sorted(legacy)), ('other', [n for n in cases if n not in legacy]))}


def concentration(changes, lang):
    first, second = (part.saved / total.saved for part, total in zip(changes['miplib3'], changes['all']))
    a, b = changes['other']
    if lang == 'en':
        return (f'Four MIPLIB 3 cases account for {first:.2%} and {second:.2%} of net CLI time saved '
                f'from product to v3. The other 41 together took {a.reduction:.2%} and {b.reduction:.2%} less time.')
    return (f'从原版到 v3，4 道 MIPLIB 3 题贡献了两次测试中 CLI 净节省时间的 {first:.2%} 和 {second:.2%}。'
            f'其余 41 题合计用时分别下降 {a.reduction:.2%} 和 {b.reduction:.2%}。')


def v4_defaults(directory, lang):
    """Show the direct comparison separately from the fixed-policy RSI run."""
    times, cases = load(history_path(directory, 'rsi-defaults-v4.csv'), V4_STAGES)
    en = lang == 'en'
    title = 'Default settings · 45 cases (ms)' if en else '默认参数 · 45 题合计用时（毫秒）'
    header = ['Entry · build', 'Product', 'v3', 'v4', 'Product → v4', 'v3 → v4'] if en else [
        '入口 · 构建', '原版', 'v3', 'v4', '原版 → v4', 'v3 → v4']
    rows = []
    for entry, label in zip(ENTRIES, ('CLI', 'Lab' if en else '实验入口')):
        for build in BUILDS:
            total = [sum(times[build, entry, stage, name] for name in cases) for stage in V4_STAGES]
            cells = ''.join(f'<td>{v:,.2f}</td>' for v in total)
            cells += ''.join(f'<td>{total[2]/v-1:+.2%}</td>' for v in total[:2])
            rows.append(f'<tr><th scope="row">{label} · {build}</th>{cells}</tr>')
    return table(header, rows, title)


def table(headers, rows, title):
    head = ''.join(f'<th scope="col">{label}</th>' for label in headers)
    return (f'<div class="table-wrap" role="region" tabindex="0" aria-label="{title}">'
            f'<table class="measurements"><thead><tr>{head}</tr></thead><tbody>\n'
            + '\n'.join(rows) + '\n</tbody></table></div>')


def paired_cli(directory, lang):
    """Verify the interleaved follow-up against the checked three-way comparison."""
    with (directory / 'rsi-defaults.csv').open(newline='') as f:
        original = {(r['build'], r['stage'], r['name']): r for r in csv.DictReader(f)
                    if r['entry'] == 'oa' and r['stage'] in ('v2', 'v3')}
    names = [n for b, s, n in original if b == '1' and s == 'v2']
    order = {name: i for i, name in enumerate(names)}
    samples = {k: {} for k in original}
    with (directory / 'rsi-paired.csv').open(newline='') as f:
        for row in csv.DictReader(f):
            pair = int(row.pop('pair'))
            key = build, stage, name = row['build'], row['stage'], row['name']
            expected = original[key]
            first = 'v2' if (order[name] + int(build) + pair - 1) % 2 else 'v3'
            if (pair not in range(1, 7) or pair in samples[key]
                    or row['order'] != ('1' if first == stage else '2')
                    or any(row[k] != v for k, v in expected.items()
                           if k not in ('samples_seconds', 'median_seconds', 'order'))):
                raise ValueError(f'Inconsistent paired CLI result on {key}')
            t = float(row['median_seconds'])
            if not 0 < t <= 30 or json.loads(row['samples_seconds']) != [t]:
                raise ValueError(f'Invalid paired timing for {key}')
            samples[key][pair] = t
    if len(samples) != 180 or len(order) != 45 or any(len(v) != 6 for v in samples.values()):
        raise ValueError('Incomplete paired CLI experiment')

    def time(build, stage, data):
        return 1000 * sum(median(data[build, stage, n].values()) for n in order)

    def savings(data):
        return [1 - time(b, 'v3', data) / time(b, 'v2', data) for b in ('1', '2')]

    initial = {k: {1: float(r['median_seconds'])} for k, r in original.items()}
    a, b = savings(initial)
    c, d = savings(samples)
    if lang == 'zh':
        return (f'<strong>单看 v2 到 v3，CLI 的耗时降幅为 {a:.2%} 和 {b:.2%}。</strong>'
                f'两次构建的结果差异较大。为检查运行顺序的影响，我们用相同的二进制文件另测全部 45 题，'
                f'每题每次构建交替执行 6 对，每版各先跑 3 次。按同样方法汇总，耗时分别降低 {c:.2%} 和 {d:.2%}。'
                '这 1,080 次补测单独统计，不参与候选筛选。')
    return (f'<strong>CLI time fell by {a:.2%} and {b:.2%} from v2 to v3.</strong> '
            'Given the variation, we tested sensitivity to run order with the same binaries on all 45 cases. '
            'For each case and build, we ran six pairs, alternating which version went first. '
            f'The sum of medians fell by {c:.2%} and {d:.2%}. '
            'These 1,080 additional calls were separate from candidate selection.')


def chart(times, cases, lang, directory):
    """Draw both entry points on the same zero-based scale, with values in milliseconds."""
    totals = {(entry, build): [sum(times[build, entry, stage, case] for case in cases)
                               for stage in STAGES] for entry in ENTRIES for build in BUILDS}
    ceiling = math.ceil(max(max(values) for values in totals.values()) / 500) * 500
    english = lang == 'en'
    caption = ('Sum of 45 case medians in milliseconds · Lower is faster' if english
               else '45 题耗时中位数之和（毫秒） · 越低越快')
    labels = ('Product' if english else '原版', 'v2', 'v3')
    builds = ('Initial', 'Rebuild') if english else ('首测', '重建')
    titles = ('CLI · oa solve', ('Lab' if english else '实验入口') + ' · oa-solver-lab')
    xs = (112, 215, 318)

    def y(ms):
        return 116 - 100 * ms / ceiling

    def panel(entry, title):
        parts, alt = [], [title, caption, ' → '.join(labels)]
        for value in (0, ceiling / 2, ceiling):
            parts.append(f'<path d="M48 {y(value):.1f}H348" stroke="#cddadd"/>'
                         f'<text x="40" y="{y(value)+5:.1f}" text-anchor="end">{value:g}</text>')
        for x, label in zip(xs, labels):
            parts.append(f'<text x="{x}" y="137" font-weight="600">{label}</text>')
        # Keep values below the plot so two nearly coincident builds are readable.
        for i, build in enumerate(BUILDS):
            values = totals[entry, build]
            alt.append(builds[i] + ' ' + ' / '.join(f'{v:.2f}' for v in values))
            row, color = (160, '#285275') if i == 0 else (182, '#006c5a')
            dash = '' if i == 0 else ' stroke-dasharray="6 4"'
            points = ' '.join(f'{x},{y(v):.2f}' for x, v in zip(xs, values))
            parts.append(f'<g fill="{color}" font-weight="600">'
                         f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.5"{dash}/>'
                         f'<text x="65" y="{row}" text-anchor="end" font-size="13">{builds[i]}</text>')
            for x, v in zip(xs, values):
                parts.append(f'<text x="{x}" y="{row}">{v:.2f}</text>')
            for x, cy in [(12, row - 5)] + [(x, y(v)) for x, v in zip(xs, values)]:
                if i == 0:
                    parts.append(f'<circle cx="{x}" cy="{cy:.2f}" r="4"/>')
                else:
                    parts.append(f'<rect x="{x-6}" y="{cy-6:.2f}" width="12" height="12" '
                                 f'fill="none" stroke="{color}" stroke-width="2"/>')
            parts.append('</g>')
        return (f'<div style="min-width:0;text-align:center"><strong>{title}</strong>'
                f'<svg viewBox="0 0 360 192" style="display:block;width:100%;max-width:460px;margin:auto" '
                f'role="img" aria-label="{escape(" · ".join(alt))}" text-anchor="middle" font-size="15" '
                f'fill="#425969">{"".join(parts)}</svg></div>')

    variation = paired_cli(directory, lang)
    impact = concentration(cli_changes(times, cases), lang)
    return ('<figure style="margin:16px 0;break-inside:avoid">'
            f'<figcaption class="note" style="margin-bottom:10px">{caption}</figcaption>'
            '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,325px),1fr));gap:20px">'
            + ''.join(panel(entry, title) for entry, title in zip(ENTRIES, titles))
            + f'</div><p style="margin-top:10px">{impact}</p>'
            + f'<p class="note" style="margin-top:10px">{variation}</p></figure>')


def render(path, lang):
    if lang not in ('en', 'zh'):
        raise ValueError('Unsupported report language')
    times, cases = load(path)

    def t(english, chinese):
        return english if lang == 'en' else chinese

    def change(before, after):
        return f'{after / before - 1:+.2%}'

    keys = {'oa': 'CLI', 'oa-solver-lab': t('Lab', '实验入口')}
    trimmed = [name for name in cases if name not in TRIM]
    summary, details = [], []
    for entry in ENTRIES:
        for build in BUILDS:
            base, v2, v3 = ({n: times[build, entry, stage, n] for n in cases} for stage in STAGES)
            first = sum(base.values())
            for stage, candidate in [('v2', v2), ('v3', v3)]:
                total = sum(candidate.values())
                fast = sum(candidate[n] < base[n] for n in cases)
                slow = sum(candidate[n] > base[n] for n in cases)
                rest = change(sum(base[n] for n in trimmed), sum(candidate[n] for n in trimmed))
                summary.append(f'<tr><th scope="row">{keys[entry]} · {build}</th><td>{first:,.2f}</td>'
                               f'<td>{stage}</td><td>{total:,.2f}</td><td>{change(first, total)}</td>'
                               f'<td>{fast} / {slow}</td><td>{rest}</td></tr>')

        def pair(name, stage):
            return ' / '.join(f'{times[b, entry, stage, name]:.3f}' for b in BUILDS)

        title = keys[entry] + t(' · 45 case medians (ms)', ' · 45 道题的耗时中位数（ms）')
        rows = []
        for name, case in cases.items():
            claim = case['candidate_claim']
            if claim in EXACT:
                proof = t('Infeasible', '不可行') if 'infeasible' in claim else t('Optimal', '最优')
            else:
                proof = {'exact_feasible': t('Feasible', '仅可行'), 'no_claim': t('No claim', '无结论')}[claim]
            values = ''.join(f'<td>{pair(name, stage)}</td>' for stage in STAGES)
            rows.append(f'<tr><th scope="row">{escape(name)}</th>{values}<td>{proof}</td></tr>')
        headers = [t('Case', '题目'), t('Product', '原版'), 'v2', 'v3', t('Proof', '证书')]
        note = t('Each cell shows build 1 / build 2. All three versions returned the same proof level per case.',
                 '每格依次列出首次构建和独立重建的耗时。三个版本在每题上的证书等级相同。')
        details.append(f'<details><summary>{title}</summary><p class="note">{note}</p>'
                       + table(headers, rows, title) + '</details>')

    headers = [t('Entry · build', '入口 · 构建'), t('Product (ms)', '原版（ms）'), t('Version', '版本'),
               t('Total (ms)', '合计（ms）'), t('Change', '变化'), t('Faster / slower', '变快 / 变慢'),
               t('Change on 43', '其余 43 题')]
    note = t('Each row compares the candidate with the product in the same build. Totals sum per-case medians. '
             'Negative values mean less time. The last column excludes MARKSHARE1 and FLUGPL.',
             '每行以同次构建的原版为基准，合计值是逐题耗时中位数之和。负数表示用时减少，最后一列为去掉 MARKSHARE1 和 FLUGPL 后的耗时变化。')
    claims = [case['candidate_claim'] for case in cases.values()]
    optimal = sum(c in EXACT and 'optimal' in c for c in claims)
    infeasible = sum('infeasible' in c for c in claims)
    feasible, unknown = claims.count('exact_feasible'), claims.count('no_claim')
    quality = t(f'Each version proved {optimal} optima and {infeasible} infeasible models. '
                f'{feasible} cases had feasibility proofs only and {unknown} remained unresolved.',
                f'三个版本均证明 {optimal} 题最优、{infeasible} 题不可行，另有 {feasible} 题只证明可行，{unknown} 题无结论。')
    return '\n'.join([chart(times, cases, lang, Path(path).parent), table(headers, summary, t('Default-policy comparison', '默认策略对照')),
                      f'<p class="note">{note}</p>', f'<p>{quality}</p>', *details])

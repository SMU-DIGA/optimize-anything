#!/usr/bin/env python3
"""Refresh both project pages and optionally build a standalone GitHub Pages tree."""
import argparse
import csv
import html
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import urlsplit

from rsi.reports.direct_summary import render as direct_render, v4_defaults
from rsi.reports import domain_report, history_path, progress, proof_rounds, round_chart, v5_report, v6_report, v7_report
from scaling import round4
from project.intro import introduction
from project.mission import research_plan
from project.impact import external_context, impact, published_results, reference_gains
from project import benchmarks as project_benchmarks
from project import matched as project_matched
from project import validation as project_validation

ROOT = Path(__file__).resolve().parents[1]
PAGES = {
    'en': ('docs/project/index.html', 'docs/plan.md'),
    'zh': ('docs/project/index.zh-CN.html', 'docs/plan.zh-CN.md'),
}
REPORTS = {'en': 'docs/rsi.en.html', 'zh': 'docs/rsi.html'}
PUBLISHED = {
    PAGES['en'][0]: 'index.html',
    PAGES['zh'][0]: 'zh.html',
    REPORTS['en']: 'docs/rsi.html',
    REPORTS['zh']: 'docs/rsi.zh.html',
}
FAMILIES = {
    'path': ('Path', '路径'), 'blocks': ('Rational blocks', '有理数分块'),
    'transport': ('Transport', '平衡运输'), 'unbalanced': ('Infeasible transport', '供需矛盾'),
    'sparse': ('Random sparse', '随机稀疏'), 'dense': ('Random dense', '随机稠密'),
    'boundary': ('Size limits', '维度边界'),
}
EVIDENCE = ROOT / 'docs/scaling/expanded'
COMMERCIAL = ROOT / 'docs/scaling/commercial'
JOURNAL = COMMERCIAL / 'matched.jsonl'
REPLAY = COMMERCIAL / 'round4.jsonl'


def tasks(plan, lang):
    groups = []
    for line in plan.splitlines():
        if re.match(r'### (?:第\S+阶段|Phase \d+) · ', line):
            groups.append((line[4:], []))
        if not line.startswith(('- [x] ', '- [ ] ')):
            continue
        match = re.fullmatch(r'- \[([x ])\] \*\*(.+?)\*\* (.+)', line)
        if not groups or not match:
            raise ValueError(f'Unrecognized task: {line}')
        state, name, body = match.groups()
        # Only render the displayed text of source references on the hosted site.
        body = html.escape(re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', body))
        body = re.sub(r'`([^`]+)`', r'<code>\1</code>', body)
        status, label = ('done', '已完成') if state == 'x' else ('todo', '待完成')
        if lang == 'en':
            label = 'Done' if state == 'x' else 'Open'
        name = name.rstrip('。.')
        groups[-1][1].append(
            f'  <details class="task" data-status="{status}"><summary>'
            f'<span class="state">{label}</span><span>{html.escape(name)}</span>'
            f'</summary><p>{body}</p></details>')
    if not groups or any(not items for _, items in groups):
        raise ValueError('Missing plan sections')
    return '\n'.join(f'<div class="task-group">\n  <h3>{html.escape(name)}</h3>\n' +
                     '\n'.join(items) + '\n</div>' for name, items in groups)


def metrics(lang):
    with (EVIDENCE / 'summary.csv').open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if r['seed'] in ('41', '73')]
    if len(rows) != 78 or len({r['input_sha256'] for r in rows}) != 78:
        raise ValueError('Expected 78 distinct evaluation inputs')
    result = []
    for family, labels in FAMILIES.items():
        label = labels[lang == 'zh']
        subset = [r for r in rows if r['family'] == family]
        if len(subset) != (6 if family == 'boundary' else 12):
            raise ValueError(f'Unexpected case count for {family}')
        bars = []
        for side, names in [('baseline', ('Baseline', '旧版')), ('candidate', ('New solver', '新版'))]:
            version = names[lang == 'zh']
            passed = ' proved ' if lang == 'en' else '通过 '
            n = sum(r[side + '_proofs'] == '5' for r in subset)
            bars.append(f'<div class="rate {side}" aria-label="{version}{passed}{n} / {len(subset)}">'
                        f'<div class="track"><span style="width:{n * 100 / len(subset):.4f}%"></span></div>'
                        f'<b>{n}/{len(subset)}</b></div>')
        result.append(f'<div class="pair"><strong>{label}</strong>{"".join(bars)}</div>')
    return '\n'.join(result)


def timing(lang):
    with (EVIDENCE / 'summary.csv').open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream)
                if r['n'] == '1024' and r['seed'] in ('41', '73')]
    result = []
    for family in ('path', 'blocks', 'transport', 'unbalanced'):
        label = FAMILIES[family][lang == 'zh']
        samples = sorted((r for r in rows if r['family'] == family), key=lambda r: r['seed'])
        if [r['seed'] for r in samples] != ['41', '73'] or any(r['candidate_proofs'] != '5' for r in samples):
            raise ValueError('Update the 1,024-variable findings before regenerating')
        times = [float(r['candidate_median_ms']) for r in samples]
        peak = max(float(r['candidate_peak_mib']) for r in samples)
        result.append(f'<tr><td>{label}</td><td>{samples[0]["m"]}</td>'
                      f'<td>{times[0]:.1f}</td><td>{times[1]:.1f}</td><td>{peak:.1f}</td></tr>')
    return '\n'.join(result)


def size_curve(lang, published):
    """Count only whether original MIPLIB dimensions fit hypothetical size limits."""
    with (COMMERCIAL / 'milp-limits.csv').open(newline='') as stream:
        rows = [tuple(map(int, r)) for r in list(csv.reader(stream))[1:]]
    if (len(rows) != 13 or rows[0] != (64, 128, 4, 240)
            or rows[4][2] != 28 or rows[-1][2] != 227):
        raise ValueError('Review the comparison text before changing the dimension screen')
    points, ticks = [], []
    for i, (n, m, count, total) in enumerate(rows):
        if (n, m, total) != (64 << i, 128 << i, 240) or count > total or (i and count < rows[i-1][2]):
            raise ValueError('Unexpected MIPLIB size data')
        points.append(f'{100*i},{total-count}')
        if i % 2 == 0:
            ticks.append(f'<span style="left:{100*i/12:g}%;bottom:{100*count/total:g}%">{count}</span>')
    label = ('MILP variable limit' if lang == 'en' else 'MILP 变量上限')
    alt = ('Models within the variable and constraint limits, out of 240' if lang == 'en'
           else '240 题中原始维度落在变量与约束上限内的题数')
    values = ','.join(str(r[2]) for r in rows)
    needed = ('Additional models needed to match each published count if every fitting model were solved'
              if lang == 'en' else '假设能容纳的题全部解出，要追平公布的解题数，至少还需多容纳的题数')
    targets = ''.join(f'<span>{r["solver"]} <b data-target="{r["solved"]}">{int(r["solved"]) - rows[0][2]}</b></span>'
                      for r in published)
    return f"""<div class="fit-curve">
  <div class="fit-plot" role="img" aria-label="{alt} · 64 × 128 → 4, 1,024 × 2,048 → 28, 262,144 × 524,288 → 227">
    <svg viewBox="0 0 1200 240" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 0H1200 M0 60H1200 M0 120H1200 M0 180H1200 M0 240H1200" stroke="#cfddd9" fill="none" vector-effect="non-scaling-stroke"/>
      <polygon points="0,240 {' '.join(points)} 1200,240" fill="#d8ede5" fill-opacity=".72"/>
      <polyline points="{' '.join(points)}" stroke="#08695b" fill="none" vector-effect="non-scaling-stroke" stroke-width="2.5"/>
    </svg>
    {''.join(ticks)}
    <i hidden></i>
  </div>
  <div class="fit-axis" aria-hidden="true"><span>64</span><span>1,024</span><span>16,384</span><span>262,144</span></div>
  <div class="fit-tools" hidden>
    <label for="size-limit">{label}</label>
    <input id="size-limit" type="range" min="0" max="12" value="0" data-counts="{values}">
    <output for="size-limit"></output>
  </div>
  <div class="capacity-gap" aria-live="polite">{needed}{targets}</div>
</div>"""


def mip_screen(lang, published):
    """Match the original data, checked evidence and independent argument across runs."""
    cases = {}
    names = ('gen-ip002', 'gen-ip054', 'markshare_4_0', 'neos5')
    for stage in ('current', 'v2', 'v3'):
        with (COMMERCIAL / f'miplib2017-{stage}.csv').open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        if tuple(r['name'] for r in rows) != names:
            raise ValueError(f'Unexpected MIPLIB inputs for {stage}')
        for r in rows:
            name = r['name']
            identity = ('source_sha256', 'mps_sha256', 'input_sha256', 'importer_sha256',
                        'n', 'm', 'reference', 'checker_sha256')
            others = cases.setdefault(name, [])
            if others and any(r[k] != others[0][k] for k in identity):
                raise ValueError(f'Inconsistent MIPLIB input or checker for {name}')
            others.append(r)
            if name == 'gen-ip054':
                if (not r['import_status'].startswith('cannot derive finite upper bounds')
                        or r['solve_status'] != 'not_run' or r['claim'] or r['objective']):
                    raise ValueError('Revisit the unbounded domain')
                continue
            if r['import_status'] != 'ok' or not r['input_sha256']:
                raise ValueError(f'Unexpected import failure on {name}')
            if name == 'gen-ip002':
                if (r['solve_status'], r['claim'], r['lp_iterations'], r['objective']) != (
                        'arithmetic_limit', 'no_claim', '2', ''):
                    raise ValueError('Revisit arithmetic limits')
                continue
            if (r['claim'], r['replay'], r['mps_point_check']) != (
                    'exact_feasible', 'accepted', 'passed (HiGHS 1.10.0 reader)'):
                raise ValueError(f'Missing feasibility checks on {name}')
            expected = ('16', 'iteration_limit', '164', '20000')
            if name == 'markshare_4_0':
                expected = (('1', 'iteration_limit', '367', '20000') if stage == 'v3' else
                            ('63', 'node_limit', '512', '16358' if stage == 'current' else '15967'))
            if (r['objective'], r['solve_status'], r['nodes_explored'], r['lp_iterations']) != expected:
                raise ValueError(f'Review the MIPLIB comparison for {stage} on {name}')

    audit = json.loads((COMMERCIAL / 'markshare-audit.json').read_text())
    v3 = cases['markshare_4_0'][-1]
    if (audit['instance'] != v3['name'] or audit['checker_claim'] != v3['claim']
            or any(audit[k] != v3[k] for k in ('source_sha256', 'mps_sha256', 'input_sha256',
                                               'checker_sha256', 'solver_sha256', 'bundle_sha256'))):
        raise ValueError('Independent argument and solver evidence differ')
    proof = audit['independent_audit']
    if tuple(proof[k] for k in ('bits', 'equalities', 'left_subsets', 'right_subsets', 'zero_cost_hits',
                                'lower_bound', 'feasible_cost', 'optimal_value')) != (30, 4, 32768, 32768, 0, 1, 1, 1):
        raise ValueError('Review the residual-sum proof')

    def outcome(r):
        if r['solve_status'] == 'not_run':
            return ('Import blocked · no finite bound', '无法导入 · 缺有限上界')[lang == 'zh']
        if r['solve_status'] == 'arithmetic_limit':
            return ('Arithmetic limit', '触及算术上限')[lang == 'zh']
        stop = {'node_limit': ('node limit', '节点上限'),
                'iteration_limit': ('LP iteration limit', 'LP 迭代上限')}[r['solve_status']]
        excess = int(r['objective']) - int(r['reference'])
        return (f"<b>{r['objective']} (+{excess})</b><small>{stop[0]}</small>" if lang == 'en'
                else f"<b>{r['objective']}（+{excess}）</b><small>{stop[1]}</small>")

    labels = (['Model · vars × rows', 'Minimum', 'Product & v2', 'Experimental v3'] if lang == 'en'
              else ['模型 · 变量 × 行数', '最小值', '产品版与 v2', '实验版 v3'])
    labels += [row['solver'] + ' · ASU' for row in published]
    headers = ''.join(f'<th scope="col">{html.escape(s)}</th>' for s in labels)
    result = [f'<thead><tr>{headers}</tr></thead><tbody>']
    for name, (base, v2, v3) in cases.items():
        if outcome(base) != outcome(v2):
            raise ValueError(f'Split the product and v2 columns for {name}')
        values = [html.escape(base['reference']), outcome(base), outcome(v3)]
        values += [f'{int(row[name])} {"s" if lang == "en" else "秒"}' for row in published]
        cells = ''.join(f'<td data-label="{html.escape(label)}">{value}</td>'
                        for label, value in zip(labels[1:], values))
        result.append(f'<tr><th scope="row">{name}<small>{int(base["n"])} × {int(base["m"])}</small></th>'
                      f'{cells}</tr>')
    result.append('</tbody>')
    return '\n'.join(result)


def render(source, plan, lang):
    published = published_results(COMMERCIAL / 'asu-milp.csv')
    matched = project_matched.results(JOURNAL)
    replay = project_matched.round4_results(REPLAY, matched)
    board = project_matched.scoreboard(matched, replay, lang)
    opening, project = introduction(
        lang, progress.trajectory(lang), progress.headline(lang), progress.render(lang, homepage=True),
        [proof_rounds.render(v, lang, homepage=True) for v in proof_rounds.DATA] +
        [report.render(lang, homepage=True) for report in (v7_report, v6_report, v5_report)],
        impact(ROOT / 'docs', board, lang), project_validation.render(lang))
    sections = {'introduction': opening, 'project': project,
                'research-plan': research_plan(lang),
                'domain-results': domain_report.render(ROOT / 'docs', lang, landing=True),
                'round-chart': round_chart.chart(round_chart.changes(ROOT / 'docs'), lang),
                'v4-defaults': v4_defaults(ROOT / 'docs', lang),
                'round4-results': '<p>' + round_chart.recovery(lang) + '</p>\n'
                                  + project_matched.detail_table(matched, False, lang, replay),
                'matched-mip': project_matched.detail_table(matched, False, lang),
                'matched-lp': project_matched.detail_table(matched, True, lang),
                'matched-time': project_matched.common_timing(matched, lang),
                'external-context': external_context(published, lang),
                'tasks': tasks(plan, lang), 'coverage': metrics(lang), 'timing': timing(lang),
                'size-curve': size_curve(lang, published), 'mip-screen': mip_screen(lang, published),
                'reference-gains': reference_gains(ROOT / 'docs', lang),
                'defaults': direct_render(history_path(ROOT / 'docs', 'rsi-defaults.csv'), lang)}
    for name, content in sections.items():
        start, end = f'<!-- {name} -->', f'<!-- /{name} -->'
        if source.count(start) != 1 or source.count(end) != 1:
            raise ValueError(f'Invalid marker for {name}')
        before, region = source.split(start)
        _, after = region.split(end)
        source = before + start + '\n' + content + '\n' + end + after
    return source


def check_tasks(pages):
    """The two plans must agree on the status of every task in every phase."""
    def groups(page):
        return [re.findall(r'data-status="(done|todo)"', section.split('</div>', 1)[0])
                for section in page.split('<div class="task-group">')[1:]]
    if not groups(pages['en']) or groups(pages['en']) != groups(pages['zh']):
        raise ValueError('Plan translations have different task states or phase sizes')


def published_links(markup, source):
    """Resolve local links from the checked-in page to their public Pages URLs."""
    def rewrite(match):
        url = urlsplit(match[2])
        if url.scheme or url.netloc or not url.path or url.path.startswith('/'):
            return match[0]
        target = posixpath.normpath(posixpath.join(posixpath.dirname(source), url.path))
        target = PUBLISHED.get(target, target)
        if target.startswith('docs/rsi-history/'):
            target = 'docs/' + posixpath.basename(target)
        path = posixpath.relpath(target, posixpath.dirname(PUBLISHED[source]) or '.')
        return match[1] + url._replace(path=path).geturl() + '"'
    return re.sub(r'(\b(?:href|src)=")([^"]+)"', rewrite, markup)


def publish_tree(dest, pages):
    """Publish an explicit list of reader-facing files only. Never copy the checkout."""
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f'Choose an empty directory for the site: {dest}')
    dest.mkdir(parents=True, exist_ok=True)
    (dest / '.nojekyll').touch()
    (dest / 'examples').mkdir()
    model = Path('examples/production.json')
    (dest / model).write_bytes((ROOT / model).read_bytes())
    # Keep the original GitHub Pages download URLs independent of the archive layout.
    (dest / 'docs').mkdir()
    for filename in ('rsi-search-v1.csv', 'rsi-search-v2.csv', 'rsi-search-v3.csv', 'rsi-search-v4.csv',
                     'rsi-defaults.csv', 'rsi-defaults-v4.csv', 'rsi-paired.csv', 'rsi-public-v1.csv'):
        source = history_path(ROOT / 'docs', filename)
        (dest / 'docs' / filename).write_bytes(source.read_bytes())
    for asset in ('project/mark.svg', 'project/landing.css', 'project/plan.js', 'project/plan.css', 'scaling/expanded/scaling.png',
                  'scaling/expanded/summary.csv', 'scaling/expanded/netlib.csv',
                  'scaling/expanded/cross-family.csv', 'scaling/commercial/milp-limits.csv',
                  'scaling/commercial/miplib2017-screen.csv', 'scaling/commercial/miplib2017-current.csv',
                  'scaling/commercial/miplib2017-v2.csv', 'scaling/commercial/miplib2017-v3.csv',
                  'scaling/commercial/netlib-current.csv', 'scaling/commercial/markshare-audit.json',
                  'scaling/commercial/asu-milp.csv', 'scaling/commercial/matched.csv',
                  'scaling/commercial/matched.jsonl',
                  'scaling/commercial/round4.csv', 'scaling/commercial/round4.jsonl',
                  'project/tracks.css', 'project/progress.css',
                  'rsi-tracks/results.csv', 'rsi-tracks/summary.json', 'rsi-tracks/schedule.csv',
                  'project/StE01.lean', 'project/KnapsackV5.lean', 'project/NetlibV6.lean',
                  'project/IntegerV7.lean', 'project/PackingV8.lean', 'project/MixedV10.lean', 'project/validation.css',
                  *('benchmarks/'+item for item in project_benchmarks.ASSETS),
                  *('rsi-v5/'+item for item in v5_report.ASSETS),
                  *('rsi-v6/'+item for item in v6_report.ASSETS),
                  *('rsi-v7/'+item for item in v7_report.ASSETS),
                  *(f'rsi-v{v}/'+item for v in proof_rounds.DATA for item in proof_rounds.ASSETS[v]),
                  *('rsi-validation/'+item for item in project_validation.ASSETS)):
        path = Path('docs') / asset
        (dest / path).parent.mkdir(parents=True, exist_ok=True)
        (dest / path).write_bytes((ROOT / path).read_bytes())
    for lang, page in pages.items():
        english = lang == 'en'
        # Keep plan sources and the older uncompressed SC105 bundle out of the published tree.
        page = re.sub(r'(?:\n[ \t]*)?<a href="\.\./(?:plan(?:\.zh-CN)?\.md|scaling/expanded/sc105-candidate\.json)" download>[^<]+</a>', '', page)
        homepage = PAGES[lang][0]
        (dest / PUBLISHED[homepage]).write_text(published_links(page, homepage))
        report = published_links((ROOT / REPORTS[lang]).read_text(), REPORTS[lang])
        # Preserve the interactive report and replace its source download panel
        # with public navigation. Experiment patches and raw logs stay private.
        back = '../' + PUBLISHED[homepage]
        title = 'Optimize Anything · Project' if english else 'Optimize Anything · 项目主页'
        switch = posixpath.basename(PUBLISHED[REPORTS['zh' if english else 'en']])
        switch_label = '中文' if english else 'English'
        report = re.sub(r'<a [^>]*href="rsi(?:\.zh)?\.html"[^>]*>[^<]*</a>', '', report)
        links = (f'<a href="{back}#progress">{title}</a>'
                 f'<a href="{switch}" hreflang="{"zh-CN" if english else "en"}">{switch_label}</a>')
        report, count = re.subn(r'<div class="files">.*?</div>', f'<div class="files">{links}'
                                + ('<a href="rsi-search-v4.csv">Round 4 data</a><a href="rsi-defaults-v4.csv">v4 defaults</a>'
                                   '<a href="rsi-search-v3.csv">Round 3 data</a><a href="rsi-search-v2.csv">Round 2 data</a><a href="rsi-search-v1.csv">Round 1 data</a><a href="rsi-defaults.csv">v3 defaults</a><a href="rsi-paired.csv">CLI pairs</a>' if english else
                                   '<a href="rsi-search-v4.csv">第 4 轮数据</a><a href="rsi-defaults-v4.csv">v4 默认参数</a>'
                                   '<a href="rsi-search-v3.csv">第 3 轮数据</a><a href="rsi-search-v2.csv">第 2 轮数据</a><a href="rsi-search-v1.csv">第 1 轮数据</a><a href="rsi-defaults.csv">v3 默认参数</a><a href="rsi-paired.csv">CLI 交替测试</a>')
                                + '</div>', report, flags=re.S)
        if count != 1:
            raise ValueError('The RSI report download panel changed')
        report, count = re.subn(r'<body[^>]*>', lambda tag: tag[0] + '\n<div class="page-links">' + links + '</div>', report, count=1)
        if count != 1:
            raise ValueError('Missing report body')
        report = report.replace('</style>', '''
header {position:relative}
.page-links {display:flex;gap:18px;padding:10px 5%;background:#eff6f4;font-size:14px}
.page-links a {color:#08695b}
.page-links a:last-child {margin-left:auto}
@media print {.page-links {display:none}}
</style>''', 1)
        (dest / PUBLISHED[REPORTS[lang]]).write_text(report)
    for page in dest.rglob('*.html'):
        data = page.read_text()
        if any(key in data for key in ('/Users/', 'chatgpt.site', 'file://', 'github_pat_')):
            raise ValueError(f'Found a local or private reference in {page}')
        for href in re.findall(r'(?:href|src)="([^"]+)"', data):
            if href.startswith(('https://', '#')):
                continue
            target = (page.parent / href.split('#')[0]).resolve()
            if not target.is_relative_to(dest.resolve()) or not target.is_file():
                raise ValueError(f'Broken link in {page.name}: {href}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--site', type=Path, help='write a Pages site to a new or empty directory')
    args = parser.parse_args()
    for journal, summary in ((JOURNAL, project_matched.summary_csv(JOURNAL)),
                             (REPLAY, project_matched.summary_csv(REPLAY, round4.validate))):
        path = journal.with_suffix('.csv')
        if args.check:
            if path.read_text() != summary:
                raise SystemExit(f'Stale {path.name}. Run python3 tools/project_page.py')
        else:
            path.write_text(summary)
    pages = {}
    for lang, (filename, plan) in PAGES.items():
        old = (ROOT / filename).read_text()
        for sheet, chart in (
                (project_validation.DATA / project_validation.SHEETS[lang], project_validation.render(lang, sheet=True)),
                *((proof_rounds.DATA[v] / proof_rounds.SHEETS[lang], proof_rounds.render(v, lang, svg=True))
                  for v in proof_rounds.DATA),
                (v7_report.DATA / v7_report.SHEETS[lang], v7_report.render(lang, svg=True)),
                (v6_report.DATA / v6_report.SHEETS[lang], v6_report.render(lang, svg=True)),
                (v5_report.DATA / v5_report.SHEETS[lang], v5_report.render(lang, svg=True))):
            if not sheet.exists() or sheet.read_text() != chart:
                if args.check:
                    raise SystemExit(f'Stale {sheet.name}. Run python3 tools/project_page.py')
                sheet.write_text(chart)
        pages[lang] = render(old, (ROOT / plan).read_text(), lang)
        if args.check and old != pages[lang]:
            raise SystemExit(f'Stale {filename}. Run python3 tools/project_page.py')
    check_tasks(pages)
    if not args.check:
        for lang, data in pages.items():
            path = ROOT / PAGES[lang][0]
            if path.read_text() != data:
                path.write_text(data)
    if args.site:
        publish_tree(args.site, pages)
    print('Both plans, LP measurements, RSI comparisons and the MIPLIB screen are in sync.')


if __name__ == '__main__':
    main()

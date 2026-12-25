#!/usr/bin/env python3
"""Refresh the project pages in both languages and optionally build a standalone GitHub Pages tree."""
import argparse
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import urlsplit

from rsi.reports import history_path, progress, proof_rounds, release, v5_report, v6_report, v7_report
from scaling import round4
from project import intro, impact, comparison
from project import benchmarks as project_benchmarks
from project import matched as project_matched
from project import roadmap as project_roadmap
from project import scorecard as project_scorecard
from project import tracks as project_tracks
from project import validation as project_validation

ROOT = Path(__file__).resolve().parents[1]
PLANS = {'en': 'docs/plan.md', 'zh': 'docs/plan.zh-CN.md'}
REPORTS = {'en': 'docs/rsi.en.html', 'zh': 'docs/rsi.html'}


def page_path(key, lang):
    return 'docs/project/' + intro.filename(key, lang)


def public(key, lang):
    """Pages sit at the site root. The Chinese home page keeps its original address."""
    stem = intro.filename(key, 'en').removesuffix('.html')
    if lang == 'en':
        return stem + '.html'
    return 'zh.html' if key == 'home' else stem + '.zh.html'


PUBLISHED = {
    **{page_path(key, lang): public(key, lang) for key, *_ in intro.SITE for lang in PLANS},
    REPORTS['en']: 'docs/rsi.html',
    REPORTS['zh']: 'docs/rsi.zh.html',
}
# Pages that are now part of the progress page. Their addresses send visitors there.
MERGED = ('evaluation', 'rsi-log', 'solvers')
COMMERCIAL = ROOT / 'docs/scaling/commercial'
JOURNAL = COMMERCIAL / 'matched.jsonl'
REPLAY = COMMERCIAL / 'round4.jsonl'


def check_tasks():
    """Keep the task states and phase sizes in sync across the two plans."""
    def groups(plan):
        phases = []
        for line in plan.splitlines():
            if re.match(r'### (?:第\S+阶段|Phase \d+) · ', line):
                phases.append([])
            if line.startswith(('- [x] ', '- [ ] ')):
                if not phases or not re.fullmatch(r'- \[([x ])\] \*\*(.+?)\*\* (.+)', line):
                    raise ValueError(f'Unrecognized task: {line}')
                phases[-1].append(line[3])
        if not phases or not all(phases):
            raise ValueError('Missing plan sections')
        return phases

    en, zh = (groups((ROOT / plan).read_text()) for plan in PLANS.values())
    if en != zh:
        raise ValueError('Plan translations have different task states or phase sizes')


def crosslink(pages, lang):
    """Sections link to each other by fragment. Point those that moved to their page."""
    ids = {key: set(re.findall(r'\bid="([^"]+)"', page)) for key, page in pages.items()}
    owner = {}
    for key, found in ids.items():
        for name in found:
            owner.setdefault(name, key)

    def resolve(key):
        def rewrite(match):
            name = match['id']
            if name in ids[key] or name not in owner:
                return match[0]
            # An arrow that pointed up or down the page now leads to another page.
            text = re.sub(r'[↓↑](?=(?:</span>)?\s*$)', '→', match['text'])
            return f'{match["head"]}{intro.filename(owner[name], lang)}#{name}{match["tail"]}{text}</a>'
        return re.sub(r'(?P<head><a\b[^>]*\bhref=")#(?P<id>[^"]+)(?P<tail>"[^>]*>)(?P<text>.*?)</a>',
                      rewrite, pages[key], flags=re.S)

    linked = {key: resolve(key) for key in pages}
    # Bookmarks to the former single page keep working. plan.js reads this map on the home page.
    moved = {name: key for name, key in sorted(owner.items()) if key != 'home' and name not in ids['home']}
    script = '<script src="plan.js"></script>'
    if linked['home'].count(script) != 1:
        raise ValueError('Missing the page script')
    data = json.dumps(moved, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    linked['home'] = linked['home'].replace(script, f'<script id="moved" type="application/json">{data}</script>\n{script}')
    return linked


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
                     'rsi-defaults.csv', 'rsi-defaults-v4.csv', 'rsi-paired.csv', 'rsi-public-v1.csv',
                     'quality-time.csv', 'cli-v5.csv', 'native-release.csv', 'native-controls.csv'):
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
                  'project/tracks.css', 'project/progress.css', 'scorecard/scorecard.json',
                  *('peers/'+item for item in ('results.csv', 'summary.json', 'protocol.json', 'run.json',
                                                'trials.jsonl.gz')),
                  'rsi-tracks/results.csv', 'rsi-tracks/summary.json', 'rsi-tracks/schedule.csv',
                  'project/StE01.lean', 'project/KnapsackV5.lean', 'project/NetlibV6.lean',
                  'project/IntegerV7.lean', 'project/PackingV8.lean', 'project/MixedV10.lean', 'project/validation.css',
                  *('comparison/'+item for item in comparison.ASSETS),
                  'rsi-v41/stress.json', 'rsi-v41/stress.csv', 'rsi-v41/stress-protocol.json',
                  *('benchmarks/'+item for item in project_benchmarks.ASSETS),
                  *('benchmarks/tracks/'+item for item in project_tracks.ASSETS),
                  *(f'rsi-v{v}/'+item for v in (12, 14, 16, 19, 21, 23)
                    for item in ('results.csv','summary.json','protocol.json','run.json','trials.jsonl.gz',
                                 'proofs.jsonl.gz','curves.svg','curves.zh-CN.svg')),
                  'rsi-v12/reference.csv', 'rsi-v14/feedback.json', 'rsi-v16/feedback.json', 'rsi-v19/feedback.json',
                  'rsi-v21/feedback.json', 'rsi-v21/instances.csv', 'rsi-v21/tours.svg', 'rsi-v21/tours.zh-CN.svg',
                  *('rsi-v23/'+item for item in ('heldout.csv', 'peers.csv', 'peer.json', 'peer-trials.jsonl.gz')),
                  *(f'rsi-{v}/'+item for v, files in release.ASSETS.items() for item in files),
                  *('rsi-v5/'+item for item in v5_report.ASSETS),
                  *('rsi-v6/'+item for item in v6_report.ASSETS),
                  *('rsi-v7/'+item for item in v7_report.ASSETS),
                  *(f'rsi-v{v}/'+item for v in proof_rounds.DATA for item in proof_rounds.ASSETS[v]),
                  *('rsi-validation/'+item for item in project_validation.ASSETS)):
        path = Path('docs') / asset
        (dest / path).parent.mkdir(parents=True, exist_ok=True)
        (dest / path).write_bytes((ROOT / path).read_bytes())
    for lang, site in pages.items():
        english = lang == 'en'
        for key, page in site.items():
            (dest / public(key, lang)).write_text(published_links(page, page_path(key, lang)))
        target = public('progress', lang)
        for stem in MERGED:
            (dest / target.replace('progress', stem)).write_text(f'''<!doctype html>
<html lang="{'en' if english else 'zh-CN'}">
<head>
  <meta charset="utf-8">
  <title>Optimize Anything · {'Progress' if english else '进展'}</title>
  <link rel="canonical" href="{target}">
  <script>location.replace('{target}' + location.search + location.hash);</script>
  <meta http-equiv="refresh" content="0; url={target}">
</head>
<body><a href="{target}">{'This page moved to Progress' if english else '本页已并入“进展”'}</a></body>
</html>
''')
        report = published_links((ROOT / REPORTS[lang]).read_text(), REPORTS[lang])
        # Preserve the interactive report and replace its source download panel
        # with public navigation. Experiment patches and raw logs stay private.
        title = 'Optimize Anything · Project' if english else 'Optimize Anything · 项目主页'
        log = 'Progress' if english else '进展'
        switch = posixpath.basename(PUBLISHED[REPORTS['zh' if english else 'en']])
        switch_label = '中文' if english else 'English'
        report = re.sub(r'<a [^>]*href="rsi(?:\.zh)?\.html"[^>]*>[^<]*</a>', '', report)
        links = (f'<a href="../{public("home", lang)}">{title}</a>'
                 f'<a href="../{public("progress", lang)}">{log}</a>'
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
    check_tasks()
    impact.check_archive(ROOT / 'docs')
    project_matched.round4_results(REPLAY, project_matched.results(JOURNAL))
    for journal, summary in ((JOURNAL, project_matched.summary_csv(JOURNAL)),
                             (REPLAY, project_matched.summary_csv(REPLAY, round4.validate))):
        path = journal.with_suffix('.csv')
        if not path.exists() or path.read_text() != summary:
            if args.check:
                raise SystemExit(f'Stale {path.name}. Run python3 tools/project_page.py')
            path.write_text(summary)
    feedback = project_scorecard.document()
    if not project_scorecard.OUTPUT.exists() or project_scorecard.OUTPUT.read_text() != feedback:
        if args.check:
            raise SystemExit('Stale scorecard.json. Run python3 tools/project_page.py')
        project_scorecard.OUTPUT.parent.mkdir(exist_ok=True)
        project_scorecard.OUTPUT.write_text(feedback)
    dashboard, cases = comparison.build(check=args.check)
    pages = {}
    for lang in PLANS:
        for sheet, chart in (
                (project_validation.DATA / project_validation.SHEETS[lang], project_validation.render(lang)),
                *((proof_rounds.DATA[v] / proof_rounds.SHEETS[lang], proof_rounds.render(v, lang, svg=True))
                  for v in proof_rounds.DATA),
                (v7_report.DATA / v7_report.SHEETS[lang], v7_report.render(lang, svg=True)),
                (v6_report.DATA / v6_report.SHEETS[lang], v6_report.render(lang, svg=True)),
                (v5_report.DATA / v5_report.SHEETS[lang], v5_report.render(lang, svg=True))):
            if not sheet.exists() or sheet.read_text() != chart:
                if args.check:
                    raise SystemExit(f'Stale {sheet.name}. Run python3 tools/project_page.py')
                sheet.write_text(chart)
        story = progress.parts(lang, homepage=True, roadmap=project_roadmap.render,
                               preview=comparison.inline_dashboard(lang, dashboard, cases))
        pages[lang] = crosslink(intro.render(lang, *story, dashboard), lang)
        for key, data in pages[lang].items():
            path = ROOT / page_path(key, lang)
            if not path.exists() or path.read_text() != data:
                if args.check:
                    raise SystemExit(f'Stale {path.name}. Run python3 tools/project_page.py')
                path.write_text(data)
    if args.site:
        publish_tree(args.site, pages)
    print('Both plans, LP measurements, RSI comparisons and the MIPLIB screen are in sync.')


if __name__ == '__main__':
    main()

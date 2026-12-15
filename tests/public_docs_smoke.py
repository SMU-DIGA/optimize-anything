"""Offline checks for the bilingual documentation, static site and CLI quickstart."""
import csv
from functools import cache
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
OVERVIEWS = ('README.md', 'README.zh-CN.md')
PLANS = ('docs/plan.md', 'docs/plan.zh-CN.md')
HOMEPAGES = ('docs/project/index.html', 'docs/project/index.zh-CN.html')
GUIDES = ('docs/guide.md', 'docs/guide.zh-CN.md')
PAIRS = [
    OVERVIEWS, PLANS, GUIDES,
    ('docs/README.md', 'docs/README.zh-CN.md'),
    ('docs/deployment.md', 'docs/deployment.zh-CN.md'),
    ('docs/benchmarks/README.md', 'docs/benchmarks/README.zh-CN.md'),
    ('docs/benchmarks/cvrp/README.md', 'docs/benchmarks/cvrp/README.zh-CN.md'),
    ('docs/scaling/commercial/README.md', 'docs/scaling/commercial/README.zh-CN.md'),
    ('docs/rsi-tracks/README.md', 'docs/rsi-tracks/README.zh-CN.md'),
    ('docs/rsi-tracks/methods.md', 'docs/rsi-tracks/methods.zh-CN.md'),
    ('docs/rsi-validation/README.md', 'docs/rsi-validation/README.zh-CN.md'),
    ('docs/rsi-v10/README.md', 'docs/rsi-v10/README.zh-CN.md'),
    ('docs/rsi-v9/README.md', 'docs/rsi-v9/README.zh-CN.md'),
    ('docs/rsi-v8/README.md', 'docs/rsi-v8/README.zh-CN.md'),
    ('docs/rsi-v7/README.md', 'docs/rsi-v7/README.zh-CN.md'),
    ('docs/rsi-v6/README.md', 'docs/rsi-v6/README.zh-CN.md'),
    ('docs/rsi-v5/README.md', 'docs/rsi-v5/README.zh-CN.md'),
    *((f'docs/{name}.en.md', f'docs/{name}.md') for name in (
        'optimization-guarantees', 'formal-verification', 'releasing', 'rsi',
        'scaling/README', 'scaling/expanded/README')),
    *((path, path.with_name('README.zh-CN.md')) for path in ROOT.glob('crates/*/README.md')),
]
SITE = 'https://smu-diga.github.io/optimize-anything/'
SOURCE = 'https://github.com/SMU-DIGA/optimize-anything/'
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$', re.M | re.S)


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids, self.links, self.lang = set(), set(), None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'html':
            self.lang = attrs.get('lang')
        if 'id' in attrs:
            self.ids.add(attrs['id'])
        self.links.update(attrs[k] for k in ('href', 'src') if attrs.get(k))


@cache
def document(path):
    text = path.read_text(encoding='utf-8')
    if path.suffix == '.html':
        return Page(text)
    # Only prose contributes Markdown links or headings. Parse explicit HTML anchors too.
    text = FENCE.sub('', text)
    prose = re.sub(r'`[^`\n]+`', '', text)
    page = Page(prose)
    page.links.update(re.findall(r'\]\(\s*<?([^)\s>]+)', prose))
    for heading in re.findall(r'^#{1,6}[ \t]+(.+)$', text, re.M):
        heading = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', heading)
        slug = re.sub(r'[^\w -]', '', heading.strip().lower()).replace(' ', '-')
        name, number = slug, 0
        while name in page.ids:
            number += 1
            name = f'{slug}-{number}'
        page.ids.add(name)
    return page


class PublicDocs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name).resolve()
        subprocess.run([sys.executable, 'tools/project_page.py', '--check', '--site', cls.site],
                       cwd=ROOT, check=True, timeout=30)

    def check_links(self, path):
        for link in document(path).links:
            url = urlsplit(link)
            if link.startswith(SITE):
                target = self.site / (unquote(url.path).removeprefix('/optimize-anything/') or 'index.html')
            elif link.startswith((SOURCE + 'blob/main/', SOURCE + 'tree/main/')):
                target = ROOT / unquote(url.path.split('/main/', 1)[1])
            elif url.scheme or url.netloc:
                continue
            else:
                target = (path.parent / unquote(url.path)).resolve() if url.path else path
            msg = f'{path.name} in {path.parent} links to {link}'
            target = target.resolve()
            self.assertTrue(target.is_relative_to(ROOT) or target.is_relative_to(self.site), msg)
            self.assertTrue(target.exists(), msg)
            if url.fragment and target.suffix in ('.html', '.md'):
                self.assertIn(unquote(url.fragment), document(target).ids, msg)

    def test_document_pairs(self):
        for en, zh in PAIRS:
            for filename, other in ((en, zh), (zh, en)):
                path = ROOT / filename
                with self.subTest(page=path.name, directory=path.parent):
                    self.assertIn(Path(other).name, document(path).links)
                    self.check_links(path)

    def test_site(self):
        # Repository copies link to the archive. Pages keeps the original public CSV URLs.
        for local in (*HOMEPAGES, 'docs/rsi.en.html', 'docs/rsi.html'):
            with self.subTest(local=local):
                self.check_links(ROOT / local)
        for i, lang in enumerate(('en', 'zh-CN')):
            local = document(ROOT / HOMEPAGES[i])
            self.assertEqual(local.lang, lang)
            self.assertIn(Path(HOMEPAGES[1-i]).name, local.links)
            self.assertIn('../' + Path(PLANS[i]).name, local.links)
            self.assertIn(PLANS[i], document(ROOT / OVERVIEWS[i]).links)
        for en, zh in (('index.html', 'zh.html'), ('docs/rsi.html', 'docs/rsi.zh.html')):
            for name, other, lang in ((en, zh, 'en'), (zh, en, 'zh-CN')):
                page = self.site / name
                with self.subTest(page=name):
                    self.assertEqual(document(page).lang, lang)
                    self.assertIn(Path(other).name, document(page).links)
                    self.check_links(page)
                    content = page.read_text()
                    for version, proof in [(8, 'project/PackingV8.lean'), (9, 'rsi-v9/example.lean'),
                                           (10, 'project/MixedV10.lean')]:
                        marker = f'id="round-{version}"'
                        self.assertEqual(content.count(marker), 1)
                        detail = content.split(marker, 1)[1].split('</section>', 1)[0]
                        self.assertEqual(detail.count('<svg role="img"'), 6 if version == 10 else 4)
                        self.assertIn(proof, detail)
                        if version == 10:
                            self.assertIn('rsi-v10/example.lean', detail)
                            self.assertIn('rsi-v10/bounds.csv', detail)
                            original, stress = detail.split('id="stress-10"')
                            self.assertEqual(original.count('<svg role="img"'), 4)
                            self.assertEqual(stress.count('<svg role="img"'), 2)
                            self.assertIn('Criteria missed' if lang == 'en' else '未达门槛', original)
                            for filename in ('protocol.json', 'run.json', 'summary.json', 'results.csv',
                                             'trials.jsonl.gz', 'proofs.jsonl.gz'):
                                self.assertIn(f'rsi-v10/stress/{filename}', stress)
                        if version == 8:
                            self.assertIn('rsi-v8/postcheck.json', detail)
                            self.assertIn('19/20', detail)
                        for asset in ('results.csv', 'protocol.json', 'run.json', 'summary.json',
                                      'trials.jsonl.gz', 'proofs.jsonl.gz',
                                      'curves.svg' if lang == 'en' else 'curves.zh-CN.svg'):
                            self.assertIn(f'rsi-v{version}/{asset}', detail)
                    self.assertEqual(content.count('id="round-7"'), 1)
                    integer = content.split('id="round-7"', 1)[1].split('</section>', 1)[0]
                    self.assertEqual(integer.count('<svg role="img"'), 4)
                    for link in ('IntegerV7.lean', 'rsi-v7/example.lean', 'trials.jsonl.gz',
                                 'proofs.jsonl.gz', 'results.csv', 'markshare_4_0', 'neos5',
                                 'curves.svg' if lang == 'en' else 'curves.zh-CN.svg'):
                        self.assertIn(link, integer)
                    self.assertEqual(content.count('id="round-6"'), 1)
                    current = content.split('id="round-6"', 1)[1].split('</section>', 1)[0]
                    self.assertEqual(current.count('<svg role="img"'), 4)
                    for link in ('NetlibV6.lean', 'rsi-v6/example.lean', 'trials.jsonl.gz', 'proofs.jsonl.gz', 'results.csv',
                                 'curves.svg' if lang == 'en' else 'curves.zh-CN.svg'):
                        self.assertIn(link, current)
                    self.assertEqual(content.count('id="round-5"'), 1)
                    latest = content.split('id="round-5"', 1)[1].split('</section>', 1)[0]
                    self.assertEqual(latest.count('<svg role="img"'), 4)
                    self.assertIn('download="example.lean"', latest)
                    self.assertIn('curves.svg' if lang == 'en' else 'curves.zh-CN.svg', latest)
        for asset in [*(ROOT / 'docs/rsi-v5').iterdir(), *(ROOT / 'docs/rsi-v6').iterdir(),
                      *(ROOT / 'docs/rsi-v7').iterdir(), *(ROOT / 'docs/rsi-v8').iterdir(),
                      *(ROOT / 'docs/rsi-v9').iterdir(), ROOT / 'docs/project/PackingV8.lean',
                      *(ROOT / 'docs/rsi-v10').rglob('*'), ROOT / 'docs/project/MixedV10.lean',
                      ROOT / 'docs/project/IntegerV7.lean',
                      ROOT / 'docs/project/NetlibV6.lean']:
            if asset.suffix in {'.svg', '.csv', '.json', '.lean', '.gz'}:
                self.assertEqual((self.site / asset.relative_to(ROOT)).read_bytes(), asset.read_bytes())
        self.assertEqual((self.site / 'examples/production.json').read_bytes(),
                         (ROOT / 'examples/production.json').read_bytes())
        snapshot = 'docs/scaling/commercial/asu-milp.csv'
        self.assertEqual((self.site / snapshot).read_bytes(), (ROOT / snapshot).read_bytes())
        with (self.site / snapshot).open(newline='') as f:
            solvers = list(csv.DictReader(f))
        for file in ('matched.csv', 'matched.jsonl', 'round4.csv', 'round4.jsonl'):
            target = Path(snapshot).with_name(file)
            self.assertEqual((self.site / target).read_bytes(), (ROOT / target).read_bytes())
        with (self.site / Path(snapshot).with_name('matched.csv')).open(newline='') as f:
            self.assertEqual(len(list(csv.DictReader(f))), 176)
        with (self.site / Path(snapshot).with_name('round4.csv')).open(newline='') as f:
            self.assertEqual(len(list(csv.DictReader(f))), 88)
        for filename, count in [('rsi-search-v4.csv', 180), ('rsi-defaults-v4.csv', 540)]:
            target = Path('docs') / filename
            self.assertEqual((self.site / target).read_bytes(), (ROOT / target).read_bytes())
            with (self.site / target).open(newline='') as f:
                self.assertEqual(len(list(csv.DictReader(f))), count)
        for filename in ('docs/rsi.html', 'docs/rsi.zh.html'):
            page = self.site / filename
            self.assertTrue({'round-4', 'defaults-v4'} <= document(page).ids)
            for i in range(1, 5):
                self.assertIn(f'rsi-search-v{i}.csv', document(page).links)
            self.assertIn('value="v4-1" selected', page.read_text())
            self.assertIn('value="v4-2"', page.read_text())
        for filename in ('index.html', 'zh.html', 'docs/rsi.html', 'docs/rsi.zh.html'):
            page = self.site / filename
            self.assertIn('tracks', document(page).ids)
            self.assertEqual(page.read_text().count('class="proof-row"'), 5)
        for filename, count in [('results.csv', 263), ('schedule.csv', 48)]:
            target = 'docs/rsi-tracks/' + filename
            self.assertEqual((self.site / target).read_bytes(), (ROOT / target).read_bytes())
            with (self.site / target).open(newline='') as f:
                self.assertEqual(len(list(csv.DictReader(f))), count)
        for name in ('rsi-search-v1.csv', 'rsi-search-v2.csv', 'rsi-search-v3.csv', 'rsi-public-v1.csv',
                     'rsi-defaults.csv', 'rsi-paired.csv'):
            self.assertEqual((self.site / 'docs' / name).read_bytes(),
                             (ROOT / 'docs/rsi-history' / name).read_bytes())
        trial_data = Path('docs/rsi-public-v1.csv')
        with (self.site / trial_data).open(newline='') as f:
            train = [row for row in csv.DictReader(f) if row['split'] == 'train']
        totals = []
        for run in ('baseline', 'candidate-1'):
            rows = [row for row in train if row['run'] == run]
            self.assertEqual(len(rows), 23)
            self.assertEqual(sum(row['claim'] in {
                'exact_optimal', 'exact_integer_optimal', 'exact_convex_quadratic_optimal',
                'exact_infeasible'} for row in rows), 19)
            totals.append(sum(float(row['median_ms']) for row in rows))
        reduction = 1 - totals[1] / totals[0]
        self.assertLess(reduction, 0.05)
        proof = Path('docs/project/StE01.lean')
        self.assertEqual((self.site / proof).read_bytes(), (ROOT / proof).read_bytes())
        for name, unit in (('index.html', 's'), ('zh.html', '秒')):
            page = self.site / name
            self.assertTrue({'mission', 'research-plan', 'proof-example', 'proof-replay',
                             'guarantee-levels', 'candidate-review'} <= document(page).ids)
            self.assertIn(str(proof), document(page).links)
            content = page.read_text()
            self.assertNotIn('RSH', content)
            validation = content.split('id="validation"', 1)[1].split('</section>', 1)[0]
            self.assertEqual(validation.count('data-group="validation"'), 7)
            self.assertEqual(validation.count('<svg role="img"'), 14)
            self.assertEqual(validation.count('<table>'), 7)
            for key in ('capacity', 'ring', 'binary', 'qp', 'poly', 'schedule', 'bbob'):
                self.assertIn('sweep-' + key, document(page).ids)
            for asset in (ROOT / 'docs/rsi-validation').iterdir():
                if asset.suffix not in ('.csv', '.json', '.gz', '.svg'):
                    continue
                dest = self.site / asset.relative_to(ROOT)
                self.assertEqual(dest.read_bytes(), asset.read_bytes())
            self.assertTrue({'idea', 'idea-loop', 'idea-trial', 'example'} <= document(page).ids)
            self.assertIn(str(trial_data), document(page).links)
            self.assertIn('class="lab-verdict" href="#round-7"', content)
            self.assertIn('32 to 46' if name == 'index.html' else '32 增至 46', content)
            self.assertIn('<h1>Can AI design' if name == 'index.html' else '<h1>AI 能设计出', content)
            for total in totals:
                self.assertIn(f'{total:.3f} ms', content)
            self.assertIn(f'{reduction:.2%}', content)
            self.assertLess(content.index('id="quickstart"'), content.index('id="example"'))
            mission = content.split('id="mission"', 1)[1].split('</section>', 1)[0]
            goals = re.findall(r'</span>([^<>]+)</a></li>', mission)
            self.assertEqual(len(goals), 4)
            en = name == 'index.html'
            plan = ROOT / PLANS[0 if en else 1]
            self.assertIn(SOURCE + 'blob/main/' + plan.relative_to(ROOT).as_posix(), document(page).links)
            statement = ' '.join(goals) if en else '，'.join(goals) + '。'
            self.assertIn(statement, plan.read_text())
            example = content.split('id="proof-example"', 1)[1].split('</article>', 1)[0]
            self.assertEqual(re.findall(r'<dd>([^<]+)</dd>', example),
                             ['−20/3', '−20/3', '0', '−20/3', '−5', '5/3', '−20/3', '—', '—'])
            self.assertIn('lean StE01.lean', example)
            self.assertTrue({'impact', 'cost-all', 'cost-miplib3', 'cost-other',
                             'four-models', 'capacity', 'matched-netlib', 'matched-method',
                             'round-4', 'defaults-v4', 'earlier', 'external'} <= document(page).ids)
            text = page.read_text()
            comparison = text.split('<!-- round4-results -->')[1].split('<!-- /round4-results -->')[0]
            self.assertEqual(comparison.count('data-label="RSI v4"'), 4)
            chart = text.split('<!-- round-chart -->')[1].split('<!-- /round-chart -->')[0]
            self.assertEqual(chart.count('<polyline '), 2)
            self.assertEqual(chart.count('<circle '), 8)
            for group, count in (('matched-mip', 4), ('matched-lp', 7)):
                table = text.split(f'<!-- {group} -->')[1].split(f'<!-- /{group} -->')[0]
                self.assertEqual(table.count('<th scope="row">'), count)
                for solver in ('COPT 9.0.1', 'HiGHS 1.10.0', 'RSI v3'):
                    self.assertEqual(table.count(f'data-label="{solver}"'), count)
            screen = text.split('<!-- mip-screen -->')[1].split('<!-- /mip-screen -->')[0]
            models = re.findall(r'<tr><th scope="row">([^<]+)<small>.*?</tr>', screen)
            self.assertEqual(models, ['gen-ip002', 'gen-ip054', 'markshare_4_0', 'neos5'])
            for row in solvers:
                self.assertIn(f'{row["solved"]} / 240', text)
                values = re.findall(rf'data-label="{row["solver"]} · ASU">(\d+) {unit}</td>', screen)
                self.assertEqual(values, [row[model] for model in models])

    def test_public_benchmarks(self):
        self.check_routing_benchmark()
        folder = Path('docs/benchmarks')
        population = {'lp': (98, 27, 71, 0), 'mip': (240, 6, 7, 227),
                      'convex': (138, 12, 0, 126), 'nonconvex': (102, 0, 0, 102)}
        files = [*(k+'.csv' for k in population), 'protocol.json', 'summary.json', 'results.csv', 'mip-diagnostics.csv',
                 'mip-relaxations.csv', 'reference-check.json', 'deadlines.csv']
        for name in files:
            self.assertEqual((self.site / folder / name).read_bytes(), (ROOT / folder / name).read_bytes())
        with (ROOT / folder / 'results.csv').open(newline='') as stream:
            observations = list(csv.DictReader(stream))
        for page, guide, unscored in [('index.html', 'README.md', 'Screened only'),
                                      ('zh.html', 'README.zh-CN.md', '仅查规模')]:
            content = (self.site / page).read_text()
            self.assertLess(content.index('id="benchmarks"'), content.index('id="progress"'))
            self.assertGreaterEqual(content.count('href="#benchmarks"'), 2)
            block = content.split('id="benchmarks"', 1)[1].split('</section>', 1)[0]
            self.check_proof_deadlines(page, block)
            chart = folder / ('coverage.svg' if page=='index.html' else 'coverage.zh-CN.svg')
            self.assertEqual((self.site/chart).read_bytes(), (ROOT/chart).read_bytes())
            self.assertIn(str(chart), Page(block).links)
            self.assertIn('<code>import_error</code>', block)
            self.assertIn('fallback status' if page == 'index.html' else '备用流程', block)
            links = Page(block).links
            self.assertIn(SOURCE + 'blob/main/docs/benchmarks/' + guide, links)
            self.assertTrue({str(folder / f) for f in files} <= links)
            rows = dict(re.findall(r'<tr data-family="(\w+)">(.*?)</tr>', block, re.S))
            self.assertEqual(rows.keys(), population.keys())
            for family, expected in population.items():
                row = rows[family]
                self.assertEqual(tuple(map(int, re.findall(r'<td [^>]+>(\d+)</td>', row))), expected)
                self.assertIn(f'docs/benchmarks/{family}.csv', row)
                self.assertIn('href="https://', row)
                pair = {'lp': ('v6', 'v9'), 'mip': ('v8', 'v10')}.get(family)
                if not pair:
                    self.assertIn(unscored, row)
                    self.assertNotIn(' → ', row)
                    continue
                for split, total in [('fresh', expected[0]-expected[1]), ('prior', expected[1])]:
                    for metric in ('checked', 'bounded', 'proved'):
                        a, b = (sum(r[metric] == '1' for r in observations if r['family'] == family
                                    and r['split'] == split and r['engine'] == engine) for engine in pair)
                        result = f'{a} → {b} / {total}'
                        self.assertIn(result, block.split('<details>', 1)[1])
                        if split == 'fresh' and metric == 'proved':
                            self.assertIn(result, row)

    def check_proof_deadlines(self, page, block):
        folder = Path('docs/benchmarks')
        en = page == 'index.html'
        chart = folder / ('deadlines.svg' if en else 'deadlines.zh-CN.svg')
        self.assertEqual((self.site / chart).read_bytes(), (ROOT / chart).read_bytes())
        lang = 'en' if en else 'zh-CN'
        self.assertRegex((self.site / chart).read_text(), rf'<svg\b[^>]*\blang="{lang}"')
        self.assertEqual(block.count('id="deadlines"'), 1)
        self.assertIn(f'href="{chart}"', block)
        self.assertIn(f'src="{chart}"', block)
        self.assertIn('Time per run' if en else '单次求解时限', block)
        with (self.site / folder / 'deadlines.csv').open(newline='') as stream:
            counts = {(r['budget_s'], r['split']): r for r in csv.DictReader(stream)}
        budgets = ['0.1', '0.25', '0.5', '1', '2', '5', '10']
        self.assertEqual(set(counts), {(b, s) for b in budgets for s in ('all', 'fresh', 'prior')})
        choices = re.findall(r'<input [^>]*name="deadline"[^>]*>', block)
        self.assertEqual(len(choices), len(budgets))
        self.assertIn('104.8 to 104.7 ms' if en else '104.8 到 104.7 毫秒', block)
        cells = re.findall(r'<div class="oa-counts" data-budget="([^"]+)" id="[^"]+">(.*?)</div></div>',
                           block, re.S)
        self.assertEqual([budget for budget, _ in cells], budgets)
        for choice, (budget, cell) in zip(choices, cells, strict=True):
            key = 'oa-budget-' + str(int(float(budget) * 1000))
            self.assertIn(f'id="{key}"', choice)
            self.assertIn(f'aria-describedby="{key}-counts"', choice)
            self.assertIn(f'data-budget="{budget}" id="{key}-counts"', block)
            self.assertIn(f'value="{budget}"', choice)
            self.assertEqual('checked' in choice, budget == '1')
            unit = 's' if en else '秒'
            self.assertIn(f'<label for="{key}">{budget} {unit}</label>', block)
            expected = [counts[budget, split] for split in ('all', 'fresh')]
            self.assertEqual(re.findall(r'<b>(.*?)</b>', cell), [
                f"{r['v6_proved']} → {r['v9_proved']} / {r['models']}" for r in expected])

    def test_quality_time(self):
        published = self.site / 'docs/quality-time.csv'
        self.assertEqual(published.read_bytes(), (ROOT / 'docs/rsi-history/quality-time.csv').read_bytes())
        with published.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        expected = {f"{r['panel']}/{r['engine']}": r for r in rows}
        self.assertEqual((len(rows), len(expected)), (21, 21))
        for name in ('index.html', 'zh.html', 'docs/rsi.html', 'docs/rsi.zh.html'):
            with self.subTest(page=name):
                path = self.site / name
                link = 'quality-time.csv' if name.startswith('docs/') else 'docs/quality-time.csv'
                self.assertIn(link, document(path).links)
                content = path.read_text()
                anchors = re.findall(r'<a\b[^>]*\bdata-round="(\d+)"[^>]*>(.*?)</a>', content, re.S)
                for version, baseline in enumerate(('v4', 'v5', 'v6', 'v7', 'v6', 'v8'), 5):
                    panel = f'v{version}'
                    before, after = (float(expected[f'{panel}/{e}']['total_ms']) for e in (baseline, panel))
                    row = dict(anchors)[str(version)]
                    self.assertIn(f'<span class="oa-cost">{before:.1f} → {after:.1f} ms<small>', row)
                table = re.findall(r'<tr data-timing="([^"]+)">(.*?)</tr>', content, re.S)
                self.assertCountEqual([key for key, _ in table], list(expected))
                fields = ('solve_ms', 'check_ms', 'total_ms', 'total_p90_ms')
                for key, row in table:
                    values = re.findall(r'<td\b[^>]*>\s*(\d+\.\d)\s*</td>', row)
                    self.assertEqual(values, [f'{float(expected[key][k]):.1f}' for k in fields], key)

    def check_routing_benchmark(self):
        folder = Path('docs/benchmarks/cvrp')
        files = ['instances.csv', 'protocol.json', 'summary.json', 'results.csv', 'routes.jsonl.gz',
                 'run.json', 'checks.json.gz']
        for name in [*files, 'coverage.svg', 'coverage.zh-CN.svg']:
            self.assertEqual((self.site / folder / name).read_bytes(), (ROOT / folder / name).read_bytes())
        study = json.loads((ROOT / folder / 'summary.json').read_text())
        with (ROOT / folder / 'instances.csv').open(newline='') as stream:
            cases = list(csv.DictReader(stream))
        sizes = [int(case['customers']) for case in cases]
        self.assertEqual((len(set(row['name'] for row in cases)), min(sizes), max(sizes)), (100, 100, 1000))
        self.assertEqual((study['models'], study['attempts']), (100, 600))
        for page, report, locale in [('index.html', 'docs/rsi.html', ''), ('zh.html', 'docs/rsi.zh.html', '.zh-CN')]:
            content = (self.site / page).read_text()
            nav = content.split('<nav id="sections"', 1)[1].split('</nav>', 1)[0]
            self.assertIn('#problems', Page(nav).links)
            self.assertNotIn('#cvrp', Page(nav).links)
            self.assertIn(f'../{page}#problems', document(self.site / report).links)
            self.assertNotIn(f'../{page}#cvrp', document(self.site / report).links)
            before_evidence, evidence = content.split('id="evidence"', 1)
            self.assertNotIn('cvrp', before_evidence.lower())
            self.assertLess(content.index('id="problems"'), content.index('id="benchmarks"'))
            self.assertLess(content.index('id="progress"'), content.index('id="trajectory"'))
            overview = before_evidence.split('id="problems"', 1)[1].split('</section>', 1)[0]
            families = re.findall(r'<details id="family-(\w+)" class="problem">(.*?)</details>',
                                  overview, re.S)
            self.assertEqual([slug for slug,_ in families], [
                'linear','integer','convex','nonconvex','combinatorial','blackbox'])
            for slug, body in families:
                self.assertIn('<small>', body, slug)
                self.assertTrue(Page(body).links, slug)
            self.assertIn('#discrete', Page(dict(families)['combinatorial']).links)
            discrete = evidence.split('<details class="oa-chapter" id="discrete">', 1)[1]
            self.assertTrue({'#round-5', '#round-8', '#tracks', '#sweep-schedule', '#cvrp'}
                            <= Page(discrete.split('<details class="route-evidence">', 1)[0]).links)
            self.assertIn('id="cvrp"', discrete.split('<details class="route-evidence">', 1)[1])
            block = content.split('id="cvrp"', 1)[1].split('</section>', 1)[0]
            links = Page(block).links
            self.assertIn('https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/instances', links)
            self.assertIn(SOURCE + f'blob/main/{folder}/README{locale}.md', links)
            self.assertTrue({str(folder / name) for name in [*files, f'coverage{locale}.svg']} <= links)
            self.assertIn('下界' if locale else 'lower bound', block)
            wins = study['iterated_vs_descent']['wins']
            self.assertIn(f'<b>{wins} 题</b>' if locale else f'<b>{wins} problems</b>', block)
            rows = dict(re.findall(r'<tr data-method="(\w+)">(.*?)</tr>', block, re.S))
            self.assertEqual(rows.keys(), {'savings', 'descent', 'iterated'})
            for key, row in rows.items():
                result = study['methods'][key]
                values = re.findall(r'<td data-label="[^"]+">(.*?)</td>', row)
                self.assertEqual(values[:3], [f"{result['checked']}/100", f"{result['median_gap_pct']:.2f}%",
                                              f"{result['median_ms']:.2f} ms"])
                self.assertEqual(values[4:], list(map(str, [result['matches'], result['proved']])))
                if key != 'savings':
                    paired = study['comparisons'][key]
                    self.assertEqual(values[3], ' / '.join(str(paired[k]) for k in ('wins', 'ties', 'losses')))

    def test_progress_story(self):
        # Each timing is relative to the previous version. The proof sets differ by round.
        changes = [('−20.79%', '−19.16%'), ('−16.83%', '−15.68%'),
                   ('−11.14%', '−9.61%'), ('−29.44%', '−27.97%'),
                   ('133→145/180', '+12'), ('4→18/27', '+14'), ('32→46/60', '+14')]

        # Recompute new-case gains from the per-model records, excluding regression cases.
        def results(version):
            with (ROOT / f'docs/rsi-v{version}/results.csv').open(newline='') as stream:
                return list(csv.DictReader(stream))

        packing, lp, mixed = results(8), results(9), results(10)
        for data, panels, before, after, n in [
                (packing, {'fresh'}, 'v7', 'v8', 20),
                (lp, {'sparse', 'dense'}, 'v6', 'v9', 60),
                (mixed, {'fresh'}, 'v8', 'v10', 20)]:
            rows = [r for r in data if r['panel'] in panels]
            counts = []
            for engine in (before, after):
                subset = [r for r in rows if r['engine'] == engine]
                self.assertEqual(len(subset), n)
                self.assertEqual(len({r['name'] for r in subset}), n)
                counts.append(sum(int(r['proved']) for r in subset))
            delta = counts[1] - counts[0]
            changes.append((f'{counts[0]}→{counts[1]}/{n}', f'{delta:+d}'.replace('-', '−') if delta else '0'))

        def verified(rows, engine):
            return sum(int(r['proved']) for r in rows if r['engine'] == engine)

        repeat_pack = [r for r in packing if r['panel'] == 'regression']
        repeat_lp = [r for r in lp if r['name'].startswith('netlib-')]
        self.assertEqual(verified(repeat_pack, 'v7'), 6)
        self.assertEqual(verified(repeat_lp, 'v6'), 18)

        # Recompute wins, ties and losses from the worst checked objectives (minimization).
        public = [r for r in mixed if r['panel'] == 'public']
        objectives = {(r['name'], r['engine']): float(r['worst_objective'])
                      for r in public if r['checked'] == '1'}
        bounds = {(r['name'], r['engine']): float(r['verified_lower']) for r in public
                  if r['bounded'] == '1'}
        models = {r['name'] for r in public}
        self.assertEqual(len(models), 6)
        self.assertEqual(len(public), 24)
        self.assertEqual({(r['name'], r['engine']) for r in public},
                         {(n, e) for n in models for e in ('v8', 'v10', 'copt', 'highs')})
        records = []
        for peer in ('copt', 'highs'):
            gaps = [objectives[name, 'v10'] - objectives[name, peer] for name in models
                    if (name, 'v10') in objectives and (name, peer) in objectives]
            wins = sum(gap < -1e-6 for gap in gaps)
            ties = sum(abs(gap) <= 1e-6 for gap in gaps)
            losses = sum(gap > 1e-6 for gap in gaps)
            records.append((peer, f'{wins}/{ties}/{losses}'))
        fresh = [r for r in mixed if r['panel'] == 'fresh']
        with (ROOT / 'docs/rsi-v10/stress/results.csv').open(newline='') as stream:
            stress = list(csv.DictReader(stream))
        self.assertEqual(len(stress), 40)
        self.assertTrue({r['name'] for r in mixed}.isdisjoint({r['name'] for r in stress}))
        # Cross-check both quality curves from the paired per-model data.
        quality, separate = [], []
        for engine in ('v8', 'v10'):
            for size in (12, 16, 20, 24, 28):
                rows = [r for r in fresh if int(r['discrete']) == size]
                self.assertEqual(len(rows), 8)
                quality.append(f'<title>{engine} · {size} → {verified(rows, engine)}</title>')
            for size in (24, 32, 40, 56, 72):
                rows = [r for r in stress if int(r['discrete']) == size]
                self.assertEqual(len(rows), 8)
                separate.append(f'<title>{engine} · {size} → {verified(rows, engine)}</title>')
            for size in (36, 48, 60):
                rows = [r for r in mixed if r['panel'] == 'residual' and int(r['discrete']) == size]
                self.assertEqual(len(rows), 8)
                gaps = sorted(float(r['worst_objective']) - float(r['verified_lower']) for r in rows
                              if r['engine'] == engine and r['bounded'] == '1')
                self.assertEqual(len(gaps), 4)
                median_gap = (gaps[1] + gaps[2]) / 2
                quality.append(f'<title>{engine} · {size} → {median_gap:g}</title>')

        def visible_numbers(markup):
            return ''.join(unescape(re.sub(r'<[^>]*>', '', markup)).split())

        for name in ('index.html', 'zh.html', 'docs/rsi.html', 'docs/rsi.zh.html'):
            with self.subTest(page=name):
                content = (self.site / name).read_text()
                self.assertEqual(content.count('<div class="progress-story">'), 1)
                self.assertEqual(content.count('id="trajectory"'), 1)
                plots = re.findall(r'<div class="oa-plot [^"]+">\s*<svg[^>]+aria-label="([^"]+)"', content)
                self.assertEqual(len(plots), 6)
                self.assertIn('id="prior-comparison"', content)
                self.assertCountEqual([p.split(', ')[-1] for p in plots if '/11' not in p],
                                      [f"v9 {verified(repeat_lp, 'v9')}/27", f"v8 {verified(repeat_pack, 'v8')}/20",
                                       f"v10 {verified(fresh, 'v10')}/20", f"v10 {verified(stress, 'v10')}/20"])
                round10 = content.split('id="round-10"', 1)[1].split('</section>', 1)[0]
                scaling, followup = round10.split('id="stress-10"')
                self.assertIn(f"{verified(stress, 'v8')} → {verified(stress, 'v10')} / 20", followup)
                for marker in quality:
                    self.assertIn(marker, scaling)
                for marker in separate:
                    self.assertIn(marker, followup)
                self.assertEqual([re.findall(r'(\d+)/11', plot) for plot in plots if '/11' in plot],
                                 [list(map(str, values)) for values in ((3, 3, 5, 5, 11, 11),
                                                                        (1, 2, 2, 2, 7, 8))])
                story = content.split('<div class="progress-story">', 1)[1]
                sections = re.findall(r'<section\b[^>]*\bid="(progress|gap|next)"[^>]*>(.*?)</section>',
                                      story, re.S)
                self.assertEqual([key for key, _ in sections], ['progress', 'gap', 'next'])
                progress, gap, upcoming = [body for _, body in sections]
                self.assertEqual(re.findall(r'data-round="([^"]+)"', progress), list(map(str, range(1, 11))))
                rows = re.findall(r'<a\b[^>]*\bdata-round="[^"]+"[^>]*>.*?</a>', progress, re.S)
                self.assertEqual(len(rows), len(changes))
                for i, (row, values) in enumerate(zip(rows, changes), 1):
                    self.assertRegex(row, rf'href="[^"]*#round-{i}"')
                    for value in values:
                        self.assertIn(value, visible_numbers(row), f'Round {i}')
                self.assertIn('rsi-v10/bounds.csv', gap)
                self.assertIn('#round-10', Page(gap).links)
                self.assertIn('#round-9', Page(gap).links)
                self.assertIn('#round-7', Page(gap).links)
                for engine, label in [('v6', 'v6'), ('v9', 'v9'), ('copt', 'COPT'), ('highs', 'HiGHS')]:
                    count = sum(int(r['checked']) for r in repeat_lp if r['engine'] == engine)
                    self.assertIn(f'{label}{count}/27', visible_numbers(gap))
                self.assertCountEqual(re.findall(r'data-peer="([^"]+)" data-record="([^"]+)"', gap), records)
                table = re.findall(r'<tr data-model="([^"]+)">(.*?)</tr>', gap)
                self.assertCountEqual([model for model, _ in table], models)
                for model, row in table:
                    cells = re.findall(r'<td>(.*?)</td>', row)
                    self.assertEqual(len(cells), 7)
                    for engine, value in zip(('v8', 'v10', 'copt', 'highs'), cells):
                        if (model, engine) in objectives:
                            displayed = float(value.replace('−', '-'))
                            if engine in ('v8', 'v10'):
                                self.assertGreaterEqual(displayed, objectives[model, engine])
                            self.assertAlmostEqual(displayed, objectives[model, engine], delta=0.001)
                        else:
                            self.assertEqual(value, '—')
                    for engine, value in zip(('v8', 'v10'), cells[4:6], strict=True):
                        if (model, engine) in bounds:
                            displayed = float(value.replace('−', '-'))
                            self.assertLessEqual(displayed, bounds[model, engine])
                            self.assertAlmostEqual(displayed, bounds[model, engine], delta=0.001)
                        else:
                            self.assertEqual(value, '—')
                    if (model, 'v10') in objectives and (model, 'copt') in objectives:
                        delta = objectives[model, 'v10'] - objectives[model, 'copt']
                        if abs(delta) <= 1e-6:
                            self.assertIn(cells[6], ('Tie', '持平'))
                        else:
                            self.assertAlmostEqual(float(cells[6].replace('−', '-')), delta, places=3)
                    else:
                        self.assertEqual(cells[6], '—')
                plan = PLANS[0 if document(self.site / name).lang == 'en' else 1]
                self.assertIn(SOURCE + 'blob/main/' + plan, Page(upcoming).links)

    def test_quickstart(self):
        # Only execute these fixed commands. Code snippets from docs are data.
        binary = ROOT / 'target/debug/oa'
        with TemporaryDirectory() as tmp:
            proof = Path(tmp) / 'proof.json'
            subprocess.run([binary, 'solve', 'examples/production.json', '--output', proof],
                           cwd=ROOT, check=True, capture_output=True, timeout=15)
            report = json.loads(subprocess.check_output([binary, 'verify', proof, '--json'], timeout=15))
        self.assertTrue(report['accepted'])
        self.assertEqual(report['claim'], 'exact_optimal')
        fields = ('accepted', 'claim', 'solution', 'objective', 'global_bound', 'absolute_gap')
        expected = {key: report[key] for key in fields}
        for en, zh in (OVERVIEWS, GUIDES):
            snippets = []
            for path in (ROOT / en, ROOT / zh):
                text = path.read_text(encoding='utf-8')
                snippets.append(re.search(r'```sh\n(.*?)\n```', text, re.S)[1])
                proof_fields = re.search(r'```json\n(.*?)\n```', text, re.S)[1]
                self.assertEqual(json.loads(proof_fields), expected, str(path))
            self.assertEqual(*snippets)
            if en == 'README.md':
                for name in ('index.html', 'zh.html'):
                    html = (self.site / name).read_text(encoding='utf-8')
                    commands = re.search(r'<code id="run-commands">(.*?)</code>', html, re.S)[1]
                    self.assertEqual(commands, snippets[0], name)


if __name__ == '__main__':
    unittest.main()

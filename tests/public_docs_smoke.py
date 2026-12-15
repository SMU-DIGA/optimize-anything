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
    ('docs/scaling/commercial/README.md', 'docs/scaling/commercial/README.zh-CN.md'),
    ('docs/rsi-tracks/README.md', 'docs/rsi-tracks/README.zh-CN.md'),
    ('docs/rsi-tracks/methods.md', 'docs/rsi-tracks/methods.zh-CN.md'),
    ('docs/rsi-validation/README.md', 'docs/rsi-validation/README.zh-CN.md'),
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
                    for version, proof in [(8, 'project/PackingV8.lean'), (9, 'rsi-v9/example.lean')]:
                        marker = f'id="round-{version}"'
                        self.assertEqual(content.count(marker), 1)
                        detail = content.split(marker, 1)[1].split('</section>', 1)[0]
                        self.assertEqual(detail.count('<svg role="img"'), 4)
                        self.assertIn(proof, detail)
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

    def test_progress_story(self):
        # Each timing is relative to the previous version. The proof sets differ by round.
        changes = [('−20.79%', '−19.16%'), ('−16.83%', '−15.68%'),
                   ('−11.14%', '−9.61%'), ('−29.44%', '−27.97%'),
                   ('133→145/180', '+12'), ('4→18/27', '+14'), ('32→46/60', '+14')]

        # Recompute new-case gains from the per-model records, excluding regression cases.
        def results(version):
            with (ROOT / f'docs/rsi-v{version}/results.csv').open(newline='') as stream:
                return list(csv.DictReader(stream))

        packing, lp = results(8), results(9)
        for data, panels, before, after, n in [
                (packing, {'fresh'}, 'v7', 'v8', 20),
                (lp, {'sparse', 'dense'}, 'v6', 'v9', 60)]:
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
        with (ROOT / 'docs/rsi-v7/results.csv').open(newline='') as stream:
            objectives = {(r['name'], r['engine']): float(r['worst_objective'])
                          for r in csv.DictReader(stream) if r['family'] == 'public' and r['checked'] == '1'}
        models = {name for name, engine in objectives if engine == 'v7'}
        self.assertEqual(len(models), 6)
        records = []
        for peer in ('copt', 'highs'):
            gaps = [objectives[name, 'v7'] - objectives[name, peer] for name in models]
            wins = sum(gap < -1e-6 for gap in gaps)
            ties = sum(abs(gap) <= 1e-6 for gap in gaps)
            losses = sum(gap > 1e-6 for gap in gaps)
            records.append((peer, f'{wins}/{ties}/{losses}'))
        self.assertEqual(records, [('copt', '2/2/2'), ('highs', '1/1/4')])

        def visible_numbers(markup):
            return ''.join(unescape(re.sub(r'<[^>]*>', '', markup)).split())

        for name in ('index.html', 'zh.html', 'docs/rsi.html', 'docs/rsi.zh.html'):
            with self.subTest(page=name):
                content = (self.site / name).read_text()
                self.assertEqual(content.count('<div class="progress-story">'), 1)
                self.assertEqual(content.count('id="trajectory"'), 1)
                plots = re.findall(r'<div class="oa-plot [^"]+">\s*<svg[^>]+aria-label="([^"]+)"', content)
                self.assertEqual(len(plots), 4)
                self.assertIn('id="prior-comparison"', content)
                self.assertCountEqual([p.split(', ')[-1] for p in plots if '/11' not in p],
                                      [f"v9 {verified(repeat_lp, 'v9')}/27", f"v8 {verified(repeat_pack, 'v8')}/20"])
                self.assertEqual([re.findall(r'(\d+)/11', plot) for plot in plots if '/11' in plot],
                                 [list(map(str, values)) for values in ((3, 3, 5, 5, 11, 11),
                                                                        (1, 2, 2, 2, 7, 8))])
                story = content.split('<div class="progress-story">', 1)[1]
                sections = re.findall(r'<section\b[^>]*\bid="(progress|gap|next)"[^>]*>(.*?)</section>',
                                      story, re.S)
                self.assertEqual([key for key, _ in sections], ['progress', 'gap', 'next'])
                progress, gap, upcoming = [body for _, body in sections]
                self.assertEqual(re.findall(r'data-round="([^"]+)"', progress), list('123456789'))
                rows = re.findall(r'<a\b[^>]*\bdata-round="[^"]+"[^>]*>.*?</a>', progress, re.S)
                self.assertEqual(len(rows), len(changes))
                for i, (row, values) in enumerate(zip(rows, changes), 1):
                    self.assertRegex(row, rf'href="[^"]*#round-{i}"')
                    for value in values:
                        self.assertIn(value, visible_numbers(row), f'Round {i}')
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
                    for engine, value in zip(('v6', 'v7', 'copt', 'highs'), cells):
                        if (model, engine) in objectives:
                            self.assertAlmostEqual(float(value.replace('−', '-')), objectives[model, engine], places=3)
                        else:
                            self.assertEqual(value, '—')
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

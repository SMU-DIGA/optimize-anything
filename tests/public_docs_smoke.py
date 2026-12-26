"""Offline checks for the bilingual documentation, static site and CLI quickstart."""
import csv
from fractions import Fraction
from functools import cache
import gzip
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
OVERVIEWS = ('README.md', 'README.zh-CN.md')
PLANS = ('docs/plan.md', 'docs/plan.zh-CN.md')
HOMEPAGES = ('docs/project/index.html', 'docs/project/index.zh-CN.html')
# The site has one page per topic. Each tuple lists the home page first.
STEMS = ('index', 'progress', 'roadmap')
MERGED = ('evaluation', 'rsi-log', 'solvers')
LOCAL_PAGES = {HOMEPAGES[0]: tuple(f'docs/project/{stem}.html' for stem in STEMS),
               HOMEPAGES[1]: tuple(f'docs/project/{stem}.zh-CN.html' for stem in STEMS)}
SITE_PAGES = {'index.html': tuple(f'{stem}.html' for stem in STEMS),
              'zh.html': ('zh.html', *(f'{stem}.zh.html' for stem in STEMS[1:]))}
SECTIONS = (['vision', 'guarantees', 'results', 'solver-updates', 'quickstart'],
            ['standing', 'method-guarantees', 'evolution', 'full-results', 'library-results', 'gap', 'benchmarks', 'scorecard',
             'latest-round', 'all-rounds', 'progress'], ['next'])
GUIDES = ('docs/guide.md', 'docs/guide.zh-CN.md')
PAIRS = [
    OVERVIEWS, PLANS, GUIDES,
    *((f'docs/benchmarks/final/{name}.md',f'docs/benchmarks/final/{name}.zh-CN.md')
      for name in ('README','or','qp','routes','coverage')),
    ('docs/rsi-v39/README.md', 'docs/rsi-v39/README.zh-CN.md'),
    ('docs/rsi-v40/README.md', 'docs/rsi-v40/README.zh-CN.md'),
    ('docs/rsi-v59/README.md', 'docs/rsi-v59/README.zh-CN.md'),
    ('docs/benchmarks/server/README.md', 'docs/benchmarks/server/README.zh-CN.md'),
    ('docs/rsi-v61/README.md', 'docs/rsi-v61/README.zh-CN.md'),
    ('docs/rsi-v60/README.md', 'docs/rsi-v60/README.zh-CN.md'),
    ('docs/rsi-v57/README.md', 'docs/rsi-v57/README.zh-CN.md'),
    ('docs/rsi-v56/README.md', 'docs/rsi-v56/README.zh-CN.md'),
    *((f'docs/rsi-v55/{name}.md',f'docs/rsi-v55/{name}.zh-CN.md')
      for name in ('README','external','reserve','stress')),
    ('docs/rsi-v54/README.md', 'docs/rsi-v54/README.zh-CN.md'),
    ('docs/rsi-v54/external.md', 'docs/rsi-v54/external.zh-CN.md'),
    ('docs/rsi-v54/reserve.md', 'docs/rsi-v54/reserve.zh-CN.md'),
    ('docs/rsi-v54/ablation.md', 'docs/rsi-v54/ablation.zh-CN.md'),
    ('docs/rsi-v53/README.md', 'docs/rsi-v53/README.zh-CN.md'),
    ('docs/rsi-v53/external.md', 'docs/rsi-v53/external.zh-CN.md'),
    ('docs/rsi-v53/pricing.md', 'docs/rsi-v53/pricing.zh-CN.md'),
    ('docs/rsi-v43/README.md', 'docs/rsi-v43/README.zh-CN.md'),
    ('docs/rsi-v43/external.md', 'docs/rsi-v43/external.zh-CN.md'),
    ('docs/rsi-v42/README.md', 'docs/rsi-v42/README.zh-CN.md'),
    ('docs/rsi-v42/starts.md', 'docs/rsi-v42/starts.zh-CN.md'),
    ('docs/rsi-v41/README.md', 'docs/rsi-v41/README.zh-CN.md'),
    ('docs/README.md', 'docs/README.zh-CN.md'),
    ('docs/deployment.md', 'docs/deployment.zh-CN.md'),
    ('docs/benchmarks/README.md', 'docs/benchmarks/README.zh-CN.md'),
    ('docs/benchmarks/feedback/README.md', 'docs/benchmarks/feedback/README.zh-CN.md'),
    ('docs/benchmarks/cvrp/README.md', 'docs/benchmarks/cvrp/README.zh-CN.md'),
    ('docs/scaling/commercial/README.md', 'docs/scaling/commercial/README.zh-CN.md'),
    ('docs/rsi-tracks/README.md', 'docs/rsi-tracks/README.zh-CN.md'),
    ('docs/rsi-tracks/methods.md', 'docs/rsi-tracks/methods.zh-CN.md'),
    ('docs/rsi-validation/README.md', 'docs/rsi-validation/README.zh-CN.md'),
    ('docs/comparison/README.md', 'docs/comparison/README.zh-CN.md'),
    ('docs/peers/README.md', 'docs/peers/README.zh-CN.md'),
    ('docs/rsi-v23/README.md', 'docs/rsi-v23/README.zh-CN.md'),
    ('docs/rsi-v21/README.md', 'docs/rsi-v21/README.zh-CN.md'),
    ('docs/rsi-v19/README.md', 'docs/rsi-v19/README.zh-CN.md'),
    ('docs/rsi-v16/README.md', 'docs/rsi-v16/README.zh-CN.md'),
    ('docs/rsi-v14/README.md', 'docs/rsi-v14/README.zh-CN.md'),
    ('docs/rsi-v12/README.md', 'docs/rsi-v12/README.zh-CN.md'),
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

    def site_text(self, name):
        """A home page together with the pages split from it. Other pages are read alone."""
        return ''.join((self.site / page).read_text() for page in SITE_PAGES.get(name, (name,)))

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

    def test_solver_dashboard(self):
        lp = json.loads((ROOT / 'docs/benchmarks/final/netlib-v60-30s.json').read_bytes())['results']
        baseline = json.loads((ROOT / 'docs/benchmarks/final/netlib-v59-30s.json').read_bytes())['results']
        prev_second, now_second = (r['oa']['solved_within_ms']['1000'] for r in (baseline, lp))
        goals = [f'{lp[engine]["optimal"]}/98' for engine in ('oa', 'highs')]
        for lang, home, filename in [('en', 'index.html', 'index.html'), ('zh-CN', 'zh.html', 'index.zh-CN.html')]:
            page = 'docs/comparison/' + filename
            self.assertEqual(document(self.site / page).lang, lang)
            self.check_links(self.site / page)
            text = self.site_text(home)
            solvers = SITE_PAGES[home][1]
            links = document(self.site / solvers).links
            self.assertNotIn(page, links)
            self.assertNotIn('dashboard.js', (self.site / home).read_text())
            for asset in ('dashboard.css', 'dashboard.js', 'summary.json', 'models.csv'):
                self.assertIn('docs/comparison/' + asset, links)
            self.assertIn('class="button primary" href="#vision"', text)
            actions = text.split('class="actions"', 1)[1].split('id="highlights"', 1)[0]
            self.assertTrue({'#vision', '#solver-updates', '#quickstart'} <= Page(actions).links)
            self.assertIn('href="#gap"', text.split('id="benchmarks"', 1)[1].split('</section>', 1)[0])
            gap = text.split('id="gap"', 1)[1].split('</section>', 1)[0]
            radar, folds = gap.split('<div class="folds">', 1)
            for html in (radar,(self.site/page).read_text()):
                self.assertEqual(html.count('id="final-eval"'),1)
                standard = html.split('id="final-eval"',1)[1].split('id="batch-study"',1)[0]
                self.assertEqual(standard.count('<option data-groups='), 240)
                for token in ('15,885','91/98','392','netlib-v57-30s.csv','protocol.json',
                              'netlib-v59-30s.csv','netlib-v60-30s.csv','netlib-v60-30s.json','netlib-v60-30s.jsonl.xz',
                              'miplib-v55.csv','miplib-v56.csv','miplib-v56-package.csv','miplib-v57.csv',
                              'miplib-v57.json','id="miplib-study"','id="mip-picker"',
                              'miplib-v57-30s.csv','id="miplib-standard"','id="mip-standard"'):
                    self.assertIn(token,standard)
                self.assertIn(SOURCE + 'blob/main/docs/rsi-v61/' + ('README.md' if lang=='en' else 'README.zh-CN.md'),
                              Page(standard).links)
                for token in ('RSI v61', '128/240', '20/240', '205'):
                    self.assertIn(token, standard)
                netlib = standard.split('id="netlib-standard"', 1)[1]
                self.assertEqual(re.findall(r'<strong>(\d+/98)</strong>', netlib), goals)
                for token in ('RSI v60', '98/98', '93/98', 'pilot', 'qap12', 'qap15',
                              'maros-r7', 'pilot87', '0.000001%'):
                    self.assertIn(token, netlib)
                guide = 'README.md' if lang == 'en' else 'README.zh-CN.md'
                self.assertIn(SOURCE + 'blob/main/docs/rsi-v60/' + guide, Page(netlib).links)
            self.assertIn('#final-eval', document(self.site / SITE_PAGES[home][1]).links)
            core = radar.split('id="core-study"',1)[1].split('id="adaptive-study"',1)[0]
            timing = text.split('id="benchmarks"',1)[1].split('</section>',1)[0]
            for token in ('RSI v61', '128/240', '20/240', 'RSI v60', *goals, 'href="#netlib-standard"'):
                self.assertIn(token, timing)
            self.assertIn(f'v59 proved {prev_second} optima and v60 proved {now_second}' if lang == 'en'
                          else f'v59 为 {prev_second} 题，v60 为 {now_second} 题', timing)
            batch = radar.split('id="batch-study"',1)[1].split('id="core-study"',1)[0]
            self.assertEqual(batch.count('aria-controls="batch-detail"'),12)
            self.assertEqual(batch.count('aria-pressed="true"'),1)
            for token in ('RSI v55','12/12','0/12','1/12','0.404%','0.730%','0.000%',
                          '22,887','22,702','--adaptive','mknapcb4-10','3/12','250','0/6','5/6','6/6'):
                self.assertIn(token,batch)
            self.assertIn('docs/rsi-v55/external.csv',links)
            for token in ('href="#batch-study"','7.84','0.78','8.74'):
                self.assertIn(token,timing)
            for token in ('href="#core-study"', '4.80', '0.25', '6.68', '7.70'):
                self.assertIn(token,timing)
            for token in ('RSI v54','6/12','4/12','12/12','0.184%','0.363%','0.751%','0.343%',
                          'mknapcb4-4','22,772','22,941','169','--adaptive'):
                self.assertIn(token, core)
            self.assertEqual(core.count('class="gap-line '),6)
            self.assertIn('docs/rsi-v54/external.csv',links)
            adaptive = radar.split('id="adaptive-study"', 1)[1].split('id="tree-study"', 1)[0]
            self.assertIn('href="#adaptive-study"', text.split('id="benchmarks"', 1)[1].split('</section>', 1)[0])
            for token in ('v53', 'HiGHS', '19/25', '22/25', '0.175605%', '0.175341%', '12/25', '4/25',
                          'MIPLIB', '--adaptive', '3.02 s', '0.53 s', '0.27 s'):
                self.assertIn(token, adaptive)
            self.assertEqual([adaptive.count(f'<i class="{k}" title=') for k in ('both','peer','open')], [19, 3, 3])
            self.assertIn('docs/rsi-v53/external.csv', links)
            current = radar.split('id="tree-study"', 1)[1].split('id="cover-study"', 1)[0]
            self.assertIn('href="#tree-study"', text.split('id="benchmarks"', 1)[1].split('</section>', 1)[0])
            for token in ('RSI v43', 'OR-Library', '10,618', '10,629', 'mknap1-6', '2.47 s', '0.22 s', 'MIPLIB', '16.66%', '14.29%'):
                self.assertIn(token, current)
            self.assertIn('docs/rsi-v43/external.csv', links)
            self.assertEqual(re.findall(r'<td>([0-9]+/[0-9]+)</td>', current),
                             ['16/16']*3 + ['8/16', '16/16', '16/16', '1/16', '15/16', '16/16'])
            latest = radar.split('id="cover-study"', 1)[1].split('<div class="overview"', 1)[0]
            self.assertIn('href="#cover-study"', text.split('id="benchmarks"', 1)[1].split('</section>', 1)[0])
            for token in ('RSI v42', '9.02%', '3.33%', 'relief-4', '9.23%', '27.31%', '0.37%'):
                self.assertIn(token, latest)
            self.assertEqual(re.findall(r'<td>(\d+/\d+)</td>', latest),
                             ['20/20']*3 + ['16/20']*2 + ['1/20','5/20','20/20', '0/20','1/20','20/20'])
            for name in ('transfer','cli','starts','ablation'):
                self.assertIn('docs/rsi-v42/' + name + '.csv', links)
            new = radar.split('id="joint-study"', 1)[1].split('id="equality-study"', 1)[0]
            self.assertIn('href="#joint-study"', text.split('id="benchmarks"', 1)[1].split('</section>', 1)[0])
            for token in ('--joint', 'backbone-3', '59.55%', '9.75%', 'RSI v41', '31.67%'):
                self.assertIn(token, new)
            self.assertEqual(re.findall(r'<td>(\d+/\d+)<i', new),
                             ['20/20']*3 + ['19/20']*2 + ['1/20']*2 + ['20/20', '0/20', '0/20', '20/20'])
            for name in ('transfer', 'stress', 'regression', 'ablation'):
                self.assertIn('docs/rsi-v41/' + name + '.csv', links)
            app = json.loads((ROOT / 'docs/rsi-v40/transfer.json').read_bytes())
            study = radar.split('id="equality-study"', 1)[1].split('id="highs-challenge"', 1)[0]
            self.assertIn('href="#equality-study"', text.split('id="benchmarks"', 1)[1].split('</section>', 1)[0])
            self.assertEqual(re.findall(r'<td>(\d+/\d+)<i', study), [
                f'{app[e][field]}/{app["models"]}' for field in ('point', 'tight', 'optimal')
                for e in ('v39', 'v40', 'highs')])
            for token in ('22/38', '15,965', '809', '777', '1.24%', '83.5%', 'blending-4'):
                self.assertIn(token, study)
            for name in ('transfer', 'regression', 'ablation'):
                self.assertIn('docs/rsi-v40/' + name + '.csv', links)
            report = json.loads((ROOT / 'docs/rsi-v39/summary.json').read_text())
            self.assertIn('docs/rsi-v39/results.csv', links)
            fresh = radar.split('id="highs-challenge"', 1)[1].split('</table>', 1)[0]
            self.assertIn('RSI v39', fresh)
            self.assertIn('Diagnostic only' if lang == 'en' else '仅作诊断', fresh)
            sensitivity = json.loads((ROOT / 'docs/rsi-v39/reserve.json').read_bytes())['summary']
            self.assertIn(f'{sensitivity["quality"]}/{report["known"]}', radar.split('</table>', 1)[1])
            self.assertIn(f'{sensitivity["point"]}/{report["known"]}', radar.split('</table>', 1)[1])
            self.assertEqual(re.findall(r'<td>(\d+/\d+)<i', fresh), [
                f'{report[e][field]}/{report["models" if field == "closed" else "known"]}'
                for field in ('quality', 'point', 'dual', 'closed') for e in ('v38', 'v39', 'highs')])
            self.assertEqual(re.findall(r'data-panel="(\w+)"', radar), ['copt', 'highs', 'best'])
            self.assertEqual(radar.count('<svg '), 3)
            self.assertNotIn('<details', radar)
            self.assertEqual(re.findall(r'<details id="([^"]+)" class="fold">', folds),
                             ['cases', 'gap-next', 'scale', 'scope', 'features', 'method'])
            standalone = (self.site / page).read_text()
            for field in ('data-name', 'data-pick', 'data-tags'):
                pattern = field + r'="([^"]+)"'
                self.assertCountEqual(re.findall(pattern, gap), re.findall(pattern, standalone))
            self.assertEqual(len(re.findall(r'\bid="next"', text)), 1)
        for asset in ('summary.json', 'models.csv', 'dashboard.js', 'dashboard.css', 'copt.svg', 'copt.zh-CN.svg'):
            path = Path('docs/comparison') / asset
            self.assertEqual((self.site / path).read_bytes(), (ROOT / path).read_bytes())

    def test_site(self):
        # Repository copies link to the archive. Pages keeps the original public CSV URLs.
        for local in (*sum(LOCAL_PAGES.values(), ()), 'docs/rsi.en.html', 'docs/rsi.html'):
            with self.subTest(local=local):
                self.check_links(ROOT / local)
        for i, lang in enumerate(('en', 'zh-CN')):
            pages = LOCAL_PAGES[HOMEPAGES[i]]
            for page, other in zip(pages, LOCAL_PAGES[HOMEPAGES[1-i]]):
                local = document(ROOT / page)
                self.assertEqual(local.lang, lang)
                self.assertIn(Path(other).name, local.links)
                # Every page reaches every other page in its language.
                self.assertTrue({Path(peer).name for peer in pages} - {Path(page).name} <= local.links)
            self.assertIn(SOURCE + 'blob/main/' + PLANS[i], document(ROOT / pages[2]).links)
            self.assertIn(PLANS[i], document(ROOT / OVERVIEWS[i]).links)
        for en, zh in (('index.html', 'zh.html'), ('docs/rsi.html', 'docs/rsi.zh.html')):
            for name, other, lang in ((en, zh, 'en'), (zh, en, 'zh-CN')):
                page = self.site / name
                with self.subTest(page=name):
                    self.assertEqual(document(page).lang, lang)
                    self.assertIn(Path(other).name, document(page).links)
                    self.check_links(page)
                    content = self.site_text(name)
                    if not name.startswith('docs/'):
                        pages = zip(SITE_PAGES[name], SITE_PAGES[other], SECTIONS)
                        for part, translation, sections in pages:
                            # Each page has one title and its own sections, and no id twice.
                            split = (self.site / part).read_text()
                            self.assertEqual(document(self.site / part).lang, lang)
                            self.assertIn(translation, document(self.site / part).links)
                            self.check_links(self.site / part)
                            self.assertEqual(split.count('<h1>'), 1, part)
                            self.assertEqual(re.findall(r'<section\b[^>]*\bid="([^"]+)"', split), sections)
                            ids = re.findall(r'\bid="([^"]+)"', split)
                            self.assertEqual(len(ids), len(set(ids)), part)
                            self.assertEqual(len(re.findall(r'<a [^>]*aria-current="page"[^>]*data-page|data-page="[^"]+" aria-current="page"', split)), 1)
                            self.assertEqual(split.count(' data-page="'), len(STEMS))
                        self.check_homepage(name, content)
                        continue
                    for version in range(11, 62):
                        self.assertEqual(content.count(f'id="round-{version}"'), 1)
                    self.assertIn('id="mps-release"', content)
                    release = content.split('id="mps-release"', 1)[1].split('</section>', 1)[0]
                    for token in ('v32', 'v33', 'v34', 'Plotkin', 'v34 hybrid',
                                  'v35', 'v36', 'v37', 'v38', 'v38 hybrid', '8,192', '16,384',
                                  'v39', 'HiGHS', 'id="v39-comparison"', 'v40', 'id="v40-comparison"',
                                  'v41', 'id="v41-comparison"', '--joint', 'v42', 'id="v42-comparison"',
                                  'v43', 'id="v43-comparison"', '--no-tree', 'v53', 'id="v53-comparison"', '--adaptive',
                                  'v54', 'id="v54-comparison"', 'v55', 'id="v55-comparison"', 'id="v56-comparison"',
                                  'id="v57-comparison"', 'Project57.lean', 'id="v59-comparison"',
                                  'netlib-v59-30s.json', 'netlib-v59-30s.csv', 'id="v60-comparison"',
                                  'netlib-v60-30s.json', 'netlib-v60-30s.csv'):
                        self.assertIn(token, release)
                    self.assertNotIn('id="v58-comparison"', release)
                    self.assertIn('id="v61-comparison"', release)
                    self.assertIn('128/240', release)
                    self.assertNotIn('cannot certify infeasibility', release)
                    self.assertNotIn('无法证明模型不可行', release)
                    for asset in ('results.csv', 'summary.json', 'protocol.json', 'run.json',
                                  'trials.jsonl.gz', 'proofs.jsonl.gz',
                                  'curves.svg' if lang == 'en' else 'curves.zh-CN.svg'):
                        for version in (12, 14, 16, 19, 21, 23):
                            self.assertIn(f'rsi-v{version}/{asset}', content)
                    for version in (14, 16, 19, 21):
                        self.assertIn(f'rsi-v{version}/feedback.json', content)
                    self.assertIn('rsi-v21/instances.csv', content)
                    tsp = content.split('id="round-20"', 1)[1].split('</section>', 1)[0]
                    self.assertIn('id="round-21"', tsp)
                    with (ROOT / 'docs/rsi-v21/results.csv').open(newline='') as stream:
                        seen = {(r['name'], r['engine']): r for r in csv.DictReader(stream)}
                    for model in ('gr17', 'fri26'):
                        self.assertIn(' → '.join(seen[model, v]['lower'] for v in ('base', 'v20', 'v21')), tsp)
                    self.assertIn(' → '.join(seen['ch150', v]['cost'] for v in ('base', 'v20', 'v21')), tsp)
                    self.assertIn('rsi-v21/tours' + ('.svg' if lang == 'en' else '.zh-CN.svg'), tsp)
                    routes = content.split('id="round-22"', 1)[1].split('</section>', 1)[0]
                    self.assertIn('id="round-23"', routes)
                    self.assertIn('rsi-v23/heldout.csv', Page(routes).links)
                    self.assertIn('benchmarks/cvrp/instances.csv', Page(routes).links)
                    with (ROOT / 'docs/rsi-v23/results.csv').open(newline='') as stream:
                        sample = [r for r in csv.DictReader(stream) if r['name'] == 'X-n101-k25']
                    self.assertEqual(len(sample), 3)
                    for row in sample:
                        for key in ('cost', 'lower', 'reference'):
                            self.assertIn(f'{int(row[key]):,}', routes)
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
                      *(ROOT / 'docs/rsi-v12').iterdir(), *(ROOT / 'docs/rsi-v14').iterdir(),
                      *(ROOT / 'docs/rsi-v16').iterdir(), *(ROOT / 'docs/rsi-v19').iterdir(),
                      *(ROOT / 'docs/rsi-v21').iterdir(), *(ROOT / 'docs/rsi-v23').iterdir(),
                      *(ROOT / 'docs/rsi-v10').rglob('*'), ROOT / 'docs/project/MixedV10.lean',
                      ROOT / 'docs/project/IntegerV7.lean',
                      ROOT / 'docs/project/NetlibV6.lean']:
            if asset.suffix in {'.svg', '.csv', '.json', '.lean', '.gz'}:
                self.assertEqual((self.site / asset.relative_to(ROOT)).read_bytes(), asset.read_bytes())
        self.assertEqual((self.site / 'examples/production.json').read_bytes(),
                         (ROOT / 'examples/production.json').read_bytes())
        snapshot = 'docs/scaling/commercial/asu-milp.csv'
        self.assertEqual((self.site / snapshot).read_bytes(), (ROOT / snapshot).read_bytes())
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
        for filename in ('docs/rsi.html', 'docs/rsi.zh.html'):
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
        for asset in (ROOT / 'docs/rsi-validation').iterdir():
            if asset.suffix in ('.csv', '.json', '.gz', '.svg'):
                self.assertEqual((self.site / asset.relative_to(ROOT)).read_bytes(), asset.read_bytes())

    def check_homepage(self, name, content):
        # A short overview links directly to the full evidence in the same language.
        report = 'docs/rsi.html' if name == 'index.html' else 'docs/rsi.zh.html'
        # Only the detailed results of the progress page are folded.
        overview = content.replace((self.site / SITE_PAGES[name][1]).read_text().split('id="full-results"', 1)[1], '')
        self.assertNotRegex(overview, r'<(?:details|summary)\b|role="tabpanel"')
        self.assertNotIn('RSH', content)
        self.assertIn('CVRPLIB', content)
        scope = 'formal-verification.en.md' if name == 'index.html' else 'formal-verification.md'
        self.assertIn(SOURCE + 'blob/main/docs/' + scope, Page(content).links)
        # Bookmarks to the former single page lead to the page that now holds the section.
        home = (self.site / name).read_text()
        moved = json.loads(re.search(r'<script id="moved" type="application/json">(.*?)</script>', home)[1])
        for anchor, key in (('scorecard', 'progress'), ('deadlines', 'progress'), ('progress', 'progress'),
                            ('gap', 'progress'), ('final-eval', 'progress'), ('miplib-study', 'progress'),
                            ('evolution', 'progress'), ('next', 'roadmap')):
            self.assertEqual(moved[anchor], key)
            page = SITE_PAGES[name][('home', 'progress', 'roadmap').index(key)]
            self.assertIn(anchor, document(self.site / page).ids)
        self.assertFalse(set(moved) & document(self.site / name).ids)
        self.assertIn('git clone https://github.com/SMU-DIGA/optimize-anything.git', home.split('id="local-run"', 1)[1])
        # Every problem of the comparison has one outcome, and its runs are published.
        details = (self.site / SITE_PAGES[name][1]).read_text()
        table = details.split('id="library-results"', 1)[1].split('</table>', 1)[0]
        rows = re.findall(r'<tr data-track=.*?</tr>', table)
        self.assertEqual(len(rows), 8)
        for row in rows:
            cells = re.findall(r'<td[^>]*>(\d+|–)(?:<small>\D*(\d+)</small>)?</td>', row)
            total, *outcomes, proved, claimed = (value for value, _ in cells)
            # A note says how many bounds equal the cost of the plan where not all do.
            self.assertTrue(all(not strict or int(strict) < int(value) for value, strict in cells))
            self.assertEqual([bool(strict) for _, strict in cells[:-2]], [False] * (len(cells) - 2))
            self.assertEqual(int(total), sum(map(int, outcomes)))
            self.assertLessEqual(int(proved), int(total))
            # LKH and OR-Tools claim no optimal tours.
            self.assertEqual(claimed == '–', 'data-track="tsp"' in row)
        self.assertIn('docs/benchmarks/tracks/runs.csv', Page(details).links)
        # The home page and the progress page open with the same overview of seven kinds of problems.
        boards = [re.search(r'<tbody>.*?</tbody>', text.split(f'id="{anchor}"', 1)[1], re.S)[0]
                  for text, anchor in ((home, 'results'), (details, 'standing'))]
        self.assertEqual(*boards)
        self.assertEqual(boards[0].count('<tr data-family='), 7)
        # Every round is one square, and all detailed results keep their anchors.
        steps = details.split('id="evolution"', 1)[1].split('</section>', 1)[0]
        self.assertEqual(re.findall(r'#round-(\d+)" title=', steps), list(map(str, range(1, 62))))
        self.assertNotIn('<details open', details)
        self.assertEqual(re.findall(r'class="oa-fold" data-holds="([^"]+)"', details), SECTIONS[1][4:])
        for stem in MERGED:
            old = (self.site / SITE_PAGES[name][1].replace('progress', stem)).read_text()
            self.assertIn(f"location.replace('{SITE_PAGES[name][1]}' + location.search + location.hash)", old)
        # The scorecard on the page and its published data come from the same archived results.
        card = json.loads((ROOT / 'docs/scorecard/scorecard.json').read_text())
        self.assertEqual((self.site / 'docs/scorecard/scorecard.json').read_bytes(),
                         (ROOT / 'docs/scorecard/scorecard.json').read_bytes())
        grid = content.split('id="scorecard"', 1)[1].split('</table>', 1)[0]
        # The compact layout repeats each header next to its measurement.
        headers = re.findall(r'<th scope="col">(.*?)</th>', grid)
        labels = re.findall(r'<div class="oa-dimension" aria-hidden="true">(.*?)</div>', grid)
        self.assertEqual(len(headers), len(card['dimensions']))
        self.assertEqual(labels, headers * len(card['families']))
        states = re.findall(r'<td class="oa-(full|part|none|na)"', grid)
        self.assertEqual(card['dimensions'], ['panel', 'quality', 'proof', 'time', 'peers', 'unseen', 'diagnosis',
                                              'stability', 'soundness', 'scale'])
        self.assertEqual(len(states), 6 * len(card['dimensions']))
        # A thin bar shows the result wherever a cell reports one. Coverage figures have none.
        meters = sum(bool(c['total']) for f in card['families'].values()
                     for key, c in f['cells'].items() if key not in card['figures']['coverage'])
        self.assertEqual(grid.count('<u aria-hidden="true">'), meters)
        self.assertEqual(card['target'], 2 * len(card['dimensions']) + 8)
        for state, key in (('full', 'full'), ('part', 'part'), ('none', 'none')):
            self.assertEqual(states.count(state), card[key])
        self.assertEqual(card['full'] + card['part'] + card['none'], card['applicable'])
        self.assertIn('docs/scorecard/scorecard.json', Page(content).links)
        cvrp = card['families']['combinatorial']
        rounds = [int(path.parent.name[5:]) for filename in ('summary.json', 'transfer.json', 'external.json', 'development.json')
                  for path in (ROOT / 'docs').glob(f'rsi-v[0-9]*/{filename}')]
        rounds.extend(int(path.stem.split('-v')[-1].split('-')[0])
                      for path in (ROOT / 'docs/benchmarks/final').glob('*-v[0-9]*-30s.json'))
        latest = max(rounds)
        self.assertEqual(latest, card['latest_round'])
        self.assertIn(f'RSI v{latest}', content)
        self.assertEqual(card['release']['version'], 'v38')
        self.assertEqual(card['latest_round'], 61)
        diagnostic = json.loads((ROOT/'docs/rsi-v61/development.json').read_bytes())
        self.assertFalse(diagnostic['final_evaluation_complete'])
        self.assertEqual(card['miplib_v61_development'],
                         {k: diagnostic[k] for k in ('models','population','trials','final_evaluation_complete')})
        server = json.loads((ROOT/'docs/benchmarks/server/results/v61-milp-acceptance-2/summary.json').read_bytes())
        self.assertTrue(server['acceptance']['accepted'])
        for key in ('counts', 'comparison', 'acceptance'):
            self.assertEqual(card['miplib_v61'][key], server[key])
        self.assertEqual(card['miplib']['version'], 'v57')
        self.assertEqual(card['miplib_v56']['version'], 'v56')
        self.assertEqual(card['miplib']['v56-package'], card['final_evaluation']['milp_retest']['results']['oa'])
        self.assertEqual(card['miplib']['v57'], card['final_evaluation']['tracks']['milp']['results']['oa'])
        self.assertEqual(card['batch'], json.loads((ROOT / 'docs/rsi-v55/external.json').read_text()))
        self.assertEqual(card['core'], json.loads((ROOT / 'docs/rsi-v54/external.json').read_text()))
        self.assertEqual(card['adaptive'], json.loads((ROOT / 'docs/rsi-v53/external.json').read_text()))
        self.assertEqual(card['tree'], json.loads((ROOT / 'docs/rsi-v43/external.json').read_text()))
        self.assertEqual(card['cover'], json.loads((ROOT / 'docs/rsi-v42/transfer.json').read_text()))
        self.assertEqual(card['challenge'], json.loads((ROOT / 'docs/rsi-v39/summary.json').read_text()))
        self.assertEqual(card['support'], json.loads((ROOT / 'docs/rsi-v40/transfer.json').read_text()))
        self.assertEqual(card['recourse'], json.loads((ROOT / 'docs/rsi-v41/transfer.json').read_text()))
        release = json.loads((ROOT / 'docs/rsi-v31/summary.json').read_text())
        retest = json.loads((ROOT / 'docs/rsi-v34/summary.json').read_text())
        recent = retest['stages']
        followup = json.loads((ROOT / 'docs/rsi-v38/summary.json').read_text())
        current = followup['stages']
        self.assertEqual(card['release']['trial_counts'],
                         {k: followup[k] for k in ('trials', 'rejected', 'timeouts')})
        for field in ('baseline', 'copt'):
            self.assertEqual(card['release'][field], release[field])
        self.assertEqual(card['release']['stages'],
                         release['stages'] | {k: recent[k] for k in ('32', '33', '34')} |
                         {k: current[k] for k in ('35', '36', '37', '38')})
        self.assertEqual(card['release']['retests'], {k: recent[k] for k in ('30', 'hybrid')})
        self.assertEqual(card['release']['comparison'],
                         {k: current[k] for k in ('34', 'hybrid', 'expanded_hybrid')})
        new_protocol = json.loads((ROOT / 'docs/rsi-v38/protocol.json').read_text())
        self.assertEqual(card['release']['comparison_limits'], new_protocol['limits'])
        protocol = json.loads((ROOT / 'docs/rsi-v34/protocol.json').read_text())
        self.assertEqual(card['release']['retest_limits'], protocol['limits'])
        goals = protocol['near_copt']
        self.assertEqual(card['release']['near_copt'], goals)
        for mode, stage in (('default', '37'), ('hybrid', 'hybrid')):
            reached = (release['stages']['25']['optimal'] >= goals['lp_optimal']
                       and current[stage]['feasible'] >= goals['mip_feasible']
                       and current[stage]['near'] >= goals['mip_within_1pct'])
            self.assertEqual(card['release']['reached'][mode], reached)
        self.assertEqual(card['release']['mip_with_reference'], 36)
        timing = content.split('id="benchmarks"', 1)[1].split('id="deadlines"', 1)[0]
        for token in ('v25', 'v37', 'v38', '--hybrid', f'{release["stages"]["25"]["optimal"]}/93',
                      f'{current["hybrid"]["feasible"]}/38', f'{current["hybrid"]["near"]}/36',
                      f'{current["37"]["feasible"]}/38', f'{current["37"]["near"]}/36',
                      'v16', 'v19', 'v21', 'v23'):
            self.assertIn(token, timing)
        self.assertIn('#mps-comparison', Page(timing).links)
        self.assertIn('#mps-expanded', Page(timing).links)
        self.assertEqual(cvrp['version'], 'v23')
        self.assertEqual(cvrp['cells']['panel'], {'state': 'part', 'done': 154, 'total': 10100})
        self.assertNotIn('full', {c['state'] for c in cvrp['cells'].values()})
        with (ROOT / 'docs/rsi-v23/results.csv').open(newline='') as stream:
            routes = [r for r in csv.DictReader(stream) if r['engine'] == 'v23']
        self.assertEqual(len(routes), 154)
        held = [r for r in routes if r['split'] == 'held_out']
        self.assertEqual(len(held), 54)
        self.assertFalse({r['name'] for r in held if r['name'] in json.dumps(cvrp)})
        for cell, field in [('quality', 'within_1pct'), ('time', 'certified_1pct'),
                            ('proof', 'optimal'), ('stability', 'stable'), ('soundness', 'feasible')]:
            self.assertEqual(cvrp['cells'][cell]['done'], sum(int(r[field]) for r in routes))
        self.assertEqual(cvrp['cells']['unseen']['done'], sum(int(r['within_1pct']) for r in held))
        self.assertEqual(cvrp['cells']['scale']['done'],
                         sum(int(r['within_1pct']) for r in routes if int(r['customers']) > 800))
        self.assertIn('PyVRP', grid)
        tsp = cvrp['tsp']
        self.assertEqual(tsp['version'], 'v21')
        self.assertEqual(tsp['earlier'], {'library': 'PSPLIB J30', 'measured': 432})
        self.assertEqual(tsp['cells']['peers']['state'], 'none')
        self.assertNotIn('full', {c['state'] for c in tsp['cells'].values()})
        with (ROOT / 'docs/rsi-v21/results.csv').open(newline='') as stream:
            tours = [r for r in csv.DictReader(stream) if r['engine'] == 'v21']
        self.assertEqual(len(tours), 40)
        held = [r for r in tours if r['split'] == 'held_out']
        self.assertEqual(len(held), 32)
        self.assertEqual(tsp['cells']['unseen']['done'], sum(int(r['optimal']) for r in held))
        self.assertEqual(tsp['cells']['proof']['done'], sum(int(r['optimal']) for r in tours))
        self.assertEqual(tsp['cells']['quality']['done'],
                         sum(r['cost'] != '' and int(r['cost'])*100 <= int(r['reference'])*101 for r in tours))
        self.assertEqual(tsp['cells']['scale']['done'],
                         sum(int(r['optimal']) for r in tours if int(r['cities']) > 100))
        self.assertFalse({r['name'] for r in held if r['name'] in json.dumps(tsp)})
        lp = card['families']['lp']
        self.assertEqual(lp['version'], 'v16')
        with (ROOT / 'docs/rsi-v16/results.csv').open(newline='') as stream:
            linear = [r for r in csv.DictReader(stream) if r['engine'] == 'v16']
        self.assertEqual(len(linear), 98)
        for key, field in [('quality', 'fresh'), ('proof', 'fresh'), ('time', 'under_1s')]:
            self.assertEqual(lp['cells'][key]['done'], sum(int(r[field]) for r in linear))
        self.assertEqual(lp['archived_only'], sum(int(r['archived_only']) for r in linear))
        self.assertEqual(lp['archive_total'], lp['cells']['proof']['done'] + lp['archived_only'])
        self.assertEqual(lp['cells']['diagnosis']['done'], len(linear) - lp['fresh'])
        self.assertEqual({r['key']: r['models'] for r in lp['feedback']},
                         {key: sum(key in r['status'].split('|') for r in linear)
                          for key in ('factor_limit_or_singular', 'no_basis', 'time_limit')})
        self.assertEqual((lp['cells']['unseen']['state'], lp['unseen_version']), ('part', 'v9'))
        # Peer results come from a separate run on the same models and limits.
        for asset in ('results.csv', 'summary.json', 'protocol.json', 'run.json', 'trials.jsonl.gz'):
            self.assertEqual((self.site / 'docs/peers' / asset).read_bytes(), (ROOT / 'docs/peers' / asset).read_bytes())
        for asset in ('results.csv', 'protocol.json'):
            self.assertIn(f'docs/peers/{asset}', Page(content).links)
        with (ROOT / 'docs/peers/results.csv').open(newline='') as stream:
            rivals = list(csv.DictReader(stream))
        self.assertEqual(len(rivals), 2 * (98 + 64))
        best = {}
        for r in rivals:
            entry = best.setdefault((r['family'], r['name']),
                                    dict(ran=False, optimal=False, infeasible=False, objective=None))
            entry['ran'] |= r['ran'] == '1'
            entry['optimal'] |= r['optimal'] == '1'
            entry['infeasible'] |= set(r['status'].split('|')) == {'infeasible'}
            if r['solved'] == '1':
                value = float(r['objective'])
                entry['objective'] = value if entry['objective'] is None else min(value, entry['objective'])
        self.assertTrue(all(entry['ran'] for entry in best.values()))
        self.assertEqual((lp['cells']['peers']['state'], lp['peer_version']), ('full', 'v16'))
        behind = sum(r['fresh'] == '0' and best['lp', r['name']]['optimal'] for r in linear)
        self.assertEqual(lp['cells']['peers'], {'state': 'full', 'done': 98 - behind, 'total': 98})
        self.assertEqual({r['key']: r['models'] for r in lp['versus']}['peer_optimal_no_proof'], behind)
        self.assertEqual(lp['cells']['stability']['total'], 98)
        self.assertEqual(lp['cells']['soundness'], {'state': 'full', 'done': lp['fresh'], 'total': lp['fresh']})
        self.assertEqual(sum(g['models'] for g in lp['by_size']), 98)
        self.assertEqual(sum(g['proved'] for g in lp['by_size']), lp['fresh'])
        self.assertEqual(lp['cells']['scale']['done'], lp['by_size'][-1]['proved'])
        self.assertEqual({r['name'] for r in lp['worklist']}, {r['name'] for r in linear if r['fresh'] == '0'})
        self.assertIn(f'<span>{lp["fresh"]} / 98</span>', grid)
        self.assertIn(f'{lp["cells"]["time"]["done"]} / 98<small>≤ 1 s</small>', grid)
        mip = card['families']['mip']
        self.assertEqual(mip['version'], 'v19')
        gates = json.loads((ROOT / 'docs/rsi-v19/summary.json').read_text())
        self.assertEqual(mip['acceptance'], {v: gates[v]['passed'] for v in ('v17', 'v18', 'v19')})
        self.assertEqual(mip['cells']['panel']['done'], 64)
        self.assertEqual(mip['cells']['unseen']['total'], 16)
        self.assertEqual(mip['cells']['time']['state'], 'part')
        self.assertEqual(mip['cells']['diagnosis']['state'], 'part')
        with (ROOT / 'docs/rsi-v19/results.csv').open(newline='') as stream:
            latest = [r for r in csv.DictReader(stream) if r['engine'] == 'v19']
        self.assertEqual(len(latest), 64)
        self.assertEqual(mip['cells']['quality']['done'], sum(int(r['within_1pct']) for r in latest))
        self.assertEqual(mip['cells']['proof']['done'], sum(int(r['optimal']) for r in latest))
        self.assertEqual(mip['cells']['unseen']['done'],
                         sum(int(r['feasible']) for r in latest if r['split'] == 'held_out'))
        self.assertEqual(mip['finite_bounds'], sum(int(r['bounded']) for r in latest))
        self.assertEqual(mip['solutions'], sum(int(r['feasible']) for r in latest))
        self.assertEqual(mip['cells']['time']['done'], sum(bool(r['target_ms']) for r in latest))
        self.assertEqual(mip['cells']['soundness']['done'], mip['solutions'] + mip['finite_bounds'])
        self.assertEqual((mip['cells']['peers']['state'], mip['peer_version']), ('full', 'v19'))
        behind = refuted = 0
        for r in latest:
            peer = best['mip', r['name']]['objective']
            cost = float(Fraction(r['cost'])) if r['feasible'] == '1' else None
            behind += peer is not None and (cost is None or cost > peer + 1e-6 * max(1.0, abs(peer)))
            # A peer that reports infeasible on every run concludes more than a round with no answer.
            refuted += peer is None and cost is None and best['mip', r['name']]['infeasible']
        self.assertEqual(mip['cells']['peers']['done'], 64 - behind - refuted)
        self.assertEqual({r['key']: r['models'] for r in mip['versus']}['peer_infeasible_ours_none'], refuted)
        self.assertEqual(sum(r['models'] for r in mip['reference_gap']), 64)
        self.assertEqual([g['models'] for g in mip['by_size']],
                         [gates['by_size'][k]['v19']['n'] for k in ('1-512', '513-1024', '1025-2048', '2049-3072')])
        self.assertEqual(sum(g['within_1pct'] for g in mip['by_size']), mip['cells']['quality']['done'])
        # The proposer sees held-out models only as counts.
        hidden = {r['name'] for r in latest if r['split'] == 'held_out'}
        self.assertFalse(hidden & {r['name'] for r in mip['worklist']})
        self.assertEqual(mip['held_out']['models'], len(hidden))
        self.assertEqual(mip['held_out']['no_solution'],
                         sum(r['feasible'] == '0' for r in latest if r['split'] == 'held_out'))
        with (ROOT / 'docs/rsi-v12/reference.csv').open(newline='') as stream:
            previous = {r['name'] for r in csv.DictReader(stream)}
        old = [r for r in latest if r['name'] in previous]
        self.assertEqual(len(old), 28)
        close = sum(int(r['within_1pct']) for r in old)
        # The v19 target belongs to the historical panel in the plan.
        # The public roadmap shows the current product acceptance tests instead.
        english = name == 'index.html'
        plan = (ROOT / PLANS[0 if english else 1]).read_text()
        lp_history = next(line for line in plan.splitlines() if line.startswith('| 3 · ') and 'v16' in line)
        self.assertIn(f'{lp["fresh"]}/98', lp_history)
        history = next(line for line in plan.splitlines() if line.startswith('| 2 · ') and 'v19' in line)
        self.assertIn(f'{close}/28', history)
        self.assertIn('14/28', history)
        upcoming = content.split('id="next"', 1)[1].split('</section>', 1)[0]
        for key, numbers in [('product', '12'), ('solver', '345')]:
            table = plan.split(f'<!-- {key}-milestones -->')[1].split(f'<!-- /{key}-milestones -->')[0]
            expected = [[cell.strip() for cell in row.strip('|').split('|')]
                        for row in table.strip().splitlines()[2:]]
            group = upcoming.split(f'aria-labelledby="{key}-milestones"', 1)[1].split('</ol>', 1)[0]
            rows = re.findall(r'<li id="milestone-(\d+)">(.*?)</li>', group, re.S)
            self.assertEqual([number for number, _ in rows], list(numbers))
            self.assertEqual([[unescape(s) for s in re.findall(r'<(?:h4|p|small)>([^<]+)<', body)]
                              for _, body in rows], expected)
        vision = content.split('id="vision"', 1)[1].split('</section>', 1)[0]
        self.assertIn('choice-result', Page(vision).ids)
        proof = content.split('id="guarantees"', 1)[1].split('</section>', 1)[0]
        self.assertIn('3 × 5 + 1 = 16', proof)
        self.assertEqual(re.findall(r'<li class="oa-g-(\w+)">', proof), ['optimal', 'gap', 'infeasible', 'open'])
        # The opening shows the same knapsack. Three steps tell the whole story and name what already works.
        cover = content.split('class="cover"', 1)[1].split('id="vision"', 1)[0]
        demo = cover.split('id="demo"', 1)[1].split('</figure>', 1)[0]
        for token in ('6a + 10b + 12c', '2a + 3b + 4c ≤ 5', '3 × 5 + 1 = 16'):
            self.assertIn(token, demo)
        story = cover.split('id="highlights"', 1)[1]
        steps = re.findall(r'<li id="step-(\w+)">\s*<h3><a href="#([\w-]+)">([^<]+?) <span.*?class="oa-status oa-(\w+)"', story, re.S)
        self.assertEqual([(key, anchor, state) for key, anchor, _, state in steps],
                         [('say', 'vision', 'draft'), ('proof', 'guarantees', 'ready'),
                          ('improve', 'solver-updates', 'planned')])
        # Each chapter repeats the number and the name of its step, in the same order.
        chapters = re.findall(r'<section id="([\w-]+)"[^>]*>\s*<span class="oa-index oa-chapter"><b aria-hidden="true">(\d)</b>([^<]+)</span>', content)
        self.assertEqual(chapters, [(anchor, str(i), title) for i, (_, anchor, title, _) in enumerate(steps, 1)])
        updates = content.split('id="solver-updates"', 1)[1].split('</section>', 1)[0]
        self.assertTrue({'team-research', 'private-experiments'} <= Page(updates).ids)
        # The mock invitation keeps private use first and submits nothing by itself.
        invite = updates.split('class="oa-invite"', 1)[1].split('</figure>', 1)[0]
        self.assertEqual(len(re.findall(r'<span>[^<]+</span>', invite.split('class="oa-choices"', 1)[1])), 2)
        self.assertNotRegex(invite, r'<(?:button|a|input|form)\b')
        for token in ('GPT', 'RM', 'RSI'):
            self.assertNotIn(token, vision)
            self.assertIn(token, updates)
        self.assertEqual(re.findall(r'class="oa-step oa-(\w+)"', updates),
                         ['dev', 'check', 'stable', 'install'])
        self.assertTrue({SITE_PAGES[name][1] + '#evolution', SITE_PAGES[name][2] + '#next'} <= Page(updates).links)
        # The six families sit in the first chapter and lead to the scorecard.
        overview = vision.split('id="problems"', 1)[1]
        self.assertIn(SITE_PAGES[name][1] + '#scorecard', Page(overview).links)
        groups = re.findall(r'<li id="family-(\w+)"( class="oa-later")?>(.*?)</li>', overview, re.S)
        self.assertEqual([key for key, _, _ in groups],
                         ['linear', 'integer', 'convex', 'nonconvex', 'combinatorial', 'blackbox'])
        # Each family names a question a user might ask and what the solver handles today.
        for _, _, item in groups:
            self.assertRegex(item, r'<strong>[^<]+</strong><p>[^<]+</p>\s*<small><b>[^<]+</b>[^<]+</small>')
        # Black-box methods run only in the RSI lab, so that card must not claim solver support.
        self.assertEqual([key for key, later, _ in groups if later], ['blackbox'])
        self.assertFalse(list((ROOT / 'crates').rglob('*blackbox*')))
        self.assertLess(vision.index('id="problems"'), vision.index('class="oa-say-grid"'))
        self.assertIn(report, Page(content).links)
        self.assertIn(f'../{name}#problems', document(self.site / report).links)
        sheet = 'curves.svg' if name == 'index.html' else 'curves.zh-CN.svg'
        self.assertIn(f'rsi-validation/{sheet}', document(self.site / report).links)
        self.assertEqual((self.site / 'docs/rsi-validation' / sheet).read_text().count('<svg '), 15)
        self.assertLess(content.index('id="quickstart"'), content.index('id="example"'))
        data = re.search(r'<script id="example-model" [^>]*>(.*?)</script>', content, re.S)
        self.assertEqual(json.loads(data[1]), json.loads((ROOT / 'examples/production.json').read_text()))

    def test_development_cases_stay_separate_from_final_scores(self):
        path = 'docs/benchmarks/feedback/protocol.json'
        self.assertEqual((self.site / path).read_bytes(), (ROOT / path).read_bytes())
        spec = json.loads((ROOT / path).read_bytes())
        self.assertIs(spec['development_only'], True)
        self.assertIs(spec['publishable'], False)
        card = json.loads((self.site / 'docs/scorecard/scorecard.json').read_bytes())
        self.assertEqual(card['development_panel'], {
            'version': spec['version'], 'protocol': path, 'development_only': True,
            'publishable': False, 'cases': 38, 'areas': 12, 'cli_cases': 30, 'research_cases': 8})
        expanded = 'docs/benchmarks/feedback/protocol-120.json'
        self.assertEqual((self.site / expanded).read_bytes(), (ROOT / expanded).read_bytes())
        spec = json.loads((ROOT / expanded).read_bytes())
        self.assertIs(spec['development_only'], True)
        self.assertIs(spec['publishable'], False)
        bands = ('small', 'medium', 'large')
        groups = {}
        for key in dict.fromkeys(r['track'] for r in spec['cases']):
            rows = [r for r in spec['cases'] if r['track'] == key]
            counts = {band: sum(r['size_band'] == band for r in rows) for band in bands}
            self.assertTrue(all(counts.values()))
            groups[key] = dict(counts, boundary=sum(r['boundary'] for r in rows))
        self.assertEqual(card['development_panel_v2'], {
            'version': 'rsi-feedback-2', 'protocol': expanded, 'development_only': True,
            'publishable': False, 'cases': 120, 'areas': 12, 'cli_cases': 90, 'research_cases': 30,
            'size_bands': {'small': 37, 'medium': 42, 'large': 41}, 'boundary_cases': 4, 'by_area': groups})
        for home, guide in [('index.html', 'README.md'), ('zh.html', 'README.zh-CN.md')]:
            docs = SOURCE + 'blob/main/docs/benchmarks/feedback/' + guide
            evaluation = solvers = SITE_PAGES[home][1]
            for filename, anchor in [(evaluation, 'benchmarks'), (solvers, 'final-eval')]:
                section = self.site_text(filename).split(f'id="{anchor}"', 1)[1].split('</section>', 1)[0]
                self.assertTrue({path, expanded, docs} <= Page(section).links)
                note = section.split(docs, 1)[1].split('</p>', 1)[0]
                for number in (120, 90, 30, 37, 42, 41, 4, 38):
                    self.assertRegex(note, rf'\b{number}\b')
                self.assertIn('Final reports still require full tracks' if home == 'index.html'
                              else '仅用于开发诊断，终评仍须跑完相关赛道', note)
            scorecard, timing = self.site_text(evaluation).split('id="benchmarks"', 1)
            self.assertTrue({path, expanded} <= Page(scorecard).links)
            table = timing.split('<table class="oa-development">', 1)[1].split('</table>', 1)[0]
            values = [list(map(int, re.findall(r'<td>(\d+)</td>', row)))
                      for row in re.findall(r'<tr><th scope="row">.*?</tr>', table)]
            self.assertEqual(values[:-1], [[*(g[k] for k in bands), g['boundary'], sum(g[k] for k in bands)]
                                           for g in groups.values()])
            self.assertEqual(values[-1], [37, 42, 41, 4, 120])

    def test_public_benchmarks(self):
        self.check_routing_benchmark()
        folder = Path('docs/benchmarks')
        final = folder/'final'
        spec = json.loads((ROOT/final/'protocol.json').read_bytes())
        for f in [*spec['sha256'],'protocol.json','netlib.csv','netlib.json','netlib-v59-30s.csv','netlib-v59-30s.json',
                  'netlib-v60-30s.csv','netlib-v60-30s.json',
                  *(f'{name}-v57-30s.{ext}' for name in ('netlib','miplib') for ext in ('csv','json')),
                  *(f'miplib-v{num}.{ext}' for num in ('55','56','56-package','57') for ext in ('csv','json'))]:
            self.assertEqual((self.site/final/f).read_bytes(), (ROOT/final/f).read_bytes())
        scorecard = json.loads((self.site/'docs/scorecard/scorecard.json').read_bytes())
        card = scorecard['final_evaluation']
        self.assertEqual(card['models'],spec['models'])
        self.assertEqual(set(card['tracks']),set(spec['tracks']))
        self.assertEqual(card['tracks']['lp']['results'],json.loads((ROOT/final/'netlib.json').read_bytes())['results'])
        milp = json.loads((ROOT/final/'miplib-v57.json').read_bytes())
        self.assertEqual(card['tracks']['milp']['results'],milp['results'])
        self.assertEqual(card['milp_trial'],milp['meta'])
        self.assertEqual(card['milp_baseline'],'v56-package')
        # Runs at the limit for final reports sit beside the quick version comparison.
        for key,name in (('lp','netlib-v60'),('milp','miplib-v57')):
            run = json.loads((ROOT/final/f'{name}-30s.json').read_bytes())
            self.assertEqual(card['standard'][key],{k:run[k] for k in ('meta','results','objectives','comparison')})
            self.assertEqual((run['meta']['wall_seconds'],run['meta']['tier']),(spec['mps']['wall_seconds'],'standard'))
        self.assertEqual(scorecard['netlib']['highs'], card['standard']['lp']['results']['highs'])
        for key, old, new, wide in (('netlib_v59','v57','v59',['qap12','qap15']),
                                    ('netlib','v59','v60',[])):
            study = scorecard[key]
            self.assertEqual((study['version'], study['baseline'], study['wall_seconds']), (new,old,30))
            proofs = {}
            for version in (old, new):
                run = json.loads((ROOT/final/f'netlib-{version}-30s.json').read_bytes())
                self.assertEqual(study[version], run['results']['oa'])
                with (ROOT/final/f'netlib-{version}-30s.csv').open(newline='') as stream:
                    proofs[version] = {r['name'] for r in csv.DictReader(stream)
                                       if r['oa_status_1'] == r['oa_status_2'] == 'exact_optimal'}
            self.assertEqual(study['highs'], run['results']['highs'])
            self.assertEqual(study['gained_optima'], sorted(proofs[new] - proofs[old]))
            self.assertEqual(study['lost_optima'], sorted(proofs[old] - proofs[new]))
            self.assertEqual(study['gap_over_1pct'], wide)
        self.assertEqual(card['milp_retest'],json.loads((ROOT/final/'miplib-v56-package.json').read_bytes()))
        for key in set(spec['tracks'])-{'lp','milp'}:
            self.assertIsNone(card['tracks'][key]['results'])
        population = {'lp': (98, 27, 71, 0), 'mip': (240, 6, 7, 227),
                      'convex': (138, 12, 0, 126), 'nonconvex': (102, 0, 0, 102)}
        files = [*(k+'.csv' for k in population), 'protocol.json', 'summary.json', 'results.csv', 'mip-diagnostics.csv',
                 'mip-relaxations.csv', 'reference-check.json', 'deadlines.csv']
        for name in files:
            self.assertEqual((self.site / folder / name).read_bytes(), (ROOT / folder / name).read_bytes())
        with (ROOT / folder / 'results.csv').open(newline='') as stream:
            observations = list(csv.DictReader(stream))
        families = json.loads((self.site / folder / 'summary.json').read_bytes())['families']
        for family, (total, prior, timed, excluded) in population.items():
            sample = families[family]
            self.assertEqual(sample['prior']['total'], prior)
            self.assertEqual(sample['fresh']['total'] + prior, total)
            self.assertEqual(sample['fresh']['attempted'], timed)
            self.assertEqual(sample['fresh']['total'] - timed, excluded)
            for split in ('fresh', 'prior'):
                for engine, stats in sample[split]['engines'].items():
                    runs = [r for r in observations if r['family'] == family
                            and r['engine'] == engine and r['split'] == split]
                    for metric in ('checked', 'bounded', 'proved'):
                        self.assertEqual(sum(r[metric] == '1' for r in runs), stats[metric])
        for page, guide in [('index.html', 'README.md'), ('zh.html', 'README.zh-CN.md')]:
            content = self.site_text(page)
            block = content.split('id="benchmarks"', 1)[1].split('</section>', 1)[0]
            self.check_proof_deadlines(page, block)
            chart = folder / ('coverage.svg' if page == 'index.html' else 'coverage.zh-CN.svg')
            self.assertEqual((self.site/chart).read_bytes(), (ROOT/chart).read_bytes())
            self.assertIn(SOURCE + 'blob/main/docs/benchmarks/' + guide, Page(block).links)
            for library in ('Netlib', 'MIPLIB', 'TSPLIB', 'CVRPLIB'):
                self.assertIn(library, block)
            self.assertEqual(re.findall(r'<table\b[^>]*>', block), ['<table class="oa-development">'])

    def check_proof_deadlines(self, page, block):
        folder = Path('docs/benchmarks')
        en = page == 'index.html'
        chart = folder / ('deadlines.svg' if en else 'deadlines.zh-CN.svg')
        self.assertEqual((self.site / chart).read_bytes(), (ROOT / chart).read_bytes())
        lang = 'en' if en else 'zh-CN'
        self.assertRegex((self.site / chart).read_text(), rf'<svg\b[^>]*\blang="{lang}"')
        self.assertEqual(block.count('id="deadlines"'), 1)
        self.assertIn(f'href="{chart}"', block)
        self.assertNotIn(f'src="{chart}"', block)
        self.assertIn('Time per run' if en else '单次求解时限', block)
        with (self.site / folder / 'deadlines.csv').open(newline='') as stream:
            counts = {(r['budget_s'], r['split']): r for r in csv.DictReader(stream)}
        budgets = ['0.1', '0.25', '0.5', '1', '2', '5', '10']
        self.assertEqual(set(counts), {(b, s) for b in budgets for s in ('all', 'fresh', 'prior')})
        choices = re.findall(r'<input [^>]*name="deadline"[^>]*>', block)
        self.assertEqual(len(choices), len(budgets))
        # Independent replay of the archives, requiring every repeat by each cutoff.
        proofs = {'lp': [28, 66, 76, 81, 85, 86, 86], 'mip': [0, 1, 2, 2, 2, 2, 2],
                  'tsp': [6, 11, 18, 25, 35, 36, 36]}
        feasible = [[0, 3, 15, 32, 42, 47, 47], [18, 33, 40, 40, 40, 40, 40]]
        certified = [[0, 1, 2, 2, 2, 3, 3], [6, 14, 18, 25, 36, 40, 40]]
        families = json.loads((self.site / 'docs/scorecard/scorecard.json').read_text())['families']
        families['cvrp'] = families['combinatorial']
        families['tsp'] = families['cvrp']['tsp']
        directory = self.site / 'docs/rsi-v23'
        with (directory / 'results.csv').open(newline='') as stream:
            references = {r['name']: int(r['reference']) for r in csv.DictReader(stream)}
        with gzip.open(directory / 'trials.jsonl.gz', 'rt') as stream:
            trials = [json.loads(line) for line in stream]
        # Score each seed at the latest checkpoint visible by that cutoff. Require all three.
        def routing_counts(success):
            result = []
            for b in budgets:
                hits = {}
                for trial in trials:
                    name = trial['name']
                    stages = [s for s in trial.get('stages', {}).values() if s['seconds'] <= float(b)]
                    if stages:
                        s = max(stages, key=lambda s: s['seconds'])
                        if success(s['cost'], s['lower'], references[name]):
                            hits.setdefault(name, set()).add(trial['seed'])
                result.append(sum(len(qualified) == 3 for qualified in hits.values()))
            return result

        proofs['cvrp'] = routing_counts(lambda u, l, r: u == l)
        feasible.append(routing_counts(lambda u, l, r: u > 0))
        certified.append(routing_counts(lambda u, l, r: 100 * (u - l) <= u))
        near = routing_counts(lambda u, l, r: 100 * u <= 101 * r)
        report = 'docs/rsi.html' if en else 'docs/rsi.zh.html'
        for family, series in proofs.items():
            panel = families[family]
            self.assertIn(f'{report}#round-{panel["version"][1:]}', Page(block).links)
            curve = block.split(f'<g class="oa-series-{family}">', 1)[1].split('</g>', 1)[0]
            ys = [float(y) for y in re.findall(r'cy="([\d.]+)"', curve)]
            self.assertEqual(ys, [round(236 - 200*n/panel['cells']['proof']['total'], 2) for n in series])
        cells = re.findall(r'<div class="oa-counts" data-budget="([^"]+)" id="[^"]+">(.*?)</div></div>',
                           block, re.S)
        self.assertEqual([budget for budget, _ in cells], budgets)
        for i, (choice, (budget, cell)) in enumerate(zip(choices, cells, strict=True)):
            key = 'oa-budget-' + str(int(float(budget) * 1000))
            self.assertIn(f'id="{key}"', choice)
            self.assertIn(f'aria-describedby="{key}-counts"', choice)
            self.assertIn(f'data-budget="{budget}" id="{key}-counts"', block)
            self.assertIn(f'value="{budget}"', choice)
            self.assertEqual('checked' in choice, budget == '1')
            unit = 's' if en else '秒'
            self.assertIn(f'<label for="{key}">{budget} {unit}</label>', block)
            self.assertIn(f'<path class="{key}"', block)
            self.assertEqual(re.findall(r'· (v\d+)</span>', cell), [families[f]['version'] for f in proofs])
            self.assertEqual(re.findall(r'<b>(.*?)</b>', cell),
                             [f"{series[i]} / {families[f]['cells']['proof']['total']}" for f, series in proofs.items()])
            details = re.findall(r'<small>(.*?)</small>', cell)
            expected = [[str(f[i]), str(c[i]), '1'] for f, c in zip(feasible, certified)]
            expected[-1].extend([str(near[i]), '1'])
            self.assertEqual([re.findall(r'\d+', d) for d in details[1:]], expected)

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
                content = self.site_text(name)
                anchors = re.findall(r'<a\b[^>]*\bdata-round="(\d+)"[^>]*>(.*?)</a>', content, re.S)
                for version, baseline in enumerate(('v4', 'v5', 'v6', 'v7', 'v6', 'v8'), 5):
                    panel = f'v{version}'
                    before, after = (float(expected[f'{panel}/{e}']['total_ms']) for e in (baseline, panel))
                    row = dict(anchors)[str(version)]
                    self.assertIn(f'<span class="oa-cost">{before:.1f} → {after:.1f} ms<small>', row)
                gap = content.split('id="gap"', 1)[1].split('</section>', 1)[0]
                current, _, legacy = gap.partition('<details id="legacy-gap">')
                self.check_solver_comparison(current, name.startswith('docs/'))
                if not name.startswith('docs/'):
                    self.assertFalse(legacy)
                    self.assertNotIn('data-timing=', content)
                    continue
                self.assertIn('quality-time.csv', document(path).links)
                table = re.findall(r'<tr data-timing="([^"]+)">(.*?)</tr>', content, re.S)
                self.assertCountEqual([key for key, _ in table], list(expected))
                fields = ('solve_ms', 'check_ms', 'total_ms', 'total_p90_ms')
                for key, row in table:
                    values = re.findall(r'<td\b[^>]*>\s*(\d+\.\d)\s*</td>', row)
                    self.assertEqual(values, [f'{float(expected[key][k]):.1f}' for k in fields], key)

    def check_solver_comparison(self, block, report):
        mps, extra = block.split('id="mps-comparison"', 1)[1].split('<h3>', 1)[0].split('id="mps-expanded"')
        for version in ('v31', 'v34', 'v38', 'v39', 'v40', 'v41', 'v42', 'v43', 'v53', 'v54', 'v55', 'v56', 'v57'):
            files = ('summary.json', 'results.csv', 'protocol.json')
            if version == 'v57':
                files = ('ring.mps','summary.json','transfer.json')
            if version == 'v56':
                files = ('cover.mps',)
            if version == 'v55':
                files = ('external.json','external.csv','external-protocol.json','ablation.json','ablation.csv',
                         'ablation-counts.csv','batch.mps','reserve.csv','stress.csv')
            if version == 'v54':
                files = ('external.json','external.csv','external-protocol.json','ablation.json','ablation.csv','core.mps')
            if version == 'v53':
                files = ('external.json','external.csv','external-protocol.json','rounds.json','pricing.json','package.json')
            if version == 'v43':
                files = ('external.json', 'external.csv', 'external-protocol.json')
            if version == 'v42':
                files = ('transfer.json','transfer.csv','transfer-protocol.json','public.csv','public.json',
                         'ablation.csv','ablation.json','starts.csv','starts.json','cli.csv','cli.json')
            if version in ('v40', 'v41'):
                files = ('transfer.json', 'transfer.csv', 'transfer-protocol.json', 'regression.json',
                         'regression.csv', 'ablation.json', 'ablation.csv')
                if version == 'v40':
                    files += ('strength.json',)
            for name in files + (('expanded.csv',) if version == 'v38' else ()):
                path = f'docs/rsi-{version}/' + name
                self.assertEqual((self.site / path).read_bytes(), (ROOT / path).read_bytes())
                self.assertIn(path.removeprefix('docs/') if report else path, Page(mps).links)
        data = json.loads((self.site / 'docs/rsi-v31/summary.json').read_text())
        recent = json.loads((self.site / 'docs/rsi-v34/summary.json').read_text())['stages']
        current = json.loads((self.site / 'docs/rsi-v38/summary.json').read_text())['stages']
        for name in ('v25', 'v31 hybrid', 'v34 hybrid', 'v37', 'COPT', '--hybrid'):
            self.assertIn(name, mps)
        stages = data['stages']
        lp = [data['baseline']['lp'], stages['24'], stages['25'], data['copt']['lp']]
        peer = json.loads((self.site / 'docs/peers/summary.json').read_text())['families']
        empty = peer['mip']['engines']['copt']['infeasible']
        mip = [stages['31'], recent['34'], recent['hybrid'], current['34'], current['37'],
               current['hybrid'], dict(data['copt']['mip'], infeasible=empty)]
        scores = [f'{r["optimal"]}/93' for r in lp]
        scores += [score for r in mip for score in
                   (f'{r["feasible"]}/38', f'{r["near"]}/36', f'{r["optimal"]}/38',
                    f'{r.get("infeasible", 0)}/38')]
        self.assertEqual(re.findall(r'<td>(\d+/\d+)</td>', mps), scores)
        self.assertIn('v38', extra)
        self.assertEqual(re.findall(r'<td>(\d+/\d+)</td>', extra), [
            f'{current[mode][k]}/{30 if k=="near" else 31}' for mode in ('38', 'expanded_hybrid')
            for k in ('bounded', 'feasible', 'near', 'optimal', 'infeasible')])
        families = json.loads((self.site / 'docs/scorecard/scorecard.json').read_text())['families']
        for asset in ('results.csv', 'protocol.json'):
            self.assertIn(('' if report else 'docs/') + 'peers/' + asset, Page(block).links)
        expected = []
        for key, metric, cell in [('lp', 'optimal', 'proof'), ('mip', 'within_1pct', 'quality')]:
            ours, study = families[key], peer[key]
            n = study['models']
            self.assertEqual(study['version'], ours['version'])
            self.assertEqual(n, ours['cells'][cell]['total'])
            expected.append((metric, ours['version'], f"{ours['cells'][cell]['done']}/{n}"))
            for engine in ('highs', 'copt'):
                expected.append((metric, engine, f"{study['engines'][engine][metric]}/{n}"))
        self.assertEqual(re.findall(r'data-metric="(\w+)" data-engine="(\w+)">[^<]*<span>.*?<b>(\d+/\d+)</b>',
                                    block, re.S), expected)
        for count in ('162', '131', '31'):
            self.assertIn(count, block)
        self.assertCountEqual(re.findall(r'data-peer="([^"]+)" data-record="([^"]+)"', block),
                              [('highs', '10/4/31'), ('copt', '5/6/17')])
        for engine, label in [('highs', 'HiGHS'), ('copt', 'COPT')]:
            times = peer['lp']['versus'][engine]['proof_time']
            row = block.split(f'<th scope="row">{label}</th>', 1)[1].split('</tr>', 1)[0]
            self.assertEqual(re.findall(r'<td>(.*?)</td>', row), [str(times['models']),
                             f"{times['ours_median_ms']:.1f}", f"{times['peer_median_ms']:.1f}"])
        folder = self.site / 'docs/rsi-v23'
        for asset in ('peer.json', 'peers.csv', 'peer-trials.jsonl.gz'):
            self.assertIn(('' if report else 'docs/') + 'rsi-v23/' + asset, Page(block).links)
        with (folder / 'results.csv').open(newline='') as stream:
            ours = {r['name']: r for r in csv.DictReader(stream) if r['engine'] == 'v23'}
        with (folder / 'peers.csv').open(newline='') as stream:
            rivals = {r['name']: r for r in csv.DictReader(stream)}
        self.assertEqual(set(ours), set(rivals))
        self.assertIn('PyVRP 0.11.3', block)
        self.assertIn('0.5', block)
        self.assertIn('v23', block)
        pairs = families['combinatorial']['peers']['by_split']
        for split, label in [('regression', 'X'), ('held_out', 'XML100')]:
            group = [name for name, r in ours.items() if r['split'] == split]
            shared = [n for n in group if rivals[n]['checked'] == '1' and ours[n]['feasible'] == '1']
            gaps = [int(ours[n]['cost'])-int(rivals[n]['cost']) for n in shared]
            record = [sum(g < 0 for g in gaps), gaps.count(0), sum(g > 0 for g in gaps)]
            self.assertEqual(record, [pairs[split][k] for k in ('ours_better', 'tie', 'peer_better')])
            rows = re.findall(rf'<th scope="row">{label}</th>(.*?)</tr>', block, re.S)
            self.assertEqual(len(rows), 2)
            self.assertEqual(re.findall(r'<td>(.*?)</td>', rows[0]), list(map(str, record)))
            times = [f"{median(float(s[n]['median_ms']) for n in shared):.0f}" for s in (ours, rivals)]
            self.assertEqual(re.findall(r'<td>(.*?)</td>', rows[1]), [f'{len(shared)}/{len(group)}', *times])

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

    def test_cli_integration(self):
        archive = ROOT / 'docs/rsi-history/cli-v5.csv'
        self.assertEqual((self.site / 'docs/cli-v5.csv').read_bytes(), archive.read_bytes())
        with archive.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        controls = [r for r in rows if r['panel'] == 'controls']
        packs = [r for r in rows if r['panel'] == 'knapsack']
        self.assertEqual((len(rows), len(controls), len(packs)), (285, 45, 240))
        self.assertEqual(len({r['name'] for r in rows}), len(rows))
        self.assertTrue(all(r['before_claim'] == r['after_claim'] for r in controls))
        self.assertEqual(sum(r['before_checked_objective'] != r['after_checked_objective']
                             for r in controls), 4)
        for side, matches, proofs in [('before', 210, 183), ('after', 240, 205)]:
            self.assertEqual(sum(r[f'{side}_checked_objective'] == r['optimum'] for r in packs), matches)
            self.assertEqual(sum(r[f'{side}_claim'] == 'exact_integer_optimal' for r in packs), proofs)
        native = {}
        for filename in ('native-release.csv', 'native-controls.csv'):
            archive = ROOT / 'docs/rsi-history' / filename
            self.assertEqual((self.site / 'docs' / filename).read_bytes(), archive.read_bytes())
            with archive.open(newline='') as stream:
                for r in csv.DictReader(stream):
                    native.setdefault(r['panel'], []).append(r)
        self.assertEqual({p: len(rs) for p, rs in native.items()},
                         dict(lp=30, milp=80, tsp=40, cvrp=54, controls=45, knapsack=240))
        for panel, cases in native.items():
            self.assertEqual(len({r['name'] for r in cases}), len(cases), panel)
        for panel, old in [('lp', 12), ('milp', 40)]:
            claim = 'exact_optimal' if panel == 'lp' else 'exact_integer_optimal'
            self.assertEqual(sum(r['before_claim'] == claim for r in native[panel]), old)
            for r in native[panel]:
                self.assertEqual((r['claim'], r['lower'], r['gap']), (claim, r['objective'], '0'))
                if panel == 'lp':
                    self.assertEqual(r['objective'], r['reference'])
        for panel, matches, proofs in [('tsp', 33, 15), ('cvrp', 21, 0)]:
            cases = native[panel]
            self.assertEqual(sum(r['objective'] == r['reference'] for r in cases), matches)
            self.assertEqual(sum(r['claim'] == 'exact_integer_optimal' for r in cases), proofs)
            for r in cases:
                lo, ref, cost, gap = map(Fraction, (r['lower'], r['reference'], r['objective'], r['gap']))
                self.assertTrue(lo <= ref <= cost and cost - lo == gap, r)
                self.assertEqual(r['claim'], 'exact_integer_optimal' if not gap else 'certified_global_gap')
        for side, proofs in [('before', 205), ('after', 218)]:
            self.assertEqual(sum(r[side + '_claim'] == 'exact_integer_optimal'
                                 for r in native['knapsack']), proofs)
            self.assertTrue(all(r[side + '_checked_objective'] == r['optimum'] for r in native['knapsack']))
        for name in (*(pages[1] for pages in LOCAL_PAGES.values()), 'docs/rsi.en.html', 'docs/rsi.html'):
            content = (ROOT / name).read_text().split('id="progress"', 1)[1].split('</section>', 1)[0]
            for token in ('RSI v1–v23', 'RSI v24–v61', 'RSI v61', 'RSI v60', 'native-release.csv', 'native-controls.csv', '12 → 30 / 30',
                          '40 → 80 / 80', '205 → 218 / 240', '33/40', '21/54'):
                self.assertIn(token, content)

    def test_round_ledger(self):
        """The overview lists every round once, newest first, and states the accepted session."""
        rounds = json.loads((ROOT/'docs/rsi-history/rounds.json').read_text())
        counts = json.loads((ROOT/'docs/benchmarks/server/results/v61-milp-acceptance-2/summary.json').read_bytes())['counts']
        for lang, name in (('en', 'docs/project/progress.html'), ('zh', 'docs/project/progress.zh-CN.html')):
            page = (ROOT/name).read_text()
            table = page.split('id="all-rounds"', 1)[1].split('</section>', 1)[0]
            listed = [int(n) for n in re.findall(r'<a href="[^"]*#round-(\d+)">v\d+</a>', table)]
            self.assertEqual(listed, list(range(len(rounds), 0, -1)))
            for r in rounds:
                self.assertIn(r['change'][lang], table)
                self.assertIn(r['result'][lang], table)
            latest = page.split('id="latest-round"', 1)[1].split('</section>', 1)[0]
            for arm in ('baseline', 'candidate', 'highs'):
                for key in ('feasible', 'bounded', 'optimal', 'near_reference'):
                    self.assertIn(f'<td>{counts[arm][key]}/240</td>', latest)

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

        with (ROOT / 'docs/rsi-v12/results.csv').open(newline='') as f:
            wider = [r for r in csv.DictReader(f) if r['split']=='held_out']
        for a, b, key in [('v10','v11','bounded'), ('v11','v12','feasible')]:
            def held_out(e):
                sample = [r for r in wider if r['engine']==e]
                self.assertEqual(len(sample), 11)
                return sum(int(r[key]) for r in sample)
            changes.append((f'{held_out(a)}→{held_out(b)}/11',))

        # Quality trends have a fixed denominator. Acceptance uses a separate held-out group.
        current = results(14)
        gates = json.loads((ROOT / 'docs/rsi-v14/summary.json').read_text())
        near = {}
        for engine in ('v12', 'v13', 'v14'):
            sample = [r for r in current if r['engine'] == engine and r['split'] == 'regression']
            self.assertEqual({r['name'] for r in sample}, {r['name'] for r in results(12)})
            near[engine] = sum(int(r['within_1pct']) for r in sample)
        for a, b in [('v12', 'v13'), ('v13', 'v14')]:
            changes.append((f'{near[a]}→{near[b]}/28', f'{len(gates[b]["gains"])}/9'))

        # LP gates count additions to the archive. Fresh counts require both timed proofs.
        decisions = {}
        linear = results(16)
        lp_summary = json.loads((ROOT / 'docs/rsi-v16/summary.json').read_text())
        for i, older in [(15, 'v9'), (16, 'v15')]:
            version = f'v{i}'
            before = sum(int(r['proved']) for r in linear if r['engine'] == older)
            data = [r for r in linear if r['engine'] == version]
            fresh_count = sum(int(r['fresh']) for r in data)
            after = fresh_count + sum(int(r['archived_only']) for r in data)
            self.assertEqual(after - before, len(lp_summary[version]['gains']))
            changes.append((f'{before}→{after}/98', f'+{after-before}', str(fresh_count),
                            f'{lp_summary["total"][version]["median_ms"]:.0f}ms'))
            decisions[i] = lp_summary[version]['passed']
        mip_summary = json.loads((ROOT / 'docs/rsi-v19/summary.json').read_text())
        for i in (17, 18, 19):
            version = f'v{i}'
            decision = mip_summary[version]
            held = decision['improved_by_split']['held_out']
            self.assertCountEqual(held, decision['gains'])
            decisions[i] = bool(held and not decision['failures'] and not decision['lost_endpoints'])
            self.assertEqual(decision['passed'], decisions[i])
            changes.append((f'{len(held)}/16', f'{mip_summary["total"][version]["median_ms"]:.0f}ms'))
        tsp_summary = json.loads((ROOT / 'docs/rsi-v21/summary.json').read_text())
        tsp = results(21)
        for i, previous in ((20, 'base'), (21, 'v20')):
            version = f'v{i}'
            decision = tsp_summary[version]
            old = sum(int(r['optimal']) for r in tsp if r['engine'] == previous)
            new = [r for r in tsp if r['engine'] == version]
            proofs = sum(int(r['optimal']) for r in new)
            matches = sum(int(r['matched']) for r in new)
            changes.append((f'{old}→{proofs}/40', f'{proofs-old:+}', str(matches),
                            f'{tsp_summary["total"][version]["median_ms"]:.0f}ms'))
            decisions[i] = decision['passed']

        routing = json.loads((ROOT / 'docs/rsi-v23/summary.json').read_text())
        routes = results(23)
        for i, prev, metric in ((22, 'base', 'median_error_pct'), (23, 'v22', 'median_gap_pct')):
            version = f'v{i}'
            decisions[i] = routing['gates'][version]['passed']
            numbers = [f'{routing["total"][version]["median_ms"]:.0f}ms']
            for split in ('regression', 'held_out'):
                panel = routing['by_split'][split]
                cases = [r for r in routes if r['engine'] == version and r['split'] == split]
                wins = sum(int(r['improved']) for r in cases)
                numbers.append(f'{wins}/{len(cases)}')
                numbers.append(f'{panel[prev][metric]:.2f}%→{panel[version][metric]:.2f}%')
            changes.append(numbers)

        controls = None
        rounds = {}
        with (ROOT / 'docs/rsi-v38/expanded.csv').open(newline='') as stream:
            additional = {r['name'] for r in csv.DictReader(stream)}
        self.assertEqual(len(additional), 31)
        for archive in (31, 34, 38):
            mps = json.loads((ROOT / f'docs/rsi-v{archive}/summary.json').read_text())
            cases = results(archive)
            for key, stage in mps['stages'].items():
                label = 'v' + key if key.isdigit() else key
                rows = [r for r in cases if r['stage'] == label]
                expanded = key in ('38', 'expanded_hybrid')
                n = 31 if expanded else 93 if key in ('24', '25') else 38
                self.assertEqual(len(rows), n)
                self.assertEqual(len({r['name'] for r in rows}), n)
                for field in ('feasible', 'optimal', 'near', 'improved'):
                    self.assertEqual(sum(int(r[field]) for r in rows), stage[field])
                if archive == 38:
                    self.assertEqual({r['panel'] for r in rows}, {'expanded' if expanded else 'known'})
                    self.assertEqual(sum(bool(r['reference']) for r in rows), stage['references'])
                    for field in ('bounded', 'infeasible'):
                        self.assertEqual(sum(int(r[field]) for r in rows), stage[field])
                    for r in rows:
                        self.assertEqual(bool(int(r['bounded'])), bool(r['lower']))
                        self.assertEqual(bool(int(r['infeasible'])), r['statuses'].split('|') ==
                                         ['exact_infeasible']*3)
                if expanded:
                    self.assertEqual({r['name'] for r in rows}, additional)
                    self.assertTrue(additional.isdisjoint(controls))
                    self.assertFalse(any(r['copt_objective'] for r in rows))
                if n == 38:
                    panel = {r['name']: r['reference'] for r in rows}
                    if controls is None:
                        controls = panel
                    self.assertEqual(panel, controls)
                    self.assertEqual(sum(bool(r) for r in panel.values()), 36)
                if n in (31, 38):
                    for r in rows:
                        near = False
                        if r['objective'] and r['reference']:
                            cost, ref = Fraction(r['objective']), Fraction(r['reference'])
                            near = abs(cost-ref)*100 <= max(1, abs(ref))
                        self.assertEqual(bool(int(r['near'])), near, (archive, key, r['name']))
                if not key.isdigit() or (archive, key) in ((34, '30'), (38, '34')):
                    continue
                rounds[int(key)] = stage
        for i in range(24, 39):
            stage = rounds[i]
            n = stage['models']
            decisions[i] = stage['accepted']
            primary = stage['optimal'] if i <= 25 or 35 <= i <= 37 else stage['feasible']
            values = [f'{primary}/{n}', str(stage['improved'])]
            if i == 38:
                values = [f'{primary}/31', str(stage['bounded']),
                          f'{mps["stages"]["expanded_hybrid"]["feasible"]}/31']
            elif i >= 35:
                values.append(f'{stage["infeasible"]}/38')
            elif i >= 26:
                values.append(f'{stage["near"]}/36')
            changes.append(values)

        # Recompute the separate v39 comparison from all three columns of the new panel.
        challenge = json.loads((ROOT / 'docs/rsi-v39/summary.json').read_text())
        panel = results(39)
        known = sum(r['reference'] == 'opt' for r in panel)
        self.assertEqual({r['reference'] for r in panel}, {'opt', 'inf'})
        self.assertEqual((challenge['version'], challenge['groups'], challenge['models'],
                          challenge['known']), ('v39', 30, 42, known))
        self.assertEqual(len(panel), 42)
        self.assertEqual(len({r['name'] for r in panel}), 42)
        denominators = {'quality': known, 'point': known, 'dual': known, 'bounded': len(panel),
                        'optimal': known, 'infeasible': len(panel)-known, 'closed': len(panel)}
        challenge_cells = []
        for key, denominator in denominators.items():
            for engine in ('v38', 'v39', 'highs'):
                values = [r[f'{engine}_{key}'] for r in panel]
                self.assertTrue(set(values) <= {'0', '1'})
                total = sum(map(int, values))
                self.assertEqual(total, challenge[engine][key], (engine, key))
                challenge_cells.append(f'{total}/{denominator}')
        old, ours, peer = (challenge[k] for k in ('v38', 'v39', 'highs'))
        decisions[39] = (not challenge['reference_conflicts'] and ours['quality'] > peer['quality']
                         and ours['point'] >= peer['point'])
        self.assertIs(challenge['accepted'], decisions[39])
        changes.append([f'{old["quality"]}→{ours["quality"]}/{known}',
                        f'{ours["quality"]-old["quality"]:+}', f'{peer["quality"]}/{known}',
                        f'{ours["point"]}/{known}', f'{peer["point"]}/{known}'])

        # This independent synthetic panel has no acceptance criterion or reference optima.
        transfer = ROOT / 'docs/rsi-v40'
        support = json.loads((transfer / 'transfer.json').read_text())
        strength = json.loads((transfer / 'strength.json').read_text())
        protocol = json.loads((transfer / 'transfer-protocol.json').read_text())
        with (transfer / 'transfer.csv').open(newline='') as stream:
            panel = list(csv.DictReader(stream))
        self.assertEqual((len(panel), support['models'], protocol['repeats'], protocol['wall_seconds']),
                         (20, 20, 2, 10))
        self.assertEqual({r['sha256'] for r in panel}, {r['sha256'] for r in protocol['models']})
        engines = ('v39', 'v40', 'highs')
        support_cells = []
        for field in ('point', 'bounded', 'tight', 'optimal'):
            for engine in engines:
                total = sum(int(r[f'{engine}_{field}']) for r in panel)
                if field == 'point':
                    self.assertEqual(total, sum(r[f'{engine}_points'] == '2' for r in panel))
                self.assertEqual(total, support[engine][field])
                support_cells.append(f'{total}/20')
        before, after, highs = (support[e]['point'] for e in engines)
        changes.append([f'{before}→{after}/20', f'{after-before:+}', f'{highs}/20'])

        # Recompute the v41 acceptance rule from exact endpoints, independent
        # of the rounded percentages and the standalone HiGHS comparison.
        folder = ROOT / 'docs/rsi-v41'
        recourse = json.loads((folder / 'transfer.json').read_text())
        spec = json.loads((folder / 'transfer-protocol.json').read_text())
        with (folder / 'transfer.csv').open(newline='') as stream:
            apps = list(csv.DictReader(stream))
        self.assertTrue({r['sha256'] for r in apps}.isdisjoint(r['sha256'] for r in panel))
        self.assertEqual({r['sha256'] for r in apps}, {r['sha256'] for r in spec['models']})
        self.assertEqual((len(apps), spec['repeats'], spec['wall_seconds']), (20, 2, 10))
        cells41 = []
        retained = True
        for field in ('point', 'bounded', 'tight', 'optimal'):
            for engine in ('v40', 'v41', 'highs'):
                total = sum(int(r[f'{engine}_{field}']) for r in apps)
                self.assertEqual(total, recourse[engine][field])
                cells41.append(f'{total}/20')
            retained &= all(r[f'v40_{field}'] <= r[f'v41_{field}'] for r in apps)

        def deltas(rival):
            for r in apps:
                if r['v41_point'] == r[rival+'_point'] == '1':
                    base = Fraction(r[rival+'_upper'])
                    yield r['group'], 100*(Fraction(r['v41_upper'])-base)/max(1, abs(base))

        pairs = list(deltas('v40'))
        groups = {g for g, d in pairs if d < 0}
        wins = sum(d < 0 for _, d in pairs)
        losses = sum(d > 0 for _, d in pairs)
        decisions[41] = (retained and len(groups) >= 2 and wins > losses
                         and median(d for _, d in pairs) <= 0 and max(d for _, d in pairs) <= 1)
        self.assertIs(recourse['accepted'], decisions[41])
        self.assertEqual(len(pairs), recourse['v40_cost']['tie'])
        differences = [d for _, d in deltas('highs')]
        ties = sum(abs(d) <= Fraction(1, 10000) for d in differences)
        maximum = f'{float(max(differences)):+.2f}%'
        changes.append(['--joint', f'{wins}/20', f'{recourse["v41"]["tight"]}/20',
                        f'{ties}/20', maximum])

        # Evaluate the v42 rule from paired rational endpoints, without rounded summaries.
        folder = ROOT / 'docs/rsi-v42'
        cover = json.loads((folder / 'transfer.json').read_text())
        with (folder / 'transfer.csv').open(newline='') as stream:
            new = list(csv.DictReader(stream))
        self.assertTrue({r['sha256'] for r in new}.isdisjoint(r['sha256'] for r in apps))
        self.assertEqual(len(new), 20)
        fields = ('point', 'bounded', 'tight', 'optimal')
        cells42 = [f"{sum(int(r[e+'_'+k]) for r in new)}/20"
                   for k in fields for e in ('v41', 'v42', 'highs')]
        retained = all(r['v41_'+k] <= r['v42_'+k] for k in fields for r in new)
        groups = [r['group'] for r in new if Fraction(r['v42_lower']) > Fraction(r['v41_lower'])]
        losses = sum(Fraction(r['v42_lower']) < Fraction(r['v41_lower']) for r in new)
        def own_gap(key):
            pairs = [(Fraction(r[key+'_upper']), Fraction(r[key+'_lower'])) for r in new]
            return median(100*abs(u-l)/max(1, abs(u)) for u,l in pairs)
        old_gap, new_gap = own_gap('v41'), own_gap('v42')
        self.assertTrue(all(r['v41_upper'] == r['v42_upper'] for r in new))
        decisions[42] = retained and len(set(groups)) >= 2 and len(groups) > losses and new_gap < old_gap
        self.assertIs(cover['accepted'], decisions[42])
        changes.append([f'{len(groups)}/20', f'{float(old_gap):.2f}%', f'{float(new_gap):.2f}%'])

        folder = ROOT / 'docs/rsi-v43'
        tree = json.loads((folder / 'external.json').read_text())
        with (folder / 'external.csv').open(newline='') as stream:
            public = list(csv.DictReader(stream))
        self.assertEqual(len(public), 16)
        self.assertTrue({r['sha256'] for r in new}.isdisjoint(r['sha256'] for r in public))
        cells43 = [f"{sum(int(r[e+'_'+k]) for r in public)}/16"
                   for k in fields for e in ('v42', 'v43', 'highs')]
        self.assertTrue(all(Fraction(r['v42_upper']) == Fraction(r['v43_upper']) == Fraction(r['reference'])
                            and r['conflict'] == 'False' for r in public))
        gains = [r['group'] for r in public if Fraction(r['v43_lower']) > Fraction(r['v42_lower'])]
        self.assertTrue(all(Fraction(r['v43_lower']) >= Fraction(r['v42_lower']) for r in public))
        decisions[43] = (len(set(gains)) >= 2 and tree['v43']['median_gap_pct'] < tree['v42']['median_gap_pct']
                         and all(r['v42_'+k] <= r['v43_'+k] for k in fields for r in public))
        self.assertIs(tree['accepted'], decisions[43])
        changes.append(['1→15/16', '+14', '16/16'])
        panel = ROOT/'docs/rsi-v53'
        levels = json.loads((panel/'rounds.json').read_bytes())['levels']
        for level in range(44,53):
            a = levels[str(level)]
            changes.append([f'{a["closed"]}/{a["n"]}',str(a['plans']),str(a['lp_calls'])])
        d = json.loads((panel/'external.json').read_bytes())
        self.assertFalse(d['accepted'])
        self.assertEqual(d['baseline_open_groups'], ['mknap'])
        decisions[53] = False
        changes.append(['19→19/25', '+0', '22/25'])
        cells53 = [f'{d[e][k]}/25' for k in ('point','bounded','tight','optimal') for e in ('v43','v53','highs')]

        v54 = json.loads((ROOT/'docs/rsi-v54/external.json').read_bytes())
        self.assertIs(v54['accepted'], True)
        self.assertEqual(v54['improved_by_group'], dict(m5=6,m10=6))
        decisions[54] = True
        changes.append(['0→6/12', '+6', '4/12'])
        cells54 = [f'{v54[e][k]}/12' for k in ('point','bounded','tight','optimal') for e in ('v53','v54','highs')]

        v55 = json.loads((ROOT/'docs/rsi-v55/external.json').read_bytes())
        self.assertIs(v55['accepted'], True)
        self.assertEqual(v55['improved_by_group'],dict(t25=4,t50=4,t75=4))
        decisions[55] = True
        changes.append(['0→12/12', '+12', '1/12'])
        cells55 = [f'{v55[e][k]}/12' for k in ('point','bounded','tight','optimal') for e in ('v54','v55','highs')]

        previous, latest = (json.loads((ROOT/f'docs/benchmarks/final/miplib-v{v}.json').read_bytes())['results']
                            for v in (55, 56))
        columns = previous['oa'], latest['oa'], latest['highs']
        old, current, peer = (entry['feasible'] for entry in columns)
        changes.append([f'{old}→{current}/240', f'{current-old:+}', f'{peer}/240'])
        cells56 = [f'{entry[k]}/240' for k in ('feasible','bounded','within_1pct','optimal','infeasible','unresolved')
                   for entry in columns]

        previous, latest = (json.loads((ROOT/f'docs/benchmarks/final/miplib-v{v}.json').read_bytes())['results']
                            for v in ('56-package', '57'))
        columns = previous['oa'], latest['oa'], latest['highs']
        old, current, peer = (entry['feasible'] for entry in columns)
        changes.append([f'{old}→{current}/240', f'{current-old:+}', f'{peer}/240'])
        cells57 = [f'{entry[k]}/240' for k in ('feasible','bounded','within_1pct','optimal','infeasible','unresolved')
                   for entry in columns]
        changes.append(['v58'])  # Development only. The public row has no score.
        lp_tables = {}
        for base, version in [(57, 59), (59, 60)]:
            previous, latest = (json.loads((ROOT/f'docs/benchmarks/final/netlib-v{v}-30s.json').read_bytes())['results']
                                for v in (base, version))
            columns = previous['oa'], latest['oa'], latest['highs']
            old, current, peer = (entry['optimal'] for entry in columns)
            changes.append([f'{old}→{current}/98', f'{current-old:+}', f'{peer}/98'])
            lp_tables[base, version] = [f'{entry[k]}/98'
                for k in ('feasible','bounded','within_1pct','optimal','infeasible','unresolved')
                for entry in columns]

        server = json.loads((ROOT/'docs/benchmarks/server/results/v61-milp-acceptance-2/summary.json').read_bytes())['counts']
        old, current, peer = (server[k]['feasible'] for k in ('baseline', 'candidate', 'highs'))
        changes.append([f'{old}→{current}/240', f'{current-old:+}', f'{peer}/240'])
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
                content = self.site_text(name)
                # The report tells the three parts as one story. The site folds the first two into the progress page.
                self.assertEqual(content.count('<div class="progress-story">'), 6 if name in SITE_PAGES else 1)
                story = content.split('<div class="progress-story">', 1)[1]
                sections = re.findall(r'<section\b[^>]*\bid="(progress|gap|next)"[^>]*>(.*?)</section>',
                                      story, re.S)
                self.assertEqual([key for key, _ in sections], ['gap', 'progress', 'next'] if name in SITE_PAGES
                                 else ['progress', 'gap', 'next'])
                progress, gap, upcoming = map(dict(sections).get, ('progress', 'gap', 'next'))
                self.assertEqual(re.findall(r'data-round="([^"]+)"', progress), list(map(str, range(1, 62))))
                rows = re.findall(r'<a\b[^>]*\bdata-round="[^"]+"[^>]*>.*?</a>', progress, re.S)
                self.assertEqual(len(rows), len(changes))
                self.assertIn('Development only' if name in ('index.html','docs/rsi.html') else '仅作开发诊断', rows[57])
                self.assertIn('Passed' if name in ('index.html','docs/rsi.html') else '达标', rows[60])
                self.assertNotRegex(visible_numbers(rows[57]), r'\d+/\d+')
                choices = ('Missed', 'Passed') if name in ('index.html', 'docs/rsi.html') else ('未通过', '通过')
                self.assertIn('Synthetic' if choices[0] == 'Missed' else '合成题', rows[39])
                for choice in choices:
                    self.assertNotIn(choice, rows[39])
                for i, (row, values) in enumerate(zip(rows, changes), 1):
                    self.assertRegex(row, rf'href="[^"]*#round-{i}"')
                    if i in decisions:
                        self.assertIn(f'<small>{choices[decisions[i]]} · ', row)
                    for value in values:
                        self.assertIn(value, visible_numbers(row), f'Round {i}')
                plan = PLANS[0 if document(self.site / name).lang == 'en' else 1]
                self.assertIn(SOURCE + 'blob/main/' + plan, Page(upcoming).links)
                if not name.startswith('docs/'):
                    report = 'docs/rsi.html' if name == 'index.html' else 'docs/rsi.zh.html'
                    for i, row in enumerate(rows, 1):
                        self.assertIn(f'{report}#round-{i}', Page(row).links)
                    self.assertIn(f'{report}#stress-10', Page(progress).links)
                    self.assertIn(f'{report}#gap', Page(gap).links)
                    self.assertNotIn('data-model=', gap)
                    continue
                detail = content.split('id="round-39"', 1)[1].split('</section>', 1)[0]
                self.assertIn(f'<strong>{choices[decisions[39]]}</strong>', detail)
                table = detail.split('id="v39-comparison"', 1)[1].split('</table>', 1)[0]
                self.assertRegex(table, r'(?s)<thead>.*?v38.*?v39.*?HiGHS.*?</thead>')
                self.assertEqual(re.findall(r'<td>(\d+/\d+)</td>', table), challenge_cells)
                detail = content.split('id="round-40"', 1)[1].split('id="round-41"', 1)[0]
                table = detail.split('id="v40-comparison"', 1)[1].split('</table>', 1)[0]
                self.assertRegex(table, r'(?s)<thead>.*?v39.*?v40.*?HiGHS.*?</thead>')
                self.assertEqual(re.findall(r'<td>(\d+/\d+)</td>', table), support_cells)
                for choice in choices:
                    self.assertNotIn(choice, detail)
                self.assertIn('rsi-v40/strength.json', Page(detail).links)
                for count in (strength['queries'], strength['impossible'],
                              *(level['rejected'] for level in strength['levels'].values())):
                    self.assertIn(f'{count:,}', detail)
                detail = content.split('id="round-41"', 1)[1].split('</section>', 1)[0]
                table = detail.split('id="v41-comparison"', 1)[1].split('</table>', 1)[0]
                self.assertRegex(table, r'(?s)<thead>.*?v40.*?v41.*?HiGHS.*?</thead>')
                self.assertEqual(re.findall(r'<td>(\d+/\d+)</td>', table), cells41)
                self.assertIn(f'<strong>{choices[decisions[41]]}</strong>', detail)
                for token in ('--joint', maximum.lstrip('+'), 'backbone-4', 'Lean'):
                    self.assertIn(token, detail)
                detail = content.split('id="round-43"', 1)[1].split('id="round-44"', 1)[0]
                table = detail.split('id="v43-comparison"', 1)[1].split('</table>', 1)[0]
                self.assertEqual(re.findall(r'<td>([0-9]+/[0-9]+)</td>', table), cells43)
                self.assertIn(f'<strong>{choices[decisions[43]]}</strong>', detail)
                for token in ('--tree', '--no-tree', 'mknap1-6', 'Lean'):
                    self.assertIn(token, detail)
                detail = content.split('id="round-53"', 1)[1].split('id="round-54"', 1)[0]
                table = detail.split('id="v53-comparison"', 1)[1].split('</table>', 1)[0]
                self.assertEqual(re.findall(r'<td>([0-9]+/[0-9]+)</td>', table), cells53)
                self.assertIn('--adaptive', detail)
                self.assertIn(f'<strong>{choices[False]}</strong>', detail)
                detail = content.split('id="round-54"', 1)[1].split('</section>', 1)[0]
                table = detail.split('id="v54-comparison"',1)[1].split('</table>',1)[0]
                self.assertEqual(re.findall(r'<td>([0-9]+/[0-9]+)</td>', table), cells54)
                self.assertIn(f'<strong>{choices[True]}</strong>', detail)
                self.assertIn('ReducedCore.lean',detail)
                detail = content.split('id="round-55"',1)[1].split('</section>',1)[0]
                table = detail.split('id="v55-comparison"',1)[1].split('</table>',1)[0]
                self.assertEqual(re.findall(r'<td>([0-9]+/[0-9]+)</td>', table), cells55)
                self.assertIn(f'<strong>{choices[True]}</strong>',detail)
                self.assertIn('BatchBound.lean',detail)
                detail = content.split('id="round-56"',1)[1].split('</section>',1)[0]
                table = detail.split('id="v56-comparison"',1)[1].split('</table>',1)[0]
                self.assertEqual(re.findall(r'<td>([0-9]+/[0-9]+)</td>',table), cells56)
                self.assertIn('Cover56.lean',detail)
                detail = content.split('id="round-57"',1)[1].split('</section>',1)[0]
                table = detail.split('id="v57-comparison"',1)[1].split('</table>',1)[0]
                self.assertEqual(re.findall(r'<td>([0-9]+/[0-9]+)</td>',table), cells57)
                self.assertIn('Project57.lean',detail)
                for (base, version), cells in lp_tables.items():
                    detail = content.split(f'id="round-{version}"',1)[1].split('</section>',1)[0]
                    table = detail.split(f'id="v{version}-comparison"',1)[1].split('</table>',1)[0]
                    self.assertRegex(table, rf'(?s)<thead>.*?Netlib LP.*?2 × 30.*?v{base}.*?v{version}.*?HiGHS.*?</thead>')
                    self.assertEqual(re.findall(r'<td>([0-9]+/[0-9]+)</td>',table), cells)
                detail = content.split('id="round-42"', 1)[1].split('id="round-43"', 1)[0]
                table = detail.split('id="v42-comparison"', 1)[1].split('</table>', 1)[0]
                self.assertRegex(table, r'(?s)<thead>.*?v41.*?v42.*?HiGHS.*?</thead>')
                self.assertEqual(re.findall(r'<td>(\d+/\d+)</td>', table), cells42)
                self.assertIn(f'<strong>{choices[decisions[42]]}</strong>', detail)
                self.assertIn('Lean', detail)
                gap = gap.split('<details id="legacy-gap">', 1)[1]
                self.assertCountEqual(re.findall(r'data-peer="([^"]+)" data-record="([^"]+)"', gap), records)
                self.assertIn('27.5%', gap)
                self.assertIn('48.05', gap)
                self.assertIn('1/6', gap)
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
                self.assertIn('rsi-v10/bounds.csv', gap)
                self.assertIn('#round-10', Page(gap).links)
                self.assertIn('#round-9', Page(gap).links)
                self.assertIn('#round-7', Page(gap).links)
                for engine, label in [('v6', 'v6'), ('v9', 'v9'), ('copt', 'COPT'), ('highs', 'HiGHS')]:
                    count = sum(int(r['checked']) for r in repeat_lp if r['engine'] == engine)
                    self.assertIn(f'{label}{count}/27', visible_numbers(gap))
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
        for name, guide in [('index.html', 'guide.md#first-run'), ('zh.html', 'guide.zh-CN.md#首次运行')]:
            page = self.site / name
            self.assertIn(SOURCE + 'blob/main/docs/' + guide, document(page).links)
            html = page.read_text()
            # The page shows the same first-run commands as the guide.
            commands = re.search(r'```sh\n(.*?)\n```', (ROOT / 'docs' / guide.split('#')[0]).read_text().split(
                '\n## First run\n' if name == 'index.html' else '\n## 首次运行\n', 1)[1], re.S)
            self.assertIn('<code id="local-commands">' + commands[1] + '</code>', unescape(html))
            # plan.js rewrites these commands and this note when the reader changes the hours.
            stated = re.search(r'<p id="local-model">.*?<code>objective</code>[^<]*<code>(.*?)</code>', html, re.S)
            self.assertEqual(stated[1], report['objective'])
            ceiling = int(report['global_bound']) * 1000
            self.assertIn(f'¥{ceiling:,}', html.split('<p id="local-model">', 1)[1].split('</p>', 1)[0])
            self.assertIn(f'id="ceiling">¥{ceiling:,}</strong>', html)
            self.assertIn(f'for="hours">¥{ceiling:,}</output>', html)

    def test_project_selection_proof(self):
        binary = ROOT / 'target/debug/oa'
        model = 'examples/knapsack.json'
        for plan in PLANS:
            text = (ROOT / plan).read_text()
            self.assertIn(f'./target/debug/optimize-anything solve {model} --output choice.cert.json\n'
                          './target/debug/optimize-anything verify choice.cert.json --json', text)
        with TemporaryDirectory() as tmp:
            proof = Path(tmp) / 'choice.cert.json'
            subprocess.run([binary, 'solve', model, '--output', proof], cwd=ROOT,
                           check=True, capture_output=True, timeout=15)
            verify = [binary, 'verify', proof, '--json']
            report = json.loads(subprocess.check_output(verify, timeout=15))
            self.assertTrue(report['accepted'])
            self.assertEqual(report['claim'], 'exact_integer_optimal')
            self.assertEqual(report['solution'], ['1', '1', '0'])
            self.assertEqual([report[key] for key in ('objective', 'global_bound', 'absolute_gap')],
                             ['16', '16', '0'])
            # A changed budget must invalidate the old proof.
            bundle = json.loads(proof.read_text())
            bundle['problem']['model']['capacity'] = '4'
            proof.write_text(json.dumps(bundle))
            rejected = subprocess.run(verify, capture_output=True, timeout=15)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn('原始组合问题', rejected.stderr.decode())
            bundle['problem']['model']['capacity'] = '5'
            bundle['evidence']['certificate']['mip_certificate']['incumbent'] = ['1', '1', '1']
            proof.write_text(json.dumps(bundle))
            rejected = subprocess.run(verify, capture_output=True, timeout=15)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertFalse(json.loads(rejected.stdout)['accepted'])


if __name__ == '__main__':
    unittest.main()

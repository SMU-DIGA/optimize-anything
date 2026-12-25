"""Browser regression checks for the bilingual public pages.

Run python3 tests/site_layout.py with Playwright and Chromium installed.
Uses only the checked-in HTML and CSS. Pass --live to check deployed pages.
"""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE = 'https://smu-diga.github.io/optimize-anything/'
WIDTHS = (320, 360, 380, 381, 390, 480, 481, 490, 560, 680, 740, 761, 768, 840, 841, 851, 900, 921,
          980, 981, 1024, 1101, 1258, 1260, 1440, 1920)

# Measure the typeset content as well as each box. A grid cell may overflow
# into its neighbour without making the document itself scroll.
MEASURE = """() => {
    const failures = [];
    const check = (ok, el) => {
        if (!ok) failures.push([el.closest('[id]')?.id, el.tagName, el.textContent.trim().slice(0, 40)]);
    };
    check(document.documentElement.scrollWidth <= innerWidth, document.documentElement);
    const nav = document.getElementById('sections');
    if (nav) {
        check(nav.getBoundingClientRect().right <= nav.parentElement.getBoundingClientRect().right + 1, nav);
        check(nav.scrollWidth <= nav.clientWidth + 1, nav);
    }
    const range = document.createRange();
    for (const el of document.querySelectorAll(
        '.oa-proof > *, .oa-finding b, .oa-goal small, .oa-step p, .oa-scorecard tbody td, ' +
        '.oa-say-grid p, .oa-step h3, .oa-plan h4, #project-choices label, #choice-result, ' +
        '.oa-plan-heading, .oa-return, .oa-feeds, .oa-demo li > *, .oa-math code, .oa-storyline h2, .oa-storyline li > *, ' +
        '.oa-cycle span, .oa-chapter, .oa-status, .problem-head > *, .problem-list li > *, .problem-list .oa-foot, .oa-scope, .oa-say-grid h3, .oa-guarantees li > *, ' +
        '.oa-path h3, .oa-path p, .oa-invite > :not(.oa-line), .oa-choices span, .oa-line span, ' +
        '.oa-page-title > *, .oa-local h3, .oa-local p, .oa-local pre, ' +
        '#mip-outcomes span, #mip-count, .mip-change > *, .metric strong, .measure, #oa-dashboard table:not(.ledger table) :is(td,th), #oa-dashboard nav a'
    )) {
        if (!el.offsetWidth) continue;
        const box = el.getBoundingClientRect();
        range.selectNodeContents(el);
        for (const fragment of range.getClientRects()) {
            if (fragment.width && (fragment.left < box.left - 2 || fragment.right > box.right + 2)) {
                check(false, el);
                break;
            }
        }
    }
    for (const el of document.querySelectorAll(
        '.progress-story > section > p, .oa-plan p, .v5-result .lede, #tracks .track-lede, #oa-dashboard .box > p, #miplib-study > p, #miplib-standard > p'
    )) {
        if (!el.offsetWidth) continue;
        const parent = el.parentElement, style = getComputedStyle(parent);
        const column = parent.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        check(Math.abs(el.offsetWidth - column) <= 2, el);
    }
    for (const el of document.querySelectorAll('.oa-grid-scroll, #oa-dashboard .scroll:not(.ledger)')) {
        check(el.scrollWidth <= el.clientWidth + 1, el);
    }
    // A select can silently truncate a model name without creating horizontal scroll.
    for (const el of document.querySelectorAll('.mip-select select')) {
        if (!el.offsetWidth) continue;
        const style = getComputedStyle(el);
        const ctx = document.createElement('canvas').getContext('2d');
        ctx.font = style.fontWeight + ' ' + style.fontSize + ' ' + style.fontFamily;
        const text = Math.max(...Array.from(el.options, o => ctx.measureText(o.textContent).width));
        check(text + parseFloat(style.paddingLeft) + parseFloat(style.paddingRight) + 20 <= el.clientWidth, el);
    }
    const score = document.querySelector('.oa-scorecard');
    if (score) {
        const headers = [...score.querySelectorAll('thead th')];
        for (const row of score.querySelectorAll('tbody tr')) {
            const labels = [...row.querySelectorAll('.oa-dimension')];
            check(labels.length === headers.length && labels.every((label, i) =>
                label.textContent === headers[i].textContent &&
                (label.offsetWidth > 0) === (getComputedStyle(row).display === 'grid')), row);
        }
    }
    return failures;
}"""


def check_home_navigation(page):
    page.evaluate("document.documentElement.style.scrollBehavior = 'auto'")
    for section in ('vision', 'solver-updates', 'quickstart'):
        page.locator(f'.actions a[href="#{section}"]').click()
        page.wait_for_function("id => document.getElementById(id).getBoundingClientRect().top < 160", arg=section)
        page.wait_for_timeout(100)
        alternate = page.locator('.language a:not([aria-current])')
        alternate.focus()
        # The interactive example sits beside the last heading on wide screens.
        expected = ('#quickstart', '#example') if section == 'quickstart' else ('#' + section,)
        assert alternate.get_attribute('href').endswith(expected), alternate.get_attribute('href')
    # Each step of the storyline opens the chapter with the same number.
    steps = page.locator('.oa-storyline h3 a')
    assert steps.count() == 3
    for i in range(3):
        steps.nth(i).click()
        page.wait_for_function(
            "n => [...document.querySelectorAll('.oa-chapter b')].find(b => b.textContent === n)"
            ".closest('section').getBoundingClientRect().top < 160", arg=str(i + 1))

def check_site_navigation(page):
    """Every page lists the same pages, marks itself and reaches its translation."""
    current = page.locator('#sections a[aria-current="page"]')
    assert page.locator('#sections a').count() == 3 and current.count() == 1
    here = page.url.split('#')[0].split('?')[0]
    assert current.evaluate('a => a.href') == here
    alternate = page.locator('.language a:not([aria-current])').evaluate('a => a.href')
    assert alternate != here and page.locator('.language a[aria-current="page"]').evaluate('a => a.href') == here


def check_old_bookmarks(page, live):
    """Anchors of the former single page lead to the page that now holds the section."""
    home = page.url.split('#')[0].split('?')[0]
    zh = page.locator('html').get_attribute('lang') != 'en'
    for anchor, stem in (*((name, 'progress') for name in ('evolution', 'scorecard', 'deadlines', 'progress', 'gap', 'miplib-study')),
                         ('next', 'roadmap'), ('roadmap', 'roadmap')):
        page.goto(home + '#' + anchor)
        suffix = ('.zh.html' if live else '.zh-CN.html') if zh else '.html'
        page.wait_for_url(lambda url: url.split('#')[0].endswith('/' + stem + suffix), timeout=5000)
        assert page.url.endswith('#' + ('next' if anchor == 'roadmap' else anchor)), page.url
        # Results that are folded away open for a link into them.
        page.wait_for_function("id => document.getElementById(id).getClientRects().length > 0", arg=page.url.split('#')[1], timeout=5000)
    page.goto(home + '#round-12')
    page.wait_for_url(lambda url: 'rsi' in url.split('/')[-1] and url.endswith('#round-12'), timeout=5000)
    page.goto(home + '#vision')
    page.wait_for_timeout(200)
    assert page.url == home + '#vision'
    page.goto(home)


def check_project_choices(page):
    english = page.locator('html').get_attribute('lang') == 'en'
    choices = page.locator('#project-choices input')
    result = page.locator('#choice-result')
    assert choices.count() == 3 and result.get_attribute('data-state') == 'optimal'
    # All eight selections, ending with the documented optimum A+B.
    for mask in (0, 1, 2, 4, 5, 6, 7, 3):
        for i in range(3):
            choices.nth(i).set_checked(bool(mask & (1 << i)))
        cost = sum(w for i, w in enumerate([2, 3, 4]) if mask & (1 << i))
        value = 3 * cost + int(bool(mask & 2))
        state = 'over' if cost > 5 else 'optimal' if value == 16 else 'feasible'
        assert result.get_attribute('data-state') == state
        expected = f'Cost {cost} · Return {value}' if english else f'花费 {cost} 万元 · 收益 {value} 万元'
        assert result.text_content().startswith(expected)


def check_production_example(page):
    """The commands solve the model on offer, and the solver returns the profit shown."""
    home = page.url.split('#')[0].split('?')[0]
    binary = ROOT / 'target/debug/oa'
    first_run = page.locator('#local-commands').text_content()
    assert ' solve examples/production.json ' in first_run
    # The last value arrives in the address, as it does after switching language.
    for hours in ('5', '6', '4', '8', '5.5', '5', '6.5'):
        if hours == '6.5':
            page.goto(home + '?hours=6.5')
        else:
            page.locator('#hours').evaluate(
                "(el, v) => { el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); }", hours)
        link = page.locator('#save-example')
        saved, href = link.get_attribute('download'), link.get_attribute('href')
        commands = page.locator('#local-commands').text_content()
        note = page.locator('#local-model')
        stated = note.locator('code').last.text_content()
        profit = page.locator('#daily').text_content()
        assert profit in note.text_content() and profit == page.locator('#ceiling').text_content()
        if hours == '5':
            assert saved == 'production.json' and commands == first_run and not href.startswith('data:')
            model = json.loads((ROOT / 'examples/production.json').read_text())
        else:
            assert saved == f'production-{hours}h.json' and saved in note.text_content()
            proof = f'production-{hours}h.cert.json'
            assert f' solve {saved} --json --output {proof}\n' in commands, commands
            assert commands.endswith(f' verify {proof} --json'), commands
            assert 'examples/production.json' not in commands and 'production.cert.json' not in commands
            assert commands.count('\n') == first_run.count('\n')
            model = json.loads(unquote(href.split(',', 1)[1]))
        assert model['constraints'][1]['rhs'] == hours
        assert Fraction(stated) * 1000 == int(profit.lstrip('¥').replace(',', ''))
        if binary.exists():
            # Only execute these fixed commands. The page's own commands are data.
            with TemporaryDirectory() as tmp:
                (Path(tmp) / saved).write_text(json.dumps(model))
                subprocess.run([binary, 'solve', saved, '--output', 'proof.json'],
                               cwd=tmp, check=True, capture_output=True, timeout=15)
                report = json.loads(subprocess.check_output([binary, 'verify', 'proof.json', '--json'], cwd=tmp, timeout=15))
            assert report['accepted'] and report['claim'] == 'exact_optimal'
            assert report['objective'] == stated, (hours, report['objective'], stated)
    page.goto(home)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for local, deployed in [
            ('project/index.html', 'index.html'), ('project/index.zh-CN.html', 'zh.html'),
            *((f'project/{stem}{end}', f'{stem}{out}') for stem in ('progress', 'roadmap')
              for end, out in (('.html', '.html'), ('.zh-CN.html', '.zh.html'))),
            ('comparison/index.html', 'docs/comparison/index.html'),
            ('comparison/index.zh-CN.html', 'docs/comparison/index.zh-CN.html'),
            ('rsi.en.html', 'docs/rsi.html'), ('rsi.html', 'docs/rsi.zh.html'),
        ]:
            page = browser.new_page()
            page.goto(SITE + deployed if args.live else (ROOT/'docs'/local).as_uri())
            page.evaluate("document.fonts.ready.then(() => document.querySelectorAll('details').forEach(d => d.open = true))")
            if local.startswith('project/'):
                check_site_navigation(page)
            if local.startswith('project/index'):
                check_old_bookmarks(page, args.live)
                page.evaluate("document.fonts.ready.then(() => document.querySelectorAll('details').forEach(d => d.open = true))")
                for width in (320, 1280):
                    page.set_viewport_size(dict(width=width, height=900))
                    check_home_navigation(page)
                check_project_choices(page)
                check_production_example(page)
                page.evaluate("document.fonts.ready.then(() => document.querySelectorAll('details').forEach(d => d.open = true))")
            if page.locator('#mip-picker').count():
                page.wait_for_selector('#mip-picker', state='visible')
                assert page.locator('#mip-model option').count() == 240
                assert page.locator('#mip-totals thead th').all_text_contents()[1:] == ['v56', 'v57', 'HiGHS']
                totals = page.locator('#mip-totals tbody tr').evaluate_all(
                    'rows => rows.map(r => [...r.querySelectorAll("b")].map(b => Number(b.textContent)))')
                assert list(map(int, page.locator('.mip-change b').all_text_contents())) == [
                    totals[i][1] - totals[i][2] for i in (0, 4, 1)]
                initial = page.locator('#mip-model').input_value()
                arrows = page.locator('#mip-picker button')
                arrows.last.click()
                assert page.locator('#mip-model').input_value() != initial
                arrows.first.click()
                assert page.locator('#mip-model').input_value() == initial
                for key in ('peer', 'oa', 'gain', 'loss', 'higher', 'lower', 'wider', 'narrower',
                            'bound', 'oa-point', 'peer-point', 'open', ''):
                    page.locator('#mip-subset').select_option(value=key)
                    label = page.locator('#mip-subset option:checked').text_content()
                    count = int(label.rsplit('(', 1)[1].removesuffix(')'))
                    assert page.locator('#mip-model option').count() == count, (key, label)
                    assert page.locator('#mip-model').is_disabled() == (count == 0)
                    assert page.locator('#mip-model option').evaluate_all(
                        '(rows,k) => rows.every(o => !k || o.dataset.groups.split(" ").includes(k))', key)
                assert page.locator('#mip-model option').count() == 240
                assert page.locator('#mip-outcomes b').all_text_contents() == page.locator(
                    '#mip-model option').first.evaluate('(o) => [o.dataset.old,o.dataset.new,o.dataset.peer]')
            for width in WIDTHS:
                page.set_viewport_size(dict(width=width, height=930))
                failures = page.evaluate(MEASURE)
                if failures:
                    raise AssertionError((local, width, failures[:5]))
            print(local, len(WIDTHS), 'widths checked', flush=True)
            page.close()
        browser.close()


if __name__ == '__main__':
    main()

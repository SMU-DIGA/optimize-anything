"""Browser regression checks for the bilingual public pages.

Run python3 tests/site_layout.py with Playwright and Chromium installed.
Uses only the checked-in HTML and CSS. Pass --live to check deployed pages.
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE = 'https://smu-diga.github.io/optimize-anything/'
WIDTHS = (320, 360, 390, 490, 560, 680, 740, 761, 768, 851, 900, 921, 1024, 1101, 1258, 1260, 1440, 1920)

# Measure the typeset content as well as each box. A grid cell may overflow
# into its neighbour without making the document itself scroll.
MEASURE = """() => {
    const failures = [];
    const check = (ok, el) => {
        if (!ok) failures.push([el.closest('[id]')?.id, el.tagName, el.textContent.trim().slice(0, 40)]);
    };
    check(document.documentElement.scrollWidth <= innerWidth, document.documentElement);
    const range = document.createRange();
    for (const el of document.querySelectorAll(
        '.oa-proof > *, .oa-finding b, .oa-goal small, .oa-step p, .oa-scorecard tbody td, ' +
        '#mip-outcomes span, #mip-count, .metric strong, .measure, #oa-dashboard table:not(.ledger table) :is(td,th), #oa-dashboard nav a'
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
        '.progress-story > section > p, .oa-plan p, .v5-result .lede, #tracks .track-lede, #oa-dashboard .box > p'
    )) {
        if (!el.offsetWidth) continue;
        const parent = el.parentElement, style = getComputedStyle(parent);
        const column = parent.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        check(Math.abs(el.offsetWidth - column) <= 2, el);
    }
    for (const el of document.querySelectorAll('.oa-grid-scroll, #oa-dashboard .scroll:not(.ledger)')) {
        check(el.scrollWidth <= el.clientWidth + 1, el);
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for local, deployed in [
            ('project/index.html', 'index.html'), ('project/index.zh-CN.html', 'zh.html'),
            ('comparison/index.html', 'docs/comparison/index.html'),
            ('comparison/index.zh-CN.html', 'docs/comparison/index.zh-CN.html'),
            ('rsi.en.html', 'docs/rsi.html'), ('rsi.html', 'docs/rsi.zh.html'),
        ]:
            page = browser.new_page()
            page.goto(SITE + deployed if args.live else (ROOT/'docs'/local).as_uri())
            page.evaluate("document.fonts.ready.then(() => document.querySelectorAll('details').forEach(d => d.open = true))")
            if page.locator('#mip-picker').count():
                page.wait_for_selector('#mip-picker', state='visible')
                assert page.locator('#mip-model option').count() == 240
                initial = page.locator('#mip-model').input_value()
                arrows = page.locator('#mip-picker button')
                arrows.last.click()
                assert page.locator('#mip-model').input_value() != initial
                arrows.first.click()
                assert page.locator('#mip-model').input_value() == initial
                for key in ('peer', 'oa', 'gain', 'higher', 'lower', 'wider', 'bound', 'open', ''):
                    page.locator('#mip-subset').select_option(value=key)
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

#!/usr/bin/env python3
"""Build the English RSI report from the same checked-in measurements as the Chinese edition."""
import argparse
import re

import html_report

OUTPUT = html_report.DOCS / 'rsi.en.html'

# Require an explicit English label for every value, including the pilot names in the CSV.
LABELS = {
    '训练': 'Training', '留出': 'Holdout', '全部': 'All',
    '训练集': 'Training', '留出集': 'Holdout', '题': 'cases',
    '首测': 'Initial', '重建': 'Rebuild',
    '其余 20 题': 'Other 20 cases',
    '{label}题目，原版 0%，v1 实测降低 {first:.2%}，v2 估算累计降低 {cumulative:.2%}':
        '{label} cases. Time saved relative to the original, 0% at baseline, '
        '{first:.2%} measured for v1 and {cumulative:.2%} estimated for v2.',
    '线性': 'Linear', '混合整数': 'Mixed integer', '凸二次': 'Convex quadratic',
    '多项式': 'Polynomial', '组合': 'Combinatorial',
    '最优': 'Optimal', '可行': 'Feasible', '无结论': 'No claim',
    '新增吻合': 'New match', '吻合': 'Match', '未吻合': 'Miss', '无核验值': 'No value',
    '已证最优': 'Optimal', '未证明': 'Unproved', '—': '—',
    '未测': 'Unmeasured', '保留试跑': 'Retained', '未入选': 'Rejected',
    'Bland → Dantzig 策略初测': 'Bland → Dantzig, first test',
    'Bland → Dantzig 精细计时': 'Bland → Dantzig, precise timing',
    'Lean 核验下的 Bland → Dantzig 初测': 'Bland → Dantzig, first Lean check',
    'Lean 审计下的 Bland → Dantzig 复测': 'Bland → Dantzig, Lean audit rerun',
    'Bland → Dantzig 策略复测': 'Bland → Dantzig, rerun',
    'Lean 核验下的 Bland → Dantzig 终测': 'Bland → Dantzig, final Lean check',
    'Lean 核验下的 Bland → Dantzig 静默复测': 'Bland → Dantzig, quiet Lean rerun',
    'Codex 优化有理数取负（Lean 核验）': 'Codex rational negation with Lean',
    '五类单次试跑（Bland → Dantzig）': 'Five families, Bland → Dantzig once',
    '五类 Codex 枢轴行倒数复用': 'Five families, Codex pivot reciprocal reuse',
    '公开集 Bland → Dantzig 初测': 'Public set, first Bland → Dantzig test',
    '公开集 Bland → Dantzig 复测': 'Public set, Bland → Dantzig rerun',
}


def render():
    report = html_report.render('report_template.en.html', LABELS.__getitem__)
    if re.search(r'[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]', report):
        raise ValueError('untranslated text in English RSI report')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='fail if the checked-in report is stale')
    args = parser.parse_args()
    report = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding='utf-8') != report:
            parser.error('stale docs/rsi.en.html, run python3 tools/rsi/html_report_en.py')
        print('English RSI report up to date')
    else:
        OUTPUT.write_text(report, encoding='utf-8')

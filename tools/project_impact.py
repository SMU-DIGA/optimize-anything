"""Evidence for the first two questions on the bilingual project site."""
import csv
from html import escape

from rsi.direct_summary import cli_changes, load


def published_results(path):
    with path.open(newline='') as f:
        rows = list(csv.DictReader(f))
    if [(r['solver'], r['version'], r['solved']) for r in rows] != [
            ('COPT', '9.0.0', '225'), ('OptVerse', '2.0.1', '210')] or any(
            (r['date'], r['threads'], r['limit_s'], r['total']) != ('2026-11-20', '12', '7200', '240')
            for r in rows):
        raise ValueError('Update the commercial benchmark commentary for this snapshot')
    return rows


def reference_gains(directory, lang):
    """Separate checked feasibility, published objectives and actual proofs."""
    with (directory / 'rsi-search-v1.csv').open(newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['run'] == '1' and r['reference_minimum']]
    before, after = [{r['name']: r for r in rows if r['solver'] == stage}
                     for stage in ('baseline', 'candidate')]
    labels = {'miplib3-stein27': 'STEIN27', 'sfu-rosenbrock-2d': 'Rosenbrock',
              'sfu-beale': 'Beale', 'sfu-booth': 'Booth'}
    hits = [{n for n, r in stage.items() if r['reference_error'] == '0'} for stage in (before, after)]
    if (len(rows) != 26 or before.keys() != after.keys() or len(before) != 13
            or [len(h) for h in hits] != [6, 10] or hits[1] - hits[0] != labels.keys()
            or sum(r['claim'].endswith('_optimal') for r in after.values()) != 4
            or any(before[n]['claim'] != r['claim'] for n, r in after.items())):
        raise ValueError('Review round-one gains on the 13 public cases')
    with (directory / 'rsi-defaults.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            stage = before if r['stage'] == 'product' else after
            if r['name'] in stage and any(r[k] != stage[r['name']][k]
                                          for k in ('split', 'reference_error', 'claim', 'checked_objective')):
                raise ValueError('Revisit public objectives across RSI and CLI experiments')
    examples = []
    for name, label in labels.items():
        a, b = before[name], after[name]
        if b['claim'] != 'exact_feasible' or b['checked_objective'] != b['reference_minimum']:
            raise ValueError(f'Review the new reference match on {name}')
        split = {'train': ('Training', '训练集'), 'holdout': ('Holdout', '留出集')}[b['split']]
        examples.append(f'<li><span>{label}</span><b>{escape(a["checked_objective"])} → '
                        f'{escape(b["checked_objective"])}</b><small>{split[lang == "zh"]}</small></li>')
    return '<ul class="new-matches">' + ''.join(examples) + '</ul>'


def timing_panel(key, label, builds, lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    def bar(name, ms):
        return (f'<div class="cost-bar"><span>{name}</span><i aria-hidden="true">'
                f'<b style="width:{100 * ms / maximum:.3f}%"></b></i><span>{ms:,.2f} ms</span></div>')

    maximum = max(max(b.before, b.after) for b in builds)
    output = [f'<div id="cost-{key}" class="tab-panel" role="tabpanel" data-group="cost" '
              f'aria-labelledby="see-{key}" tabindex="0"><h3>{label}</h3>']
    for title, b in zip((t('Initial', '首测'), t('Rebuild', '重建复测')), builds):
        stats = t(f'{b.faster} faster · {b.slower} slower', f'{b.faster} 题更快 · {b.slower} 题更慢')
        output.append(f'<div class="cost-head"><strong>{title}</strong><span>{stats}</span>'
                      f'<b>−{b.reduction:.2%}</b></div>')
        output.append(bar(t('Product', '原版'), b.before) + bar('RSI v3', b.after))
    a, b = builds
    output.append('<p class="cost-foot">' + t(
        f'Saved {a.saved:,.2f} and {b.saved:,.2f} ms in total. Median reduction per case was '
        f'{a.median_reduction:.2%} and {b.median_reduction:.2%}.',
        f'合计分别节省 {a.saved:,.2f} 和 {b.saved:,.2f} 毫秒。逐题耗时降幅的中位数为 '
        f'{a.median_reduction:.2%} 和 {b.median_reduction:.2%}。') + '</p></div>')
    return '\n'.join(output)


def matrix(key, label, count):
    """240 cells, read left to right in four rows. Counts are printed in text too."""
    rows, extra = divmod(count, 60)
    return f'''<div class="count-row"><span>{label}</span><strong>{count} / 240</strong></div>
<svg viewBox="0 0 600 40" aria-hidden="true">
  <defs><pattern id="dots-{key}" width="10" height="10" patternUnits="userSpaceOnUse">
    <rect width="8" height="8" rx="1.3" fill="white"/>
  </pattern><mask id="grid-{key}"><rect width="600" height="40" fill="url(#dots-{key})"/></mask></defs>
  <g mask="url(#grid-{key})">
    <rect width="600" height="40" fill="#dbe4e1"/>
    <path d="M0 0h600v{rows * 10}H0z M0 {rows * 10}h{extra * 10}v10H0z" fill="currentColor"/>
  </g>
</svg>'''


def impact(directory, published, lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    times, cases = load(directory / 'rsi-defaults.csv')
    changes = cli_changes(times, cases)
    if [round(times[build, 'oa', stage, 'miplib3-stein27']) for build in ('1', '2')
            for stage in ('product', 'v3')] != [480, 120, 498, 113]:
        raise ValueError('Update the STEIN27 example')
    a, b = changes['other']
    shares = [p.saved / total.saved for p, total in zip(changes['miplib3'], changes['all'])]
    if any(abs(s - .96) > .01 for s in shares) or any(abs(r.reduction - .40) > .02 for r in changes['all']):
        raise ValueError('Review the rounded RSI headlines')
    labels = {'all': t('All 45', '全部 45 题'), 'miplib3': t('4 MIPLIB 3 cases', '4 道 MIPLIB 3 题'),
              'other': t('Other 41', '其余 41 题')}
    tabs = ''.join(f'<button type="button" role="tab" id="see-{key}" aria-controls="cost-{key}" '
                   f'data-panel="cost-{key}" aria-selected="{str(key == "all").lower()}">{label}</button>'
                   for key, label in labels.items())
    panels = ''.join(timing_panel(k, label, changes[k], lang) for k, label in labels.items())
    charts = ''.join(matrix(row['solver'], row['solver'] + ' ' + row['version'], int(row['solved']))
                     for row in published)
    return f'''<section class="section" id="impact" aria-label="{t('RSI results and commercial gap', 'RSI 收益与商业差距')}">
  <article>
    <div class="eyebrow">{t('RSI · Experimental v3', 'RSI 递归自我改进 · 实验版 v3')}</div>
    <h2>{t('About 40% less time on 45 cases', '45 题总耗时下降约 40%')}</h2>
    <p>{t('Three rounds of recursive self-improvement (RSI) brought public reference matches from <strong>6 to 10 of 13</strong>. The Rust checker still proved 4 optima. These changes remain experimental.', '三轮实验后，13 道公开题中达到参考值的从 <strong>6 题增至 10 题</strong>。Rust 检查器能证明最优的仍是 4 题。改进尚未合入产品。')}</p>
    <div class="cost-chart">
      <div class="tabs" hidden data-tab-group="cost" role="tablist" aria-label="{t('CLI workload', '选择 CLI 测试题集')}">{tabs}</div>
      {panels}
    </div>
    <p class="takeaway">{t(f'<strong>Four MIPLIB 3 cases account for about 96% of the time saved.</strong> The other 41 took {a.reduction:.2%} and {b.reduction:.2%} less time.', f'<strong>约 96% 的净节省来自 4 道 MIPLIB 3 题。</strong>其余 41 题的合计耗时仅下降 {a.reduction:.2%} 和 {b.reduction:.2%}。')}</p>
    <p class="note">{t('Default CLI with internal checks, built from <code>69fdb2b</code>. Each bar sums the selected cases’ five-run medians. Both builds use the same scale within each tab.', '基于 <code>69fdb2b</code> 构建，默认 CLI 含内部检查。每题运行 5 次取中位数，再对所选题目求和。每个选项内的两次构建共用同一刻度。')}</p>
    <div class="impact-links"><a href="#evolution">{t('Which solutions improved?', '哪些题找到了更好的解？')} ↓</a><a href="#defaults">{t('Timing details', '计时明细')} ↓</a></div>
  </article>
  <article>
    <div class="eyebrow">{t('Commercial solvers · MIPLIB 2017', '商业求解器差距 · MIPLIB 2017')}</div>
    <h2>{t('Only 4 of 240 models fit', '240 题中仅 4 题符合尺寸限制')}</h2>
    <p>{t('Our integer solver accepts up to 64 variables and 128 constraints. Of the four models within those limits, <strong>3 imported, 2 yielded feasible solutions and 0 had a Rust proof of optimality</strong>.', '我们的整数求解器上限为 64 个变量、128 行约束。符合尺寸的 4 题中，<strong>3 题能导入，2 题找到可行解，0 题由 Rust 证明最优</strong>。')}</p>
    <div class="count-chart">
      <h3>{t('Solved in the ASU benchmark · 20 Nov 2026', 'ASU 解出题数 · 2026 年 11 月 20 日')}</h3>
      {charts}
      <h3>{t('Within our size limits before presolve', '原始模型符合本地尺寸限制的题数')}</h3>
      {matrix('local', 'Optimize Anything', 4)}
    </div>
    <p class="takeaway">{t('<strong>At least 221 more models must fit to reach COPT’s count.</strong> This assumes we solve every model that fits. For OptVerse the minimum is 206 more.', '<strong>要追平 COPT 的解题数，至少还要多容纳 221 题。</strong>这个下限假设每道能放下的题都能解出。追平 OptVerse 至少还要多容纳 206 题。')}</p>
    <p class="note">{t('Each square is one model. <a href="https://plato.asu.edu/ftp/milp.html">ASU</a> used presolve, 12 threads and two hours per case. Local runs used original files and 10 seconds. We have no matched speed test.', '每格一题。<a href="https://plato.asu.edu/ftp/milp.html">ASU</a> 做了预处理，用 12 线程，每题 2 小时。本地用原始文件，每题 10 秒。现有数据无法比较相对速度。')}</p>
    <div class="impact-links"><a href="#four-models">{t('Compare the four cases', '逐题对照商业求解器')} ↓</a><a href="#capacity">{t('Try larger limits', '模拟扩大规模')} ↓</a></div>
  </article>
</section>'''

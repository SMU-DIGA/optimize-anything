"""One data source for the project home page, round report and downloadable curves."""
import json
from pathlib import Path

from .curves import plot, sheet

DATA = Path(__file__).resolve().parents[3]/'docs/rsi-v5'
SHEETS = {'en': 'curves.svg', 'zh': 'curves.zh-CN.svg'}
ASSETS = (*SHEETS.values(), 'protocol.json', 'paired.csv', 'run.json', 'control.json',
          'summary.json', 'proofs.jsonl.gz', 'example.lean')


def render(lang, *, homepage=False, svg=False):
    def t(en, zh):
        return en if lang == 'en' else zh

    prefix = 'docs/' if homepage else ''
    path = prefix+'rsi-v5/'
    data = json.loads((DATA/'summary.json').read_bytes())
    main = data['fresh']
    overall = main['overall']
    rows = main['sizes']
    x = [r['variables'] for r in rows]
    families = [('independent', t('Independent weights and profits', '重量与收益独立')),
                ('correlated', t('Profit = weight + 10', '收益等于重量加 10')),
                ('subset', t('Profit = weight', '收益等于重量'))]
    if (data['decision'] != 'retain_in_lab' or data['unchanged_controls'] != 45 or
            x != [8, 16, 32, 48, 64] or any(r['n'] != 36 for r in rows) or
            [r['v5']['proved'] for r in (overall, rows[-1], data['regression']['sizes'][-1])] != [145, 23, 12]
            or [data[k]['sizes'][-1]['gained'] for k, _ in families] != [6, 0, 0]):
        raise ValueError('Review the v5 narrative for the new data')

    def curves(title, metric, ticks, group='fresh', logarithmic=False):
        series = [(e, [r[e][metric] for r in data[group]['sizes']]) for e in ('v4', 'v5')]
        return plot(title, t('Binary variables', '二元变量数'), x, ticks, series, log_y=logarithmic)

    proofs = curves(t('Proved optimal · out of 36', '证明最优 · 每档 36 题'), 'proved', [0, 9, 18, 27, 36])
    matches = curves(t('Reached the reference value · out of 36', '达到参考最优值 · 每档 36 题'), 'hits', [0, 9, 18, 27, 36])
    timing = curves(t('Penalized time · PAR-2, ms · log scale', '计入失败惩罚的耗时 · 毫秒，对数轴'),
                    'par2_ms', [1, 10, 100, 1000], logarithmic=True)
    hard = curves(t('Proved optimal when profit = weight + 10', '收益等于重量加 10 · 证明最优题数'),
                  'proved', [0, 3, 6, 9, 12], 'correlated')
    if svg:
        return sheet(t('Round 5 · Can we prove more knapsack optima?', '第 5 轮 · 0–1 背包的最优性证明'),
                     t('180 fresh models · Two builds, four trials per version · Each unproved trial costs 1,000 ms in PAR-2.',
                       '180 道新题 · 两次独立构建，每个版本每题运行 4 次 · PAR-2 将每次未证明最优的运行按 1,000 毫秒计。'),
                     [('v4 → v5', t('Solution quality and proof coverage', '解的质量与证明覆盖率'), [matches, proofs]),
                      ('v4 → v5', t('Cost and the hardest family', '求解代价和最困难的一类问题'), [timing, hard])])

    def pair(record, metric):
        return f'{record["v4"][metric]} → {record["v5"][metric]}'

    body = ''.join(f'<tr><th scope="row">{n}</th><td>{pair(r, "hits")}</td><td>{pair(r, "proved")}</td>'
                   f'<td>{pair(r, "par2_ms")}</td></tr>' for n, r in zip(x, rows))
    detail = ''.join(f'<li>{label} <b>{pair(data[k]["sizes"][-1], "proved")} / 12</b></li>' for k, label in families)
    report = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-v5/'+t('README.md', 'README.zh-CN.md')
    assets = [(t('All four plots', '四张曲线总览'), SHEETS[lang]), (t('Protocol', '冻结规则'), 'protocol.json'),
              (t('1,920 runs', '1,920 次运行'), 'paired.csv'), (t('Proof archive', '证据存档'), 'proofs.jsonl.gz')]
    links = ''.join(f'<a href="{path}{name}">{label}</a>' for label, name in assets)
    return f'''<section class="section v5-result" id="round-5" aria-labelledby="v5-heading">
  <div class="section-heading">
    <div class="eyebrow">{t('RSI · Round 5 · Experimental 0–1 knapsack solver', 'RSI · 第 5 轮 · 0–1 背包实验版')}</div>
    <h2 id="v5-heading">{t('12 more proofs on 180 new problems', '180 道新题，多了 12 份最优性证明')}</h2>
    <p class="lede">{t(f'With the same 512-node limit, v5 reached the known optimum on all 180 models. Independently verified optima rose from <strong>{overall["v4"]["proved"]} to {overall["v5"]["proved"]}</strong>. The other 35 ran out of nodes with a feasible solution.', f'在相同的 512 个节点上限下，v5 的 180 个解都达到了参考最优值。独立核验通过的最优证明从 <strong>{overall["v4"]["proved"]} 份增至 {overall["v5"]["proved"]} 份</strong>。其余 35 题用完节点预算，只能确认解可行。')}</p>
  </div>
  <div class="sweep-plots">{matches[0]}{proofs[0]}</div>
  <div class="v5-pair">
    <div>
      <h3>{t('64 variables · 17 → 23 proofs out of 36', '64 个变量 · 证明最优的题数从 17 增至 23')}</h3>
      <ul>{detail}</ul>
      <p>{t('The six extra proofs meet the pre-set threshold exactly. All six came from one family. On the 12 previously studied 64-variable cases, proofs rose from 2 to 12. They count separately.', '新增 6 份证明，恰好达到预设门槛，全部来自第一类。之前研究过的 12 道 64 变量旧题从 2 道增至 12 道，单独计分。')}</p>
    </div>
    <div class="v5-replay">
      <h3>{t('Check a real proof in Lean', '用 Lean 核验一份最优性证明')}</h3>
      <p>{t('On regression case 702, v4 found a feasible value of 3,934. Lean checks that 3,941 is attainable and that no feasible selection can earn more. The file includes all 64 items and the 49-node tree.', '在回归题 702 上，v4 找到价值 3,934 的可行解。Lean 核验了价值 3,941 的方案可行，且任何可行方案都无法超过它。文件包含 64 件物品与 49 个证明节点。')}</p>
      <a href="{path}example.lean" download="example.lean">{t('Download example.lean', '下载 example.lean')} ↓</a>
      <code>lean example.lean</code>
      <p class="note">{t('Lean 4.34.1 checks the explicit model and proof. The Rust solver and JSON translation remain outside this theorem.', 'Lean 4.34.1 核验文件中的模型和证明。Rust 实现及 JSON 转换不在该定理的覆盖范围内。')}</p>
    </div>
  </div>
  <details>
    <summary>{t('Search method, timing and all five sizes', '搜索方法、计时口径与五档规模的结果')}</summary>
    <p>{t('For eligible single-capacity models, dynamic programming proposes a feasible selection. Fractional knapsack supplies exact bounds to the existing proof tree. The extra dynamic programming work counts toward wall time. The checker and the model size limits stay unchanged.', '对符合条件的单容量背包，动态规划先给出候选方案。分数背包松弛为原有证明树提供精确界。动态规划的额外工作计入求解时间。检查器与模型规模上限保持不变。')}</p>
    <div class="sweep-plots">{timing[0]}{hard[0]}</div>
    <div class="table-wrap" tabindex="0"><table><thead><tr><th>{t('Variables', '变量数')}</th><th>{t('Matches', '达到参考值')}</th><th>{t('Proofs', '证明最优')}</th><th>PAR-2 (ms)</th></tr></thead><tbody>{body}</tbody></table></div>
    <p class="note">{t('Each cell compares v4 → v5. Each model must pass four runs over two builds. Per run, the solver gets 500 ms and the external checker gets 1 s. PAR-2 averages solver time, charging 1,000 ms whenever optimality is unproved. The 45 previous control outcomes were unchanged. This lab result covers a specific model class. The released CLI has not changed.', '各列按 v4 → v5 排列。每题须在两次构建的 4 次运行中全部通过。求解限 500 毫秒，外部复验另限 1 秒。PAR-2 对未证明最优的每次运行计入 1,000 毫秒，再对全部运行取平均。原有 45 道对照题结果不变。本轮仅覆盖特定模型，尚未集成到正式 CLI。')}</p>
  </details>
  <div class="sweep-links"><a href="{report}">{t("Methods and limitations", "方法与局限")} ↗</a>{links}</div>
</section>'''

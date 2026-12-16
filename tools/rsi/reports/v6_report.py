"""Round 6. Keep stable LP proofs, numerical points and reference hits separate."""
import json
from pathlib import Path

from .curves import plot, sheet

DATA = Path(__file__).resolve().parents[3]/'docs/rsi-v6'
SHEETS = {'en':'curves.svg', 'zh':'curves.zh-CN.svg'}
ASSETS = (*SHEETS.values(), 'results.csv', 'protocol.json', 'run.json', 'summary.json',
          'trials.jsonl.gz', 'proofs.jsonl.gz', 'example.lean')


def render(lang, *, homepage=False, svg=False):
    def t(en, zh):
        return en if lang == 'en' else zh

    data = json.loads((DATA/'summary.json').read_bytes())
    panels, timing = data['panels'], data['shared_lp_ms']
    x = [16, 32, 64, 128, 256]
    if (not data['score_gates_pass'] or data['attempts'] != 976 or timing['n'] != 18 or
            [panels[p][e]['proved'] for p in ('netlib27', 'new17', 'synthetic60', 'mip4')
             for e in ('v5', 'v6')] != [4, 18, 0, 8, 13, 60, 0, 0] or
            [panels['public31'][e]['checked'] for e in ('v5','v6','copt','highs')] != [8,22,31,31]):
        raise ValueError('Review the round 6 headline against the audit')

    def charts(time):
        pair = []
        for k, label in [('sparse', t('Sparse', '稀疏')), ('dense', t('Dense', '稠密'))]:
            cells = data['scaling'][k]
            if [r['size'] for r in cells] != x or any(r['n'] != 6 for r in cells):
                raise ValueError('Review the scaling panel')
            series = [(e, [r[e]['par2_ms']/1000 if time else r[e]['proved'] for r in cells])
                      for e in ('v5', 'v6')]
            caption = t('PAR-2 seconds, log scale', '惩罚耗时，秒，对数轴') if time else t(
                'Proved optimal out of 6', '证明最优题数，每档 6 题')
            pair.append(plot(label+' · '+caption, t('Variables', '变量数'), x,
                             [.01, .1, 1, 10, 20] if time else [0, 2, 4, 6],
                             series, log_x=True, log_y=time))
        return pair

    coverage, times = charts(False), charts(True)
    if svg:
        return sheet(t('Round 6 · Exact proofs on 60 generated linear programs', '第 6 轮 · 60 道合成线性规划的最优性证明'),
                     t('Six problems per size and density · Four attempts per version · Unproved attempts cost 20 s in PAR-2.',
                       '每档规模和密度各 6 题，每个版本每题运行 4 次。PAR-2 将每次未证明最优的运行按 20 秒计。'),
                     [('v5 → v6', t('Proof coverage', '最优性证明覆盖率'), coverage),
                      ('v5 → v6', t('Time including failures', '计入失败的耗时'), times)])

    path = ('../' if homepage else '')+'rsi-v6/'
    lean = ('' if homepage else 'project/')+'NetlibV6.lean'
    report = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-v6/'+t('README.md','README.zh-CN.md')
    plan = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/'+t(
        'plan.md#which-problems-need-attention-first', 'plan.zh-CN.md#哪些问题最急需改进')
    methods = [('v5','RSI v5'), ('v6','RSI v6'), ('copt','COPT 9.0.1'), ('highs','HiGHS 1.10.0')]
    body = ''
    for e, label in methods:
        cells = [f'{panels[p][e][k]}/{panels[p]["n"]}' for p,k in (
            ('netlib27','checked'), ('mip4','checked'), ('public31','checked'), ('matched11','hit'))]
        body += '<tr><th scope="row">'+label+'</th>'+''.join(f'<td>{cell}</td>' for cell in cells)+'</tr>'
    elapsed = ' · '.join(f'{name} {timing[e]["elapsed_s"]:.1f} ms' for e,name in methods[1:])
    assets = [(t('Four charts', '四张曲线'), SHEETS[lang]), (t('Protocol', '冻结规则'), 'protocol.json'),
              (t('Per model', '逐题结果'), 'results.csv'), (t('976 trials', '976 次记录'), 'trials.jsonl.gz'),
              (t('Proofs', '证书'), 'proofs.jsonl.gz')]
    links = ''.join(f'<a href="{path}{name}">{label}</a>' for label, name in assets)
    return f'''<section class="section v5-result" id="round-6" aria-labelledby="v6-heading">
  <div class="section-heading">
    <div class="eyebrow">{t('RSI · Round 6 · Experimental linear programming solver', 'RSI · 第 6 轮 · 线性规划实验版')}</div>
    <h2 id="v6-heading">{t('From 4 to 18 proven optima on 27 Netlib problems', '27 道 Netlib 线性规划，证明最优从 4 题增至 18 题')}</h2>
    <p class="lede">{t('On the 17 additional problems, v6 proved <strong>8 optima</strong> against zero for v5. The target was four more. The other six gains came from the seven problems used in development. All four runs had to pass.', '17 道新增题中，v6 证明了 <strong>8 道题的最优性</strong>，v5 为 0 道，预设目标是多证明 4 道。其余 6 道提升来自开发时研究过的 7 题。每题要连续 4 次通过核验才计入。')}</p>
  </div>
  <div class="v5-pair">
    <div>
      <h3>{t('Nine LPs still out of reach', '与对照求解器还差 9 道 LP')}</h3>
      <p>{t('COPT and HiGHS returned checked points on every public model. All nine LPs we missed have explicit variable bounds. On the four integer models v6 reused v5 and proved feasibility only.', 'COPT 和 HiGHS 在所有公开题上都交出了可复验的可行解。我们漏掉的 9 道 LP 都有显式变量边界。4 道整数规划沿用 v5，均只证明了可行性。')}</p>
      <p class="note">{t('Same host, same MPS, one thread, 10 s including startup. Median time on the 18 LPs shared by the three methods, before external checks', '同机、同一 MPS、单线程、10 秒含启动。三方共同通过的 18 道 LP 上，外部复验前的耗时中位数为')} <strong>{elapsed}</strong>{t('.', '。')}</p>
    </div>
    <div class="v5-replay">
      <h3>{t('How a numeric search earns an exact proof', '如何从浮点搜索得到精确证明')}</h3>
      <p>{t('Simplex selects a basis. Rational arithmetic reconstructs a feasible solution and a lower bound. A separate checker reads the original MPS and requires exact equality. Lean proves the mathematical rule. The parsers and solver code remain outside that proof.', '单纯形法先选基，再用有理数重建可行解和下界。独立程序读取原始 MPS，要求两者严格相等。Lean 证明了这一数学判据，解析器和求解器实现仍在证明范围之外。')}</p>
      <p class="note">{t('On dense-16-2403, v5 stopped at its arithmetic limit. Lean checks the v6 optimum of −42627/16.', '在 dense-16-2403 上，v5 触及算术上限。Lean 核验了 v6 的最优值 −42627/16。')}</p>
      <a href="{path}example.lean" download="example.lean">{t('Check this model', '复验这道题')} ↓</a><code>lean example.lean</code>
    </div>
  </div>
  <div class="table-wrap" tabindex="0"><table>
    <thead><tr><th>{t('Solver','求解器')}</th><th>{t('LP points','LP 可行')}</th><th>{t('MIP points','MIP 可行')}</th><th>{t('All checked','合计可行')}</th><th>{t('Reference hits','命中参考值')}</th></tr></thead>
    <tbody>{body}</tbody></table></div>
  <p class="note">{t('Only 11 models have frozen reference values. For SCAGR7 the exact proof agrees with both numerical solvers to the displayed precision, yet misses the old reference. The table retains that miss. Numerical status alone earns no proof credit.', '仅 11 题有冻结的参考值。SCAGR7 的精确解与两款数值求解器的结果在显示精度内一致，与旧参考值有偏差。表中保留这次未命中。数值求解器报告最优不计为独立证明。')}</p>
  <p><strong>{t('What motivated round 7?', '如何选出第 7 轮方向？')}</strong> {t('The four MIPs needed stronger bounds. Round 7 uses LP prices to check integer solution quality. For nonconvex problems, the priority is stronger global lower bounds.', '4 道 MIP 都需要更紧的界。第 7 轮用线性松弛的对偶乘子核验整数解质量。非凸优化优先加强全局下界。')} <a href="{plan}">{t('See all six priorities', '查看六类问题的优先级')} ↗</a></p>
  <h3>{t('Scaling test · 13 to 60 proofs on 60 generated LPs', '规模测试 · 60 道合成 LP，证明最优从 13 题增至 60 题')}</h3>
  <div class="sweep-plots">{coverage[0][0]}{coverage[1][0]}</div>
  <details>
    <summary>{t('Solve time including failures and limits of the test', '查看计入失败的耗时和测试局限')}</summary>
    <div class="sweep-plots">{times[0][0]}{times[1][0]}</div>
    <p>{t('PAR-2 averages solve time over 24 attempts per cell, charging 20 seconds for each missing proof. Each model has as many constraints as variables. Rows have four or n/2 entries. These deliberately structured instances have unique optima. We tested up to 256 variables here. At 256 variables, v6 averaged 84 ms on sparse models and 3.36 s on dense models. The CLI now uses basis selection from v6 for LP recovery.', '每档有 24 次运行。PAR-2 取平均求解时间，每次未证明最优按 20 秒计。每题约束数等于变量数，每行有 4 个或 n/2 个非零系数。这组特意构造的题具有唯一最优解，测到 256 个变量。256 变量时，v6 在稀疏题平均用时 84 毫秒，稠密题为 3.36 秒。CLI 现已采用 v6 的选基方法恢复 LP 证书。')}</p>
  </details>
  <div class="sweep-links"><a href="{report}">{t("Method and replay", "方法与复验")} ↗</a><a href="{lean}">{t('Theorem', '通用定理')}</a>{links}</div>
</section>'''

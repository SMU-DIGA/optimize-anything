"""Draw the integer panel from the journal audit for both sites and reports."""
import csv
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING, ROUND_HALF_EVEN
import json
from pathlib import Path

from .curves import plot, sheet

DATA = Path(__file__).resolve().parents[3]/'docs/rsi-v7'
SHEETS = {'en':'curves.svg', 'zh':'curves.zh-CN.svg'}
ASSETS = (*SHEETS.values(),'protocol.json','run.json','results.csv','summary.json',
          'trials.jsonl.gz','proofs.jsonl.gz','example.lean')


def render(lang, *, homepage=False, svg=False):
    def t(en, zh):
        return en if lang=='en' else zh

    s = json.loads((DATA/'summary.json').read_bytes())
    new, public = s['generated'],s['public']
    families = [('packing',t('Packing','多约束装填')),('cover',t('Covering','多重覆盖')),
                ('residual',t('Residual','残差最小化'))]
    if (not s['score_gates_pass'] or s['attempts']!=576 or
            [(new[e]['proved'],new[e]['bounded']) for e in ('v6','v7')]!=[(32,32),(46,60)]
            or [public[e]['checked'] for e in ('v6','v7','copt','highs')]!=[4,6,6,6]
            or public['v7']['proved']!=1 or len(public['improved'])!=3
            or [len(s['families'][k]['gained_proofs']) for k,_ in families]!=[0,0,14]):
        raise ValueError('Revisit round 7 narrative')
    axis = t('Integer variables','整数变量数')
    sizes = [12,16,20,24,28]
    for k,_ in families:
        if [c['size'] for c in s['scaling'][k]] != sizes:
            raise ValueError('Wrong integer sizes')

    def paired(k, metric, caption):
        cells = s['scaling'][k]
        values = [(e,[c[e][metric] for c in cells]) for e in ('v6','v7')]
        return plot(caption,axis,sizes,[0,1,2,3,4],values)

    def overall(metric, caption):
        series = [(e,[sum(s['scaling'][k][i][e][metric] for k,_ in families) for i in range(5)])
                  for e in ('v6','v7')]
        return plot(caption,axis,sizes,[0,3,6,9,12],series)

    optimum = overall('proved',t('Proved optimal · out of 12','证明最优 · 每档 12 题'))
    bounds = overall('bounded',t('Certified interval · out of 12','可核验的上下界 · 每档 12 题'))
    gaps = paired('residual','proved',t('Residual · proved optimal out of 4','残差最小化 · 每档 4 题中证明最优'))
    pack = paired('packing','bounded',t('Packing · certified interval out of 4','多约束装填 · 每档 4 题中取得上下界'))
    if svg:
        return sheet(t('Round 7 · What can we prove about integer solutions?', '第 7 轮 · 整数解的质量和最优性证明'),
                     t('60 generated models · Four attempts per method · Certified intervals include exact optima.',
                       '60 道新生成的整数规划 · 每题每个方法各运行 4 次 · 有限上下界的题数包含已证明最优的题。'),
                     [('v6 → v7', t('Three families combined','三类合成题合计'),[optimum,bounds]),
                      ('v6 → v7', t('Where progress came from','改进来自哪里'),[gaps,pack])])

    with (DATA/'results.csv').open() as f:
        rows = {(r['name'],r['engine']):r for r in csv.DictReader(f) if r['family']=='public'}

    def value(n, e, column='worst_objective'):
        v = rows[n,e][column]
        if not v:
            return '—'
        # Round the certified interval outwards, including negative lower bounds.
        mode = ROUND_FLOOR if column=='verified_lower' else ROUND_CEILING if e=='v7' else ROUND_HALF_EVEN
        displayed = Decimal(v).quantize(Decimal('.01'), rounding=mode)
        return f'{displayed:,.2f}'.removesuffix('.00').replace('-', '−')

    table = ''
    for n in ('gen-ip002','gen-ip054','markshare_4_0','neos5','markshare2','pk1'):
        cells = [value(n,'v6'), value(n,'v7'), value(n,'v7','verified_lower'), value(n,'copt'), value(n,'highs')]
        table += f'<tr><th scope="row">{n}</th>'+''.join(f'<td>{v}</td>' for v in cells)+'</tr>'
    detail = ''
    for k,label in families:
        d = s['families'][k]
        detail += f'<li>{label}<b>{d["v6"]["proved"]} → {d["v7"]["proved"]} / 20</b></li>'
    prefix = '../' if homepage else ''
    path = prefix+'rsi-v7/'
    theorem = ('' if homepage else 'project/')+'IntegerV7.lean'
    report = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-v7/'+t('README.md','README.zh-CN.md')
    assets = [(t('Four charts','四张曲线'),SHEETS[lang]),(t('Protocol','冻结规则'),'protocol.json'),
              (t('Model results','逐题结果'),'results.csv'),(t('576 trials','576 次运行'),'trials.jsonl.gz'),
              (t('Certificates','证书'),'proofs.jsonl.gz')]
    links = ''.join(f'<a href="{path}{f}">{title}</a>' for title,f in assets)
    return f'''<section class="section v5-result" id="round-7" aria-labelledby="v7-heading">
  <div class="section-heading">
    <div class="eyebrow">{t('RSI · Round 7 · Integer programming experiment','RSI · 第 7 轮 · 整数规划实验版')}</div>
    <h2 id="v7-heading">{t('Six MIPLIB solutions, one proven optimum','6 道 MIPLIB 题都有了可行解，1 道证明最优')}</h2>
    <p class="lede">{t('v7 improved three of four existing solutions and solved two more models to feasibility. It returned a checkable lower bound on all six. On <strong>markshare_4_0</strong>, the value 1 is now proved optimal. On <strong>neos5</strong>, we improved 16 to 15 and proved that no solution can cost less than 13.', 'v7 改善了原有 4 个解中的 3 个，又解出了 2 道原先无法导入的题。6 题都给出了可核验的下界。<strong>markshare_4_0</strong> 已证明最优值是 1。<strong>neos5</strong> 从 16 降至 15，同时证明任何可行解的成本都不低于 13。')}</p>
  </div>
  <div class="table-wrap" tabindex="0"><table>
    <thead><tr><th>{t('Minimize','目标最小化')}</th><th>v6</th><th>v7</th><th>{t('v7 lower bound','v7 下界')}</th><th>COPT</th><th>HiGHS</th></tr></thead>
    <tbody>{table}</tbody></table></div>
  <p class="note">{t('Worst checked objective over four attempts. The v7 intervals are rounded outwards. Lower is better for solutions. A higher lower bound gives a tighter guarantee. Dashes indicate failure. At least one peer returned a better solution on four of six development cases from the 240-model benchmark. Same MPS, one thread, 10 seconds per attempt. Peer objectives carry no OA proof claim.', '表中所列的解取四次运行中最差的可行目标值。v7 区间向外取整至小数点后两位。解的目标值越低越好，下界越高越紧。横线表示失败。6 道开发题取自 240 题的基准集，其中 4 道至少有一款对照求解器的解更好。同一 MPS、单线程、每次 10 秒。对照求解器的目标值不计为 OA 证明。')}</p>
  <h3>{t('60 new integer programs · 32 to 46 proven optima','60 道新生成的整数规划 · 证明最优从 32 题增至 46 题')}</h3>
  <div class="sweep-plots">{optimum[0]}{bounds[0]}</div>
  <div class="v5-pair">
    <div>
      <h3>{t('All 14 additional proofs came from one family','新增 14 份证明全部来自同一类题')}</h3>
      <ul>{detail}</ul>
      <p>{t('The residual checker rules out every cheaper slack vector by matching two halves of the binary choices. On general integer packing, v7 improved 12 solutions but added no optimality proof. All 14 open intervals are in this family.', '残差核验器把二元变量分为两半，逐一排除成本更低的松弛向量。多约束装填题中，v7 改善了 12 个解，最优性证明数量没有增加。仍有差距的 14 题全部属于这一类。')}</p>
    </div>
    <div class="v5-replay">
      <h3>{t('Check the remaining gap in Lean','用 Lean 核验尚未闭合的差距')}</h3>
      <p>{t('On packing-20-3104, v7 found a profit of 1,461. A rational LP bound and integer rounding limit the best possible profit to 1,475. The file proves that at most 14 units remain to be gained.', '在 packing-20-3104 上，v7 找到利润 1,461 的方案。用有理数松弛界与整数舍入，可证明最高利润不超过 1,475。这份文件证明最多还能增加 14。')}</p>
      <a href="{path}example.lean" download="example.lean">{t('Download the proof','下载证明文件')} ↓</a><code>lean example.lean</code>
      <p class="note">{t('Lean checks the encoded model. Parsing, the solver and residual enumeration remain outside this proof.', 'Lean 核验文件中写明的模型。解析、求解代码和残差枚举仍在该证明范围之外。')}</p>
    </div>
  </div>
  <details>
    <summary>{t('Break down the gains by problem family','按题型查看规模曲线与验收规则')}</summary>
    <div class="sweep-plots">{gaps[0]}{pack[0]}</div>
    <p>{t('Every measurement needs four passing runs. The thresholds were eight more exact optima and 20 more finite intervals, counting a zero gap as an interval. v7 added 14 and 28 respectively. Only v6 and v7 ran the generated cases. Median solve time rose from 108 to 152 ms. The CLI now uses selected exchange and residual searches from v7.', '每项要求四次都通过。预设门槛是多证明 8 道最优、至少多给出 20 个有限区间，差距为零也计入区间。实测分别增加 14 和 28。60 道合成题只测了 v6、v7，求解时间中位数从 108 毫秒升至 152 毫秒。CLI 现已采用 v7 的部分交换和残差搜索方法。')}</p>
  </details>
  <div class="sweep-links"><a href="{report}">{t('Methods and limits','方法与局限')} ↗</a><a href="{theorem}">{t('Theorem','下界定理')}</a>{links}</div>
</section>'''

"""Round 8 and 9 proof counts and scaling curves, split by test population."""
import csv
from html import escape
import json
from pathlib import Path

from .curves import plot, sheet

DATA = {v: Path(__file__).resolve().parents[3] / f'docs/rsi-v{v}' for v in (8, 9)}
SHEETS = {'en': 'curves.svg', 'zh': 'curves.zh-CN.svg'}
_COMMON = (*SHEETS.values(), 'protocol.json', 'results.csv', 'summary.json', 'run.json',
           'trials.jsonl.gz', 'proofs.jsonl.gz')
ASSETS = {8: (*_COMMON, 'postcheck.json'), 9: (*_COMMON, 'example.lean')}


def charts(version, lang, data):
    """Pair equal-sized cells only. PAR-2 is a penalized time, not raw latency."""
    def t(en, zh):
        return en if lang == 'en' else zh

    if version == 8:
        engines = ('v7', 'v8')
        groups = [('fresh', t('New', '新题')), ('regression', t('Earlier', '旧题'))]
        sizes, count_axis = [12, 16, 20, 24, 28], [0, 1, 2, 3, 4]
        x_label = t('Integer variables', '整数变量数')
    else:
        engines = ('v6', 'v9')
        groups = [('sparse', t('Sparse', '稀疏')), ('dense', t('Dense', '稠密'))]
        sizes, count_axis = [16, 32, 64, 128, 256], [0, 2, 4, 6]
        x_label = t('Variables', '变量数')
    per_size = count_axis[-1]
    coverage, cost = [], []
    for group, label in groups:
        cells = data['scaling'][group]
        if [r['size'] for r in cells] != sizes or any(r['n'] != per_size for r in cells):
            raise ValueError(f'Check the v{version} scaling panel for {group}')
        proved, seconds = [], []
        for engine in engines:
            counts = [r[engine]['proved'] for r in cells]
            aggregate = data[group] if version == 8 else data['panels'][group]
            if sum(counts) != aggregate[engine]['proved']:
                raise ValueError(f'Scaling counts disagree with the {group} summary')
            proved.append((engine, counts))
            seconds.append((engine, [r[engine]['par2_ms'] / 1000 for r in cells]))
        caption = t(f'Optima proved out of {per_size}', f'证明最优题数，每档 {per_size} 题')
        coverage.append(plot(f'{label} · {caption}', x_label, sizes, count_axis, proved,
                             log_x=version == 9))
        time_label = t('PAR-2 seconds, log scale', '惩罚耗时，秒，对数轴')
        cost.append(plot(f'{label} · {time_label}', x_label, sizes, [.01, .1, 1, 10, 20],
                         seconds, log_x=version == 9, log_y=True))
    return coverage, cost


def render(version, lang, *, homepage=False, svg=False):
    def t(en, zh):
        return en if lang == 'en' else zh

    s = json.loads((DATA[version] / 'summary.json').read_bytes())
    path = ('../' if homepage else '') + f'rsi-v{version}/'
    baseline = 'v7' if version == 8 else 'v6'
    candidate = f'v{version}'
    comparison = f'{baseline} → {candidate}'
    if s['attempts'] != {8: 448, 9: 912}[version]:
        raise ValueError(f'Check v{version} panel sizes or repeat counts')
    coverage, cost = charts(version, lang, s)
    if svg:
        heading = (t('Round 8 · Optimality in integer packing', '第 8 轮 · 整数装填的最优性证明')
                   if version == 8 else
                   t('Round 9 · Linear programs with explicit bounds', '第 9 轮 · 带显式边界的线性规划'))
        note = (t('20 new and 20 earlier problems.', '20 道新题，20 道旧题。') if version == 8 else
                t('30 new sparse and 30 new dense problems.', '30 道稀疏新题，30 道稠密新题。'))
        note += t(' Four attempts per solver. PAR-2 charges 20 seconds per missing proof.',
                  '每个方法每题运行 4 次。PAR-2 把每次缺失证明的耗时按 20 秒计。')
        return sheet(heading, note, [
            (comparison, t('Exact optimality proofs', '精确最优证明'), coverage),
            (comparison, t('Time including failures', '计入失败的耗时'), cost)])

    if version == 8:
        primary = s['fresh']
        subject = t('Integer packing', '整数装填')
        with (DATA[version] / 'results.csv').open(newline='') as f:
            rows = {(row['name'], row['engine']): row for row in csv.DictReader(f)}

        # The MPS objective minimizes negative profit, so the lower bound caps the profit.
        def profit_interval(name, engine):
            row = rows[name, engine]
            return -float(row['worst_objective']), -float(row['verified_lower'])

        if (len(primary['improved']) != 1
                or profit_interval('packing-20-3104', 'v7') != (1461, 1475)
                or profit_interval('packing-20-3104', 'v8') != (1461, 1461)
                or profit_interval('packing-28-8103', 'v8') != (2103, 2139)
                or primary['v8']['proved'] != 19):
            raise ValueError('Review the packing examples against the audit')
        groups = [(t('New packing problems', '装填新题'), primary),
                  (t('Earlier packing problems', '装填旧题'), s['regression']),
                  (t('Covering and residual controls', '覆盖与残差对照题'), s['controls']),
                  (t('MIPLIB 2017', 'MIPLIB 2017'), s['public'])]
        method = t('For each partial packing, nonnegative prices combine the capacity constraints into an upper bound on the profit still available. Exact integer arithmetic lets the checker rule out branches that cannot improve the solution.',
                   '装入一部分物品后，用非负价格加总剩余容量约束，给剩余物品能带来的利润设定上界。核验器用精确整数运算排除不可能提高利润的分支。')
        extra = t('On 20 new problems, v8 found a better solution once and proved 11 more optima. The other 36 problems check earlier results. Neither COPT nor HiGHS ran in round 8.',
                  '20 道新题中，v8 在 1 题上找到更好的解，多证明了 11 题最优。其余 36 题用于复测，本轮没有重跑 COPT 或 HiGHS。')
        examples = t('On <b>packing-20-3104</b>, the same profit of 1,461 now has a proof. The earlier upper bound was 1,475. The timed runs on <b>packing-28-8103</b> returned [2,103, 2,139]. A later check proved 2,103 optimal. The timed score stays at 19/20.',
                     '在 <b>packing-20-3104</b> 上，利润仍是 1,461，上界却从 1,475 收紧至 1,461，足以证明最优。<b>packing-28-8103</b> 在计时内只得到 [2,103, 2,139]。事后独立复验证明 2,103 已最优，计时成绩仍为 19/20。')
        title = t('How to rule out a more profitable packing', '如何排除利润更高的方案')
        proof = ('' if homepage else 'project/') + 'PackingV8.lean'
        proof_label = t('Profit bound in Lean', 'Lean 利润上界定理')
        proof_note = t('Lean checks the bound under its stated assumptions. The implementation and the search still need independent replay.',
                       'Lean 在所列假设下核验利润上界。算法实现和搜索过程仍需独立复验。')
        criteria = t('At least four more optima on the 20 new problems. Across all 56 problems retain all checked solutions, bounds and proofs. No weaker lower bound or worse objective is allowed.',
                     '在 20 道新题上至少多证明 4 题最优。全部 56 题均须保住原有可行解、界和证明，下界不能变弱，目标值不能变差。')
        details = t(f"On the new problems, median solve time changed from {primary['v7']['median_ms']:.1f} to {primary['v8']['median_ms']:.1f} ms.",
                    f"新题的求解耗时中位数从 {primary['v7']['median_ms']:.1f} 变为 {primary['v8']['median_ms']:.1f} 毫秒。")
    else:
        panels = s['panels']
        primary = panels['synthetic60']
        subject = t('Linear programs with explicit bounds', '带显式边界的线性规划')
        groups = [(t('New linear programs', '线性规划新题'), primary),
                  (t('Of which sparse', '其中，稀疏题'), panels['sparse']),
                  (t('Of which dense', '其中，稠密题'), panels['dense']),
                  (t('Earlier Netlib problems', 'Netlib 旧题'), panels['netlib27'])]
        method = t('The solver eliminates fixed variables, shifts lower bounds and splits free variables and two-sided rows. It recovers an exact solution from the simplex basis. The checker uses the original model to price each bound and accepts only if the resulting lower bound equals the feasible cost.',
                   '求解器消去固定变量，平移下界，拆分自由变量和双侧约束，再从单纯形基还原精确解。核验器回到原模型，按各项边界计算下界，要求下界与可行解成本严格相等。')
        extra = t('The LP baseline is v6. Rounds 7 and 8 changed integer search only. The 27 Netlib problems were already known and count separately from the new synthetic tests.',
                  '以 v6 为线性规划基线，第 7、8 轮只改动整数搜索。27 道 Netlib 旧题与新生成的测试题分开计分。')
        with (DATA[version] / 'results.csv').open(newline='') as f:
            solved = {(r['name'], r['engine']): r['proved'] == '1'
                      for r in csv.DictReader(f) if r['name'].startswith('netlib-')}
        public = sorted(name for name, engine in solved if engine == 'v9')
        if len(public) != 27:
            raise ValueError('Expected the 27 Netlib models')

        def names(items):
            return ', '.join(escape(name.removeprefix('netlib-').upper()) for name in items)

        new = names(name for name in public if solved[name, 'v9'] and not solved[name, 'v6'])
        remaining = names(name for name in public if not solved[name, 'v9'])
        examples = t('The new problems have known optima by construction. The dense problems include free variables and two-sided rows that v6 could not import. This tests proof coverage for those features.',
                     '新题均按已知最优解构造。稠密题包含 v6 无法导入的自由变量和双侧约束，这批测试专门衡量新增功能的证明覆盖率。')
        if new:
            examples += t(f' <b>New Netlib proofs</b> · {new}.', f' <b>Netlib 新增证明</b> · {new}。')
        if remaining:
            examples += t(f' <b>Still open</b> · {remaining}.', f' <b>仍未证明最优</b> · {remaining}。')
        title = t('Why the certificate refers to the original model', '为什么证书要回到原模型')
        proof = path + 'example.lean'
        proof_label = t('Check the Lean example', '下载 Lean 示例')
        proof_note = t('Lean checks the theorem and the encoded example. It does not verify the parser or the solver implementation.',
                       'Lean 核验数学定理和文件中的示例。解析器和求解器的实现仍在证明范围之外。')
        criteria = t('Prove at least 42 of 60 new optima, at least 12 more than v6 and at least 16 per density. Add four or more Netlib proofs while retaining all 18 earlier ones. Preserve checked solutions, proofs and objective quality.',
                     '60 道新题至少证明 42 题最优，较 v6 至少多 12 题，稀疏和稠密各至少 16 题。Netlib 保住原 18 份证明并至少新增 4 份。已有可行解、证明和解的质量均不得退步。')
        times = s['shared_lp_ms']
        checks = ' / '.join(f"{times[engine]['check_s']:.2f}" for engine in ('v9', 'copt', 'highs'))
        details = t(f'Only Netlib included COPT and HiGHS. Beyond the <a href="#gap">reported solve times</a>, median external checks for v9, COPT and HiGHS took {checks} ms respectively.',
                    f'只有 Netlib 部分包含 COPT 和 HiGHS。除了<a href="#gap">同场求解耗时</a>，v9、COPT 和 HiGHS 的外部复验中位耗时分别为 {checks} 毫秒。')

    def counts(block):
        return f"{block[baseline]['proved']} → {block[candidate]['proved']} / {block['n']}"

    outcome = t('Criteria met', '达到门槛') if s['score_gates_pass'] else t('Criteria missed', '未达门槛')
    results = ''.join(f'<li>{label}<b>{counts(block)}</b></li>' for label, block in groups)
    captions = t('Proven optima on new problems', '新题中证明最优的题数')
    report = f'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-v{version}/' + t('README.md', 'README.zh-CN.md')
    assets = [(t('Scaling curves', '规模曲线'), SHEETS[lang]), (t('Protocol', '实验规则'), 'protocol.json'),
              (t('Results', '逐题结果'), 'results.csv'), (t('Summary', '摘要'), 'summary.json'),
              (t('Run manifest', '运行环境'), 'run.json'),
              (t(f"{s['attempts']} trials", f"{s['attempts']} 次运行"), 'trials.jsonl.gz'),
              (t('Certificates', '证书'), 'proofs.jsonl.gz')]
    if version == 8:
        assets.append((t('Untimed proof', '计时外的补充证明'), 'postcheck.json'))
    links = ''.join(f'<a href="{path}{name}">{label}</a>' for label, name in assets)
    return f'''<section class="section v5-result" id="round-{version}" aria-labelledby="v{version}-heading">
  <div class="section-heading">
    <div class="eyebrow">{t(f'RSI · Round {version}', f'RSI · 第 {version} 轮')} · {subject}</div>
    <h2 id="v{version}-heading">{captions} · {counts(primary)}</h2>
    <p class="lede">{extra} {details}</p>
  </div>
  <div class="sweep-plots">{coverage[0][0]}{coverage[1][0]}</div>
  <p>{examples}</p>
  <div class="v5-pair">
    <div>
      <h3>{t('Exact optima', '已证明最优')} · {comparison}</h3>
      <ul>{results}</ul>
      <p><strong>{outcome}{t('.', '。')}</strong> {criteria}</p>
    </div>
    <div class="v5-replay">
      <h3>{title}</h3>
      <p>{method}</p>
      <a href="{proof}" download>{proof_label} ↓</a>
      <p class="note">{proof_note}</p>
    </div>
  </div>
  <details>
    <summary>{t('Time by size, including failed attempts', '查看各档规模耗时，包含失败的运行')}</summary>
    <div class="sweep-plots">{cost[0][0]}{cost[1][0]}</div>
    <p>{t('Each solver gets one thread and ten seconds per attempt. All four attempts must pass verification for a model to count. PAR-2 averages the elapsed times with a 20-second penalty for every attempt missing a proof. Lower is better.',
          '每个方法使用单线程，每次限时 10 秒。4 次运行全部通过核验才计入题数。PAR-2 对每次缺少证明的运行按 20 秒计，再对全部耗时求平均，数值越小越好。')}</p>
  </details>
  <div class="sweep-links"><a href="{report}">{t('Method and limitations', '方法与局限')} ↗</a>{links}</div>
</section>'''

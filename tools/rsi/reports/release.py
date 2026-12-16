"""Publish the optional MPS runs separately from the full research panels."""
import json
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parents[3] / 'docs/rsi-v31'
ASSETS = ('summary.json', 'results.csv', 'protocol.json')


def study():
    data = json.loads((DIRECTORY / 'summary.json').read_text())
    protocol = json.loads((DIRECTORY / 'protocol.json').read_text())
    counts = protocol['count']
    if (data['version'] != 'v31' or counts != {'lp': 93, 'mip': 38, 'mip_with_reference': 36}
            or protocol['limits'] != {'threads': 1, 'wall_seconds': 10, 'repeats': {'lp': 2, 'mip': 3},
                                      'shards': {'lp': 1, 'mip': 2}}
            or set(data['stages']) != set(map(str, range(24, 32)))):
        raise ValueError('Review the v24–31 panel and timing descriptions')
    for stage, record in data['stages'].items():
        size = counts['lp' if int(stage) < 26 else 'mip']
        if (record['models'] != size or type(record['accepted']) is not bool
                or not 0 <= record['optimal'] <= record['feasible'] <= size
                or not 0 <= record['near'] <= min(record['feasible'], counts['mip_with_reference'])
                or not 0 <= record['improved'] <= size):
            raise ValueError('Inconsistent MPS measurements for v' + stage)
    for source in ('baseline', 'copt'):
        for family in ('lp', 'mip'):
            if data[source][family]['models'] != counts[family]:
                raise ValueError('MPS comparison panels differ')
    return {key: data[key] for key in ('version', 'stages', 'baseline', 'copt')} | {
        'limits': protocol['limits'], 'mip_with_reference': counts['mip_with_reference'],
        'panel': 'Known inputs run by COPT. Regression only.'}


def downloads(t, prefix):
    labels = t(('Summary', 'Per-model results', 'Protocol'), ('汇总', '逐题结果', '实验协议'))
    return ' · '.join(f'<a href="{prefix}rsi-v31/{name}">{label} ({name.split(".")[-1].upper()})</a>'
                      for name, label in zip(ASSETS, labels, strict=True))


def _rounds(t):
    return {
        24: (t('Sparse LP certificates', '稀疏线性规划证书'),
             t('Fit rational values, then reconstruct the simplex basis if needed. The goal was 75 exact proofs.',
               '先拟合有理数解和价格，必要时用单纯形基精确还原。目标是证明 75 题最优。')),
        25: (t('Integer row elimination', '整数行消元'),
             t('Clear row denominators, remove common factors and reverse the row operations to recover prices. The goal was 89 proofs while retaining all earlier successes.',
               '逐行消去分母，约去公因子，再逆推行变换还原对偶价格。目标是保住已有证明，并把最优证明数提高到 89。')),
        26: (t('Integer repair', '整数解修复'),
             t('Fix selected variables in a continuous relaxation and repair the integer solution. The goal was 24 feasible solutions.',
               '从连续松弛出发，固定部分变量并修复整数解。目标是找到 24 个可行解。')),
        27: (t('Feasibility pump', '可行性泵'),
             t('Alternate rounding and continuous optimization to recover a feasible point or improve its cost on at least eight models.',
               '交替进行取整与连续优化，目标是至少在 8 题上新增可行解或降低成本。')),
        28: (t('Neighborhoods and splits', '邻域与分支'),
             t('Search around feasible points and check bounds on disjoint branches. The goals were 28 feasible solutions and improvements on ten models.',
               '围绕可行解搜索，并分支核验下界。目标是找到 28 个可行解，至少在 10 题上改善结果。')),
        29: (t('Packing moves', '装填问题局部调整'),
             t('Exploit the structure of packing constraints. The goal was three better costs with two more within 1% of the reference.',
               '利用装填约束的结构调整解。目标是降低 3 题的成本，其中新增 2 题距参考值不超过 1%。')),
        30: (t('Discrete lower bounds', '离散下界'),
             t('Use integrality to strengthen at least four lower bounds, including a new proof of optimality or infeasibility.',
               '利用整数约束加强至少 4 题的下界，其中至少新增一道最优或不可行证明。')),
        31: (t('Optional HiGHS MIP search', '可选的 HiGHS 整数搜索'),
             t('With <code>--hybrid</code>, HiGHS can also suggest integer solutions. Recover and check each point exactly. The goal was 30 feasible points and 15 within 1% without losing a verified solution.',
               '显式启用 <code>--hybrid</code> 后，HiGHS 还可搜索整数候选解。程序精确还原并核验每个点。目标是保留已有解，找到 30 个可行解，其中 15 个距参考值不超过 1%。')),
    }


def _decision(t, row):
    return t('Passed', '通过') if row['accepted'] else t('Missed', '未通过')


def overview(t, report):
    data = study()
    rows = []
    for i, (title, _) in _rounds(t).items():
        if i in (24, 26):
            panel = t('Netlib LP · MPS', 'Netlib 线性规划 · MPS') if i == 24 else t(
                'MIPLIB · MPS', 'MIPLIB 混合整数规划 · MPS')
            primary = t('Proved optimal', '证明最优') if i == 24 else t('Feasible', '可行解')
            other = t('Previous count', '上一版题数') if i == 24 else t('Within 1% of ref.', '距参考值 ≤ 1%')
            gain = t('Gains', '改善')
            rows.append(f'''<div class="oa-row oa-proof oa-labels">
              <h3>{panel}<small class="oa-compact-note">{primary} · {gain} · {other}</small></h3>
              <span>{primary}</span><span>{gain}</span><span>{other}</span></div>''')
        stage = data['stages'][str(i)]
        n = stage['models']
        total = stage['optimal' if i < 26 else 'feasible']
        if i < 26:
            prev = data['baseline']['lp'] if i == 24 else data['stages']['24']
            result = str(prev['optimal'])
            detail = t('Previous proofs', '上一版最优证明数')
            note = t('LP proofs', '线性规划最优证明')
        else:
            result = f'{stage["near"]} / {data["mip_with_reference"]}'
            detail = t('Within 1% of reference', '距参考值 ≤ 1%')
            note = t(f'{stage["optimal"]} proved optimal', f'{stage["optimal"]} 题证明最优')
        rows.append(f'''<a class="oa-row oa-proof" data-round="{i}" href="{report}#round-{i}">
          <span class="oa-version">v{i}</span><span><b>{title}</b><small>{_decision(t, stage)} · {note}</small></span>
          <span class="oa-bar">{total} / {n}<span aria-hidden="true"><i style="width:{100*total/n:.3f}%"></i></span></span>
          <strong>{stage["improved"]}</strong><span class="oa-cost">{result}<small>{detail}</small></span>
          <span aria-hidden="true">↗</span></a>''')
    note = t('Passed or missed describes the original target. Later rounds can retain methods that missed it. Gains count models improved under each round’s rule. All inputs were known.',
             '通过或未通过只表示是否达到原定目标。后续轮次仍可沿用未达标的方法。改善题数按各轮目标分别统计，全部是已知题。')
    return ''.join(rows) + f'<p class="oa-foot">{note} {downloads(t, "../" if report else "")}</p>'


def comparison(t, prefix, table):
    data = study()
    stages = data['stages']
    base, peer = data['baseline'], data['copt']
    old = t('Previous CLI', '旧版 CLI')
    copt = t('COPT report', 'COPT 自报')
    lp_rows, mip_rows = [], []
    for name, row in ((old, base['lp']), ('v24', stages['24']), ('v25', stages['25']), (copt, peer['lp'])):
        lp_rows.append(f'<tr><th scope="row">{name}</th><td>{row["optimal"]}/{row["models"]}</td></tr>')
    for name, row in ((old, base['mip']), ('v30', stages['30']), ('v31 hybrid', stages['31']), (copt, peer['mip'])):
        mip_rows.append(f'''<tr><th scope="row">{name}</th><td>{row["feasible"]}/{row["models"]}</td>
            <td>{row["near"]}/{data["mip_with_reference"]}</td><td>{row["optimal"]}/{row["models"]}</td></tr>''')
    lp = table(t('Netlib · LP', 'Netlib · 线性规划'), t(('Method', 'Optimal'), ('方法', '最优')), lp_rows)
    mip = table(t('MIPLIB · MILP', 'MIPLIB · 混合整数规划'),
                t(('Method', 'Feasible', '≤ 1%', 'Optimal'), ('方法', '可行', '≤ 1%', '最优')), mip_rows)
    lp_goal, feasible_goal, quality_goal = (
        (9 * count + 9) // 10 for count in (peer['lp']['optimal'], peer['mip']['feasible'], peer['mip']['near']))
    return f'''<h3 id="mps-comparison">{t('10 seconds on models COPT ran', '只比较 COPT 实际运行的题 · 10 秒')}</h3>
      <p>{t('The CLI checks solutions and proofs exactly. COPT 9.0.1 reported numerical results in an earlier run on the same machine. All inputs were known.',
            'CLI 精确核验解和证明。COPT 9.0.1 的数据来自同机较早一次实验，均为求解器自报的浮点结果。全部是已知题。')}</p>
      <div class="oa-pair oa-current"><div>{lp}</div><div>{mip}</div></div>
      <p class="oa-foot">{t(f'The target is 90% of each COPT count. That requires {lp_goal} LP proofs, feasible points on {feasible_goal} MILPs and costs within 1% of the reference on {quality_goal} MILPs. The experiments used different job schedules, so these counts do not establish relative speed.',
           f'按 COPT 三项题数的 90% 分别设定目标，需要证明 {lp_goal} 道线性规划题最优，在 {feasible_goal} 道混合整数规划题上找到可行解，且有 {quality_goal} 道距参考值不超过 1%。两批实验的任务调度不同，这些题数无法说明谁更快。')}</p>
      <p class="oa-foot">{t('Only 36 of 38 MILPs have a reference value. The 1% column measures distance from that reference. A proof of optimality requires a matching verified bound. v31 adds HiGHS MIP search with <code>--hybrid</code>.',
           '38 道混合整数规划题中只有 36 道有参考值。1% 一栏衡量与该参考值的偏差。要证明最优，还须有与目标值相等的已核验界。v31 通过 <code>--hybrid</code> 加用 HiGHS 整数搜索。')}
        {downloads(t, prefix)}</p>'''


def evidence(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    data = study()
    sections = []
    for i, (title, description) in _rounds(t).items():
        row = data['stages'][str(i)]
        n, opt, gains = row['models'], row['optimal'], row['improved']
        result = t(f'{opt}/{n} proved optimal', f'{opt}/{n} 题证明最优')
        if i >= 26:
            feasible, near = row['feasible'], row['near']
            result += t(f', {feasible}/{n} feasible, {near}/36 within 1% of the reference',
                        f'，{feasible}/{n} 题有可行解，{near}/36 题距参考值不超过 1%')
        sections.append(f'''<h3 id="round-{i}">v{i} · {title}</h3>
          <p>{description}</p><p><strong>{_decision(t, row)}</strong> · {result} · {t(f'{gains} improved', f'{gains} 题改善')}</p>''')
    return f'''<section class="v5-result" id="mps-release">
      <h2>{t('Sparse MPS in the release CLI', 'Release 命令行中的稀疏 MPS 求解')}</h2>
      <p>{t('The previous CLI and the new MPS mode ran on familiar models accepted by COPT. The MPS mode needs Python and HiGHS 1.10.0. Rounds 24–30 use HiGHS for continuous LP proposals. Only round 31 enables its MIP search. Every claimed solution and bound must pass exact checks on the original model.',
          '旧版 CLI 和新版 MPS 模式使用 COPT 能运行的已知题。MPS 模式需要 Python 与 HiGHS 1.10.0。第 24–30 轮用 HiGHS 连续单纯形法提供候选基，只有第 31 轮启用其整数搜索。所有解和界都须在原始模型上通过精确核验。')}</p>
      <p>{t('The 10-second limit includes cold startup, reading, search, internal checks and export on one thread. External replay is separate. Each LP must qualify twice and each MILP three times. Quality uses the worst verified cost across runs. Only the 36 MILPs with a reference enter the 1% comparison.',
          '每次单线程冷启动，10 秒时限包括读取、搜索、内部核验和导出。外部复验另计。线性规划需两次达标，混合整数规划需三次达标，质量按最差一次核验成本计。只有 36 道有参考值的混合整数规划题参与 1% 比较。')}</p>
      <p>{t('One LP queue and two MILP queues can run concurrently, so we compare results within the limit and draw no speed rankings across experiments. A missed target can still leave a useful method in the CLI. This MPS verifier cannot certify infeasibility.',
          '一个线性规划队列和两个混合整数规划队列可并行运行，因此只比较时限内的结果，跨实验不作速度排名。某轮未达标时，命令行仍可能保留该轮方法。当前 MPS 核验器无法证明模型不可行。')}</p>
      {''.join(sections)}
      <p>{downloads(t, '')}</p>
    </section>'''

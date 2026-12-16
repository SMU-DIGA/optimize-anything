"""Publish the optional MPS runs separately from the full research panels."""
from hashlib import sha256
import json
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parents[3] / 'docs/rsi-v31'
VERSIONS = ('v31', 'v34')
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
    recent = DIRECTORY.with_name('rsi-v34')
    update = json.loads((recent / 'summary.json').read_text())
    retest = json.loads((recent / 'protocol.json').read_text())
    extra = update['stages']
    if (update['version'] != 'v34' or set(extra) != {'30', '32', '33', '34', 'hybrid'}
            or update['v31_summary_sha256'] != sha256((DIRECTORY / 'summary.json').read_bytes()).hexdigest()
            or update['copt'] != data['copt'] or update['near_copt'] != retest['near_copt']
            or retest['count'] != {'mip': 38, 'mip_with_reference': 36}
            or retest['limits'] != {'threads': 1, 'wall_seconds': 10, 'repeats': {'mip': 3},
                                    'shards': {'default': 2, 'hybrid': 2}}):
        raise ValueError('Review the v32–34 panel and timing descriptions')
    # Keep the historical v30 checkpoint. The new default run includes its
    # own v30 control and the hybrid rerun is a separate comparison.
    stages = data['stages'] | {k: extra[k] for k in ('32', '33', '34')}
    for stage, record in (*data['stages'].items(), *extra.items()):
        size = counts['lp' if stage in ('24', '25') else 'mip']
        if (record['models'] != size or type(record['accepted']) is not bool
                or not 0 <= record['optimal'] <= record['feasible'] <= size
                or not 0 <= record['near'] <= min(record['feasible'], counts['mip_with_reference'])
                or not 0 <= record['improved'] <= size):
            raise ValueError('Inconsistent MPS measurements for v' + stage)
    for source in ('baseline', 'copt'):
        for family in ('lp', 'mip'):
            if data[source][family]['models'] != counts[family]:
                raise ValueError('MPS comparison panels differ')
    return {
        'version': update['version'], 'stages': stages, 'baseline': data['baseline'], 'copt': data['copt'],
        'retests': {k: extra[k] for k in ('30', 'hybrid')}, 'retest_limits': retest['limits'],
        'near_copt': update['near_copt'], 'reached': update['reached'],
        'limits': protocol['limits'], 'mip_with_reference': counts['mip_with_reference'],
        'panel': 'Known inputs run by COPT. Regression only.'}


def downloads(t, prefix):
    labels = t(('Summary', 'Per-model results', 'Protocol'), ('汇总', '逐题结果', '实验协议'))
    groups = []
    for version in VERSIONS:
        links = ' · '.join(f'<a href="{prefix}rsi-{version}/{name}">{label} ({name.split(".")[-1].upper()})</a>'
                           for name, label in zip(ASSETS, labels, strict=True))
        groups.append(f'<b>{version}</b> · {links}')
    return '<br>' + '<br>'.join(groups)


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
        32: (t('First feasible solutions', '构造首个可行解'),
             t('Choose separation directions and propagate bounds in periodic schedules. The target was to find first feasible solutions on at least three more models and reach 31 in default mode.',
               '选择分离方向，在周期调度中传播变量界。目标是让默认搜索新增至少 3 道有可行解的题，合计达到 31 题。')),
        33: (t('Inventory networks', '库存网络优化'),
             t('Choose replenishment periods by dynamic programming, resolve competing setups and refit the flows. The target was three lower costs and two more results within 1% of the reference.',
               '用动态规划选择补货期，处理不同产品的排产冲突，再重算供货量。目标是降低至少 3 题的成本，新增至少 2 题距参考值不超过 1%。')),
        34: (t('Packing bounds from binary codes', '用二元码证明装填上界'),
             t('Label the conflict graph with binary words. The verifier checks the minimum distance between compatible pairs and applies the Plotkin bound to limit how many items can be selected. The target was one more optimality proof and all three COPT count targets with default search.',
               '为互斥图中的顶点分配二元码。核验器检查所有可同时选取的顶点对之间的最小汉明距离，用 Plotkin 界限制入选物品数量。目标是新增 1 题最优证明，并让默认搜索达到与 COPT 对照的三项目标。')),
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
    note = t('Gains count models improved under each round’s rule. v32 returns to default search and compares with a fresh v30 run. The v34 hybrid comparison adds no extra round. All inputs were known.',
             '改善题数按各轮目标分别统计。v32 回到默认模式，以 v30 复测为基线。v34 混合模式的对照实验不另计轮次。全部是已知题。')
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
    repeats = data['retests']
    for name, row in ((old, base['mip']), ('v30', stages['30']), ('v31 hybrid', stages['31']),
                      (t('v30 rerun', 'v30 复测'), repeats['30']), ('v32', stages['32']),
                      ('v33', stages['33']), (t('v34 default', 'v34 默认'), stages['34']),
                      ('v34 hybrid', repeats['hybrid']), (copt, peer['mip'])):
        mip_rows.append(f'''<tr><th scope="row">{name}</th><td>{row["feasible"]}/{row["models"]}</td>
            <td>{row["near"]}/{data["mip_with_reference"]}</td><td>{row["optimal"]}/{row["models"]}</td></tr>''')
    lp = table(t('Netlib · LP', 'Netlib · 线性规划'), t(('Method', 'Optimal'), ('方法', '最优')), lp_rows)
    mip = table(t('MIPLIB · MILP', 'MIPLIB · 混合整数规划'),
                t(('Method', 'Feasible', '≤ 1%', 'Optimal'), ('方法', '可行', '≤ 1%', '最优')), mip_rows)
    goals = data['near_copt']
    lp_goal, feasible_goal, quality_goal = (
        goals[k] for k in ('lp_optimal', 'mip_feasible', 'mip_within_1pct'))
    decision = (t('Default search met all three targets.', '默认搜索三项均达标。')
                if data['reached']['default'] else
                t('Default search missed at least one target.', '默认搜索仍有项目未达标。'))
    return f'''<h3 id="mps-comparison">{t('10 seconds on models COPT ran', '只比较 COPT 实际运行的题 · 10 秒')}</h3>
      <p>{t('The CLI checks solutions and proofs exactly. COPT 9.0.1 reported numerical results in an earlier run on the same machine. All inputs were known.',
            'CLI 精确核验解和证明。COPT 9.0.1 的数据来自同机较早一次实验，均为求解器自报的浮点结果。全部是已知题。')}</p>
      <div class="oa-pair oa-current"><div><div>{lp}</div>
        <p><b>{decision}</b> {t(f'The targets are 90% of each COPT count, rounded up. We need {lp_goal} LP proofs, {feasible_goal} MILPs with a feasible point and {quality_goal} MILPs within 1% of the reference.',
            f'目标按 COPT 三项题数的 90% 向上取整。线性规划需证明 {lp_goal} 题最优，混合整数规划需有 {feasible_goal} 题找到可行解，{quality_goal} 题距参考值不超过 1%。')}</p>
        <p>{t('The v34 comparison reuses the v25 LP results and retests all 38 MILPs. Different job schedules preclude speed rankings.',
            'v34 对照沿用 v25 的线性规划成绩，重新测试全部 38 道混合整数规划题。各批任务调度不同，无法据此比较速度。')}</p>
      </div><div>{mip}</div></div>
      <p class="oa-foot">{t('Only 36 of 38 MILPs have a reference cost. The 1% column counts results whose absolute error is at most 0.01 × max(1, |reference|). A proof of optimality requires a matching verified bound. The v30 rerun is the control for v32–v34. Only the hybrid rows use HiGHS integer search via <code>--hybrid</code>.',
           '38 道混合整数规划题中只有 36 道有参考值。1% 一栏统计绝对误差不超过 0.01 × max(1, |参考值|) 的题数。要证明最优，还须有与目标值相等的已核验界。v30 复测是 v32–v34 的对照。只有标为 hybrid 的两行通过 <code>--hybrid</code> 启用了 HiGHS 整数搜索。')}
        {downloads(t, prefix)}</p>'''


def evidence(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    data = study()
    hybrid = data['retests']['hybrid']
    control = data['retests']['30']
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
      <p>{t('The previous CLI and the new MPS mode ran on familiar models accepted by COPT. The MPS mode needs Python and HiGHS 1.10.0. Default searches use HiGHS for continuous relaxations. The v31 experiment and the separate v34 hybrid run also enable its integer search. Every claimed solution and bound must pass exact checks on the original model.',
          '旧版 CLI 和新版 MPS 模式使用 COPT 能运行的已知题。MPS 模式需要 Python 与 HiGHS 1.10.0。默认搜索用 HiGHS 求连续松弛。v31 实验和 v34 混合模式复测额外启用了 HiGHS 整数搜索。所有解和界都须在原始模型上通过精确核验。')}</p>
      <p>{t('The 10-second limit includes cold startup, reading, search, internal checks and export on one thread. External replay is separate. Each LP must qualify twice and each MILP three times. Quality uses the worst verified cost across runs. Only the 36 MILPs with a reference enter the 1% comparison.',
          '每次单线程冷启动，10 秒时限包括读取、搜索、内部核验和导出。外部复验另计。线性规划需两次达标，混合整数规划需三次达标，质量按最差一次核验成本计。只有 36 道有参考值的混合整数规划题参与 1% 比较。')}</p>
      <p>{t('The v31 study used one LP queue and two MILP queues. The v34 study retained the archived LP results and reran all 38 MILPs with two queues per mode. Each mode ran in separate processes. We compare outcomes within the time limit. The MPS verifier cannot certify infeasibility.',
          'v31 实验使用一个线性规划队列和两个混合整数规划队列。v34 沿用已归档的线性规划成绩，两种模式各用两个队列，在独立进程中复测全部 38 道混合整数规划题。只比较时限内的结果。当前 MPS 核验器无法证明模型不可行。')}</p>
      {''.join(sections)}
      <p>{t(f'The v30 control rerun found {control["feasible"]}/38 feasible solutions, with {control["near"]}/36 within 1% of the reference and {control["optimal"]} verified optima. We counted the v32 gains against this rerun.',
            f'v30 对照复测有 {control["feasible"]}/38 题得到可行解，{control["near"]}/36 题距参考值不超过 1%，{control["optimal"]} 题证明最优。v32 的改善题数以这次复测为基线。')}</p>
      <p><b>v34 hybrid</b> · {t(f'The separate <code>--hybrid</code> rerun found {hybrid["feasible"]}/38 feasible solutions, {hybrid["near"]}/36 within 1% and {hybrid["optimal"]} verified optima. It counts as a comparison within v34.',
            f'单独复测 <code>--hybrid</code> 后，{hybrid["feasible"]}/38 题有可行解，{hybrid["near"]}/36 题距参考值不超过 1%，{hybrid["optimal"]} 题证明最优。这次复测只作 v34 轮内对照。')}</p>
      <p>{downloads(t, '')}</p>
    </section>'''

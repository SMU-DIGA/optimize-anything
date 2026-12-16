"""Five milestones for the homepage, each with a measured baseline and a proposed target."""
import csv
import json
from pathlib import Path

from . import scorecard

DOCS = Path(__file__).resolve().parents[2] / 'docs'
# Proposed targets. Freeze them before the round that tests them and keep both plans in sync.
TARGETS = {'near_reference': 14, 'mip_optimal': 5, 'lp_proved': 80, 'lp_fast': 60,
           'product_columns': 1024, 'unattended_rounds': 3}


def load(path):
    return json.loads((DOCS / path).read_bytes())


def table(path):
    with (DOCS / path).open(newline='') as stream:
        return list(csv.DictReader(stream))


def baselines():
    """Read every baseline from the archived results so the page cannot drift from the data."""
    lp = load('rsi-v16/summary.json')['total']['v16']
    # Keep the 14-of-28 goal on the original panel. The peer target covers all timed models.
    study = load('rsi-v19/summary.json')
    mip = study['original28']['v19']
    previous = {r['name'] for r in table('rsi-v12/reference.csv')}
    repeated = {r['name'] for r in table('rsi-v19/results.csv')
                if r['engine'] == 'v19' and int(r['variables']) <= 1024 and int(r['constraints']) <= 2048}
    if previous != repeated or mip['n'] != len(previous):
        raise ValueError('MIPLIB milestone denominator changed')

    run = load('peers/summary.json')['families']
    peers = {engine: sum(run[family]['engines'][engine]['ran'] for family in run) for engine in ('highs', 'copt')}
    peers['public'] = lp['n'] + study['total']['v19']['n']
    # Proof times on the LPs that both v16 and COPT finish.
    peers['pace'] = run['lp']['versus']['copt']['proof_time']
    if peers['highs'] != peers['public'] or not peers['pace']['models']:
        raise ValueError('The peer run no longer covers every timed public model')
    with (DOCS / 'scaling/commercial/milp-limits.csv').open(newline='') as stream:
        product_columns = int(list(csv.reader(stream))[1][0])

    return lp, mip, peers, product_columns


def render(lang, plan):
    def t(en, zh):
        return en if lang == 'en' else zh

    lp, mip, peers, columns = baselines()
    pace = peers['pace']
    card = scorecard.measure()
    goals = TARGETS
    def progress(actual, target, total):
        if actual >= target:
            return f'{actual} / {total} ✓'
        return f'{actual} → {target} / {total}'

    lp_met = lp['fresh'] >= goals['lp_proved'] and lp['under_1s'] >= goals['lp_fast']
    items = [
        (t('Complete the evaluation', '把评测做全'),
         t(f'HiGHS ran all {peers["public"]} timed LPs and MILPs under the same limits, and COPT ran {peers["copt"]} in its size-limited mode. '
           'We score traveling salesperson and vehicle routing problems separately. We still need broader public tests, '
           'unseen LPs, larger integer models, a second time limit and times to the first solution and a 1% gap inside each solver.',
           f'{peers["public"]} 道计时的线性规划和整数规划题都有了 HiGHS 的同限制结果，COPT 未授权版受规模限制跑了 {peers["copt"]} 道。'
           '旅行商和车辆路径实验分别计分。还要扩大公开题库，补测未见的线性规划题、更大的整数规划题、第二档时限，以及求解器内部首次得到解和差距缩到 1% 的时刻。'),
         progress(card['full'], card['target'], card['applicable']),
         t('scorecard cells with complete data', '记分卡中数据完整的格数')),
        (t('Improve mixed-integer solutions', '改善整数规划解'),
         t(f'On the original {mip["n"]} MIPLIB models, v19 found {mip["feasible"]} verified solutions. '
           f'It proved optimality on {mip["optimal"]} against a target of {goals["mip_optimal"]}. '
           f'The next full-panel evaluation should check infeasibility proofs and retain all {mip["bounded"]} lower bounds.',
           f'在原来 {mip["n"]} 道 MIPLIB 题上，v19 得到 {mip["feasible"]} 个核验过的解，证明了 {mip["optimal"]} 题最优，目标是 {goals["mip_optimal"]} 题。'
           f'下一次全组评测还要核验不可行证明，并保住全部 {mip["bounded"]} 个下界。'),
         progress(mip['within_1pct'], goals['near_reference'], mip['n']),
         t(f'within 1% of the reference optimum (target {goals["near_reference"]})',
           f'距参考最优值 1% 以内（目标 {goals["near_reference"]} 题）')),
        (t('Extend linear programming coverage', '扩大线性规划证明覆盖')
         + (t(' · coverage targets met', ' · 覆盖目标已达标') if lp_met else ''),
         t(f'Using HiGHS simplex and exact recovery, v16 proved {lp["fresh"]} Netlib optima within 10 seconds and {lp["under_1s"]} within one second. '
           f'The targets were {goals["lp_proved"]} and {goals["lp_fast"]}. Both runs must qualify. '
           f'On the {pace["models"]} LPs that COPT also solves, the 90th-percentile time is {pace["ours_p90_ms"]/1000:.2f} s for v16 and {pace["peer_p90_ms"]/1000:.2f} s for COPT, '
           f'against a target of twice COPT’s. Unseen models are still untested.',
           f'借助 HiGHS 单纯形法与精确还原，v16 在 10 秒内证明了 {lp["fresh"]} 道 Netlib 题最优，1 秒内证明了 {lp["under_1s"]} 题。'
           f'原定目标分别是 {goals["lp_proved"]} 和 {goals["lp_fast"]} 题。每题须两次都达标。'
           f'在 COPT 也解出的 {pace["models"]} 题上，第 90 百分位耗时 v16 为 {pace["ours_p90_ms"]/1000:.2f} 秒，COPT 为 {pace["peer_p90_ms"]/1000:.2f} 秒，目标是不超过 COPT 的两倍。未见题仍未测试。'),
         progress(lp['fresh'], goals['lp_proved'], lp['n']),
         t('Netlib optima proved within 10 seconds', 'Netlib 题 10 秒内证明最优')),
        (t('Ship the gains in the product', '把成果交付到产品'),
         t('The Rust solver recovers LP proofs, checks integer bounds and solves tours and vehicle routes. The optional MPS mode uses Python and HiGHS for larger models. Next, test both paths across platforms and expand the native solver’s limits.',
           'Rust 求解器已支持线性规划证书恢复、整数界核验、旅行商和车辆路径求解。可选的 MPS 模式借助 Python 和 HiGHS 处理更大模型。接下来要跨平台测试两条路径，并提高原生求解器的规模上限。'),
         f'{columns} → {goals["product_columns"]:,}',
         t('integer-program variables the native solver accepts', '原生求解器可接受的整数规划变量数')),
        (t('Make RSI a closed loop', '让 RSI 自动闭环'),
         t('The LP, MILP, tour and vehicle routing experiments each have their own evaluation. People still connect the steps. A shared candidate interface, benchmark registry and checker entry point will let one command run a round. '
           'It reads the scorecard, proposes a change, tests it on frozen problems and lets a fixed checker decide. Rejected proposals are published too.',
           '线性规划、混合整数规划、旅行商和车辆路径各有一套评测，仍需人工衔接。统一候选算法的接口、题库和核验入口后，目标是用一条命令读取记分卡、提出改动、在冻结的题库上测试，再由固定的核验器决定去留。'
           '落选的方案同样公开。'),
         f'0 → {goals["unattended_rounds"]}',
         t('consecutive automated rounds with no harness changes', '不改实验框架、自动连续完成的轮次')),
    ]
    rows = ''.join(f'''<li id="milestone-{i}">
          <div><h3>{title}</h3><p>{body}</p></div>
          <div class="oa-goal"><b>{figure}</b><small>{caption}</small></div>
        </li>''' for i, (title, body, figure, caption) in enumerate(items, 1))
    return f'''<p>{t('We track five milestones. Arrows point from current measurements to targets. A check marks a target already reached.',
                    '我们跟踪五项里程碑。箭头从实测值指向目标，打勾表示这项数字已达标。')}</p>
      <ol class="oa-plan" aria-label="{t('Five milestones', '五项里程碑')}">{rows}</ol>
      <p class="oa-foot">{t(f'Future rounds must preserve all {lp["proved"]} Netlib proofs and {card["families"]["mip"]["finite_bounds"]} MIPLIB bounds. A target on familiar problems leaves generalization open.',
                           f'后续各轮须保住 Netlib 的 {lp["proved"]} 份最优证明和 MIPLIB 的 {card["families"]["mip"]["finite_bounds"]} 个下界。旧题达标之后，还要用新题验证泛化能力。')}</p>
      <a href="{plan}">{t('Milestones, evidence and all tasks on GitHub', '在 GitHub 查看里程碑、依据和全部任务')} ↗</a>'''

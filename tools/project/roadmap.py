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

    matched_lp = load('rsi-v9/summary.json')['panels']['netlib27']
    matched_mip = {r['name'] for r in table('rsi-v10/bounds.csv') if r['engine'] == 'copt'}
    peers = {'matched': matched_lp['n'] + len(matched_mip), 'public': lp['n'] + study['total']['v19']['n']}
    with (DOCS / 'scaling/commercial/milp-limits.csv').open(newline='') as stream:
        product_columns = int(list(csv.reader(stream))[1][0])

    return lp, mip, peers, product_columns


def render(lang, plan):
    def t(en, zh):
        return en if lang == 'en' else zh

    lp, mip, peers, columns = baselines()
    card = scorecard.measure()
    goals = TARGETS
    def progress(actual, target, total):
        if actual >= target:
            return f'{actual} / {total} ✓'
        return f'{actual} → {target} / {total}'

    lp_met = lp['fresh'] >= goals['lp_proved'] and lp['under_1s'] >= goals['lp_fast']
    items = [
        (t('Complete the evaluation', '把评测做全'),
         t(f'Only {peers["matched"]} of {peers["public"]} timed public models have peer results, from v9 and v10. '
           'Rerun the latest LP and integer methods beside COPT and HiGHS. Track the first solution, a certified 1% gap and an exact proof. Freeze public test sets for the other four families.',
           f'{peers["public"]} 道计时公开题中，只有 {peers["matched"]} 道有同场对照，且来自 v9、v10。'
           '下一步用最新的线性规划和整数规划算法与 COPT、HiGHS 同场测试，分别记录首个解、核验差距缩到 1% 和精确证明的时间。为另外四类问题冻结公开题库。'),
         progress(card['full'], card['target'], card['applicable']),
         t('scorecard cells with complete data', '记分卡中数据完整的格数')),
        (t('Improve mixed-integer solutions', '改善整数规划解'),
         t(f'On the original {mip["n"]} MIPLIB models, v19 found {mip["feasible"]} verified solutions. '
           f'It proved optimality on {mip["optimal"]} against a target of {goals["mip_optimal"]}. '
           f'We still need a first infeasibility certificate and must retain all {mip["bounded"]} lower bounds.',
           f'在原来 {mip["n"]} 道 MIPLIB 题上，v19 得到 {mip["feasible"]} 个核验过的解，证明了 {mip["optimal"]} 题最优，目标是 {goals["mip_optimal"]} 题。'
           f'还要给出首份不可行证明，并保住全部 {mip["bounded"]} 个下界。'),
         progress(mip['within_1pct'], goals['near_reference'], mip['n']),
         t(f'within 1% of the reference optimum (target {goals["near_reference"]})',
           f'距参考最优值 1% 以内（目标 {goals["near_reference"]} 题）')),
        (t('Extend linear programming coverage', '扩大线性规划证明覆盖')
         + (t(' · coverage targets met', ' · 覆盖目标已达标') if lp_met else ''),
         t(f'Using HiGHS simplex and exact recovery, v16 proved {lp["fresh"]} Netlib optima within 10 seconds and {lp["under_1s"]} within one second. '
           f'The targets were {goals["lp_proved"]} and {goals["lp_fast"]}. Both runs must qualify. We still need unseen models and a matched test of whether the 90th percentile is within twice COPT’s.',
           f'借助 HiGHS 单纯形法与精确还原，v16 在 10 秒内证明了 {lp["fresh"]} 道 Netlib 题最优，1 秒内证明了 {lp["under_1s"]} 题。'
           f'原定目标分别是 {goals["lp_proved"]} 和 {goals["lp_fast"]} 题。每题须两次都达标。还需测试未见题，并同场验证第 90 百分位耗时能否控制在 COPT 的两倍以内。'),
         progress(lp['fresh'], goals['lp_proved'], lp['n']),
         t('Netlib optima proved within 10 seconds', 'Netlib 题 10 秒内证明最优')),
        (t('Ship the gains in the product', '把成果交付到产品'),
         t('All 19 rounds remain experimental. The <code>oa</code> command line has not changed. '
           'Port verified methods to Rust under an independent checker, then publish a first binary release.',
           '十九轮的改进都还停留在实验代码里，产品命令行 <code>oa</code> 没有变化。把经核验的算法移植到 Rust，'
           '沿用同一个独立核验器，并发布首个二进制版本。'),
         f'{columns} → {goals["product_columns"]:,}',
         t('integer-program variables the product accepts', '产品可接受的整数规划变量数')),
        (t('Make RSI a closed loop', '让 RSI 自动闭环'),
         t('Rounds 15–19 used two custom evaluations. People still connect the steps. A shared candidate interface, benchmark registry and checker entry point will let one command run a round. '
           'It reads the scorecard, proposes a change, tests it on frozen problems and lets a fixed checker decide. Rejected proposals are published too.',
           '第 15–19 轮用了两套专用评测，仍需人工衔接。统一候选算法的接口、题库和核验入口后，目标是用一条命令读取记分卡、提出改动、在冻结的题库上测试，再由固定的核验器决定去留。'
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

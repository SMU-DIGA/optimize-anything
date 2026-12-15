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
    public_lp = load('benchmarks/summary.json')['families']['lp']
    repetitions = load('benchmarks/protocol.json')['repetitions']
    statuses = {}
    for group in public_lp.values():
        for status, runs in group['engines']['v9']['statuses'].items():
            statuses[status] = statuses.get(status, 0) + runs
    if any(runs % repetitions for runs in statuses.values()):
        raise ValueError('A Netlib model changed status between repetitions')
    lp = {'models': sum(group['total'] for group in public_lp.values()),
          'proved': sum(group['engines']['v9']['proved'] for group in public_lp.values()),
          'unread': statuses.get('import_error', 0) // repetitions,
          'late': statuses.get('wall_limit', 0) // repetitions}
    fast = [r for r in table('benchmarks/deadlines.csv') if (r['budget_s'], r['split']) == ('1', 'all')]
    if len(fast) != 1 or int(fast[0]['models']) != lp['models']:
        raise ValueError('Review the one-second Netlib count')
    lp['fast'] = int(fast[0]['v9_proved'])

    # Keep the 14-of-28 goal on the original panel. The peer target covers all timed models.
    study = load('rsi-v14/summary.json')
    mip = study['by_split']['regression']['v14']
    previous = {r['name'] for r in table('rsi-v12/reference.csv')}
    repeated = {r['name'] for r in table('rsi-v14/results.csv') if r['split'] == 'regression'}
    if previous != repeated or mip['n'] != len(previous):
        raise ValueError('MIPLIB milestone denominator changed')

    matched_lp = load('rsi-v9/summary.json')['panels']['netlib27']
    matched_mip = {r['name'] for r in table('rsi-v10/bounds.csv') if r['engine'] == 'copt'}
    timing = {(r['panel'], r['engine']): float(r['solve_p90_ms']) for r in table('rsi-history/quality-time.csv')
              if r['panel'] == 'v9-netlib'}
    peers = {'matched': matched_lp['n'] + len(matched_mip), 'public': lp['models'] + study['total']['v14']['n'],
             'tail': timing['v9-netlib', 'v9'] / timing['v9-netlib', 'copt']}
    with (DOCS / 'scaling/commercial/milp-limits.csv').open(newline='') as stream:
        product_columns = int(list(csv.reader(stream))[1][0])

    # The sentences below quote these values. Revisit the wording and targets when they move.
    if (lp['proved'] >= TARGETS['lp_proved'] or lp['fast'] >= TARGETS['lp_fast']
            or mip['within_1pct'] >= TARGETS['near_reference'] or mip['optimal'] >= TARGETS['mip_optimal']
            or peers['matched'] >= peers['public'] or product_columns >= TARGETS['product_columns']
            or mip['bounded'] != mip['n'] or mip['reference_infeasible'] != 2 or peers['tail'] <= 2):
        raise ValueError('A milestone baseline moved. Update the targets and both plans')
    return lp, mip, peers, product_columns


def render(lang, plan):
    def t(en, zh):
        return en if lang == 'en' else zh

    lp, mip, peers, columns = baselines()
    card = scorecard.measure()
    missing = mip['n'] - mip['feasible']
    goals = TARGETS
    items = [
        (t('A complete evaluation as RSI feedback', '把评测做全，作为 RSI 的反馈'),
         t(f'Rounds 5–12 used seven different test sets and scored one or two numbers each. Every new version will fill the same scorecard: '
           f'public problems from six families, seven dimensions, COPT and HiGHS on the same machine, and the time to a first solution, to a 1% gap and to a proof. '
           f'First we complete the linear and mixed-integer rows, which takes matched runs from {peers["matched"]} to all {peers["public"]} timed models, and freeze a public test set for the other four families.',
           f'第 5–12 轮先后用了 7 套题组，每轮只看一两个指标。今后每个新版本都填同一张记分卡：六类问题的公开题库，七个维度，COPT 和 HiGHS 同场，'
           f'并记录得到首个解、差距缩到 1% 和给出证明的时间。第一步补齐线性规划和整数规划两行，同场对照从 {peers["matched"]} 道扩到全部 {peers["public"]} 道计时题，'
           '并为其余四类冻结公开题库。'),
         f'{card["full"]} → {card["target"]} / {card["applicable"]}',
         t('scorecard cells with complete data', '记分卡中数据完整的格数')),
        (t('Mixed-integer programs: better solutions first', '整数规划：先把解做好'),
         t(f'On the original {mip["n"]} MIPLIB models, v14 found {mip["feasible"]} verified solutions and proved optimality on {mip["optimal"]}. It returned no solution on {missing}. '
           f'The target is {goals["mip_optimal"]} proved optima, a first infeasibility certificate and no weaker bound on any of the {mip["bounded"]}.',
           f'在原来的 {mip["n"]} 道 MIPLIB 题上，v14 交出 {mip["feasible"]} 个可行解，证明了 {mip["optimal"]} 题最优，{missing} 题尚无可核验的解。'
           f'目标是证明最优增至 {goals["mip_optimal"]} 题，给出首份不可行证明，{mip["bounded"]} 个下界一个都不退步。'),
         f'{mip["within_1pct"]} → {goals["near_reference"]} / {mip["n"]}',
         t('MIPLIB solutions within 1% of the reference optimum', 'MIPLIB 解距参考最优值 1% 以内')),
        (t('Linear programs: wider coverage', '线性规划：扩大覆盖'),
         t(f'Of {lp["models"]} Netlib LPs, v9 failed to read {lp["unread"]} and timed out on {lp["late"]}. Its 90th-percentile solve time was {peers["tail"]:.1f} times COPT’s. '
           f'A sparse exact method will replace the dense tableau and raise proofs within one second from {lp["fast"]} to {goals["lp_fast"]}.',
           f'{lp["models"]} 道 Netlib 题中，v9 有 {lp["unread"]} 题读入失败、{lp["late"]} 题超时，慢题耗时（第 90 百分位）是 COPT 的 {peers["tail"]:.1f} 倍。'
           f'用稀疏精确算法替换稠密单纯形表，把 1 秒内证明最优的题数从 {lp["fast"]} 提到 {goals["lp_fast"]}。'),
         f'{lp["proved"]} → {goals["lp_proved"]} / {lp["models"]}',
         t('Netlib optima proved within 10 seconds', 'Netlib 题 10 秒内证明最优')),
        (t('Ship the gains in the product', '把成果交付到产品'),
         t('All 14 rounds remain experimental. The <code>oa</code> command line has not changed. '
           'We will port the v9 LP certificates and the v11 and v12 integer methods to Rust under the same independent checker, then publish a first binary release.',
           '十四轮的改进都还停留在实验代码里，产品命令行 <code>oa</code> 没有变化。把 v9 的线性规划证书和 v11、v12 的整数规划方法移植到 Rust，'
           '沿用同一个独立核验器，并发布首个二进制版本。'),
         f'{columns} → {goals["product_columns"]:,}',
         t('integer-program variables the product accepts', '产品可接受的整数规划变量数')),
        (t('Make RSI a closed loop', '让 RSI 自动闭环'),
         t('Rounds 6–12 each needed a purpose-built harness. A shared candidate interface, benchmark registry and checker entry point will let one command run a round. '
           'It reads the scorecard, proposes a change, tests it on frozen problems and lets a fixed checker decide. Rejected proposals are published too.',
           '第 6–12 轮各写了一套专用实验代码。统一候选算法的接口、题库和核验入口后，一条命令就能跑完一轮：读取记分卡，提出改动，在冻结的题库上测试，由固定的核验器决定去留。'
           '落选的方案同样公开。'),
         f'0 → {goals["unattended_rounds"]}',
         t('consecutive rounds run with no harness changes', '不改实验框架、连续完成的轮次')),
    ]
    rows = ''.join(f'''<li id="milestone-{i}">
          <div><h3>{title}</h3><p>{body}</p></div>
          <div class="oa-goal"><b>{figure}</b><small>{caption}</small></div>
        </li>''' for i, (title, body, figure, caption) in enumerate(items, 1))
    return f'''<p>{t('Each round so far improved one kind of problem. These five milestones address what limits the project as a whole, starting with the evaluation itself. The figures show today’s measured baseline and a proposed target.',
                    '此前每一轮只改进一类题目。下面五件事针对的是整个项目的短板，第一件就是评测本身。右侧数字是当前实测基线和拟定目标。')}</p>
      <ol class="oa-plan" aria-label="{t('Five milestones', '五项里程碑')}">{rows}</ol>
      <p class="oa-foot">{t(f'Milestone 1 comes first because milestones 2 and 3 are scored on it. Milestones 4 and 5 proceed in parallel. Targets are frozen before the round that tests them. All {lp["proved"]} Netlib proofs and all {mip["bounded"]} MIPLIB bounds must hold throughout. Convex and nonconvex optimization and formal proofs follow.',
                           f'先做第 1 项，第 2、3 项用它来计分，第 4、5 项并行推进。目标在相应轮次开始前冻结。全程保住 Netlib 的 {lp["proved"]} 份最优证明和 MIPLIB 的 {mip["bounded"]} 个下界。凸优化、非凸优化和形式化证明排在其后。')}</p>
      <a href="{plan}">{t('Milestones, evidence and all tasks on GitHub', '在 GitHub 查看里程碑、依据和全部任务')} ↗</a>'''

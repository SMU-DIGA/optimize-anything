"""Compare full-panel results and times on shared successes in the separate peer study."""
from hashlib import sha256
import json
from pathlib import Path

from . import release, routing

DOCS = Path(__file__).resolve().parents[3] / 'docs'
ENGINES = (('highs', 'HiGHS'), ('copt', 'COPT'))


def results():
    def read(name):
        return json.loads((DOCS / name).read_bytes())

    protocol = read('peers/protocol.json')
    report = read('peers/summary.json')
    families = report['families']
    limits = protocol['limits']
    if (limits['wall_s'] != 10 or limits['threads'] != 1 or limits['repetitions'] != {'lp': 2, 'mip': 3}
            or any(sha256((DOCS/'peers'/name).read_bytes()).hexdigest() != report['files'][name]
                   for name in ('protocol.json', 'results.csv'))):
        raise ValueError('Review the peer study inputs and limits')
    ours = {}
    for family, study in families.items():
        version, n = study['version'], study['models']
        if version not in protocol['latest'] or n != study['covered']:
            raise ValueError('Review solver comparison coverage')
        directory = DOCS / f'rsi-{version}'
        totals = read(directory/'summary.json')['total'][version]
        if (sha256((directory/'results.csv').read_bytes()).hexdigest() != protocol['latest'][version]
                or n != totals['n'] or study['repeats'] != limits['repetitions'][family]):
            raise ValueError('Peer and research versions must cover the same panel')
        ours[family] = totals
        for key, _ in ENGINES:
            peer, pairs = study['engines'][key], study['versus'][key]
            if (peer['ran'] + peer['license_limit'] != n or peer['ran'] != pairs['models']
                    or (key == 'highs' and peer['ran'] != n)):
                raise ValueError('Check accepted models and size limits')
            if family == 'lp':
                common = pairs['proof']['both']
                if common != pairs['proof_time']['models'] or common > min(totals['fresh'], peer['optimal']):
                    raise ValueError('Check paired LP times')
            elif not (sum(pairs['objective'].values()) == pairs['solution']['both']
                      == pairs['first_solution_time']['models']):
                raise ValueError('Check paired costs')
    return families['lp'], families['mip'], ours['lp'], ours['mip']


def render(lang, homepage, preview=''):
    def t(en, zh):
        return en if lang == 'en' else zh

    lp, mip, linear, integer = results()
    v, w = lp['version'], mip['version']
    total = lp['models'] + mip['models']
    refused = sum(study['engines']['copt']['license_limit'] for study in (lp, mip))
    prefix = '../' if homepage else ''
    report = t('../rsi.en.html', '../rsi.html') if homepage else ''
    index = '05' if homepage else '02'

    def bars(study, metric, ours):
        items = [(study['version'], study['version'], ours)]
        items.extend((key, name, study['engines'][key][metric]) for key, name in ENGINES)
        n = study['models']
        return ''.join(f'''<div class="oa-lp" data-metric="{metric}" data-engine="{key}">
            <span>{name}</span><span aria-hidden="true"><i style="width:{100*value/n:.3f}%"></i></span>
            <b>{value}/{n}</b></div>''' for key, name, value in items)

    times, costs = [], []
    for key, name in ENGINES:
        shared = lp['versus'][key]['proof_time']
        times.append(f'''<tr><th scope="row">{name}</th><td>{shared["models"]}</td>
          <td>{shared["ours_median_ms"]:.1f}</td><td>{shared["peer_median_ms"]:.1f}</td></tr>''')
        comparison = mip['versus'][key]['objective']
        wins, ties, losses = (comparison[k] for k in ('ours_better', 'tie', 'peer_better'))
        costs.append(f'''<tr data-peer="{key}" data-record="{wins}/{ties}/{losses}">
          <th scope="row">{name}</th><td>{wins}</td><td>{ties}</td><td>{losses}</td></tr>''')

    def table(caption, heads, body):
        columns = ''.join(f'<th scope="col">{label}</th>' for label in heads)
        return f'''<table class="oa-match"><caption>{caption}</caption>
            <thead><tr>{columns}</tr></thead><tbody>{''.join(body)}</tbody></table>'''

    timing = table(t('Median time on shared optima (ms)', '双方均解出的题 · 中位耗时（毫秒）'),
                   (t('Peer','对照'), t('LPs','题数'), v, t('Peer time','对照耗时')), times)
    record = table(t(f'{w} costs when both found a solution', f'双方都有解时，{w} 的成本'),
                   t(('Peer','Lower','Tied','Higher'), ('对照','更低','相同','更高')), costs)
    highs, copt = (mip['engines'][key] for key, _ in ENGINES)
    lp_total, mip_total = lp['models'], mip['models']
    more = ''
    if homepage:
        extra = f'<a href="{report}#gap">{t("Timings and comparison details", "查看计时与完整对照")} →</a>'
    else:
        rows = []
        for key, name in ENGINES:
            tail = lp['versus'][key]['proof_time']
            first = mip['versus'][key]['first_solution_time']
            rows.append(t(
                f'On {tail["models"]} LPs, the 90th percentile was {tail["ours_p90_ms"]:.0f} ms for {v} and {tail["peer_p90_ms"]:.0f} ms for {name}. On {first["models"]} MILPs where both found solutions, median time to the first observed solution was {first["ours_median_ms"]:.0f} ms for {w} and {first["peer_median_ms"]:.0f} ms for {name}.',
                f'在双方都得出最优结果的 {tail["models"]} 道线性规划题上，第 90 百分位耗时为 {v} {tail["ours_p90_ms"]:.0f} 毫秒、{name} {tail["peer_p90_ms"]:.0f} 毫秒。在双方都有解的 {first["models"]} 道混合整数规划题上，首次观察到可行解的耗时中位数为 {w} {first["ours_median_ms"]:.0f} 毫秒、{name} {first["peer_median_ms"]:.0f} 毫秒。'))
        extra = f'''<a href="#round-{v[1:]}">{t("LP results", "线性规划结果")} →</a> ·
          <a href="#round-{w[1:]}">{t("MILP results", "混合整数规划结果")} →</a>'''
        more = f'''
        <h3>{t("Time to a result on shared models", "相同题目上，多久得到结果？")}</h3>
        {''.join(f'<p class="oa-foot">{row}</p>' for row in rows)}
        <p class="oa-foot">{t(f'{w} proved {integer["optimal"]} MILP optima. HiGHS reported {highs["optimal"]} and COPT reported {copt["optimal"]}. For costs we compare the worst of three runs. Differences within 10⁻⁶ × max(1, |peer cost|) count as ties.',
                              f'{w} 证明了 {integer["optimal"]} 道混合整数规划题最优。HiGHS 和 COPT 分别报告 {highs["optimal"]} 道和 {copt["optimal"]} 道最优。比较成本时每题取三次中的最高值，差值不超过 10⁻⁶ × max(1, |对照成本|) 计平。')}</p>'''
    return f'''<span class="oa-index">{index} / {t('Solver comparison', '求解器对照')}</span>
      <h2 id="gap-title">{t('How do we compare with other solvers?', '与其他求解器相比，差距有多大？')}</h2>
      {preview}{release.comparison(t, prefix, table)}
      <h3>{t('Earlier research on the full v16 and v19 panels', '早期研究 · v16 和 v19 全部计时题')}</h3>
      <p>{t(f'HiGHS ran all {total} LPs and MILPs. COPT ran {total-refused} in size-limited mode. The {refused} models it refused still count in the totals. We compare vehicle routing with PyVRP separately.',
            f'HiGHS 跑完全部 {total} 道线性规划和混合整数规划题。COPT 未授权版受规模限制，跑了 {total-refused} 题，拒绝的 {refused} 题仍计入分母。车辆路径另与 PyVRP 比较。')}</p>
      <div class="oa-pair oa-current">
        <div>
          <h3>{t(f'Linear programs · {lp_total} Netlib models', f'线性规划 · {lp_total} 道 Netlib 题')}</h3>
          <h4>{t('Optimal results in 10 seconds', '10 秒内得出最优结果')}</h4>
          {bars(lp, 'optimal', linear['fresh'])}
          <p>{t(f'{v} supplies exact proofs. HiGHS and COPT report numerical optima. COPT refused {lp["engines"]["copt"]["license_limit"]} LPs.',
                f'{v} 提供精确证明，HiGHS 和 COPT 报告数值最优。COPT 拒绝了 {lp["engines"]["copt"]["license_limit"]} 题。')}</p>
          {timing}
        </div>
        <div>
          <h3>{t(f'Mixed-integer programs · {mip_total} MIPLIB models', f'混合整数规划 · {mip_total} 道 MIPLIB 题')}</h3>
          <h4>{t('Within 1% of the reference', '距参考最优值 1% 以内')}</h4>
          {bars(mip, 'within_1pct', integer['within_1pct'])}
          <p>{t(f'{w} found solutions on {integer["feasible"]} models, HiGHS on {highs["solved"]} and COPT on {copt["solved"]}. COPT refused {copt["license_limit"]}.',
                f'{w}、HiGHS、COPT 分别在 {integer["feasible"]}、{highs["solved"]}、{copt["solved"]} 题上找到可行解。COPT 拒绝了 {copt["license_limit"]} 题。')}</p>
          {record}
        </div>
      </div>
      <p class="oa-foot">{t(f'Same machine, one thread and 10 seconds per run. Both LP runs and all three MILP runs must qualify. Peers ran in a later session and report numerical results. {v} and {w} include exact checks. Times are indicative.',
          f'同机单线程，每次限时 10 秒。线性规划每题两次、混合整数规划每题三次，每次均达标才计数。对照求解器另择时段运行，结果为求解器自报。{v} 和 {w} 的耗时包含精确核验，时间对比仅供参考。')}</p>
      <p class="oa-foot"><a href="{prefix}peers/results.csv">{t('Peer results', '逐题对照')} · CSV</a> ·
        <a href="{prefix}peers/protocol.json">{t('Protocol', '实验协议')}</a> · {extra}</p>{more}
      {vehicle_comparison(t, prefix, report, table)}'''


def vehicle_comparison(t, prefix, report, table):
    _, stages = routing.study()
    peer = routing.compare(stages['v23'])
    costs, times = [], []
    for split, name in routing.PANELS.items():
        group = peer['by_split'][split]
        wins, ties, losses = (group[k] for k in ('ours_better', 'tie', 'peer_better'))
        costs.append(f'''<tr data-routing="{split}"><th scope="row">{name}</th>
            <td>{wins}</td><td>{ties}</td><td>{losses}</td></tr>''')
        times.append(f'''<tr><th scope="row">{name}</th><td>{group["both"]}/{group["models"]}</td>
            <td>{group["ours_median_ms"]:.0f}</td><td>{group["peer_median_ms"]:.0f}</td></tr>''')
    record = table(t('v23 distance compared with PyVRP', 'v23 总里程与 PyVRP 相比'),
                   t(('Set', 'Shorter', 'Equal', 'Longer'), ('题组', '更短', '相同', '更长')), costs)
    timing = table(t('Median wall time per trial (ms)', '单次总耗时中位数（毫秒）'),
                   t(('Set', 'Both', 'v23', 'PyVRP'), ('题组', '均有解', 'v23', 'PyVRP')), times)
    folder = prefix + 'rsi-v23/'
    return f'''<h3>{t('Vehicle routing · CVRPLIB', '车辆路径 · CVRPLIB')}</h3>
      <p class="oa-foot">{t(f'PyVRP {peer["version"]} used a {peer["budget_s"]} s search budget. Our 10 s limit includes the v22 route search and the v23 lower bound. With different budgets we compare final distances only. We use the longest checked distance across three seeds per problem. Both solvers must succeed on every seed.',
          f'PyVRP {peer["version"]} 的搜索预算为 {peer["budget_s"]} 秒。我们的 10 秒上限含 v22 的路线搜索和 v23 的下界计算。两者预算不同，只比较最终里程。每题取三个种子中最长的核验里程，双方三次均有解才参与比较。')}</p>
      <div class="oa-pair"><div>{record}</div><div>{timing}</div></div>
      <p class="oa-foot"><a href="{folder}peers.csv">{t('PyVRP results', 'PyVRP 逐题结果')}</a> ·
        <a href="{folder}peer.json">{t('Run settings', '运行配置')}</a> ·
        <a href="{folder}peer-trials.jsonl.gz">{t('Runs and routes', '运行记录和路线')}</a> ·
        <a href="{report}#round-23">{t('v23 results', 'v23 实验结果')} →</a></p>
      <p class="oa-foot">{t('The traveling salesperson study still lacks a specialist comparison.',
                            '旅行商实验尚缺专用求解器对照。')}
        <a href="{report}#round-21">{t('v21 results', 'v21 实验结果')} →</a></p>'''

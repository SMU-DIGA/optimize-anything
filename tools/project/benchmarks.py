"""Public-model retrospective and a separate capacitated vehicle routing study."""
import csv
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / 'docs/benchmarks'
SUITES = {
    'lp': ('Netlib LP', 'https://netlib.org/lp/data/readme'),
    'mip': ('MIPLIB 2017', 'https://miplib.zib.de/tag_benchmark.html'),
    'convex': ('Maros–Mészáros', 'https://www.doc.ic.ac.uk/research/technicalreports/1997/DTR97-6.pdf'),
    'nonconvex': ('QPLIB', 'https://qplib.zib.de/instances.html'),
}
ROUTING_FILES = ('instances.csv', 'protocol.json', 'summary.json', 'results.csv', 'run.json',
                 'routes.jsonl.gz', 'checks.json.gz', 'coverage.svg', 'coverage.zh-CN.svg')
ASSETS = (*(key+'.csv' for key in SUITES), 'protocol.json', 'summary.json', 'results.csv', 'mip-diagnostics.csv',
          'mip-relaxations.csv', 'reference-check.json', 'coverage.svg', 'coverage.zh-CN.svg',
          *('cvrp/'+name for name in ROUTING_FILES))


def load_results():
    families = json.loads((DATA/'summary.json').read_text())['families']
    protocol = json.loads((DATA/'protocol.json').read_text())
    if ((protocol['repetitions'], protocol['wall_s'], protocol['threads']) != (2, 10, 1)
            or protocol['independent_point_tolerance'] != 1e-6):
        raise ValueError('Review benchmark conditions')
    for key in SUITES:
        with (DATA/(key+'.csv')).open(newline='') as stream:
            catalog = list(csv.DictReader(stream))
        for group, prior in [('fresh', '0'), ('prior', '1')]:
            rows = [r for r in catalog if r['prior'] == prior]
            n = sum(key == 'lp' or (key == 'mip' and int(r['variables']) <= 256
                                    and int(r['constraints']) <= 512) for r in rows)
            sample = families[key][group]
            if (sample['total'], sample['attempted']) != (len(rows), n):
                raise ValueError(f'Review the {key} {group} denominator')
            if set(sample['engines']) != set(protocol['engines'][key]):
                raise ValueError(f'Review the {key} engine pair')
            for stats in sample['engines'].values():
                if not 0 <= stats['proved'] <= stats['bounded'] <= stats['checked'] <= n:
                    raise ValueError(f'Inconsistent {key} {group} coverage')
    return families, protocol['engines']


def render(lang, guide):
    def t(en, zh):
        return en if lang == 'en' else zh

    families, pairs = load_results()
    prior = sum(s['prior']['total'] for s in families.values())
    fresh = sum(s['fresh']['total'] for s in families.values())
    tried = sum(s['fresh']['attempted'] for s in families.values())
    lp = families['lp']['fresh']
    mip = families['mip']['fresh']
    if any(s['checked'] or s['statuses'] != {'import_error': 2*mip['attempted']}
           for s in mip['engines'].values()):
        raise ValueError('Revisit the reported MIPLIB statuses')
    refs = json.loads((DATA/'reference-check.json').read_text())
    old_hits, new_hits = (refs[v]['within_scaled_1e_6'] for v in pairs['mip'])
    prior_mip = families['mip']['prior']
    if any(refs[v]['checked'] != prior_mip['total'] or refs[v]['proved'] != 1 for v in pairs['mip']):
        raise ValueError('Review the prior MIPLIB reference comparison')
    old_proofs, new_proofs = (lp['engines'][v]['proved'] for v in pairs['lp'])
    invite = t(f'<a href="#benchmarks">Public benchmarks ↓</a> On {lp["total"]} new Netlib LPs, v6 proved '
               f'<strong>{old_proofs}</strong> optima and v9 proved <strong>{new_proofs}</strong>. '
               f'Neither v8 nor v10 produced a verified feasible solution on the {mip["attempted"]} new MIPLIB cases attempted.',
               f'<a href="#benchmarks">公开基准 ↓</a> {lp["total"]} 道 Netlib 线性规划新题中，'
               f'v6 证明了 <strong>{old_proofs} 题</strong>最优，v9 证明了 <strong>{new_proofs} 题</strong>。'
               f'在尝试的 {mip["attempted"]} 道 MIPLIB 新题上，v8 和 v10 均未给出通过核验的可行解。')
    labels = t(['Benchmark', 'Listed', 'Used before', 'New, timed', 'New, too large', 'Proven on new cases'],
               ['公开题库', '总数', '已用', '新题计时', '新题超限', '新题证明最优'])
    outcomes = t(['Group', 'Versions', 'Checked feasible', 'With a bound', 'Proven optimal'],
                 ['题组', '版本', '可行解通过核验', '有可验证界', '证明最优'])
    subtitles = {
        'lp': t('Linear', '线性规划'),
        'mip': t('Mixed integer · Benchmark v2', '混合整数 · 基准集 v2'),
        'convex': t('Convex quadratic · MAT', '凸二次规划 · MAT'),
        'nonconvex': t('Continuous nonconvex subset', '连续非凸子集'),
    }

    def headers(names):
        return ''.join(f'<th scope="col">{name}</th>' for name in names)

    overview, details = [], []
    for key, (suite, url) in SUITES.items():
        old, new = families[key]['prior'], families[key]['fresh']
        engines = pairs[key]
        versions = ' → '.join(engines)

        def change(sample, metric):
            a, b = (sample['engines'][version][metric] for version in engines)
            return f"{a} → {b} / {sample['total']}"

        if engines:
            score = f"<b>{change(new, 'proved')}</b><small>{versions}</small>"
            for sample, group in [(new, t('new', '新题')), (old, t('prior', '已用题'))]:
                values = ''.join(f'<td>{change(sample, metric)}</td>'
                                 for metric in ('checked', 'bounded', 'proved'))
                details.append(f'<tr><th scope="row">{suite} · {group}</th><td>{versions}</td>{values}</tr>')
        else:
            score = t('Screened only', '仅查规模')
        counts = [old['total']+new['total'], old['total'], new['attempted'],
                  new['total']-new['attempted'], score]
        cells = ''.join(f'<td data-label="{label}">{value}</td>'
                        for label, value in zip(labels[1:], counts, strict=True))
        overview.append(f'''<tr data-family="{key}"><th scope="row">
            <a href="{url}">{suite} ↗</a> <a href="../benchmarks/{key}.csv" download>CSV ↓</a>
            <small>{subtitles[key]}</small></th>{cells}</tr>''')

    return invite, f'''<div class="progress-story oa-benchmarks">
    <section id="benchmarks" aria-labelledby="benchmarks-title">
      <span class="oa-index">{t('Public benchmarks · Retrospective', '公开基准 · 历史版本复测')}</span>
      <h2 id="benchmarks-title">{t('How well do earlier versions solve new problems?', '旧版本遇到没用过的公开题，表现如何？')}</h2>
      <p>{t(f'Of {prior+fresh} entries, we had used {prior} before. We timed <b>{tried} of the {fresh} new cases</b>. The other {fresh-tried} exceeded size limits. Every new case counts in its benchmark’s denominator, including timeouts and failed checks.',
            f'共收录 {prior+fresh} 个条目，此前用过 {prior} 个。<b>{fresh} 道新题中有 {tried} 道进入计时</b>，其余 {fresh-tried} 道超过规模上限。每组新题全部计入分母，超时或核验失败也保留。')}</p>
      <div class="oa-scroll oa-catalog">
        <table aria-labelledby="benchmarks-title"><thead><tr>{headers(labels)}</tr></thead>
        <tbody>{''.join(overview)}</tbody></table>
      </div>
      <p class="oa-foot">{t(f'We timed the full Netlib set. MIPLIB attempts were limited to 256 columns and 512 rows. <b>Both versions reported <code>import_error</code> on all {mip["attempted"]} new cases they attempted.</b> The fallback status hides how far the solver got.',
         f'Netlib 全部计时。MIPLIB 限 256 列、512 行。<b>对进入计时的 {mip["attempted"]} 道 MIPLIB 新题，两个版本均报告 <code>import_error</code>。</b>备用流程返回的状态无法说明求解进行到了哪一步。')}
        <a href="../benchmarks/mip-diagnostics.csv" download>{t('MIPLIB diagnostics', 'MIPLIB 逐题诊断')} · CSV ↓</a></p>
      <p class="oa-foot">{t('In a separate follow-up, the newer reader accepted six of seven models. Five had exact LP bounds. All five solutions violated integer constraints.',
         '事后单独诊断时，新版读取器能解析 7 题中的 6 题，其中 5 题有精确 LP 松弛下界，但 5 个解都违反了整数要求。')}
        <a href="../benchmarks/mip-relaxations.csv" download>{t('Root LP checks', '根节点松弛复验')} · CSV ↓</a></p>
      <p class="oa-foot">{t('All new convex QPs exceed 8 variables or 64 rows. The smallest continuous nonconvex case has 17 variables, above our limit of 8.',
         '凸二次规划新题均超过 8 个变量或 64 行。连续非凸题最少有 17 个变量，超过 8 个变量的上限。')}</p>
      <p class="oa-foot">{t('One thread, 10 seconds per attempt. We reversed the version order on the second pass. To count, a result had to pass both times. We checked points against the original MPS at 10⁻⁶ absolute tolerance and replayed certificates exactly on the parsed model. Only archived RSI versions ran here. The peer comparisons below cover previously used cases.',
         '单线程，每次限时 10 秒，第二次交换版本顺序。两次均通过核验才计分。按原始 MPS 核对可行点，绝对容差为 10⁻⁶，在解析后的模型上精确复验证书。本次只复测 RSI 历史版本，下方与其他求解器的同场对照仅覆盖已用题。')}</p>
      <details>
        <summary>{t('Netlib by size · 8 more proofs at 1,025–2,048 variables', '按规模看 Netlib · 1,025 至 2,048 个变量的题新增 8 份证明')}</summary>
        <a href="../benchmarks/{t('coverage.svg', 'coverage.zh-CN.svg')}" class="oa-size-chart">
          <img width="900" height="456" loading="lazy" src="../benchmarks/{t('coverage.svg', 'coverage.zh-CN.svg')}"
            alt="{t('New Netlib LPs, v6 to v9. 0 of 22 to 8 of 22 proofs at 1,025 to 2,048 variables. Neither proved any larger case.',
               '新增 Netlib 题中，1,025 至 2,048 个变量的最优证明从 0/22 增至 8/22。更大的题两版均未证明最优。')}">
        </a>
        <p class="oa-foot">{t('Neither version proved any of the 30 larger cases. These groups also differ in sparsity and application. Select the chart to view full size.',
          '规模更大的 30 题两版均未证明最优。各组稀疏度和应用来源也有差异。点击图表放大。')}</p>
      </details>
      <details>
        <summary>{t('Feasible solutions, bounds and proofs on new and prior cases', '展开对照新题和已用题的可行解、界与最优证明')}</summary>
        <div class="oa-scroll" tabindex="0" role="region" aria-label="{t('Results by group', '分组成绩')}">
          <table><thead><tr>{headers(outcomes)}</tr></thead><tbody>{''.join(details)}</tbody></table>
        </div>
        <p class="oa-foot">{t(f'On the {prior_mip["total"]} prior MIPLIB cases, objective matches rose from {old_hits} to {new_hits} at scaled tolerance 10⁻⁶. Both versions proved one optimum. For example, v10 reached the published cost of 11 on pk1, but could only prove a lower bound of 0.',
          f'在已用的 {prior_mip["total"]} 道 MIPLIB 题上，按缩放误差 10⁻⁶ 统计，命中参考值的题从 {old_hits} 道增至 {new_hits} 道，但两版各只证明了 1 道最优。例如，v10 在 pk1 上达到了官方公布的成本 11，自己只能证明下界为 0。')}
          <a href="../benchmarks/reference-check.json">{t('Post-run comparison', '事后数值对照')} · JSON</a></p>
        <p class="oa-foot">{t('A feasible solution gives one end of the objective interval. A verified bound gives the other. Matching endpoints prove optimality. The earlier RSI charts below use their original experiments, including generated tests for specific algorithms.',
            '可行解给出目标值区间的一端，经核验的界给出另一端。两端相等才能证明最优。下方历轮 RSI 图表沿用当时的实验，其中包含为测试特定算法生成的题。')}</p>
      </details>
      <p class="oa-foot"><a href="{guide}">{t('Selection and reproduction', '选题与复现')} ↗</a> ·
        <a href="../benchmarks/protocol.json">{t('Frozen protocol', '预先锁定的方案')} · JSON</a> ·
        <a href="../benchmarks/summary.json">{t('Summary', '汇总')} · JSON</a> ·
        <a href="../benchmarks/results.csv" download>{t('Results by model', '逐题结果')} · CSV ↓</a></p>
    </section>
  </div>'''


def routing(lang, guide):
    """Use a separate denominator and figure for the CVRPLIB X heuristic study."""
    def t(en, zh):
        return en if lang == 'en' else zh

    study = json.loads((DATA/'cvrp/summary.json').read_text())
    methods, comparisons = study['methods'], study['comparisons']
    n = study['models']
    if (n, study['attempts'], study['wall_s'], study['repeats']) != (100, 600, 5, 2):
        raise ValueError('Review the routing benchmark design')
    labels = {
        'savings': 'Clarke–Wright + 2-opt',
        'descent': t('Cross-route search', '跨路线局部搜索'),
        'iterated': t('Iterated local search', '迭代局部搜索'),
    }
    titles = t(['Method', 'Checked', 'Median gap', 'Median time', 'Shorter / same / longer', 'Matched', 'Proven'],
               ['方法', '核验通过', '差距中位数', '耗时中位数', '更短 / 持平 / 更长', '命中参考值', '证明最优'])
    headers = ''.join(f'<th scope="col">{label}</th>' for label in titles)
    rows = []
    for key, name in labels.items():
        result = methods[key]
        if not (0 <= result['proved'] <= result['checked'] == n and 0 <= result['matches'] <= n):
            raise ValueError(f'Review the {key} routing results')
        comparison = t('Baseline', '基线')
        if key != 'savings':
            counts = [comparisons[key][field] for field in ('wins', 'ties', 'losses')]
            if sum(counts) != n:
                raise ValueError(f'Incomplete {key} routing comparison')
            comparison = ' / '.join(map(str, counts))
        values = [f"{result['checked']}/{n}", f"{result['median_gap_pct']:.2f}%", f"{result['median_ms']:.2f} ms",
                  comparison, result['matches'], result['proved']]
        cells = ''.join(f'<td data-label="{label}">{value}</td>'
                        for label, value in zip(titles[1:], values, strict=True))
        rows.append(f'<tr data-method="{key}"><th scope="row">{name}</th>{cells}</tr>')

    path = '../benchmarks/cvrp/'
    chart = path + t('coverage.svg', 'coverage.zh-CN.svg')
    lib = '<a href="https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/instances">CVRPLIB X ↗</a>'
    old, new = (methods[k]['median_gap_pct'] for k in ('savings', 'iterated'))
    start, end = (methods[k]['median_ms'] for k in ('savings', 'iterated'))
    if not (new < old and start < end):
        raise ValueError('Review the routing quality and runtime comparison')
    shorter = comparisons['iterated']['wins']
    step = study['iterated_vs_descent']
    if step['wins'] + step['ties'] != n:
        raise ValueError('Review the incremental routing results')
    proved = methods['iterated']['proved']
    return f'''<div class="progress-story oa-benchmarks">
    <section id="cvrp" aria-labelledby="cvrp-title">
      <span class="oa-index">{t('Separate experiment · Vehicle routing heuristics', '独立实验 · 车辆路径启发式算法')}</span>
      <h2 id="cvrp-title">{t('How close are our routes to the best known?', '我们的配送路线比已知最好方案长多少？')}</h2>
      <p>{t(f'We tested the full {lib} set, with 100 to 1,000 customers. Iterated local search shortened the Clarke–Wright and 2-opt baseline routes on <b>{shorter}/{n}</b> problems. The median gap to the best known distance fell from <b>{old:.2f}% to {new:.2f}%</b>. Median time rose from <b>{start:.2f} to {end:.2f} ms</b>.',
          f'我们测试了 {lib} 全部 {n} 道题，每题有 100 至 1,000 位客户。与 Clarke–Wright 加 2-opt 基线相比，迭代局部搜索在 <b>{shorter} 道题</b>上缩短了总路程。与已知最好方案的差距中位数从 <b>{old:.2f}% 降至 {new:.2f}%</b>，耗时中位数从 <b>{start:.2f} 毫秒增至 {end:.2f} 毫秒</b>。')}</p>
      <div class="oa-route-study">
        <a class="oa-size-chart" href="{chart}"><img width="900" height="470" loading="lazy" src="{chart}"
          alt="{t('Median gap to the reference and median runtime on a log scale, grouped by number of customers for three methods.',
            '按客户数比较三种方法与参考路程的差距中位数，以及耗时中位数（对数轴）。')}">{t('Open full-size chart', '打开完整图表')} ↗</a>
        <div>
          <h3>{t('What can we verify?', '这些结果能证明什么？')}</h3>
          <p class="oa-foot">{t(f'All three methods passed both checks on all {n} problems. Each customer must be served once and each vehicle must stay within capacity. We also recompute total distance.',
              f'三种方法在 {n} 道题上均通过两次核验。每个客户必须恰好服务一次，车辆不得超载。核验器还会重新计算总路程。')}</p>
          <p class="oa-foot">{t('Both extensions keep the best plan found so far. This guarantees that the baseline cost cannot get worse. A strict improvement depends on the instance.',
              '两种改进都保留迄今最好的方案，保证总路程不超过基线。能否进一步缩短，取决于具体题目。')}</p>
          <p class="oa-foot">{t(f'The best known distance is a reference. To prove optimality we need a matching, independently verified lower bound. Iterated search proved <b>{proved}/{n}</b> optima.',
              f'已知最好路程用作参考。要证明最优，还需给出与路程相等、能独立核验的下界。迭代搜索证明最优的题数为 <b>{proved}/{n}</b>。')}</p>
        </div>
      </div>
      <details>
        <summary>{t('Compare all three methods, runtimes and proofs', '展开比较三种方法的路线质量、耗时与证明')}</summary>
        <p class="oa-foot">{t(f'The table compares both extensions with the Clarke–Wright and 2-opt baseline. Compared directly with cross-route search, iterated search shortened routes on <b>{step["wins"]} problems</b> and tied on {step["ties"]}.',
            f'表中两种改进均以 Clarke–Wright 加 2-opt 为基线。在跨路线局部搜索的基础上，迭代局部搜索又缩短了 <b>{step["wins"]} 题</b>的总路程，其余 {step["ties"]} 题持平。')}</p>
        <div class="oa-scroll oa-catalog">
          <table aria-label="{t('Routing results', '车辆路径实验结果')}"><thead><tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table>
        </div>
        <p class="oa-foot">{t('The baseline merges routes using Clarke–Wright savings and shortens each with 2-opt. The second method also moves customers between routes. The third perturbs a plan and repeats local search.',
           '基线用 Clarke–Wright 节约算法合并路线，再用 2-opt 缩短每条路线。第二种方法还在路线之间调整客户分配。第三种方法扰动方案后重复局部搜索。')}</p>
        <p class="oa-foot">{t('Six hundred deterministic runs. One thread and 5 seconds per run including startup and parsing, with separate checks. We reversed the order for the second pass and scored the longer verified distance per method and problem. Gap = 100 × (distance / best known distance − 1)%. A match means equal distance to the reference. We timed no other solver.',
           '共 600 次确定性运行，单线程，每次限时 5 秒，含启动和解析，核验另计。第二遍交换运行顺序，每种方法逐题取两次核验中较长的总路程。差距 = 100 ×（总路程 / 已知最好路程 − 1）%。命中指总路程等于参考值。本次未计时对照其他求解器。')}
           <a href="{path}run.json">{t('Run environment', '运行环境')} · JSON</a> ·
           <a href="{path}checks.json.gz" download>{t('Lower bounds and checks', '下界与复验')} · JSON.gz ↓</a></p>
      </details>
      <p class="oa-foot"><a href="{guide}">{t('Method and reproduction', '方法与复现')} ↗</a> ·
        <a href="{path}instances.csv" download>{t('Instances', '题目清单')} · CSV ↓</a> ·
        <a href="{path}protocol.json">{t('Protocol', '实验方案')} · JSON</a> ·
        <a href="{path}summary.json">{t('Summary', '汇总')} · JSON</a> ·
        <a href="{path}results.csv" download>{t('Results', '结果')} · CSV ↓</a> ·
        <a href="{path}routes.jsonl.gz" download>{t('Routes', '路线')} · JSONL.gz ↓</a></p>
    </section>
  </div>'''

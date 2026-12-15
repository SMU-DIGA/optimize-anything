"""Bilingual charts for the Netlib, MIPLIB and TSPLIB rounds."""
import argparse
import csv
import json
from pathlib import Path
from xml.sax.saxutils import escape

DOCS = Path(__file__).resolve().parents[2]/'docs'
GREEN, BLUE, RUST = '#08725d', '#2962a7', '#a84f20'
DARK, MUTED, PALE = '#113a34', '#45665f', '#e6efeb'


class Chart:
    def __init__(self, title, series, note):
        self.body = []
        self.title = title
        self.desc = []
        self.rect(0, 0, 900, 532, 'white')
        self.rect(0, 0, 900, 86, DARK)
        self.text(26, 30, series, 14, '#b2e9d8', 600)
        self.text(26, 64, title, 26, 'white', 650)
        self.text(874, 60, note, 16, '#c5e9db', 500, 'end')

    def rect(self, x, y, w, h, color):
        self.body.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{h}" fill="{color}"/>')

    def text(self, x, y, value, size=16, color=DARK, weight=400, anchor='start'):
        self.body.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                         f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>')

    def table(self, headings, rows):
        self.rect(0, 286, 900, 34, PALE)
        for i, row in enumerate([headings, *rows]):
            y = 309 + 35*i
            for j, value in enumerate(row):
                self.text([25, 346, 519, 692, 869][j], y, value, 16, DARK, 600 if not i else 450,
                          'end' if j else 'start')
            if i:
                self.rect(24, y+10, 852, 1, PALE)
            self.desc.append(' / '.join(map(str, row)))

    def footer(self, a, b):
        self.text(25, 492, a, 15, MUTED)
        self.text(25, 517, b, 15, MUTED)
        self.desc.extend([a,b])

    def svg(self):
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 532" role="img" '
                'aria-labelledby="title desc" font-family="system-ui, sans-serif">\n'
                f'<title id="title">{escape(self.title)}</title><desc id="desc">'
                f'{escape(". ".join(self.desc))}</desc>\n'+'\n'.join(self.body)+'\n</svg>\n')


def netlib(path, t):
    total = json.loads((path/'summary.json').read_bytes())['total']
    chart = Chart(t('Exact LP proofs on 98 Netlib models', '98 道 Netlib 线性规划题的最优证明'),
                  t('RSI   /   ROUNDS 15 & 16', 'RSI   /   第 15、16 轮'),
                  t('2 runs per model', '每题 2 次'))
    legend = [(GREEN, t('Proved by 1 s', '1 秒内证明')), (BLUE, t('Proved later', '1 秒后证明')),
              (RUST, t('Prior archive only', '仅有历史证明')), (PALE, t('Open', '仍未证明'))]
    for i, (color, caption) in enumerate(legend):
        x = [25, 223, 415, 674][i]
        chart.rect(x, 106, 14, 14, color)
        chart.text(x+23, 119, caption, 15)
    for i, version in enumerate(('v9', 'v15', 'v16')):
        row = total[version]
        y = 141+38*i
        chart.text(25,y+17,version,17,DARK,650)
        counts = [row['under_1s'], row['fresh']-row['under_1s'], row['archived_only'], 98-row['proved']]
        x = 84
        for (color, caption), count in zip(legend, counts, strict=True):
            width = 704*count/98
            chart.rect(x,y,width,23,color)
            if count:
                chart.text(round(x+width/2),y+17,count,15,DARK if color==PALE else 'white',600,'middle')
            chart.desc.append(f'{version} {caption} {count}')
            x += width
        chart.text(871,y+17,f'{row["proved"]}/98',17,DARK,650,'end')
    chart.text(25, 274, t('v16 results by number of columns', 'v16 按变量数分组'), 18, DARK, 650)
    with (path/'results.csv').open() as stream:
        data = [r for r in csv.DictReader(stream) if r['engine']=='v16']
    rows = []
    for a,b in [(0,256), (256,1024), (1024,4096), (4096,10**9)]:
        group = [r for r in data if a < int(r['variables']) <= b]
        proved = sum(int(r['fresh']) for r in group)
        fast = sum(int(r['under_1s']) for r in group)
        rows.append([f'{a+1:,}–{b:,}' if a < 4096 else '> 4,096', len(group), fast, proved,
                     len(group)-proved])
    chart.table([t('Columns','变量数'), t('Models','题数'), t('By 1 s','1 秒内'), t('By 10 s','10 秒内'),
                 t('Open','未证明')], rows)
    chart.footer(t('The bar totals include archived proofs. Only proofs returned in both runs count toward a deadline.',
                   '条形图总数含历史证明。按时证明要求两次都在规定时间内返回，沿用的证明不计入。'),
                 t('v9 uses historical runs. All 98 models are regressions. Independent replay is excluded.',
                   'v9 使用原有计时。全部 98 题均为回归题，独立复验另计。'))
    return chart.svg()


def mip(path, t):
    summary = json.loads((path/'summary.json').read_bytes())
    versions = ('v14','v17','v18','v19')
    chart = Chart(t('Checked progress on 64 MIPLIB models','64 道 MIPLIB 题的核验结果'),
                  t('RSI   /   ROUNDS 17–19', 'RSI   /   第 17 至 19 轮'),
                  t('3 runs per model', '每题 3 次'))
    metrics = [('feasible', t('Feasible solutions', '可行解'), GREEN),
               ('within_1pct', t('Within 1% of reference','距参考最优值 ≤ 1%'), BLUE),
               ('optimal', t('Proved optimal', '已证最优'), RUST)]
    for i, (metric, name, color) in enumerate(metrics):
        x = 300*i
        chart.text(x+25,119,name,18,color,650)
        for j, stage in enumerate(versions):
            y = 133+29*j
            count = summary['total'][stage][metric]
            chart.text(x+25,y+14,stage,15)
            chart.rect(x+66,y,176,17,PALE)
            chart.rect(x+66,y,176*count/64,17,color)
            chart.text(x+273,y+14,count,16,color,650,'end')
            chart.desc.append(f'{stage} {name} {count}/64')
    chart.text(25,274,t('Median cumulative time by cohort (ms)', '各组累计耗时中位数（毫秒）'),18,DARK,650)
    names = [t('Regression','回归题'),t('Related','可能相关'),t('Held out','留出题'),t('All','全部')]
    rows = []
    for label, group in zip(names,['regression','related','held_out','all'], strict=True):
        data = summary['total'] if group=='all' else summary['by_split'][group]
        rows.append([f'{label} · {data["v14"]["n"]}', *[f'{data[v]["median_ms"]:,.1f}' for v in versions]])
    chart.table([t('Group','题组'), *versions], rows)
    chart.footer(t('All three runs must qualify. Reference distance uses v38. Equal certified endpoints prove optimality.',
                   '三次均达到要求才计数。参考值来自 MIPLIB v38。只有可核验的上下界相等才算证明最优。'),
                 t('The four stages share a 10 s limit. Times include earlier stages and exclude offline replay.',
                   '四个阶段共用 10 秒预算。各阶段耗时均从进程启动算起，独立复验另计。'))
    return chart.svg()


def tsp(path, t):
    summary = json.loads((path/'summary.json').read_bytes())
    total = summary['total']
    chart = Chart(t('Tour quality and proofs on 40 TSPLIB instances','40 道旅行商题的路线质量与最优证明'),
                  t('RSI   /   ROUNDS 20 & 21', 'RSI   /   第 20、21 轮'),
                  t('3 runs per instance', '每题 3 次'))
    versions = [('base', t('Base','基线')), ('v20','v20'), ('v21','v21')]
    for i, (key, label, color) in enumerate([
            ('matched', t('Matched optimum', '达到公开最优值'), BLUE),
            ('certified_1pct', t('Certified gap ≤ 1%', '可证明差距 ≤ 1%'), RUST),
            ('optimal', t('Proved optimal', '独立证明最优'), GREEN)]):
        x = i*300
        chart.text(x+25,121,label,18,color,650)
        for j, (v, name) in enumerate(versions):
            y = 139+33*j
            n, count = total[v]['n'], total[v][key]
            chart.text(x+25,y+15,name,15)
            chart.rect(x+73,y,165,18,PALE)
            chart.rect(x+73,y,165*count/n,18,color)
            chart.text(x+273,y+15,count,16,color,650,'end')
            chart.desc.append(f'{name} {label} {count}/{n}')
    chart.text(25,274,t('Proofs by size and cumulative median time', '按城市数统计的最优证明和累计耗时中位数'),18,DARK,650)
    rows = []
    for size, group in [*summary['by_size'].items(), (t('All','全部'),total)]:
        n = group['base']['n']
        rows.append([size.replace('-', '–'), *[f'{group[v]["optimal"]}/{n}' for v,_ in versions],
                     f'{group["v21"]["median_ms"]:,.1f}'])
    rows[:-1] = sorted(rows[:-1], key=lambda r:int(r[0].split('–')[0]))
    chart.table([t('Cities','城市数'), t('Base','基线'), 'v20', 'v21', t('v21 time (ms)','v21 耗时（毫秒）')], rows)
    chart.footer(t('All three runs must qualify. A proof requires equal verified lower and upper bounds.',
                   '三次均达标才计数。核验下界和路线成本相等时，才算独立证明最优。'),
                 t('All stages share ten seconds. Timing includes earlier stages and excludes independent replay.',
                   '三个阶段共用 10 秒，从进程启动累计计时。独立复验另计。'))
    return chart.svg()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--round', choices=['16','19','21'])
    args = parser.parse_args()
    for version, draw in [('16',netlib),('19',mip),('21',tsp)]:
        if args.round and args.round != version:
            continue
        folder = DOCS/('rsi-v'+version)
        for zh in (False, True):
            content = draw(folder, lambda en,cn: cn if zh else en)
            out = folder/('curves.zh-CN.svg' if zh else 'curves.svg')
            if args.check:
                if out.read_text() != content:
                    raise ValueError('Stale '+str(out))
            else:
                out.write_text(content)

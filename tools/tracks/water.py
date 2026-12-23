"""Water network, wastewater and pooling models of MINLPLib in the QPLIB format.

`python3 -I tools/tracks/water.py` downloads the .lp files of https://www.minlplib.org, checks
their sha256 and writes QPLIB files to artifacts/tracks/inputs/water. MINLPLib names Teles, Castro
and Matos (2012, 10.1016/j.compchemeng.2012.02.018) as a reference of the `waterund` models and
took them from the test library of ANTIGONE (`teles_etal_2009_WUN_*`).

Only models with a linear or quadratic objective and rows are listed. `REFERENCE` holds the best
known point and bound of MINLPLib in December 2026. No solver reads it.
"""
from decimal import Decimal as D
import hashlib
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT/'artifacts/tracks/inputs/water'
SITE = 'https://www.minlplib.org/lp/'
INF = '1.79769313486232E+308'
# name: (sha256 of the .lp file, best known value, best known bound)
REFERENCE = {
    'genpooling_lee1': ('edcb1a028c98d51cf7caca295cbaa13af01a3dfab2f80079384068464bb6d89d', -4640.082413, -4640.082413),
    'genpooling_lee2': ('4d755f9163967cceff4c260304106aef6e9ce643de5ffc882be1077dab8afae2', -3849.265424, -3849.265433),
    'pooling_adhya1pq': ('7ba00218612bf881507613d2b4082c9ef4c9812e638bee27c195e0fa98f087fd', -549.8030502, -549.8030645),
    'pooling_adhya1stp': ('15255c2e6fde62860bba56ba50320451b91070a0ea64c861517611f0328aaca8', -549.8030502, -549.8030631),
    'pooling_adhya1tp': ('6f94c2bbfa4c57a204f7d8865e6a90f20e1fa369f900b19f869583d7eba8c1f2', -549.8030502, -549.8030578),
    'pooling_adhya2pq': ('3aab7d325c444e263d1af9264b6326f22a8e8750d13c9d5d1edbaa72c5463d2c', -549.8030502, -549.803065),
    'pooling_adhya2stp': ('0c73f67703d46ceab8afe60af7f65646fffd8bb590cd14d1679cc908a6e54c34', -549.8030502, -549.8030538),
    'pooling_adhya2tp': ('d120af662d52bdfe9f1c1b84070cb5fd52250889bdbf041f959409f39855d290', -549.8030502, -549.8030651),
    'pooling_adhya3pq': ('112536d4711b06ce9bb4fe28a7d41ec1e48d638cccbc5f7153df6d888e2052c5', -561.0446875, -561.0446881),
    'pooling_adhya3stp': ('b0a476a6e761c1753f1653c20bd1c196624759d7801fb723403874e1948fa0b1', -561.0446875, -561.0446881),
    'pooling_adhya3tp': ('c312c08a8077b2581a92afaa3c517c8e38cdeecb3cd8ebd17252a26f9914a2f3', -561.0446875, -561.0446892),
    'pooling_adhya4pq': ('1714bf9e8b4370feb085a3ec32a4750786041e99593be57463ea6872083560c3', -877.6457399, -877.6457409),
    'pooling_adhya4stp': ('8538a6cb1697fbfcf8be410ea77cf69db7bff7480d04fe993cda70b4dca69061', -877.6457399, -877.6457403),
    'pooling_adhya4tp': ('0e39df0d4ab9d19448abec25e165abe2da97dd44db432add95f883e3ead749a9', -877.6457399, -877.6457408),
    'pooling_bental4pq': ('3dd3d6e81043704f758c33f3b82176f082cd793cd01a0ed6741e612ce247da32', -450.0, -450.0),
    'pooling_bental4stp': ('c6108a7b6be2a994dc63e84c47813311d97db616b26d10d7df9ad90101bef913', -450.0, -450.0),
    'pooling_bental4tp': ('f95c440f1e709534ad1fbd9b2846c09b400b3ff4b2b07454092aea5e87e08951', -450.0, -450.0),
    'pooling_bental5pq': ('7a575102e4f29abbda6dfac693763175b005f78f7df2f059ee091b007151bfe4', -3500.0, -3500.0),
    'pooling_bental5stp': ('f15d0b130b9348c558cdb70c6af318b2e7ba0f94c4bdb1c3c128c7692db3a03a', -3500.0, -3500.0),
    'pooling_bental5tp': ('3c3f9f2424ce344d4d5fd100a4d6e8b01e30913c7901f5e2cef2445f888c515e', -3500.0, -3500.0),
    'pooling_foulds2pq': ('6ae55068e35746e346fa5f0f640ae79184cb40b9f3f51080f2dec57c61a8a97c', -1100.0, -1100.0),
    'pooling_foulds2stp': ('369e3ca248511579ffd66ccf4029a7f73330b8fce8e7c28e9c7317398c9500c0', -1100.0, -1100.0),
    'pooling_foulds2tp': ('a0213f4ce5c4a493ade814d1d5ccc2ceb807ac24bf3055c5a5c83e2404515b1d', -1100.0, -1100.0),
    'pooling_haverly1pq': ('f33df2e70204dd153f6bcd1204a18b65d8490e5e87ddeb1bd062a0e7a8dd36b9', -400.0, -400.0),
    'pooling_haverly1stp': ('d319949a9f6605e735562b4ad5ca46d4b7c0b1c74fa10850ae58cadb16ad1538', -400.0, -400.0),
    'pooling_haverly1tp': ('d67f44ec5893dfcc51d00868a42c0a407ee23065556f1e144ec69ffc46da295f', -400.0, -400.0),
    'pooling_haverly2pq': ('05f131523488f96cf871808a5313ba077c7509e87f29dc64e14f5b429065377a', -600.0, -600.0),
    'pooling_haverly2stp': ('a3f66bad4c839ca9648ad388ab0ab3e06439400e2f3470a1570edd393f651e79', -600.0, -600.0),
    'pooling_haverly2tp': ('524e4ed863a439a09462b786e7a322572b2684686f42a67dcf89bdb09b45caa3', -600.0, -600.0000002),
    'pooling_haverly3pq': ('38db262e8bc63988647ee0dbf334196b1978ce3880b494e1eeada5ece32c4c2d', -750.0, -750.0),
    'pooling_haverly3stp': ('1bf0c61593fb9db31cb623f4b7eb2f71594736e9a61e6441dc3ec03b104cfb04', -750.0, -750.0),
    'pooling_haverly3tp': ('62804c8f72060d12addfe14b0c00d94a38f93350092e620273aefd28c10577cc', -750.0, -750.0),
    'pooling_rt2pq': ('e8286e0e4b20498c3ad3b6d213961fa33321bce23580343e7ce02bc8d55d6535', -4391.825893, -4391.82593),
    'pooling_rt2stp': ('9544b9cd2b33bdd91565bf1c637cb0904c214710fb0728bdb449801132d58ee8', -4391.825893, -4391.825897),
    'pooling_rt2tp': ('725b6a923ec568b6f5f3fb39407431b5124ca8acac6fe8218703b72d39bdd11f', -4391.825893, -4391.825898),
    'pooling_sppa0pq': ('a7b0ee51ded4fde46e8cc803feae790dafa6afbda0c0602ffc43ed89cef5cce1', -35812.33357, -36102.09785),
    'pooling_sppa0stp': ('f04150c9ac00cf3365f4e7f6ef0558f10700b6a8b9c86b6f2b6816a3778b481f', -35812.33357, -36509.54075),
    'pooling_sppa0tp': ('29b7bfcc0967f1fd84f76f4e4d927cb16b7918db67e69b0b400a44bf8794b4f3', -35812.33357, -36463.18461),
    'waste': ('be521d277c8ecb6e8bca28340db16e7b3cf242512a753dafd3909f0386d448ce', 598.9191764, 598.9191764),
    'wastewater02m1': ('22d6b38cdbfc8f879fab36780179b9bfe5c19a449c593bb3775553691bd3c680', 130.7025443, 130.7025442),
    'wastewater02m2': ('2b36c1f70cbd843347d70efba8c601d942c38fe39b0a5954c8d9989aa3fabcda', 130.7025443, 130.7025442),
    'wastewater04m1': ('e2ed6b70c80b23fec738840ae7293082e798ee3ab3809c2b7d2f261d93ed5e3b', 89.83606557, 89.83606551),
    'wastewater04m2': ('ecd4cd49c4140fba32647c15beffafeb594cc07f579110c22a407617b2085442', 89.83606557, 89.83606557),
    'wastewater05m1': ('10aae22386c064951b89c9d54b713fc4b789faedb9625c2fc4c50ef53f2493e3', 229.7008394, 229.7008392),
    'wastewater05m2': ('f76b48c3d8884aee2421327a9b43f9dc27729348cbe81c779611327534f2a44c', 229.7008394, 229.7008393),
    'wastewater11m1': ('d8c5b5d2d27d359bfdf7967aeb6476da6abb6001c9d35d7ff4397f69340d65da', 2127.115385, 2127.115382),
    'wastewater11m2': ('40cc157e778b7b6b22d28fd61b05c38bc16bab84ea91898dbbefbbe90d450a51', 2127.115385, 1492.570481),
    'wastewater12m1': ('3c1cc97709e7260b435386eeb9a3555597aacc3c8202ea6aae3f1cff67e4cf8a', 1201.038462, 1201.038279),
    'wastewater12m2': ('a61c749e13d8f77488ddda537bb2d8353da56534b81ccdc38acf4b4f7f2415d2', 1201.038462, 887.5216412),
    'wastewater13m1': ('d9becc8398b5f2390cf81451e9f7afa2e338fe24ddb4cfc5328c2e631367bc75', 1564.957983, 1564.957982),
    'wastewater13m2': ('727e29f122f9783861e44fe223b6941d7d34126ba7cc780f51c26dc9953b24a9', 1564.957983, 1192.021608),
    'wastewater14m1': ('0be10191288817f9984837a3ecd84a87ce19474dfcbfc9453d02453419fbf4f7', 513.0008681, 512.9495713),
    'wastewater14m2': ('7b287a3b03160a5ec5d9efddbbfaa4ebf4a8a58145aab3cda5bfc0d380c9c07e', 513.0008681, 403.9116969),
    'wastewater15m1': ('a5bc350a45ff2424ab596a02d2b52af345608079309a266170f34ee867acfaa0', 2446.428571, 2446.428569),
    'wastewater15m2': ('8e23b8b958d9440e1a15779ceafc82301e0f329f706671afa8ae6b2a35a77770', 2446.428571, 2446.428569),
    'waterund01': ('385b4d4c87fb278459563fc22cddedffb8cf373179b6a1e8f52c10ee69a045f4', 86.83333333, 86.78902985),
    'waterund08': ('ffbd233708b6b79f13125387c519bb59e1605ccf5667a9fb49c7ed4688e52ac7', 164.4897747, 164.4897737),
    'waterund11': ('22d99be24ed4f9f888ee3ff187acfafc6f9dd0f6ff7ce61b5cc1c5404bccc9d2', 104.8861471, 104.8860706),
    'waterund14': ('4e6d2d55eb010833d09c1bd51c5946a72ca9fd6ab0ca0bb868f2c4c7aa5ddaf6', 329.5698382, 329.4744403),
    'waterund17': ('7d64bf2c738577b84477d78b751114d06ca78c61d7febc5c84f5d5ab6a6e7d28', 157.0944444, 155.5355289),
    'waterund18': ('9e9abe53efb1669457597714ce010d68df21648d1f66a63e15d231cdf3d41631', 238.7333333, 237.143172),
    'waterund22': ('22b5cb871296382b6f5793582982b2419c1f740986ae63f6a0e88acc7b1696ba', 323.5051042, 323.4213724),
    'waterund25': ('8c0aa801e860b4146ea172b44197ce74afd0d415c0857dc34b8899ad8519d8ac', 410.6353929, 395.1435286),
    'waterund27': ('7e5b0a8fa4115b5e89fc55a4158ac06d6cb36f2e4410deb83f9b4915ca185782', 556.6751626, 513.7306959),
    'waterund28': ('c1b111f6c300c5b4bdde1602776250f251a7211281bda1936a47e8d99b9fbfe7', 1812.170327, 1719.48867),
    'waterund32': ('de1ef54a44fff02f175740f04a4ca0606a71084c93a42f66f65d283c0f75c729', 638.7167531, 330.2692926),
    'waterund36': ('fc294467be5fa187f88282eeb64fc9bd69f542c780858d6c77d842acb1cce037', 662.8070384, 607.7760507),
}
TOKEN = re.compile(r'\s*(<=|>=|=<|=>|[<>=\[\]+*^:-]|/\s*2|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|[A-Za-z_!"#$%&(),;?@\'`{}~][\w.!"#$%&(),;?@\'`{}~]*)')
SECTIONS = {'minimize': 'min', 'maximize': 'max', 'minimise': 'min', 'maximise': 'max', 'min': 'min', 'max': 'max', 'subject to': 'rows', 'st': 'rows',
            's.t.': 'rows', 'bounds': 'bounds', 'binary': 'binary', 'binaries': 'binary', 'general': 'general', 'generals': 'general', 'end': 'end'}


def tokens(text):
    out, at = [], 0
    text = text.rstrip()
    while at < len(text):
        found = TOKEN.match(text, at)
        if not found:
            raise ValueError(f'Cannot read {text[at:at + 40]!r}')
        out.append(found[1])
        at = found.end()
    return out


def expression(words):
    """Linear terms, products and constant of `3 x + [ 2 x * y + z ^2 ]`, with `/2` after the bracket applied."""
    linear, quad, constant = {}, {}, D(0)
    inside, part = False, {}
    sign, factor = 1, D(1)
    k = 0
    while k < len(words):
        w = words[k]
        k += 1
        if w in '+-':
            sign = sign if w == '+' else -sign
            continue
        if w == '[':
            inside, part, outer = True, {}, sign
            sign = 1
            continue
        if w == ']':
            half = k < len(words) and words[k][0] == '/'
            k += half
            for key, v in part.items():
                quad[key] = quad.get(key, D(0)) + outer*v/(2 if half else 1)
            inside, sign = False, 1
            continue
        if w[0].isdigit() or w[0] == '.':
            factor *= D(w)
            if k == len(words) or words[k] in ('+', '-', ']'):
                constant += sign*factor
                sign, factor = 1, D(1)
            continue
        if inside:
            if words[k] == '^':
                if words[k + 1] != '2':
                    raise ValueError('Not quadratic')
                key, k = (w, w), k + 2
            else:
                key, k = tuple(sorted((w, words[k + 1]))), k + 2
            part[key] = part.get(key, D(0)) + sign*factor
        else:
            linear[w] = linear.get(w, D(0)) + sign*factor
        sign, factor = 1, D(1)
    return linear, quad, constant


def parse(text):
    parts, name = {}, None
    sense = 'min'
    for line in text.splitlines():
        line = line.split('\\')[0]
        key = SECTIONS.get(' '.join(line.lower().split()))
        if key:
            name = 'cost' if key in ('min', 'max') else key
            sense = key if name == 'cost' else sense
            parts.setdefault(name, [])
        elif line.strip():
            parts[name].append(line)
    words = tokens(' '.join(parts['cost']))
    cost = expression(words[words.index(':') + 1:] if ':' in words else words)
    rows = []
    words = tokens(' '.join(parts['rows']))
    starts = [i - 1 for i, w in enumerate(words) if w == ':'] + [len(words)]
    for a, b in zip(starts, starts[1:]):
        body = words[a + 2:b]
        at = [i for i, w in enumerate(body) if w[0] in '<>=']
        if len(at) != 1:
            raise ValueError('Ranges are not supported')
        linear, quad, constant = expression(body[:at[0]])
        side = expression(body[at[0] + 1:])[2] - constant
        rows.append((linear, quad, None if body[at[0]][0] == '<' else side, None if body[at[0]][0] == '>' else side))
    kinds = {v: 0 for v in ' '.join(parts.get('general', [])).split()} | {v: 1 for v in ' '.join(parts.get('binary', [])).split()}
    names = dict.fromkeys(v for linear, quad, *_ in [cost, *rows] for v in [*linear, *(x for key in quad for x in key)])
    box = {v: [D(0), D(1) if kinds.get(v) == 1 else None] for v in names}
    value = lambda t: None if t.strip('+-').lower().startswith('inf') else D(t)
    for line in parts.get('bounds', []):
        t = line.replace('<=', ' < ').replace('>=', ' > ').replace('=', ' = ').split()
        t = [w for w in t if w != '+']
        while '-' in t:
            i = t.index('-')
            t[i:i + 2] = ['-' + t[i + 1]]
        if len(t) == 2 and t[1].lower() == 'free':
            box[t[0]] = [None, None]
        elif len(t) == 5 and t[1] == t[3] == '<':
            box[t[2]] = [value(t[0]), value(t[4])]
        elif len(t) == 3:
            low = t[1] in '>='
            high = t[1] in '<='
            if low:
                box[t[0]][0] = value(t[2])
            if high:
                box[t[0]][1] = value(t[2])
        else:
            raise ValueError(f'Cannot read the bound {line!r}')
    return sense, cost, rows, names, box, kinds


def section(values, default):
    known = [f'{i + 1} {v}' for i, v in enumerate(values) if v != default]
    return [default, len(known), *known]


def convert(name, text):
    """QPLIB bytes. An entry `i j v` stands for v/2*x_i*x_j."""
    sense, (c, quad, constant), rows, names, box, kinds = parse(text)
    at = {v: i for i, v in enumerate(names)}
    entry = lambda key, v: f'{max(at[x] for x in key) + 1} {min(at[x] for x in key) + 1} {2*v}'
    whole = [int(v in kinds) + int(kinds.get(v) == 1) for v in names]
    code = ('Q' if quad else 'L') + ('M' if any(whole) else 'C') + 'Q'
    out = [name, code, 'minimize' if sense == 'min' else 'maximize', len(names), len(rows)]
    if quad:
        out += [len(quad), *(entry(k, v) for k, v in quad.items())]
    out += section([c.get(v, D(0)) for v in names], D(0)) + [constant]
    terms = [f'{r + 1} {entry(k, v)}' for r, row in enumerate(rows) for k, v in row[1].items()]
    out += [len(terms), *terms]
    terms = [f'{r + 1} {at[v] + 1} {a}' for r, row in enumerate(rows) for v, a in row[0].items() if a]
    out += [len(terms), *terms, INF]
    side = lambda v, end: end if v is None else v
    out += section([side(r[2], '-' + INF) for r in rows], '-' + INF) + section([side(r[3], INF) for r in rows], INF)
    out += section([side(box[v][0], '-' + INF) for v in names], D(0)) + section([side(box[v][1], INF) for v in names], INF)
    if any(whole):
        out += section(whole, 0)
    out += [0, 0, 0, 0, 0, 0, 0, 0]
    return '\n'.join(map(str, out)).encode() + b'\n'


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, (digest, *_) in REFERENCE.items():
        with urlopen(Request(SITE + name + '.lp', headers={'User-Agent': 'python'}), timeout=60) as answer:
            data = answer.read(50_000_000)
        if hashlib.sha256(data).hexdigest() != digest:
            sys.exit(f'{name}: the file changed since its digest was recorded')
        (OUTPUT/f'{name}.qplib').write_bytes(convert(name, data.decode('ascii')))
        print(name)


if __name__ == '__main__':
    main()

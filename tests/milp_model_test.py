"""Offline tests for the sparse MILP reader. No optimization or reference solutions."""
import csv
from fractions import Fraction as F
import gzip
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.rsi.milp.model import parse
from tools.rsi.milp import crosscheck


HAVE_HIGHS = all(find_spec(module) for module in ('highspy', 'numpy'))
BASE = b"""NAME sample
ROWS
 N cost
 L row
COLUMNS
    x cost 1 row 2
RHS
    rhs row 3
BOUNDS
 UP box x 5
ENDATA
"""


class MpsReader(unittest.TestCase):
    def test_sparse_original_order_ranges_and_offset(self):
        p = parse(b"""* Example with a nonbinding row and an objective constant
NAME sample
OBJSENSE
 MIN
ROWS
 G z
 N cost
 N unused
 E e
 L row
 E f
 E missing
COLUMNS
    y cost -.02 z 7.5d-1
    y e +1. row -1.25E+02
    y f 0 unused 100.1
    x e .04 row -2
    empty z 0
RHS
    rhs z -3.25 cost -1.5
    rhs e 1 row 3
RANGES
    interval z -2 row -1
    interval e -.5 f 2.25
ENDATA
""".replace(b'\n', b'\r\n'))
        self.assertEqual(p['names'], ['y', 'x', 'empty'])
        self.assertEqual(p['integer'], [False]*3)
        self.assertEqual(p['lower'], [F(0)]*3)
        self.assertEqual(p['upper'], [None]*3)
        self.assertEqual(p['cost'], [F(-1, 50), F(0), F(0)])
        self.assertEqual(p['offset'], F(3, 2))
        self.assertEqual(p['rows'], [
            (F(-13, 4), {0:F(3, 4)}, F(-5, 4)),
            (F(1, 2), {0:F(1), 1:F(1, 25)}, F(1)),
            (F(2), {0:F(-125), 1:F(-2)}, F(3)),
            (F(0), {}, F(9, 4)),
            (F(0), {}, F(0)),
        ])
        for value in [*p['cost'], p['offset'], *p['lower']]:
            self.assertIs(type(value), F)
        for low, row, high in p['rows']:
            for value in (low, high, *row.values()):
                self.assertIs(type(value), F)

    def test_bounds_and_integer_markers(self):
        p = parse(b"""NAME boxes
ROWS
 N cost
 L l
 G g
COLUMNS
    m1 'MARKER' 'INTORG'
    a cost -1
    b cost -1
    c cost -1
    m2 'MARKER' 'INTEND'
    d cost 1
    e l 2
    f g 1
    h g 2
    i l 3
    j l -1
    m3 'MARKER' 'INTORG'
    k l 1
    m4 'MARKER' 'INTEND'
BOUNDS
 LI box b 0
 LO box c -3
 BV box d
 UI box e 4
 LI box f -2
 FX box h -3.5
 MI box i
 UP box i -1
 FR box j
 PL box k
ENDATA
""")
        self.assertEqual(p['names'], list('abcdefhijk'))
        self.assertEqual(p['integer'], [True]*6+[False]*3+[True])
        self.assertEqual(p['lower'], [0, 0, -3, 0, 0, -2, F(-7,2), None, None, 0])
        self.assertEqual(p['upper'], [1, None, None, 1, 4, None, F(-7,2), -1, None, None])
        self.assertEqual(p['rows'][0][::2], (None, 0))
        self.assertEqual(p['rows'][1][::2], (0, None))

    def test_explicit_objective_and_unnamed_vectors(self):
        p = parse(b"""NAME
OBJSENSE MIN
OBJNAME
 other
ROWS
 N first
 N other
 L limit
COLUMNS
    X first 2 other 1E-5
    X limit 1
RHS
    limit 7 other 3
RANGES
    limit 1
BOUNDS
 LO X -2
 UP X 3
ENDATA
""")
        self.assertEqual(p['cost'], [F(1,100000)])
        self.assertEqual(p['offset'], F(-3))
        self.assertEqual(p['rows'], [(F(6), {0:F(1)}, F(7))])
        self.assertEqual((p['lower'], p['upper']), ([-2], [3]))

    def test_ambiguous_or_unsupported_input(self):
        for old, new in [
            ('ROWS', 'OBJSENSE MAX\nROWS'), ('ROWS','OBJNAME row\nROWS'),
            ('ROWS', 'RHS\nROWS'), ('N cost','G cost'), ('L row','L row\n E row'),
            ('L row','Q row'), ('row 2','absent 2'), ('cost 1 row 2','cost 0 cost 1'),
            ('row 2','row 2\n    y cost 3\n    x cost 2'),
            ('row 2',"row 2\n    m 'MARKER' 'INTORG'"),
            ('row 2',"row 2\n    m 'MARKER' 'INTEND'"),
            ('row 2',"row 2\n    m 'MARKER' 'INTORG'\n    m 'MARKER' 'INTORG'"),
            ('row 2','row 2 trailing'), ('row 3','row 3 row 2'),
            ('row 3','row 3\n    other cost 2'), ('row 3','unknown 3'),
            ('BOUNDS','RANGES\n    r cost 5\nBOUNDS'),
            ('BOUNDS','RANGES\n    r row 1\n    s row 1\nBOUNDS'),
            ('UP box x 5','UP box y 3'), ('UP box x 5','SC box x 5'),
            ('UP box x 5','UP box x 5\n LO other x 2'),
            ('UP box x 5','UP box x 5\n LO box x 6'),
            ('UP box x 5','BV box x\n UP box x 3'),
            ('UP box x 5','FR box x\n MI box x'),
            ('ENDATA','QUADOBJ\n    x x 1\nENDATA'),
            ('ENDATA',''), ('ENDATA','ENDATA\n L row'),
        ]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                parse(BASE.replace(old.encode(), new.encode()))

    def test_invalid_number(self):
        for bad in ('1/3', 'NaN', 'inf', '1_2', '1e-99999999', '0x10', '.', '+', '9'*81):
            with self.subTest(token=bad), self.assertRaises(ValueError):
                parse(BASE.replace(b'cost 1', b'cost '+bad.encode()))

    def test_sparse_diagonal(self):
        n = 3000
        model = ('NAME\nROWS\n N obj\n'+''.join(f' E r{i}\n' for i in range(n))+
                 'COLUMNS\n'+''.join(f'    x{i} r{i} 1\n' for i in range(n))+'ENDATA\n')
        p = parse(model.encode())
        self.assertEqual(len(p['rows']), n)
        self.assertEqual(sum(len(row) for _,row,_ in p['rows']), n)
        self.assertEqual(p['rows'][-1][1], {n-1:F(1)})

    @unittest.skipUnless(HAVE_HIGHS, 'Independent MPS reader is optional')
    def test_independent_reader_rejects_disagreement(self):
        crosscheck.check_model(BASE)
        crosscheck.check_model(BASE.replace(b'UP box x 5', b'BV box x'))
        for key, bad in [
            ('names', []), ('names', ['y']), ('integer', [True]),
            ('cost', [1 + F(1, 10**12)]), ('offset', F(1, 10**20)),
            ('lower', [None]), ('upper', [None]), ('rows', []),
            ('rows', [(None, {}, F(3))]), ('rows', [(None, {0: F(2)}, F(4))]),
            ('rows', [(None, {0: 2 + F(1, 10**12)}, F(3))]),
        ]:
            altered = parse(BASE)
            altered[key] = bad
            with self.subTest(key=key, bad=bad), patch.object(crosscheck, 'parse', return_value=altered):
                with self.assertRaises(ValueError):
                    crosscheck.check_model(BASE)

    def test_cached_development_models(self):
        # The only model inputs allowed during development. Expected dimensions
        # and matrix nonzero counts were cross-checked with a separate reader.
        expected = {'assign1-5-8':(156,161,3720), 'enlight_hard':(200,100,560),
                    'gen-ip002':(41,24,922), 'gen-ip054':(30,27,532), 'mad':(220,51,2808),
                    'markshare2':(74,7,434), 'markshare_4_0':(34,4,123), 'mas74':(151,13,1706),
                    'mas76':(151,12,1640), 'neos-3754480-nidda':(253,402,1488),
                    'neos5':(63,63,2016), 'neos859080':(160,164,1280), 'pk1':(86,45,915)}
        with (ROOT/'docs/benchmarks/mip-diagnostics.csv').open(newline='') as stream:
            files = {r['name']:r['sha256'] for r in csv.DictReader(stream)}
        self.assertEqual(set(files),set(expected))
        cache = ROOT/'artifacts/benchmarks/mip'
        if not all((cache/(name+'.mps.gz')).exists() for name in expected):
            self.skipTest('Local development cache is optional')
        for name, shape in expected.items():
            with self.subTest(name=name):
                with gzip.open(cache/(name+'.mps.gz')) as f:
                    raw = f.read()
                self.assertEqual(sha256(raw).hexdigest(), files[name])
                if HAVE_HIGHS:
                    crosscheck.check_model(raw)
                p = parse(raw)
                self.assertEqual((len(p['names']), len(p['rows']),
                                  sum(len(row) for _,row,_ in p['rows'])), shape)


if __name__ == '__main__':
    unittest.main()

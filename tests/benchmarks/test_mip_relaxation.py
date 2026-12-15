"""A fractional LP certificate can prove a bound without an integer point."""
from fractions import Fraction as F
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import mip_relaxation as root


class RootCertificate(unittest.TestCase):
    # min -x-y, 2x <= 1, y <= 2, with both columns integer before relaxation
    model = dict(names=['x','y'], integer=[True,True], upper=[None,F(2)],
                 cost=[F(-1),F(-1)], rows=[('L',[F(2),F(0)],F(1))])
    proof = dict(point=dict(x='1/2',y='2'), dual={'0':'-1/2','u1':'-1'}, objective='-5/2')

    def test_relaxation_only(self):
        self.assertEqual(root.verify(self.model, self.proof), 1)
        # Lower-bound and equality row directions must also work.
        for kind in ('G','E'):
            model = dict(self.model, rows=[(kind,[F(-2),F(0)],F(-1))])
            self.assertEqual(root.verify(model, dict(self.proof,dual={'0':'1/2','u1':'-1'})), 1)

    def test_reject_edits(self):
        for change in [dict(objective='-2'),dict(point=dict(x='1',y='2')),
                       dict(point=dict(x='1/2',y='3')),dict(point=dict(x='0',y='2')),
                       dict(dual={'0':'-1/2'}),dict(dual={'0':'1/2','u1':'-1'}),
                       dict(dual={'0':'-1/2','u1':'1'}),dict(dual={'0':'0','u1':'-1'})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                root.verify(self.model, dict(self.proof,**change))

    def test_diagnostics_separate_from_timed_results(self):
        data = root.ARCHIVE.read_bytes()
        self.assertEqual(root.digest(data), root.PIN)
        self.assertEqual(root.summarize(data), root.TABLE.read_bytes())
        items = [root.decode(line) for line in data.splitlines()]
        self.assertEqual([r['fractional'] for r in items if 'proof' in r], [114,29,12,11,80])
        self.assertEqual([r['status'] for r in items if 'proof' not in r],
                         ['reader_rejected','no_root_certificate'])
        with self.assertRaises(ValueError):
            root.summarize(data.replace(b'mas74',b'mas76'))


if __name__ == '__main__':
    unittest.main()

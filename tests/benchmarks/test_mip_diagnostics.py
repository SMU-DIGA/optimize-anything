"""Offline checks for the distinction between initial and final MIP imports."""
from collections import Counter
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import mip_diagnostics as diag


class MipDiagnostics(unittest.TestCase):
    def test_published_reader_counts_and_worker_outcomes(self):
        with patch.object(diag, 'payload', side_effect=AssertionError('cache accessed')):
            rows = list(diag.rows())
        self.assertEqual(diag.encode_table(rows), diag.TABLE.read_bytes())
        fresh = [r for r in rows if r['split'] == 'fresh']
        self.assertEqual(Counter(r['oa_rejection'] for r in fresh),
                         {'dimensions': 4, 'number_format': 2, 'record': 1})
        self.assertEqual([r['name'] for r in rows if r['v7_reader'] != 'accepted'], ['mad'])
        self.assertTrue(all(r['final_status'] == 'import_error' and not r['checked']
                            for r in fresh))
        self.assertEqual({r['name'] for r in rows if r['oa_rejection'] and r['checked']},
                         {'pk1', 'markshare2'})
        self.assertEqual(sum(r['checked'] for r in rows), 6)

    def test_distinct_syntax_limits(self):
        model = (b'NAME A\nROWS\n N OBJ\n L R\nCOLUMNS\n X OBJ 1E-5 R 1\n'
                 b'RHS\n B R 1\nBOUNDS\n UI U X 1\nENDATA\n')
        spec = dict(name='test', variables=1, constraints=1)
        with patch('benchmark_mps._repair_positive_cost', side_effect=AssertionError('search')):
            detail, reader = diag.readers(model, spec, 'import_error')
            self.assertEqual((diag.objection(detail), reader), ('number_format', 'accepted'))
            extra = model.replace(b' L R', b' N FREE\n L R')
            detail, reader = diag.readers(extra, spec, 'import_error')
            self.assertEqual((diag.objection(detail), reader), ('record', 'multiple_N_rows'))
        with self.assertRaisesRegex(ValueError, 'dimensions changed'):
            diag.readers(model, dict(spec, variables=2), 'import_error')
        with self.assertRaisesRegex(ValueError, 'Expected oa rejection'):
            diag.readers(model.replace(b'1E-5', b'1'), spec, 'import_error')
        with self.assertRaisesRegex(ValueError, 'Unexpected oa rejection'):
            diag.objection('some other error')


if __name__ == '__main__':
    unittest.main()

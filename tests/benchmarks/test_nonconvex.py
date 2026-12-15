"""Offline population, membership and source-integrity checks for QPLIB."""
from collections import Counter
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import nonconvex as qp


class NonconvexCatalog(unittest.TestCase):
    def test_complete_continuous_nonconvex_subgroup(self):
        rows = qp.catalog()
        self.assertEqual(len(rows), 102)
        self.assertEqual(Counter(r['probtype'] for r in rows),
                         dict(LCQ=52, QCQ=30, DCQ=7, QCL=6, CCQ=4, QCC=2, QCD=1))
        self.assertEqual(Counter(r['sense'] for r in rows), dict(minimize=99, maximize=3))
        self.assertEqual(sum(int(r['quadratic_constraints']) > 0 for r in rows), 96)
        sizes = [int(r['variables']) for r in rows]
        self.assertEqual((min(sizes), max(sizes)), (17, 200008))
        self.assertEqual(max(int(r['constraints']) for r in rows), 140000)
        self.assertTrue(all(r['prior'] == '0' for r in rows))

    def test_missing_row_or_listing_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'partial.csv'
            path.write_bytes(qp.CATALOG.read_bytes().split(b'\n', 2)[-1])
            with self.assertRaisesRegex(ValueError, 'manifest'):
                qp.catalog(path)
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            qp.population(b'<TBODY></TBODY>')

    def test_header_and_payload(self):
        row = qp.catalog()[0]
        header = b'QPLIB_0018\nQCL\nminimize\n50 # variables\n1 # rows\n'
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'example.qplib'
            path.write_bytes(header)
            self.assertEqual(qp.inspect(path, row), ('minimize', qp.sha256(header).hexdigest()))
            for token, wrong in ((b'0018', b'0031'), (b'QCL', b'QBL'), (b'50', b'51'),
                                 (b'minimize', b'solve')):
                path.write_bytes(header.replace(token, wrong))
                with self.assertRaisesRegex(ValueError, 'header'):
                    qp.inspect(path, row)
            path.write_bytes(header+b'changed data')
            self.assertNotEqual(qp.inspect(path, row)[1], qp.sha256(header).hexdigest())

    def test_fetch_checks_before_install_and_never_trusts_a_cached_copy(self):
        # A synthetic header-only file exercises transport and hash validation.
        data = b'QPLIB_0018\nQCL\nminimize\n50\n1\n'
        model = dict(qp.catalog()[0], sha256=qp.sha256(data).hexdigest())
        with TemporaryDirectory() as tmp, patch.object(qp, 'catalog', return_value=[model]), \
                patch.object(qp, 'population', return_value=[model]), \
                patch.object(qp.urllib.request, 'urlopen') as get:
            cache = Path(tmp)
            (cache/'instances.html').write_bytes(b'fixture')
            path = cache/'QPLIB_0018.qplib'
            bad, good = BytesIO(data+b'changed'), BytesIO(data)
            bad.geturl = good.geturl = lambda: model['source']
            get.side_effect = [bad, good]
            with self.assertRaisesRegex(ValueError, 'Changed model'):
                qp.originals(cache, True)
            self.assertFalse(path.exists())
            self.assertEqual(qp.originals(cache, True), {model['name']: path})
            self.assertEqual(path.read_bytes(), data)
            path.write_bytes(data+b'changed')
            with self.assertRaisesRegex(ValueError, 'Changed model'):
                qp.originals(cache)
            self.assertEqual(get.call_count, 2)


if __name__ == '__main__':
    unittest.main()

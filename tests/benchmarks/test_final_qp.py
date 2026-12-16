"""Check the full inventories and failure modes without external data or solvers."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import final_qp as qp


class FinalQuadratics(TestCase):
    def test_all_models_and_senses(self):
        rows = qp.catalog()
        self.assertEqual(len(rows), 591)
        self.assertEqual(len(set(r['sha256'] for r in rows)), 591)
        self.assertEqual(sum(int(r['bytes']) for r in rows), 1_200_166_629)
        self.assertEqual(Counter(r['reference_kind'] for r in rows),
                         dict(numerical=138, feasible=447, unknown=6))
        mm = {r['name']:r for r in rows if r['suite'] == qp.MAROS}
        self.assertEqual(set(mm), {r['name'] for r in qp.convex.catalog()})
        self.assertTrue(all(r['format']=='qps' and r['sense']=='min' for r in mm.values()))
        self.assertEqual(mm['HS268']['reference'], mm['S268']['reference'])
        self.assertNotEqual(mm['HS268']['sha256'], mm['S268']['sha256'])
        self.assertEqual(mm['CVXQP1_S']['reference_kind'], 'numerical')
        qplib = [r for r in rows if r['suite']=='qplib']
        self.assertEqual(Counter(r['family'] for r in qplib),
                         dict(qp=25, qcqp=109, miqp=144, miqcqp=175))
        self.assertEqual(Counter(r['sense'] for r in qplib), dict(min=398, max=55))
        self.assertEqual({r['name'] for r in qplib if r['reference']==''},
                         {'QPLIB_'+n for n in ('0685','0686','0687','0688','3502','3661')})
        self.assertTrue(all(r['reference_kind']=='unknown' if not r['reference']
                            else qp.decimal(r['reference']) == r['reference'] for r in rows))

    def test_changed_inventory_or_reference(self):
        raw = qp.INDEX.read_bytes()
        with TemporaryDirectory() as temp:
            path = Path(temp)/'qp.csv'
            for altered in (raw.rsplit(b'\n',2)[0]+b'\n',raw.replace(b'feasible',b'optimal',1),
                            raw.replace(b'unknown,,',b'optimal,0,',1)):
                path.write_bytes(altered)
                with self.assertRaisesRegex(ValueError, 'manifest'):
                    qp.catalog(path)

    def test_omitted_constraint_count(self):
        for code, expected in [('CCB','qp'),('QBN','miqp')]:
            raw = f'M\n{code}\nmaximize\n100 # number of variables\n200 # objective terms\n'.encode()
            self.assertEqual(qp.qplib_header(raw,'M',(code,'100','0')), (expected,'max'))
            with self.assertRaises(ValueError):
                qp.qplib_header(raw,'M',(code,'100','200'))
        raw = b'M\nLMQ\nminimize\n2\n5\n'
        self.assertEqual(qp.qplib_header(raw,'M',('LMQ','2','5')), ('miqcqp','min'))
        with self.assertRaises(ValueError):
            qp.qplib_header(raw, 'M', ('LMQ','2','6'))

    def test_cache_changes_and_missing_files_rejected(self):
        def record(suite,name,raw):
            return dict(suite=suite, name=name, bytes=str(len(raw)), sha256=sha256(raw).hexdigest())
        mm, data = b'NAME TEST\n', b'QPLIB_0001\n'
        rows = [record(qp.MAROS,'TEST',mm), record('qplib','QPLIB_0001',data)]
        with TemporaryDirectory() as temp, patch.object(qp,'catalog',return_value=rows):
            cache = Path(temp)
            archive = cache/'maros.zip'
            key = qp.PREFIX+'TEST.SIF'
            with ZipFile(archive,'w') as z:
                z.writestr(key,mm)
            with self.assertRaisesRegex(ValueError,'Unknown quadratic suite'):
                list(qp.iter_models(cache=cache,suites=['custom']))
            self.assertEqual(list(qp.iter_models(cache=cache,suites=[qp.MAROS])),[(rows[0],mm)])
            with self.assertRaises(FileNotFoundError):
                list(qp.iter_models(cache=cache))
            path = qp.qplib_path('QPLIB_0001',cache)
            path.parent.mkdir()
            path.write_bytes(data)
            self.assertEqual(list(qp.iter_models(cache=cache)),list(zip(rows,[mm,data])))
            with patch.object(qp,'maros_files',side_effect=AssertionError):
                self.assertEqual(list(qp.iter_models(cache=cache,suites=['qplib'])),[(rows[1],data)])
            path.write_bytes(data.replace(b'1',b'0'))
            with self.assertRaisesRegex(ValueError,'quadratic input'):
                list(qp.iter_models(cache=cache))
            with ZipFile(archive,'w') as z:
                z.writestr(key,mm.replace(b'T',b'Z'))
            with self.assertRaisesRegex(ValueError,'quadratic input'):
                list(qp.iter_models(cache=cache))
            with ZipFile(archive,'w') as z:
                z.writestr(key,mm)
                z.writestr('../EXTRA.SIF',mm)
            with self.assertRaisesRegex(ValueError,'SIF roster'):
                list(qp.iter_models(cache=cache))


if __name__ == '__main__':
    main()

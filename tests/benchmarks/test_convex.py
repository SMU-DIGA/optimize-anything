"""The public convex catalog and its leakage checks must work offline."""
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import convex


def archive(payloads):
    out = io.BytesIO()
    with ZipFile(out, 'w') as z:
        z.writestr('../ignored.txt', 'unrelated')
        for name, raw in payloads.items():
            z.writestr(convex.PREFIX + name + '.mat', raw)
    return out.getvalue()


class ConvexCatalog(unittest.TestCase):
    def test_history_and_aliases(self):
        rows = convex.catalog()
        cases = {r['name']: r for r in rows}
        self.assertEqual(len(cases), 138)
        self.assertEqual(len({r['sha256'] for r in rows}), 138)
        self.assertEqual(len({r['model_sha256'] for r in rows}), 137)
        self.assertEqual([(r['name'], r['alias']) for r in rows if r['alias']], [('S268', 'HS268')])
        self.assertEqual(cases['S268']['model_sha256'], cases['HS268']['model_sha256'])
        self.assertEqual({r['name'] for r in rows if r['prior'] == '1'},
                         set(convex.prior_files()) | {'S268'})
        self.assertEqual(sum(r['prior'] == '0' for r in rows), 126)
        for row in rows:
            self.assertEqual(row['source'], convex.SOURCE + row['name'] + '.mat')
            self.assertEqual(int(row['mat_rows']), int(row['variables']) + int(row['constraints']))
        self.assertEqual(cases['BOYD2']['variables'], '93263')
        self.assertEqual(cases['BOYD2']['constraints'], '186531')

    def test_new_dimensions(self):
        cases = {r['name']: r for r in convex.catalog() if r['prior'] == '0'}
        self.assertEqual(sum(convex.eligibility(r) == 'unsupported_variables' for r in cases.values()), 123)
        self.assertEqual({name: int(r['constraints']) for name, r in cases.items()
                          if convex.eligibility(r) == 'unsupported_rows'},
                         {'DUALC2': 229, 'DUALC5': 278, 'DUALC8': 503})
        self.assertFalse(any(convex.eligibility(r) == 'within_dimensions' for r in cases.values()))
        self.assertEqual(convex.eligibility(dict(variables='8', constraints='64')), 'within_dimensions')

    def test_mutation(self):
        with TemporaryDirectory() as tmp:
            changed = Path(tmp)/'mutated.csv'
            changed.write_bytes(convex.INDEX.read_bytes().replace(b',S268,', b',NEW,'))
            with self.assertRaises(ValueError):
                convex.catalog(changed)
        for name in ('../outside', 'invalid/name'):
            with self.assertRaises(ValueError):
                convex.members(archive({name:b'test'}))

    def test_download_and_corrupt_cache(self):
        files = {f'P{i}':bytes(128) + str(i).encode() for i in range(138)}
        rows = [dict(name=k, sha256=convex.digest(v), model_sha256=convex.digest(v[128:]))
                for k, v in files.items()]
        with TemporaryDirectory() as tmp, patch.object(convex, 'catalog', return_value=rows):
            cache = Path(tmp)/'local'
            with self.assertRaises(FileNotFoundError):
                convex.originals(cache)
            bad = dict(files, P137=b'corrupt')
            with patch.object(convex, 'urlopen', return_value=io.BytesIO(archive(bad))):
                with self.assertRaises(ValueError):
                    convex.originals(cache, fetch=True)
                self.assertFalse(cache.exists())
            with patch.object(convex, 'urlopen', return_value=io.BytesIO(archive(files))) as get:
                paths = convex.originals(cache, fetch=True)
                self.assertEqual(len(paths), 138)
                self.assertEqual(len(list(cache.iterdir())), 138)
                self.assertEqual(convex.originals(cache, fetch=True), paths)
                get.assert_called_once()
            paths['P1'].write_bytes(files['P2'])
            with self.assertRaises(ValueError):
                convex.originals(cache)


if __name__ == '__main__':
    unittest.main()

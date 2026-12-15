"""Offline MIPLIB census, split and cache safety checks."""
from decimal import Decimal
import gzip
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/benchmarks'))
import mip


class MipCatalog(unittest.TestCase):
    def test_official_roster_and_history(self):
        with patch.object(mip, 'urlopen', side_effect=AssertionError('offline')):
            cases = mip.catalog()
        previous = {r['name'] for r in cases if r['prior'] == '1'}
        self.assertEqual(previous, {'gen-ip002', 'gen-ip054', 'markshare2', 'markshare_4_0',
                                    'neos5', 'pk1'})
        self.assertEqual([r['name'] for r in cases], sorted({r['name'] for r in cases}))
        self.assertEqual(len({r['sha256'] for r in cases}), 240)
        small = {r['name'] for r in cases if int(r['variables']) <= 256
                 and int(r['constraints']) <= 512}
        self.assertEqual(small - previous, {'assign1-5-8', 'enlight_hard', 'mad', 'mas74',
                                            'mas76', 'neos-3754480-nidda', 'neos859080'})
        self.assertIn('CMS750_4', {r['name'] for r in cases})
        for r in cases:
            self.assertEqual(r['source'], mip.HOST + 'downloads/benchmark.zip#' + r['name'] + '.mps.gz')

    def test_manifest_and_dimensions_cannot_drift(self):
        lines = mip.INDEX.read_bytes().splitlines(keepends=True)
        with TemporaryDirectory() as tmp:
            changed = Path(tmp) / 'index.csv'
            for record in (lines[2], lines[1].upper(), lines[1].replace(b',0\n', b',1\n')):
                changed.write_bytes(lines[0] + record + b''.join(lines[2:]))
                with self.assertRaises(ValueError):
                    mip.catalog(changed)
        models = {r['name']: (int(r['variables']), int(r['constraints'])) for r in mip.catalog()}
        models['mas74'], models['mas76'] = models['mas76'], models['mas74']
        with self.assertRaises(ValueError):
            mip.verify_dimensions(models)

    def test_uncompressed_hash_and_work_limit(self):
        raw = b'NAME TEST\nENDATA\n'
        row = dict(name='foo', sha256=sha256(raw).hexdigest())
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'foo.mps.gz'
            path.write_bytes(gzip.compress(raw))
            mip.verify_file(path, row)
            path.write_bytes(gzip.compress(raw + b' '))
            with self.assertRaises(ValueError):
                mip.verify_file(path, row)
        with self.assertRaises(ValueError):
            mip.stream_digest(BytesIO(raw), len(raw)-1)

    def test_extract_only_expected_gzip_payload(self):
        raw = b'NAME TEST\nENDATA\n'
        row = dict(name='foo', sha256=sha256(raw).hexdigest())
        with TemporaryDirectory() as tmp, patch.object(mip, 'catalog', return_value=[row]), \
                patch.object(mip, 'obtain', side_effect=lambda root, name, fetch: root / name):
            cache = Path(tmp)
            (cache / mip.ROSTER).write_text('foo.mps.gz\n')
            with ZipFile(cache / mip.ARCHIVE, 'w') as archive:
                archive.writestr('foo.mps.gz', gzip.compress(raw))
            paths = mip.originals(cache, fetch=True)
            self.assertEqual(gzip.decompress(paths['foo'].read_bytes()), raw)
            self.assertEqual(paths, mip.originals(cache))
            paths['foo'].write_bytes(gzip.compress(raw+b' '))
            with self.assertRaises(ValueError):
                mip.originals(cache, fetch=True)

    def test_unknown_archive_member_never_writes_a_path(self):
        with TemporaryDirectory() as tmp:
            cache = Path(tmp) / 'cache'
            cache.mkdir()
            (cache / mip.ROSTER).write_text('foo.mps.gz\n')
            with ZipFile(cache / mip.ARCHIVE, 'w') as archive:
                archive.writestr('../foo.mps.gz', b'')
            with patch.object(mip, 'catalog', return_value=[dict(name='foo')]), \
                    patch.object(mip, 'obtain', side_effect=lambda root, name, fetch: root / name):
                with self.assertRaisesRegex(ValueError, 'archive members'):
                    mip.originals(cache, fetch=True)
            self.assertFalse((Path(tmp) / 'foo.mps.gz').exists())

    def test_reference_status_is_separate_from_the_value(self):
        raw = b'=opt= x 1.01\n=inf= y\n=best= z -2\n'
        records = [dict(name=k) for k in 'xyz']
        with TemporaryDirectory() as tmp, patch.object(mip, 'catalog', return_value=records), \
                patch.dict(mip.PINS, {mip.SOLUTION: sha256(raw).hexdigest()}), \
                patch.object(mip, 'urlopen', return_value=BytesIO(raw)):
            cache = Path(tmp)
            self.assertEqual(mip.references(cache, fetch=True), {
                'x': ('=opt=', Decimal('1.01')), 'y': ('=inf=', None), 'z': ('=best=', Decimal('-2'))})
            (cache / mip.SOLUTION).write_bytes(raw.replace(b'=best=', b'=opt='))
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                mip.references(cache, fetch=True)


if __name__ == '__main__':
    unittest.main()

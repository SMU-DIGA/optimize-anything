"""Reconstruct both archived source inventories without a compiler or Git history."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import build_search as builder
import track_control
import validation_scale as scale
import validation_scale_audit as audit


class HistoricalSources(unittest.TestCase):
    def test_v4_and_v5_source_manifests_are_unchanged(self):
        tracked = builder.BASELINE.keys() | builder.RELEASE_FILES | builder.BEFORE_EXACT.keys()
        product = {p: builder.sha(ROOT/p) for p in tracked}
        for defaults in (True, False):
            with self.subTest(defaults=defaults), TemporaryDirectory() as tmp:
                work = Path(tmp).resolve()/'source'
                original = current = builder.original_sources(work, defaults)
                self.assertNotIn(builder.EXACT_ADDITION, original)
                self.assertEqual(original['Cargo.lock'], builder.BEFORE_EXACT['Cargo.lock'])
                versions = {}
                for name, (file, paths) in builder.STAGES.items():
                    current = builder.apply_stage(work, current, file, paths)
                    versions[name] = current
                if defaults:
                    snapshots = dict(original=original, baseline=versions['v3'], candidate=versions['v4'])
                    self.assertEqual(scale.run.manifest_digest(snapshots), track_control.SOURCES)
                    # Keeping the original intact cannot hide a replaced candidate.
                    manifest = dict(snapshots, version='v4', defaults={}, candidate=versions['v5'])
                    (work.parent/'manifest.json').write_bytes(scale.encode(manifest))
                    with self.assertRaisesRegex(ValueError, 'Historical source inventory'):
                        scale.files(work.parent)
                else:
                    snapshots = dict(original=original, baseline=versions['v4'], candidate=versions['v5'])
                    expected = json.loads((ROOT/'docs/rsi-v5/run.json').read_bytes())['builds'][0]
                    self.assertEqual({k: scale.digest(scale.encode(v)) for k, v in snapshots.items()},
                                     expected['sources'])
                # Undoing the product delta and replaying it are inverses.
                restored = builder.apply_stage(work, current, builder.INTEGRATION, builder.PRODUCT_FILES)
                restored = builder.apply_stage(work, restored, builder.RELEASE, builder.RELEASE_FILES)
                restored = builder.apply_stage(work, restored, builder.MPS, {'crates/optimize-cli/src/lib.rs'})
                self.assertEqual({p: restored[p] for p in builder.BEFORE_EXACT}, builder.BEFORE_EXACT)
                restored = builder.apply_stage(work, restored, builder.EXACT, builder.BEFORE_EXACT.keys())
                restored = builder.apply_stage(work, restored, builder.ROUTES, builder.ROUTES_FILES)
                self.assertEqual({p: restored[p] for p in product}, product)
        self.assertEqual({p: builder.sha(ROOT/p) for p in product}, product)

    def test_unrelated_product_change_is_not_silently_counted_in_baseline(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()/'modified'
            builder.copy_source(ROOT, root)
            with (root/builder.SIMPLEX).open('a') as f:
                f.write('// changed outside the reviewed patch\n')
            with patch.object(builder, 'ROOT', root), self.assertRaisesRegex(ValueError, 'baseline'):
                builder.original_sources(root.parent/'trial', False)

    def test_unreviewed_lock_change_cannot_enter_historical_build(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()/'modified'
            builder.copy_source(ROOT, root)
            with (root/'Cargo.lock').open('a') as f:
                f.write('# change beyond the reviewed patch\n')
            with patch.object(builder, 'ROOT', root), self.assertRaisesRegex(ValueError, 'baseline: Cargo.lock'):
                builder.original_sources(root.parent/'trial', False)

    def test_rejects_changed_product_patch_before_applying_it(self):
        with TemporaryDirectory() as tmp, patch.dict(builder.PATCH_HASHES, {builder.INTEGRATION: '0'*64}):
            with self.assertRaisesRegex(ValueError, 'changed search patch'):
                builder.original_sources(Path(tmp)/'source', False)

    def test_scale_archive_and_current_runner_are_bound_separately(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            metadata = (scale.PUBLIC/'scale.json').read_bytes()
            self.assertEqual(scale.digest(metadata), audit.PUBLISHED_META)
            self.assertEqual(scale.run.digest(scale.__file__), audit.REBUILD_SCRIPT)
            # Even a plausible script digest cannot replace the published one.
            changed = dict(json.loads(metadata), script=audit.REBUILD_SCRIPT)
            (directory/'scale.json').write_bytes(scale.encode(changed))
            with patch.object(scale, 'PUBLIC', directory), self.assertRaisesRegex(ValueError, 'metadata'):
                audit.audit(directory)
            (directory/'scale.json').write_bytes(metadata)
            with patch.object(scale.run, 'digest', return_value='0'*64), \
                    self.assertRaisesRegex(ValueError, 'Protocol changed'):
                audit.audit(directory)


if __name__ == '__main__':
    unittest.main()

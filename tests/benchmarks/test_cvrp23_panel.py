"""Offline tests for the XML100 sample and the independent route comparison."""
from collections import Counter
import csv
import gzip
from io import BytesIO, StringIO
from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.rsi.cvrp22 import panel, peer


RAW = b"""NAME : Trial
COMMENT : optimal value 12
TYPE : CVRP
DIMENSION : 3
CAPACITY : 2
EDGE_WEIGHT_TYPE : EUC_2D
NODE_COORD_SECTION
1 0 0
2 3 0
3 0 4
DEMAND_SECTION
1 0
2 1
3 1
DEPOT_SECTION
1
-1
EOF
"""


class XML100Panel(unittest.TestCase):
    def test_stratified_sample(self):
        with patch.object(panel, 'urlopen', side_effect=AssertionError('offline')):
            rows = panel.catalog()
        groups = [r['name'].split('_')[1] for r in rows]
        self.assertEqual(len(groups), 54)
        self.assertEqual({(g[0], g[1], g[3]) for g in groups},
                         set(product('123', '123', '123456')))
        self.assertEqual(sorted(Counter(g[2] for g in groups).values()), [7, 7, 8, 8, 8, 8, 8])
        for key in ('name', 'sha256', 'solution_sha256'):
            self.assertEqual(len({r[key] for r in rows}), len(rows))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'heldout.csv'
            path.write_bytes(panel.INDEX.read_bytes().replace(b'_01', b'_02'))
            with self.assertRaisesRegex(ValueError, 'Changed XML100'):
                panel.catalog(path)

    def test_no_answer_or_identity_in_input(self):
        for raw in (RAW, RAW.replace(b'\n', b'\r\n')):
            clean = panel.search_input(raw)
            self.assertNotIn(b'Trial', clean)
            self.assertNotIn(b'COMMENT', clean)
            self.assertNotIn(b'optimal value', clean)
            self.assertEqual(panel.verify._parse(clean), panel.verify._parse(raw))
            self.assertEqual(clean, panel.search_input(clean))
        relabelled = RAW.replace(b'2 3 0\n3 0 4', b'2 0 4\n3 3 0')
        self.assertEqual(panel.fingerprint(RAW), panel.fingerprint(relabelled))
        self.assertNotEqual(panel.fingerprint(RAW),
                            panel.fingerprint(RAW.replace(b'CAPACITY : 2', b'CAPACITY : 1')))

    def test_changed_archive_rejected_before_extract(self):
        with TemporaryDirectory() as tmp, patch.object(panel, 'urlopen', return_value=BytesIO(b'bad')), \
                patch.object(panel.subprocess, 'run', side_effect=AssertionError('untrusted bytes')):
            with self.assertRaisesRegex(ValueError, 'Changed XML100'):
                panel.originals(Path(tmp), fetch=True)
            self.assertFalse(list(Path(tmp).rglob('*.7z')))
            self.assertFalse((Path(tmp) / 'solutions').exists())


class PeerTrial(unittest.TestCase):
    def test_archived_peer_and_no_raw_input_dependency(self):
        with patch.object(peer, 'inputs', side_effect=AssertionError('offline')):
            peer.check(panel.INDEX.parent, full=False)
        with (panel.INDEX.parent / 'peers.csv').open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 154)
        self.assertTrue(all(r['checked'] == '1' for r in rows))

    def test_seeds_and_full_panel(self):
        schedule = list(peer.schedule())
        self.assertEqual(len(schedule), 462)
        self.assertEqual(set(schedule), set(product([row['name'] for row in peer.rows()], [22, 122, 222])))

    def test_replay_and_worst_seed(self):
        spec = dict(name='tiny', reference='12', optimal='yes', sha256='zero')
        trials = [dict(name='tiny', seed=seed, cost=12, routes=[[1, 2]], status='checked',
                       elapsed_ns=600_000_000, solve_ns=501_000_000) for seed in peer.SEEDS]
        trials[0].update(routes=[[1], [2]], cost=14, elapsed_ns=710_000_000)
        with TemporaryDirectory() as tmp, patch.object(peer, 'rows', return_value=[spec]), \
                patch.object(peer, 'inputs', return_value={'tiny': RAW}):
            def evaluate():
                data = b''.join(peer.encode(r) + b'\n' for r in trials)
                (Path(tmp) / peer.TRIALS).write_bytes(gzip.compress(data))
                text = peer.table(Path(tmp), full=True)
                return next(csv.DictReader(StringIO(text.decode())))
            row = evaluate()
            self.assertEqual(row['cost'], '14')
            self.assertEqual(float(row['median_ms']), 600)
            self.assertEqual(float(row['solve_ms']), 501)
            trials[0]['routes'] = [[1], [1]]
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                evaluate()
            trials[0] = dict(name='tiny', seed=22, status='timeout', elapsed_ns=5_010_000_000)
            self.assertEqual(evaluate()['checked'], '0')
            self.assertEqual(evaluate()['cost'], '')
            trials[0]['seed'] = 222
            with self.assertRaisesRegex(ValueError, 'trial'):
                evaluate()


if __name__ == '__main__':
    unittest.main()

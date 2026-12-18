"""Offline checks of the catalogue screens and archived family evidence."""
import ast
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.project import gap_families as families
from tools.project import gap_features


class FamilyComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scope = families.scope(current=True)
        cls.cards = {item['id']: item for item in families.measure()}

    def test_limits_follow_cli(self):
        # Alert reviewers if any backend changes the limits used in the catalogue screen.
        check = (ROOT / 'tools/rsi/advance/check.py').read_text(encoding='utf-8')
        lp, mip = families.LIMITS['lp'], families.LIMITS['mip']
        limits, = [ast.literal_eval(stmt.value) for stmt in ast.parse(check).body
                   if isinstance(stmt, ast.Assign) and stmt.targets[0].id == 'LIMITS']
        self.assertEqual(lp, limits[:2])
        self.assertEqual(mip, limits[:2])
        self.assertEqual(families.MPS_NONZEROS, limits[2])
        for family in ('lp', 'mip'):
            cols, rows = families.LIMITS[family]
            self.assertTrue(families._fits(family, cols, rows))
            self.assertFalse(families._fits(family, cols + 1, rows))
            self.assertFalse(families._fits(family, cols, rows + 1))
            for label in self.scope[family]['note'].values():
                for value in limits:
                    self.assertIn(f'{value:,}', label)
        archived = families.scope()
        self.assertEqual((archived['lp']['done'], archived['mip']['done']), (96,95))
        for family, crate, limit in [('convex', 'quadratic', 'MAX_CANONICAL_ROWS'),
                                     ('nonconvex', 'global', 'MAX_CONSTRAINTS')]:
            lib = (ROOT / f'crates/solver-{crate}/src/lib.rs').read_text(encoding='utf-8')
            n, m = families.LIMITS[family]
            self.assertIn(f'MAX_VARIABLES: usize = {n};', lib)
            self.assertIn(f'{limit}: usize = {m};', lib)
        vehicle = (ROOT / 'crates/prototype-api/src/optimization/vehicle.rs').read_text(encoding='utf-8')
        self.assertIn(f'(2..={families.CUSTOMERS + 1}).contains(&n)', vehicle)

    def test_screens_count_models_not_trials_or_public_aliases(self):
        counts = {k: (v['done'], v['total']) for k, v in self.scope.items()}
        self.assertEqual(counts, dict(lp=(98, 98), mip=(231, 240), convex=(11, 137),
                                      nonconvex=(0, 102), combinatorial=(88, 154), blackbox=(None, 600)))
        lp = families._rows(families.CATALOG['lp'])
        self.assertEqual({r['name'] for r in lp if not families._fits(
            'lp', int(r['variables']), int(r['constraints']))}, set())
        self.assertEqual(len(families._rows(families.CATALOG['convex'])), 138)
        self.assertTrue(families._fits('convex', 8, 48))
        self.assertFalse(families._fits('convex', 8, 49))
        self.assertTrue(families._fits('nonconvex', 8, 64))

    def test_evidence_stays_on_its_own_panel(self):
        def counts(key, kind):
            return [(m['done'], m['total']) for m in self.cards[key]['metrics'] if m['kind'] == kind]

        self.assertEqual(counts('convex', 'screen'), [(11, 137)])
        self.assertEqual(counts('convex', 'research'), [(11, 11)])
        self.assertEqual(counts('nonconvex', 'screen'), [(0, 102)])
        self.assertEqual(counts('nonconvex', 'research'), [(3, 9)])
        self.assertEqual(counts('blackbox', 'research'), [(1464, 1800)])
        for key in ('convex', 'nonconvex', 'blackbox'):
            self.assertEqual(counts(key, 'release'), [])
        # Within 1% of the reference, matched it, certified within 1%, proved optimal.
        self.assertEqual(counts('combinatorial', 'release'),
                         [(40, 40), (33, 40), (31, 40), (15, 40), (48, 54), (21, 54), (0, 54), (0, 54)])
        self.assertEqual(counts('combinatorial', 'research'), [(36, 40)])

    def test_invalid_proof_and_wrong_reference_rejected(self):
        rows = families._rows(families.RELEASE)
        target = next(r for r in rows if r['panel'] == 'tsp' and r['objective'] == r['reference']
                      and int(r['gap']) > 0)
        original = families._rows
        with patch.object(families, '_rows', lambda path: rows if path == families.RELEASE else original(path)):
            with patch.dict(target, claim='exact_integer_optimal'), self.assertRaisesRegex(ValueError, 'evidence'):
                families._routing()
            with patch.dict(target, reference='1'), self.assertRaisesRegex(ValueError, 'reference'):
                families._routing()

    def test_bbob_repeated_trial_cannot_replace_missing_seed(self):
        trials = families._rows(families.BBOB)
        trials[0] = trials[1]
        with patch.object(families, '_rows', return_value=trials), self.assertRaisesRegex(ValueError, 'BBOB'):
            families._bbob()

    def test_bilingual_json_and_sources(self):
        def bilingual(text):
            self.assertEqual(set(text), {'en', 'zh'})
            self.assertTrue(all(value.strip() for value in text.values()))

        json.dumps([self.cards, self.scope], allow_nan=False)
        for entry in self.scope.values():
            bilingual(entry['note'])
            for key in ('path', 'extra_path'):
                if key in entry:
                    self.assertTrue((ROOT / entry[key]).is_file())
        for entry in self.cards.values():
            for key in ('title', 'status', 'headline', 'gap', 'action'):
                bilingual(entry[key])
            for metric in entry['metrics']:
                bilingual(metric['label'])
                bilingual(metric['unit'])
            for source in entry['sources']:
                bilingual(source['label'])
                self.assertTrue((ROOT / source['path']).is_file())

    def test_product_table_links_manual_and_cli_per_row(self):
        for lang in ('en', 'zh'):
            table = ElementTree.fromstring(gap_features.render(lang)).find('table')
            self.assertEqual(len(table.findall('thead/tr/th')), 3)
            rows = table.findall('tbody/tr')
            self.assertEqual(len(rows), 11)
            for row in rows:
                self.assertEqual(len(row), 3)
                manual = row.find('th/a').get('href')
                self.assertTrue(manual.startswith(f'https://guide.coap.online/copt/{lang}-doc/'))
                source = row.find('td/a').get('href')
                path = source.removeprefix(gap_features.REPO).partition('#')[0]
                self.assertTrue((ROOT / path).is_file(), path)
                self.assertTrue(row[-1].text.strip())


if __name__ == '__main__':
    unittest.main()

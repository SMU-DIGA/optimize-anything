"""Offline route inventory and reference checks, including unusual formats."""
from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import final_routes as routes


class RoutingRoster(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = routes.catalog()
        cls.models = {r['name']:r for r in cls.rows}

    def test_population(self):
        self.assertEqual(Counter((r['suite'],r['reference_kind']) for r in self.rows), {
            ('tsplib95-tsp','optimal'):111, ('cvrplib-x','optimal'):61,
            ('cvrplib-x','feasible'):39, ('cvrplib-xml100','optimal'):10_000})
        self.assertEqual(len({r['sha256'] for r in self.rows}),10_211)
        self.assertEqual(sum(int(r['bytes']) for r in self.rows),37_756_165)
        self.assertTrue(all(r['sense']=='min' and int(r['reference'])>0 for r in self.rows))

    def test_unscreened_and_ambiguous_tours(self):
        # The historical screen omitted both very small and very large files.
        self.assertIn('burma14',self.models)
        self.assertIn('pla85900',self.models)
        self.assertEqual(self.models['dsj1000']['reference'],'18660188')
        self.assertEqual(self.models['linhp318']['reference'],'41345')
        self.assertEqual(self.models['lin318']['reference'],'42029')
        for name,old in routes.tsp.models().items():
            self.assertEqual(self.models[name]['sha256'],old['input_sha256'])

    def test_vehicle_sources(self):
        xml_rows = [r for r in self.rows if r['suite']==routes.XML]
        by_group = Counter(r['name'].rsplit('_',1)[0] for r in xml_rows)
        self.assertEqual(list(by_group.values()),[27]*172+[26]*206)
        for src in [*routes.x.catalog(),*routes.xml.catalog()]:
            record = self.models[src['name']]
            self.assertEqual(record['sha256'],src['sha256'])
            self.assertEqual(record['reference'],src['reference'])
            self.assertEqual(record['reference_kind'],'optimal' if src['optimal']=='yes' else 'feasible')
        self.assertEqual(self.models['X-n1001-k43']['reference_kind'],'feasible')

    def test_reject_changed_source_without_extraction(self):
        with TemporaryDirectory() as temp:
            bad = Path(temp)/'instances.7z'
            bad.write_bytes(b'changed')
            with patch.object(routes.xml,'CACHE',Path(temp)), self.assertRaisesRegex(ValueError,'archive'):
                routes._archive('instances',False)
            with self.assertRaisesRegex(ValueError,'manifest'):
                routes.catalog(bad)

    def test_no_silent_partial_stream(self):
        with self.assertRaisesRegex(ValueError,'Unknown'):
            list(routes.iter_models(suites=['other']))
        with patch.object(routes,'_tours',return_value=[]), patch.object(routes,'_xml') as xml:
            with self.assertRaises(ValueError):
                list(routes.iter_models(suites=[routes.TSP]))
            xml.assert_not_called()


if __name__ == '__main__':
    main()

"""Hand-built v5 evidence and adversarial mutations. No solver or data files needed."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from v5_verify import verify


def split(i, left, right):
    return dict(kind='split', variable=i, floor='0', left=left, right=right)


def bound(*dual):
    return dict(kind='bound', dual=list(dual))


class IndependentReplay(unittest.TestCase):
    def setUp(self):
        # Max 3x + 4y subject to 2x + 3y <= 3. Both bits cannot be set.
        self.model = dict(name='tiny', sense='max', objective=['3', '4'],
                          variables=[dict(name=i, kind='binary', lower='0', upper='1') for i in 'xy'],
                          constraints=[dict(name='cap', relation='le', coefficients=['2', '3'], rhs='3')])
        self.nodes = [
            split(0, 1, 2),
            bound('0', '3', '0', '4', '0'),  # x = 0
            split(1, 3, 4),
            bound('0', '3', '0', '4', '0'),  # x = 1, y = 0
            dict(kind='infeasible', certificate=dict(version=1, dual=['1/2', '0', '1', '0', '3/2'])),
        ]
        self.tree = dict(version=1, incumbent=['0', '1'], nodes=self.nodes)
        self.bundle = dict(schema_version=2, model=deepcopy(self.model), mip_certificate=self.tree)

    def test_mixed_leaf_tree_and_feasible_only(self):
        self.assertEqual(verify(self.model, self.bundle), ('exact_integer_optimal', 4, 5))
        del self.bundle['mip_certificate']
        for point, value in [(['0', '1'], 4), (['1', '0'], 3)]:
            self.bundle['feasible_solution'] = point
            self.assertEqual(verify(self.model, self.bundle), ('exact_feasible', value, 0))
        self.bundle['feasible_solution'] = ['1', '1']
        self.reject()

    def reject(self, bundle=None):
        with self.assertRaises(ValueError):
            verify(self.model, self.bundle if bundle is None else bundle)

    def test_exact_rational_bound_no_rounding(self):
        self.model['constraints'][0]['rhs'] = '2'
        self.bundle['model'] = deepcopy(self.model)
        self.tree['incumbent'] = ['1', '0']
        self.tree['nodes'] = [bound('3/2', '0', '0', '0', '1/2')]
        self.assertEqual(verify(self.model, self.bundle), ('exact_integer_optimal', 3, 1))
        # Coefficients still equal the objective. The RHS exceeds 3 by 10^-20.
        self.tree['nodes'] = [bound('3/2', '1/100000000000000000000',
                                   '1/100000000000000000000', '0', '1/2')]
        self.reject()

    def test_model_substitution_or_wrong_scope(self):
        self.bundle['model']['constraints'][0]['rhs'] = '4'
        self.reject()
        for edit in [dict(sense='min'), dict(objective=['3']), dict(objective=['3', '-1']),
                     dict(constraints=[]), dict(variables=None), dict(extra='unknown')]:
            altered = dict(self.model, **edit)
            with self.assertRaises(ValueError):
                verify(altered, dict(self.bundle, model=altered))
        self.model['variables'][0]['kind'] = 'integer'
        self.bundle['model'] = deepcopy(self.model)
        self.reject()

    def test_invalid_envelopes_and_incumbents(self):
        self.reject(dict(self.bundle, feasible_solution=['0', '1']))
        self.reject(dict(self.bundle, schema_version=2.0))
        self.reject(dict(self.bundle, mip_certificate=dict(self.tree, version=True)))
        for point in (None, ['1'], ['0', '1/2'], ['1', '1'], ['1', '0'], ['0', True]):
            self.tree['incumbent'] = point
            self.reject()

    def test_invalid_partitions(self):
        for edit in (dict(left=0), dict(left=2), dict(left=-1), dict(left=5), dict(left=True),
                     dict(floor='1'), dict(variable=2), dict(variable=True), dict(right=1.5)):
            self.nodes[0] = dict(split(0, 1, 2), **edit)
            self.reject()
        self.nodes[0] = split(1, 1, 2)
        self.reject()
        self.nodes[0] = split(0, 1, 2)
        self.nodes.append(deepcopy(self.nodes[1]))
        self.reject()
        self.tree['nodes'] = []
        self.reject()

    def test_forged_duals_or_malformed_multipliers(self):
        for invalid in ('-1', '1/0', '0e12', 'NaN', 3, None, False, '7' * 1000, '2'):
            self.nodes[1]['dual'][1] = invalid
            self.reject()
        self.nodes[1] = bound('0', '3', '0', '4')
        self.reject()
        # Both rows have the correct coefficients. The negative multipliers
        # would make the bound look stronger without enforcing nonnegativity.
        self.nodes[1] = bound('0', '3', '0', '3', '-1')
        self.reject()

    def test_farkas_requires_zero_coefficients_and_strict_contradiction(self):
        proof = self.nodes[4]['certificate']
        proof['dual'] = ['0'] * 5
        self.reject()
        proof['dual'] = ['1', '0', '2', '0', '4']
        self.reject()
        proof['dual'] = ['1', '0', '2', '0', '3']
        proof['version'] = True
        self.reject()
        self.nodes[4] = dict(kind='unknown')
        self.reject()


if __name__ == '__main__':
    unittest.main()

from pathlib import Path
import unittest

from tools.tracks import bound_unseen as B


def ran(cost, bound, status='ok', method='native:', word=None):
    return dict(status=status, method=method, objective=cost, bound=bound, stats=dict(status=word))


class BoundUnseen(unittest.TestCase):
    def test_the_seed_fixes_every_instance(self):
        for track in B.MAKE:
            made = [B.generate(track, 'x', k) for k in range(8)]
            self.assertEqual(made, [B.generate(track, 'x', k) for k in range(8)])
            self.assertEqual(len({text for _, text in made}), 8)
            self.assertNotEqual(made[0][1], B.generate(track, 'y', 0)[1])
        names = [B.generate('set-cover', 'x', k)[0].endswith('equal') for k in range(8)]
        self.assertEqual(names, [False, False, False, True]*2)

    def test_gap_counts_failures_as_infinite(self):
        self.assertEqual(B.gap(ran('100', '99')), 1.0)
        self.assertEqual(B.gap(ran('-100', '-102')), 2.0)
        self.assertEqual(B.gap(ran('0', '0')), 0.0)
        for bad in (ran('0', '-1'), ran('100', None), ran('100', '99', 'rejected')):
            self.assertEqual(B.gap(bad), float('inf'))

    def test_verdicts(self):
        self.assertEqual(B.verdict(8, 0)[1], 'ahead')
        self.assertEqual(B.verdict(7, 0)[1], 'open')
        self.assertEqual(B.verdict(0, 8)[1], 'behind')
        self.assertEqual(B.plans([(ran('10', None), ran('11', None)), (ran('10', None), ran(None, None, 'timeout')), (ran('12', None), ran('11', None))]), (2, 1))

    def test_registrations_name_files_that_exist(self):
        for name in B.FILES:
            self.assertTrue((Path(B.ROOT)/name).exists(), name)


if __name__ == '__main__':
    unittest.main()

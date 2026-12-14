#!/usr/bin/env python3
"""Offline terminal integration across mathematical families; no model/proof service."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

if __package__:
    from .terminal_smoke import ROOT, TerminalSession, require
    from .dashboard_smoke import navigate, wait_frame
else:
    from terminal_smoke import ROOT, TerminalSession, require
    from dashboard_smoke import navigate, wait_frame


def main():
    binary = Path(os.environ.get('OA_BIN', ROOT / 'target/debug/optimize-anything')).resolve()
    with tempfile.TemporaryDirectory(prefix='oa-settings-') as directory:
        path = Path(directory)
        for name in ('quadratic', 'nonconvex', 'integer-quadratic', 'knapsack', 'assignment', 'tsp'):
            proof = path / f'{name}.proof.json'
            process = subprocess.run([str(binary), 'solve', str(ROOT / 'examples' / f'{name}.json'),
                                      '--json', '--output', str(proof)], capture_output=True, text=True, timeout=30)
            require(process.returncode == 0, f'{name}: {process.stderr}')
            result = json.loads(process.stdout)
            checked = subprocess.run([str(binary), 'verify', str(proof), '--json'],
                                     capture_output=True, text=True, timeout=30, check=True)
            report = json.loads(checked.stdout)
            require(report['accepted'], f'{name}: replay rejected')
            require(report['objective'] == result['result']['objective'], f'{name}: objective mismatch')
            require(report['absolute_gap'] == result['result']['absolute_gap'], f'{name}: gap mismatch')
            require(report['kernel_formally_verified'] is False, 'unproved implementation mislabeled')

        terminal = TerminalSession(binary, path, columns=120, inline=False)
        try:
            terminal.wait_prompt(1)
            terminal.submit('/demo quadratic')
            model = navigate(terminal, b'\x1bOQ', 'Q 矩阵')
            require('1/2 xᵀ Q x' in model, 'QP lost its nonlinear objective')
            terminal.submit('/solve')
            solved = wait_frame(terminal, contains='已核验最优方案')
            require('-9/2' in solved, 'QP objective missing')
            terminal.submit('/save qp-session.json')
            saved = terminal.saved('qp-session.json')
            require(saved['model']['kind'] == 'quadratic', 'session lost the problem kind')
            terminal.submit('/demo nonconvex')
            navigate(terminal, b'\x1bOQ', 'x1^4')
            terminal.submit('/solve')
            frame = wait_frame(terminal, contains='已核验全局界与误差')
            require('尚非精确最优' in frame, 'positive gap presented as exact optimum')
            terminal.submit('/export quartic.json')
            proof = terminal.saved('quartic.json')
            require(proof['problem']['kind'] == 'polynomial', 'proof omitted original nonlinear problem')
            terminal.submit('/load qp-session.json')
            navigate(terminal, b'\x1bOQ', 'Q 矩阵')
            result = navigate(terminal, b'\x1bOR', '尚无当前模型的结果')
            require('已核验全局界与误差' not in result, 'loading kept stale polynomial results')
            terminal.submit('/solve')
            wait_frame(terminal, contains='-9/2')
            terminal.finish()
        finally:
            terminal.close()
    print('PASS six-family batch proof replay and nonlinear full-screen session')


if __name__ == '__main__':
    main()

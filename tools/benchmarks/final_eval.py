"""Prepare, export and evaluate complete RSI benchmark tracks."""
import argparse
from contextlib import redirect_stdout
from lzma import LZMAError
from pathlib import Path
from subprocess import SubprocessError
import sys
from tempfile import TemporaryDirectory

from . import final_catalog as c
from .peers import digest, require


def export(track, peer, output):
    """Stage the whole queue before exposing plan.jsonl. Never reuse a directory."""
    from .final_coverage import write_plan
    from .final_linear import stage

    if output.exists():
        raise FileExistsError(f'Output already exists: {output}')
    rows = c.catalog(track)
    pending = {(r['suite'], r['name']): i for i, r in enumerate(rows)}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        plan = Path(temp)/'plan.jsonl'
        trials = write_plan(track, peer, plan)
        inputs = Path(temp)/'inputs'
        inputs.mkdir()
        for row, src in c.sources(track):
            i = pending.pop((row['suite'], row['name']), None)
            require(i is not None and rows[i] == row, 'Duplicate or changed input')
            dest = inputs/f'{i:05}.{row["format"]}'
            if isinstance(src, Path):
                stage(row, src, dest)
            else:
                require(len(src) == int(row['bytes']) and digest(src) == row['sha256'],
                        'Changed input bytes')
                with dest.open('xb') as stream:
                    stream.write(src)
        require(not pending, 'Incomplete export')
        output.mkdir()
        inputs.rename(output/'inputs')
        plan.rename(output/'plan.jsonl')
    return dict(track=track, peer=peer, models=len(rows), trials=trials, output=str(output))


def dispatch(args):
    if args.command == 'check':
        from .final_report import check_archive
        spec = c.check()
        check_archive()
        return dict(version=spec['version'], models=spec['models'], suites=spec['suites'],
                    tracks=len(spec['tracks']), archive_checked=True)
    if args.command in ('prepare', 'verify'):
        counts = c.verify(args.track, download=args.command == 'prepare')
        return dict(track=args.track, models=sum(counts.values()), suites=counts)
    if args.command == 'export':
        return export(args.track, args.peer, args.output)
    if args.command == 'coverage':
        from .final_coverage import audit
        return audit(args.track, args.peer, args.journal)

    from .final_report import report
    if args.command == 'replay':
        summary, _ = report(args.track, args.journal, replay=True, checker=args.checker)
        return summary

    from .final_runner import collect
    with redirect_stdout(sys.stderr):
        collect(args.track, c.catalog(args.track), c.sources(args.track), args.output,
                args.binary, args.python, args.adaptive, args.tier)
    summary, results = report(args.track, args.output/'trials.jsonl.gz',
                              replay=True, checker=args.binary)
    for name, data in [('results.csv', results), ('summary.json', c.formatted(summary))]:
        with (args.output/name).open('xb') as stream:
            stream.write(data)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check', help='Check frozen catalogs, protocol and published archive offline')
    for command, help_text in [('prepare', 'Download missing data and verify inputs'),
                               ('verify', 'Verify cached inputs offline')]:
        sub = commands.add_parser(command, help=help_text)
        sub.add_argument('--track', choices=('all', *c.TRACKS), default='all')
    for command, help_text in [('export', 'Write every input and a work order for both engines'),
                               ('coverage', 'Audit an external journal for coverage only')]:
        sub = commands.add_parser(command, help=help_text)
        sub.add_argument('--track', required=True, choices=c.TRACKS)
        sub.add_argument('--peer', required=True, help='Peer solver identifier')
        sub.add_argument('--output' if command == 'export' else '--journal', type=Path, required=True)
    run = commands.add_parser('run', help='Collect paired MPS attempts, replay evidence and score')
    replay = commands.add_parser('replay', help='Replay an MPS archive with a trusted local CLI')
    for sub in (run, replay):
        sub.add_argument('--track', required=True, choices=c.MPS)
    run.add_argument('--binary', type=Path, required=True, help='OA CLI executable')
    run.add_argument('--python', type=Path, required=True, help='Python executable with highspy')
    run.add_argument('--output', type=Path, required=True, help='New directory for this run')
    run.add_argument('--adaptive', action='store_true')
    from .final_runner import TIERS
    run.add_argument('--tier', choices=tuple(TIERS), default='standard',
                     help='Wall limit per attempt in seconds: ' +
                          ', '.join(f'{k} {v}' for k, v in TIERS.items()))
    replay.add_argument('--journal', type=Path, required=True)
    replay.add_argument('--checker', type=Path, required=True, help='Trusted local OA CLI executable')
    args = parser.parse_args(argv)
    try:
        print(c.formatted(dispatch(args)).decode('utf-8'), end='')
    except (ValueError, OSError, SubprocessError, EOFError, LZMAError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()

"""One arm of one rsi-final-4 block, as its own process.

The collector starts this under numactl on the logical CPU of the block. The
timed attempt and its untimed verification are those of final_runner. The
address-space cap and the resource usage of the children are added here.
"""
import os
from pathlib import Path
import resource
import sys

from .final_runner import THREADS, attempt
from .peers import encode

CAP = 16 * 1024**3


def main(argv):
    engine, model, binary, python, wall = argv
    resource.setrlimit(resource.RLIMIT_AS, (CAP, CAP))
    env = dict(os.environ, OA_MPS_PYTHON=python, **{k: '1' for k in THREADS})
    run = attempt(engine, Path(model), Path(binary), Path(python), [], env, int(wall))
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    # Children include the untimed verification of an OA claim.
    diagnostics = dict(cpu_ns=round((used.ru_utime + used.ru_stime) * 1e9),
                       involuntary_switches=used.ru_nivcsw, peak_kib=used.ru_maxrss)
    sys.stdout.buffer.write(encode(dict(run=run, diagnostics=diagnostics)) + b'\n')


if __name__ == '__main__':
    main(sys.argv[1:])

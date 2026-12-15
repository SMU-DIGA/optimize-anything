"""Timed LP candidate. No reference values or external LP engines."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent/'v6'))
from v6.worker import run as previous, remaining


def candidate(path, deadline, solver):
    raw = path.read_bytes()
    if b'\nBOUNDS' in raw or b'\nRANGES' in raw:
        from v9.bounded import propose
        try:
            result = propose(raw)
        except (ValueError, ArithmeticError):
            result = None
        remaining(deadline)
        if result is not None:
            proof, iterations = result
            return dict(status='optimal_candidate', claim='exact_optimal', route='bounded',
                        objective=proof['objective'], proof=proof, iterations=iterations)
    return previous('v6', path, deadline, solver)


if __name__ == '__main__':
    _, model, end, binary = sys.argv
    try:
        result = candidate(Path(model), float(end), binary)
    except TimeoutError:
        result = dict(status='time_limit')
    Path('result.json').write_text(json.dumps(result, allow_nan=False))

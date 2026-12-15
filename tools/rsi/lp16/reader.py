"""Preserve exact Netlib coefficients, normalizing only MPS metadata and labels."""
from milp.model import parse


def _fixed_fields(raw):
    """Escape blanks in fixed-width identifiers, preserving label equality."""
    stage = None
    out = []
    for line in raw.splitlines():
        if not line or line.startswith(b'*'):
            continue
        if not line.startswith(b' '):
            stage = line.split()[0]
        else:
            if stage not in (b'ROWS', b'COLUMNS', b'RHS', b'RANGES', b'BOUNDS'):
                raise ValueError('Unsupported fixed-field section')
            for pos in (39, 14, 4):
                field = line[pos:pos+8]
                if field.strip():
                    if field.strip() in (b"'MARKER'", b'"MARKER"'):
                        raise ValueError('Integer model')
                    line = line[:pos] + b'f' + field.strip().hex().encode() + line[pos+8:]
        out.append(line)
    return b'\n'.join(out)


def original(raw):
    header, sep, body = raw.partition(b'\n')
    if header.startswith(b'NAME '):
        raw = b'NAME          NETLIB' + sep + body
    # Some fixed-column models contain embedded spaces in ROWS labels.
    rows = raw.partition(b'\nROWS')[2].partition(b'\nCOLUMNS')[0]
    if any(len(r.split()) > 2 for r in rows.splitlines() if r.startswith(b' ')):
        raw = _fixed_fields(raw)
    return raw


def read(raw):
    p = parse(original(raw))
    if any(p['integer']):
        raise ValueError('Expected a continuous model')
    return p

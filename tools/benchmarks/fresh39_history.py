"""Audit the v39 panel against the repository *before* the challenge.

Requires full history through the frozen commit. This checks tracked paths,
text tokens, embedded hex digests and complete blob hashes, including gzip
contents. It cannot rule out equivalent reformulations or untracked work.
"""
import gzip
import re
import subprocess

if __package__:
    from .peers import ROOT, digest, require
else:
    from peers import ROOT, digest, require


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def check(data, revision):
    # A known early benchmark must be found, guarding against a vacuous scan.
    control = b'markshare1'
    names = [m['name'].lower().encode() for m in data]
    pattern = re.compile(rb'(?<![a-z0-9])(?:' + b'|'.join(map(re.escape, [*names, control]))
                         + rb')(?![a-z0-9])')
    hashes = {r['sha256'].encode() for r in data}
    require(int(git('rev-list', '--count', revision)) == 47, 'Need full history through f3a545c')
    # A blob can be renamed without changing its object ID. Include every historical path.
    paths = git('log', '--format=', '--name-only', '-z', '--no-renames', '-m', revision).lower()
    hits = set(pattern.findall(paths))
    blobs = compressed = size = 0
    positive = False
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        for line in git('rev-list', '--objects', revision).splitlines():
            oid = line.partition(b' ')[0]
            proc.stdin.write(oid + b'\n')
            proc.stdin.flush()
            key, kind, n = proc.stdout.readline().split()
            raw = proc.stdout.read(int(n))
            require(key == oid and len(raw) == int(n) and proc.stdout.read(1) == b'\n',
                    'Incomplete Git response')
            if kind != b'blob':
                continue
            blobs += 1
            if raw.startswith(b'\x1f\x8b'):
                compressed += 1
                raw = gzip.decompress(raw)
            size += len(raw)
            require(digest(raw).encode() not in hashes, 'Found previously tracked MPS bytes')
            if b'\0' not in raw:
                text = raw.lower()
                positive |= control in text
                hits.update(pattern.findall(text))
                require(hashes.isdisjoint(re.findall(rb'[0-9a-f]{64}', text)), 'Found earlier MPS digest')
        proc.stdin.close()
        require(proc.wait() == 0, 'History read failed')
    require((blobs, compressed, size) == (1963, 43, 178891226), 'History coverage changed')
    require(positive and hits == {control}, 'Unexpected prior name exposure or missing positive control')
    print('Scanned 47 commits and 1963 unique blobs, including 43 gzip streams')

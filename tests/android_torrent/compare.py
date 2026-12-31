"""compare.py SENT GOT: says where the files that arrived differ from the ones that were sent."""

import pathlib
import sys

sent, got = map(pathlib.Path, sys.argv[1:3])
BLOCK = 16384
for original in sorted(sent.iterdir()):
    for copy in got.rglob(original.name):
        a, b = original.read_bytes(), copy.read_bytes()
        wrong = [i for i in range(0, max(len(a), len(b)), BLOCK) if a[i:i + BLOCK] != b[i:i + BLOCK]]
        zero = sum(1 for i in wrong if not b[i:i + BLOCK].strip(b"\0"))
        print(f"{original.name}: sent {len(a)} bytes, got {len(b)}, {len(wrong)} blocks differ, {zero} of them all zeros, at {wrong[:12]}")

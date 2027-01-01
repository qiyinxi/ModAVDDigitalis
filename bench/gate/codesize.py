#!/usr/bin/env python3
"""Bytes of optimized code per workload, from the translator's own perf map. Deterministic without the optimizer thread.

codesize.py GUESTS OUT.jsonl NAME=RUNNER_ROOT...    (needs a writable /data/local/tmp)
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from measure import GAME, REAL

guests, out = Path(sys.argv[1]).resolve(), open(sys.argv[2], "w")
roots = {n: Path(r).resolve() for n, r in (v.split("=", 1) for v in sys.argv[3:])}
jobs = [("frame/all", ["frame", 3000, 0, 0, 20000])] + [(f"game/{k}", ["game", 3, k]) for k in GAME] + [(f"real/{k}", ["real", 3, k]) for k in REAL if k != "jobs"]
shown = 0
for k, command in jobs:
    t, n = {}, {}
    for name, root in roots.items():
        p = subprocess.Popen([root / "bin/berberis_program_runner_arm64", guests / command[0], *map(str, command[1:])], stdout=subprocess.DEVNULL,
                             env=os.environ | {"LD_LIBRARY_PATH": str(root / "lib64"), "BERBERIS_OPTIMIZER_THREAD": "0", "BERBERIS_PROFILING": "1"})
        p.wait()
        log = f"/data/local/tmp/perf-{p.pid}.map"
        text = subprocess.check_output(["sudo", "cat", log], text=True)
        subprocess.run(["sudo", "rm", log])
        if shown < 1:
            shown += 1
            print("\n".join(text.splitlines()[:3] + text.splitlines()[-3:]))
        last, kinds = {}, {}
        for line in text.splitlines():
            m = re.match(r"\S+ 0x([0-9a-f]+) (.*)_0x([0-9a-f]+)\+(\d+)$", line)
            if m:
                kind = m[2].rsplit("_", 1)[-1]
                last[m[3]] = (kind, int(m[1], 16))
        for kind, size in last.values():
            kinds[kind] = kinds.get(kind, 0) + size
            n[name, kind] = n.get((name, kind), 0) + 1
        t[name] = kinds
    out.write(json.dumps({"r": 0, "k": k, "t": t}) + "\n")
    print(k, t)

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
jobs = [("frame/cold-cache", ["frame", 3000, 0, 0, 20000])] + [(f"game/{k}", ["game", 3, k]) for k in GAME] + [(f"real/{k}", ["real", 3, k]) for k in REAL if k != "jobs"]
for k, command in jobs:
    t = {}
    for name, root in roots.items():
        p = subprocess.Popen([root / "bin/berberis_program_runner_arm64", guests / command[0], *map(str, command[1:])], stdout=subprocess.DEVNULL,
                             env=os.environ | {"LD_LIBRARY_PATH": str(root / "lib64"), "BERBERIS_OPTIMIZER_THREAD": "0", "BERBERIS_PROFILING": "1"})
        p.wait()
        log = f"/data/local/tmp/perf-{p.pid}.map"
        text = subprocess.check_output(["sudo", "cat", log], text=True)
        subprocess.run(["sudo", "rm", log])
       last, kinds = {}, {}
        for line in text.splitlines():
            m = re.match(r"\S+ 0x([0-9a-f]+) (.*)_0x([0-9a-f]+)\+(\d+)$", line)
            if m:
                kind = m[2].rsplit("_", 1)[-1]
                last[m[3]] = (kind, int(m[1], 16))
        t[name] = sum(size for kind, size in last.values() if kind == "heavy")
    out.write(json.dumps({"k": k, "t": t}) + "\n")
    print(k, t)

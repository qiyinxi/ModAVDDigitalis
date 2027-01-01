"""android_measure.py GUESTS OUT.jsonl ROUNDS NAME...: game.c in the running emulator, builds in /data/local/tmp/d/NAME."""
import json, random, subprocess, sys
from measure import GAME, parse_best
guests, out, rounds, names = sys.argv[1], open(sys.argv[2], "w"), int(sys.argv[3]), sys.argv[4:]
for r in range(rounds):
    jobs = [(k, n) for k in GAME for n in random.sample(names, len(names))]
    script = "cd /data/local/tmp/d\n" + "\n".join(f"echo @ {k} {n}; LD_LIBRARY_PATH=$PWD/{n} ./{n}/berberis_program_runner_arm64 ./game 3 {k}" for k, n in jobs)
    text = subprocess.run(["adb", "shell"], input=script, capture_output=True, text=True, check=True, timeout=600).stdout
    times, cur = {}, None
    for line in text.replace("\r", "").splitlines():
        if line.startswith("@ "): cur = line.split()[1:]
        elif cur and line.startswith(cur[0] + " "): times.setdefault("game/" + cur[0], {})[cur[1]] = parse_best(line)[0][cur[0]]
        else: print(line)
    for k, t in times.items():
        assert len(t) == len(names), (k, t)
        out.write(json.dumps({"r": r, "k": k, "t": t}) + "\n")

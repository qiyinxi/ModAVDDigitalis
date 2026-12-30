"""Lab only: alternate several builds on one pinned CPU and keep every raw number.

usage: measure.py cpu|fp BUILDS_DIR WORKLOADS_DIR OUTPUT_DIR --cpu N --rounds N
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import time

BENCH = re.compile(r"^BENCH (.+?)\s*:\s+(\d+) ns /\s+(\d+) insns", re.M)
SUITES = {"cpu": ["base", "p100", "p102"], "fp": ["old79", "base", "p100"]}
AGAIN = "base-again"  # The same files as base, run once more: what the noise alone looks like.


def order(names, i):
    """1-2-3, 3-2-1, 2-3-1, 1-3-2 ...: every name is in every place equally often."""
    k = i // 2 % len(names)
    turned = names[k:] + names[:k]
    return turned[::-1] if i % 2 else turned


def steal(cpu):
    for line in Path("/proc/stat").read_text().splitlines():
        if line.startswith(f"cpu{cpu} "):
            return int(line.split()[8])
    raise ValueError(f"no cpu{cpu}")


def parse_fp(text):
    rows = [(name, int(ns)) for name, ns, _ in BENCH.findall(text)]
    if len(rows) != 20 or len(dict(rows)) != 20 or "[  PASSED  ] 1 test." not in text:
        raise ValueError(f"incomplete FpSlowPaths output, {len(rows)} rows")
    return dict(rows)


def load_run():
    path = Path(__file__).resolve().parent.parent / "workloads/run.py"
    spec = importlib.util.spec_from_file_location("run", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("builds", type=Path)
    parser.add_argument("workloads", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--rounds", type=int, required=True)
    args = parser.parse_args()
    builds, workloads, output = (p.resolve() for p in (args.builds, args.workloads, args.output))
    raw = output / f"raw-{args.suite}"
    raw.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("BERBERIS_") and k not in ("LD_PRELOAD", "LD_LIBRARY_PATH")}
    if args.suite == "cpu":
        module = load_run()
        # Same rule as run.py: 30 trials, the first 10 warm up.
        parse = module.parse
    else:
        parse = parse_fp
    names = SUITES[args.suite] + [AGAIN]
    runs = []
    failures = 0
    for i in range(args.rounds):
        turn = order(names, i)
        if args.suite == "cpu":
            turn = ["native"] + turn
        for place, name in enumerate(turn):
            root = builds / ("base" if name == AGAIN else name)
            proc_env = dict(env)
            if name == "native":
                command = [workloads / "cpu-x86_64"]
                cwd = workloads
            else:
                proc_env["LD_LIBRARY_PATH"] = str(root / "lib64")
                cwd = root / "bin"
                if args.suite == "cpu":
                    command = [cwd / "berberis_program_runner_arm64", workloads / "cpu-aarch64"]
                else:
                    command = [cwd / "berberis_arm64_host_tests", "--gtest_color=no",
                               "--gtest_filter=DigitalisBench.FpSlowPaths"]
            before, start = steal(args.cpu), time.time()
            result = subprocess.run(["taskset", "-c", str(args.cpu), *map(str, command)], env=proc_env,
                                    cwd=cwd, text=True, timeout=300, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            row = dict(round=i, place=place, name=name, exit=result.returncode, start=start,
                       seconds=round(time.time() - start, 3), steal_ticks=steal(args.cpu) - before,
                       load=os.getloadavg()[0])
            stem = f"{i:02d}-{place}-{name}"
            (raw / f"{stem}.txt").write_text(result.stdout)
            if result.stderr:
                (raw / f"{stem}.err").write_text(result.stderr)
            try:
                if result.returncode:
                    raise ValueError(f"exit {result.returncode}")
                row["samples"] = parse(result.stdout)
            except ValueError as error:
                failures += 1
                row["error"] = str(error)
                print(f"{stem}: {error}\n{result.stdout[-800:]}\n{result.stderr[-800:]}", flush=True)
            runs.append(row)
            print(f"{stem} {row['seconds']}s steal={row['steal_ticks']}", flush=True)
        (output / f"{args.suite}.json").write_text(json.dumps(
            dict(suite=args.suite, cpu=args.cpu, names=names, runs=runs)) + "\n")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()

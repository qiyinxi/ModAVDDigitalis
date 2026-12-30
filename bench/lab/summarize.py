"""Lab only: medians, change against base and spread. Reads the JSON from measure.py, writes nothing.

usage: summarize.py cpu.json|fp.json...
"""
import json
from pathlib import Path
from statistics import median, quantiles
import sys

NAMES = ("hdr", "alpha", "rgb565", "fp32", "fma", "integer")
GROUPS = [("fcvtzs-ws (control)", "fcvta"), ("fcvtl (control)", "fcvt"),
          ("fmla-4s (control)", "fmls"), ("fmsub-s (control)", "fnmsub")]


def control(item):
    for name, prefix in GROUPS:
        if item == name or item.startswith(prefix) and "(control)" not in item:
            return name
    raise ValueError(item)


def spread(values):
    """Interquartile range over the median, in percent."""
    q = quantiles(values, n=4, method="inclusive")
    return (q[2] - q[0]) / q[1] * 100


def load(path):
    data = json.loads(Path(path).read_text())
    table = {}
    for run in data["runs"]:
        if "error" in run:
            print(f"!! {path}: round {run['round']} {run['name']}: {run['error']}")
            continue
        samples = run["samples"]
        if data["suite"] == "cpu":
            samples = {n: median(row[k] for row in samples[10:]) for k, n in enumerate(NAMES, 1)}
        for item, ns in samples.items():
            table.setdefault(item, {}).setdefault(run["name"], {})[run["round"]] = ns
    return data, table


def compare(table, item, name, norm):
    """Per-round ratio name/base. With norm, both are first divided by the control of their own run."""
    a, b = table[item][name], table[item]["base"]
    rounds = sorted(a.keys() & b.keys())
    if norm:
        c = table[control(item)]
        return [(a[r] / c[name][r]) / (b[r] / c["base"][r]) for r in rounds]
    return [a[r] / b[r] for r in rounds]


def show(path):
    data, table = load(path)
    others = [n for n in data["names"] if n != "base"]
    if data["suite"] == "cpu":
        others = ["native"] + others
    rounds = 1 + max(r["round"] for r in data["runs"])
    steals = sum(r["steal_ticks"] for r in data["runs"])
    print(f"\n## {path}: {rounds} rounds, cpu {data['cpu']}, steal {steals} ticks")
    print("time in us; change = median of the per-round ratios, + is slower; (spread) = IQR/median\n")
    for norm in ([False, True] if data["suite"] == "fp" else [False]):
        print("### divided by the control of the same run\n" if norm else "### raw time\n")
        print("| item | base us (spread) | " + " | ".join(f"{n} us (spread) | {n} change [Q1, Q3]" for n in others) + " |")
        print("|---" * (2 + 2 * len(others)) + "|")
        for item in table:
            base = list(table[item]["base"].values())
            cells = [item, f"{median(base) / 1000:.1f} ({spread(base):.1f}%)"]
            for name in others:
                values = list(table[item][name].values())
                ratio = compare(table, item, name, norm)
                q = quantiles(ratio, n=4, method="inclusive")
                change = f"{(q[1] - 1) * 100:+.1f}% [{(q[0] - 1) * 100:+.1f}, {(q[2] - 1) * 100:+.1f}]"
                if q[1] > 1.05 and name != "native":
                    change = f"**{change}**"
                cells += [f"{median(values) / 1000:.1f} ({spread(values):.1f}%)", change]
            print("| " + " | ".join(cells) + " |")
        print()


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        show(arg)

"""Collect what a second machine needs to rebuild the translator incrementally."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

top, dest = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
os.chdir(top)
dest.mkdir(parents=True, exist_ok=True)
ninja = "prebuilts/build-tools/linux-x86/bin/ninja"
combined = "out/combined-digitalis_prebuilts.ninja"
BT = "frameworks/libs/binary_translation/"


def tool(*args):
    r = subprocess.run([ninja, "-f", combined, *args], capture_output=True, text=True)
    print("ninja", args[:4], "->", r.returncode, len(r.stdout), r.stderr[-300:])
    return r.stdout


targets = ["out/target/product/digitalis_prebuilts/system/lib64/libberberis_arm64.so",
           "out/target/product/digitalis_prebuilts/system/bin/berberis_program_runner_arm64"]
tests = subprocess.run(["find", "out/host/linux-x86", "-type", "f", "-name", "berberis_arm64_host_tests*"],
                       capture_output=True, text=True).stdout.split()
print("tests", tests)
targets += [t for t in tests if not t.endswith((".xml", ".txt"))][:1]
commands = tool("-t", "commands", *targets)
(dest / "commands.txt").write_text(commands)
rules = tool("-t", "rules")
(dest / "rules.txt").write_text(rules)
inputs = set(tool("-t", "inputs", *targets).split("\n"))
(dest / "inputs.txt").write_text("\n".join(sorted(inputs)))
deps_text = tool("-t", "deps")
(dest / "deps.txt").write_text(deps_text)

# Header dependencies of the objects that belong to the translator or its tests.
wanted, keep = set(), False
for line in deps_text.split("\n"):
    if line and not line.startswith(" "):
        keep = BT in line or "binary_translation" in line
    elif keep and line.strip():
        wanted.add(line.strip())
wanted |= {i for i in inputs if i}
wanted |= set(re.findall(r"(?:out|bionic|external|prebuilts/clang/host/linux-x86/[^ ]*?/lib)/[^ '\"=,:]+\.(?:rsp|a|o|so|txt|lds|map|h|list)", commands))

files = []
for name in sorted(wanted):
    p = Path(name)
    if p.is_absolute():
        try:
            p = p.relative_to(top)
        except ValueError:
            continue
    if p.is_file():
        s = str(p)
        if s.startswith("prebuilts/") and not re.search(r"\.(h|a|o|so|def|inc|modulemap|py)$|/include/", s):
            continue
        if p.stat().st_size > 400 << 20:
            continue
        files.append(s)
for extra in ("bionic/libc/include", "bionic/libc/kernel/uapi", "bionic/libc/kernel/android/uapi", "external/zlib",
              "bionic/libc/upstream-openbsd", BT.rstrip("/"),
              "prebuilts/gcc/linux-x86/host/x86_64-linux-glibc2.17-4.8/sysroot/usr/lib",
              "prebuilts/gcc/linux-x86/host/x86_64-linux-glibc2.17-4.8/lib"):
    if Path(extra).is_dir():
        files.append(extra)
for pattern in ("out/soong/.intermediates/bionic/libc/libc/android_*_shared_current/libc.so",
                "out/soong/.intermediates/bionic/libm/libm/android_*_shared_current/libm.so",
                "out/soong/.intermediates/bionic/libc/crt*/android_*/crt*.o",
                "prebuilts/clang/host/linux-x86/clang-r584948b/lib/clang/*/lib/**/libclang_rt.builtins*.a",
                "prebuilts/clang/host/linux-x86/clang-r584948b/lib/clang/*/lib/**/libunwind.a",
                "prebuilts/clang/host/linux-x86/clang-r584948b/lib/x86_64-unknown-linux-gnu/libc++*",
                "out/target/product/digitalis_prebuilts/symbols/system/lib64/libberberis_arm64.so"):
    files += [str(p) for p in Path().glob(pattern) if p.is_file()]
(dest / "files.txt").write_text("\n".join(sorted(set(files))) + "\n")
print(len(files), "files")
subprocess.run(["tar", "--dereference", "--ignore-failed-read", "-I", "zstd -10 -T0", "-cf", str(dest / "tree.tar.zst"),
                "-T", str(dest / "files.txt")], check=False)

# Every rsp body: ninja removes the files, the manifest keeps the contents.
main = "out/soong/build.digitalis_prebuilts.ninja"
names = [p for p in Path("out/soong").glob("build*.ninja")] + [Path(combined)]
print([(str(p), p.stat().st_size) for p in names])
keep, block, out = False, [], []
for p in names:
    for line in p.open(errors="replace"):
        if line.startswith((" ", "\t")):
            block.append(line)
            continue
        if block and (block[0].startswith("rule ") or "binary_translation" in "".join(block)):
            out += block
        block = [line]
    if block and (block[0].startswith("rule ") or "binary_translation" in "".join(block)):
        out += block
    block = []
(dest / "translator.ninja").write_text("".join(out))
subprocess.run(["zstd", "-q", "-10", "-T0", "--rm", str(dest / "translator.ninja"), str(dest / "deps.txt"), str(dest / "commands.txt")], check=False)

# The host tests with the libraries they load, to run on another Linux kernel.
import glob, shutil
run = dest / "hosttests"
run.mkdir(exist_ok=True)
for t in tests:
    shutil.copy2(t, run)
    ldd = subprocess.run(["ldd", t], capture_output=True, text=True).stdout
    print(ldd)
    for lib in re.findall(r"(/[^ ]+)", ldd):
        if Path(lib).is_file():
            shutil.copy2(lib, run)
for t in tests:
    for data in Path(t).parent.rglob("arm64_*.txt"):
        rel = data.relative_to(Path(t).parent)
        (run / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(data, run / rel)
print(subprocess.run(["du", "-sh", *map(str, dest.iterdir())], capture_output=True, text=True).stdout)

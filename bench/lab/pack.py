"""Lab only: bundle the host tests, the program runner and their private DSOs."""
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys

top, root = (Path(p).resolve() for p in sys.argv[1:])
host = top / "out/host/linux-x86"
(root / "bin").mkdir(parents=True)
(root / "lib64").mkdir()
tests = "berberis_arm64_host_tests"
pending = [(host / "nativetest64" / tests / tests, root / "bin" / tests),
           (host / "bin/berberis_program_runner_arm64", root / "bin/berberis_program_runner_arm64")]
seen = set()
while pending:
    src, dst = pending.pop()
    if dst in seen:
        continue
    seen.add(dst)
    shutil.copy2(src, dst, follow_symlinks=True)
    elf = subprocess.check_output(["readelf", "-d", dst], text=True)
    for soname in re.findall(r"Shared library: \[([^\]]+)\]", elf):
        if (host / "lib64" / soname).is_file():
            pending.append((host / "lib64" / soname, root / "lib64" / soname))
with (root / "SHA256SUMS").open("w") as sums:
    for path in sorted(p for p in root.rglob("*") if p.is_file() and p.name != "SHA256SUMS"):
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path.relative_to(root), sep="  ", file=sums)
print((root / "SHA256SUMS").read_text())

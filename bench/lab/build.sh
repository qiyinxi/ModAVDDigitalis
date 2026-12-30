#!/usr/bin/env bash
# Lab only: fetch the pinned tree, install one version's src/ and build a few targets.
# usage: build.sh PRODUCT_CHECKOUT host|libc
# The steps follow .github/actions/build-component/action.yml.
set -euo pipefail
product=$(cd -- "$1" && pwd -P)
mode=$2
lab=$(cd -- "$(dirname -- "$0")/../.." && pwd -P)
retry="$lab/.github/retry-download.sh"
: "${DIGITALIS_WORK:?}" "${RUNNER_TEMP:?}"
tools="$RUNNER_TEMP/packaging/scripts"
work=$DIGITALIS_WORK

cd "$product"
eval "$(python3 -I -B scripts/component.py env)"
test "$(git -C "$RUNNER_TEMP/packaging" rev-parse HEAD)" = "$packaging"
export GIT_HTTP_LOW_SPEED_TIME=600
python3 "$tools/fetch_aosp_libs.py" --android "$android" \
    --framework-out "$work/framework-libs" --guest-out "$work/guest-libs" --work-dir "$work"
python3 "$tools/fetch_source.py" --android "$android" --top "$work/aosp" --jobs 8 --bt-ref "$translator"
python3 -I -B scripts/component.py apply "$work/aosp"

libc=out/soong/.intermediates/bionic/libc/libc
case "$mode" in
host)
    targets=()
    tests=(berberis_arm64_host_tests out/host/linux-x86/bin/berberis_program_runner_arm64) ;;
libc)
    targets=("$libc/android_native_bridge_arm64_armv8-a_shared_current/libc.so"
             "$libc/android_x86_64_shared_current/libc.so")
    tests=() ;;
*) exit 2 ;;
esac

# Same build script and environment as the component, with a shorter target list.
python3 -I - "$tools/build.sh" "$tools/build-lab.sh" "${targets[*]}" "${tests[*]}" <<'PY'
import re, sys
source, dest, targets, tests = sys.argv[1:]
text = open(source).read()
text, n = re.subn(r'(?m)^mapfile -t build_targets < "\$targets_file"$', f"build_targets=({targets})", text)
assert n == 1
text, n = re.subn(r"(?ms)^host_test_targets=\(\n.*?^\)$", f"host_test_targets=({tests})", text)
assert n == 1
open(dest, "w").write(text)
PY
grep -nE '^(build|host_test)_targets=' "$tools/build-lab.sh"
bash "$tools/build-lab.sh" "$work/aosp" "$work/framework-libs"

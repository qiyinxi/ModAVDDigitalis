#!/usr/bin/env bash
# ARM64 and x86-64 benchmark programs, built with the tree's own clang and stub libc.
set -euxo pipefail
aosp=$(cd "$1" && pwd); out=$2; here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out"; out=$(cd "$out" && pwd)
bash "$here/build-android.sh" "$aosp" "$out"
tool=$aosp/prebuilts/clang/host/linux-x86/clang-r584948b/bin
for arch in aarch64 x86_64; do
  flags=(--target=$arch-linux-android37 -fuse-ld=lld -ffreestanding -fno-pie -fno-stack-protector -O3 -ffp-contract=off -nostdlib -static -Wl,-e,_start)
  "$tool/clang-real" "${flags[@]}" "$here/cpu.c" -o "$out/cpu-$arch"
done
git clone -q https://github.com/eembc/coremark.git "$out/coremark-src"
git -C "$out/coremark-src" checkout -q 96a71e474305e2ba177bcc5427a46f5429582bc8
ndk=$(ls -d "${ANDROID_NDK_LATEST_HOME:-/nonexistent}" "$ANDROID_HOME"/ndk/* 2>/dev/null | tail -1)
cc=$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin
cd "$out/coremark-src"
for arch in aarch64 x86_64; do
  "$cc/$arch-linux-android34-clang" -O3 -fPIE -pie -fno-lto -Ilinux -Iposix -I. -DITERATIONS=0 -DPERFORMANCE_RUN=1 \
    '-DFLAGS_STR="-O3"' core_list_join.c core_main.c core_matrix.c core_state.c core_util.c posix/core_portme.c -o "$out/cm-$arch"
  "$cc/$arch-linux-android34-clang" -O2 -fPIE -pie "$here/fma-check.c" -o "$out/fma-check-$arch" || true
done
cd "$out"; rm -rf coremark-src
sha256sum *

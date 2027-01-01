#!/usr/bin/env bash
# Boots the emulator the way tests/android/ci.sh does, without its checks. NAME
set -euo pipefail
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
sudo setfacl -m "u:$(id -un):rw" /dev/kvm
image="system-images;android-37.0;google_apis;x86_64"
bash .github/retry-download.sh sdkmanager --install platform-tools emulator "$image" >/dev/null
sudo apt-get update -qq; sudo apt-get install -y -qq --no-install-recommends libpulse0 >/dev/null
export ANDROID_USER_HOME="$RUNNER_TEMP/a" ANDROID_EMULATOR_HOME="$RUNNER_TEMP/a" ANDROID_AVD_HOME="$RUNNER_TEMP/a/avd"; mkdir -p "$ANDROID_AVD_HOME"
avdmanager create avd --name p --package "$image" --device pixel_6 </dev/null >/dev/null
printf '\ndisk.dataPartition.size=6G\n' >> "$ANDROID_AVD_HOME/p.avd/config.ini"
emulator @p -port 5560 -wipe-data -no-metrics -no-window -no-snapshot -no-boot-anim -no-audio -gpu software -feature GLDirectMem,HasSharedSlotsHostMemoryAllocator -accel on -cores 2 -memory 4096 >emu.log 2>&1 &
trap 'adb emu kill || true' EXIT
timeout 240 adb wait-for-device; timeout 360 bash -c 'until [[ "$(adb shell getprop sys.boot_completed | tr -d "\r")" == 1 ]]; do sleep 2; done'
echo "booted after $SECONDS s"; sleep 30
echo "guest flags:"; adb shell cat /proc/cpuinfo | grep -m1 flags | tr ' ' '\n' | grep -x -E 'fma|bmi1|bmi2|avx|avx2|f16c|sse4_2|avx512f|erms' | tr '\n' ' '; echo; adb shell grep -m1 'model name' /proc/cpuinfo
adb shell mkdir -p /data/local/tmp/d; adb push in/game /data/local/tmp/d/ >/dev/null
for v in v126 pre fp main; do
  mkdir -p x/$v; unzip -q -o comp/$v/modavd-digitalis-*.zip -d x/$v
  lib=$(find x/$v -name libberberis_arm64.so -path '*lib64*' | head -1); run=$(find x/$v -name berberis_program_runner_arm64 | head -1)
  for n in $v $v-b; do adb shell mkdir -p /data/local/tmp/d/$n; adb push "$lib" "$run" /data/local/tmp/d/$n/ >/dev/null; done
done
adb shell chmod -R 755 /data/local/tmp/d
start=$SECONDS; python3 -B bench/gate/android_measure.py in "$1.jsonl" 1 v126 v126-b pre pre-b fp main main-b; echo "measured in $((SECONDS - start)) s, total $SECONDS s"

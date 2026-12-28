#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Temporary, fork-only stock official SDK experiment; never part of the PR.
set -euo pipefail
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
out="$RUNNER_TEMP/sdk-dma"
mkdir -p "$out"
image='system-images;android-37.0;google_apis;x86_64'
test -c /dev/kvm
sudo setfacl -m "u:$(id -un):rw" /dev/kvm
sdkmanager --list >"$out/sdk-list.txt"
sdkmanager --install platform-tools emulator "$image"
sdkmanager --list_installed >"$out/sdk-installed.txt"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libpulse0
emulator -version >"$out/emulator-version.txt" 2>&1
cp "$ANDROID_HOME/system-images/android-37.0/google_apis/x86_64/package.xml" "$out/image-package.xml"
export ANDROID_USER_HOME="$RUNNER_TEMP/sdk-home"
export ANDROID_EMULATOR_HOME="$ANDROID_USER_HOME"
export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME"
avdmanager create avd --name digitalis-ci --package "$image" --device pixel_6 --path "$ANDROID_AVD_HOME/digitalis-ci.avd" </dev/null
ini="$ANDROID_AVD_HOME/digitalis-ci.avd/config.ini"
sed -i '/^disk\.dataPartition\.size[[:space:]]*=/d' "$ini"
printf '\ndisk.dataPartition.size=6G\n' >>"$ini"
args=()
case "$CONFIG" in
  control|c) ;;
  a) args=(-feature GLDirectMem,HasSharedSlotsHostMemoryAllocator) ;;
  b) args=(-feature GLDirectMem,HasSharedSlotsHostMemoryAllocator,Vulkan) ;;
  *) exit 2 ;;
esac
cmd=(emulator @digitalis-ci -port 5560 -wipe-data -no-metrics -no-window -no-snapshot -no-boot-anim -no-audio
     -gpu "$GPU" "${args[@]}" -accel on -cores 2 -memory 4096 -verbose)
printf '%q ' "${cmd[@]}" >"$out/launch.txt"
printf '\n' >>"$out/launch.txt"
"${cmd[@]}" >"$out/emulator.log" 2>&1 &
emu=$!
reader=
cleanup() {
  set +e
  adb -s "$ANDROID_SERIAL" logcat -b crash -d >"$out/crash-final.txt" 2>&1
  adb -s "$ANDROID_SERIAL" logcat -b events -d >"$out/events-final.txt" 2>&1
  grep -Ei 'GLDirectMem|HasSharedSlotsHostMemoryAllocator|readColorBufferDma|direct_mem|shared_slots_host_memory_allocator|read_color_buffer_dma' "$out/emulator.log" >"$out/feature-lines.txt"
  test -z "$reader" || kill "$reader" 2>/dev/null
  adb -s "$ANDROID_SERIAL" emu kill >/dev/null 2>&1
  kill "$emu" 2>/dev/null
}
trap cleanup EXIT
a() { timeout 25 adb -s "$ANDROID_SERIAL" "$@"; }
capture() { local file="$1"; shift; a "$@" >"$out/$file" 2>&1; }
ident() {
  for proc in surfaceflinger system_server zygote64; do
    printf '%s=' "$proc"
    a shell pidof "$proc" | tr -d '\r\n'
    printf '\n'
  done
  printf 'boot_id='
  a shell cat /proc/sys/kernel/random/boot_id | tr -d '\r'
}
timeout 240 adb -s "$ANDROID_SERIAL" wait-for-device
adb -s "$ANDROID_SERIAL" logcat -b all -v threadtime >"$out/logcat-live.txt" 2>&1 &
reader=$!
capture crash-early.txt logcat -b crash -d
# Attempt navigation overlay immediately on service availability, well before
# sys.boot_completed. Retain the events buffer from both sides of the command;
# only a successful change before first launcher resume qualifies.
if [[ "$CONFIG" == c ]]; then
  nav_ok=0
  for ((i=0;i<100;i++)); do
    if a shell service check overlay 2>/dev/null | grep -q ': found'; then
      capture overlay-before.txt shell cmd overlay list --user 0 || true
      capture events-before-overlay.txt logcat -b events -d
      capture activity-before-overlay.txt shell dumpsys activity activities
      capture boot-before-overlay.txt shell getprop sys.boot_completed
      if capture overlay-enable.txt shell cmd overlay enable com.android.internal.systemui.navbar.threebutton; then
        capture overlay-after.txt shell cmd overlay list --user 0 || true
        capture events-after-overlay.txt logcat -b events -d
        if grep -F '[x] com.android.internal.systemui.navbar.threebutton' "$out/overlay-after.txt"            && ! grep -Ei '(wm_on_resume_called|wm_resume_activity|am_resume_activity).*launcher' "$out/events-after-overlay.txt"            && ! grep -Ei '(mResumedActivity|topResumedActivity).*launcher' "$out/activity-before-overlay.txt"            && ! grep -qx '1' "$out/boot-before-overlay.txt"; then
          nav_ok=1
        fi
      fi
      break
    fi
    sleep 1
  done
  printf 'navigation_before_first_home=%s\n' "$nav_ok" | tee "$out/navigation-result.txt"
fi
deadline=$((SECONDS+330))
until [[ "$(a shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)" == 1 ]]; do
  ((SECONDS<deadline)) || { echo "Boot timed out"; exit 1; }
  printf 't=%s sf=%s\n' "$SECONDS" "$(a shell pidof surfaceflinger 2>/dev/null || true)" >>"$out/boot-pids.txt"
  sleep 2
done
ident >"$out/identity-start.txt" || true
capture properties-start.txt shell getprop
capture system-server-start-count.txt shell getprop sys.system_server.start_count
cat "$out/system-server-start-count.txt"
capture crash-start.txt logcat -b crash -d
capture surfaceflinger-start.txt shell dumpsys SurfaceFlinger || true
actions_failed=0
# Real desktop transitions exercising rounded status-bar / navbar sampling.
for round in 1 2 3; do
  {
    a shell input keyevent KEYCODE_HOME || actions_failed=1
    sleep 2
    a shell am start -W -a android.settings.SETTINGS || actions_failed=1
    sleep 2
    a shell cmd statusbar expand-notifications || actions_failed=1
    sleep 2
    a shell cmd statusbar collapse || actions_failed=1
    sleep 1
    a shell input keyevent KEYCODE_HOME || actions_failed=1
  } >>"$out/actions.txt" 2>&1 || actions_failed=1
  ident >>"$out/action-pids.txt" || true
done
sleep 60
ident >"$out/identity-end.txt" || true
capture properties-end.txt shell getprop
capture system-server-end-count.txt shell getprop sys.system_server.start_count
cat "$out/system-server-end-count.txt"
test "$(tr -d '\r\n' <"$out/system-server-start-count.txt")" = 1
test "$(tr -d '\r\n' <"$out/system-server-end-count.txt")" = 1
capture crash-end.txt logcat -b crash -d
capture events-end.txt logcat -b events -d || true
capture surfaceflinger-end.txt shell dumpsys SurfaceFlinger || true
for ext in ANDROID_EMU_read_color_buffer_dma ANDROID_EMU_direct_mem ANDROID_EMU_has_shared_slots_host_memory_allocator; do
  printf '%s: ' "$ext"
  grep -Fq "$ext" "$out/surfaceflinger-start.txt" "$out/surfaceflinger-end.txt" && echo present || echo absent
done | tee "$out/extensions.txt"
grep -Ei 'GLDirectMem|HasSharedSlotsHostMemoryAllocator' "$out/emulator.log" | tee "$out/feature-report.txt" || true
cat "$out/identity-start.txt" "$out/identity-end.txt"
# These are environment-probe results, not any Metal/ARM/Digitalis result.
test "$actions_failed" = 0
for name in surfaceflinger system_server zygote64; do
  grep -Eq "^$name=[1-9][0-9]*$" "$out/identity-start.txt"
done
diff -u "$out/identity-start.txt" "$out/identity-end.txt"
if grep -Ei '(Fatal signal .*\((surfaceflinger|system_server|zygote64)\)|((Executable|Cmdline):|>>>) *(/system/bin/)?(surfaceflinger|system_server|zygote64)|Process: (surfaceflinger|system_server|zygote64), PID:)' "$out/"crash-{early,start,end}.txt; then exit 1; fi
if [[ "$CONFIG" == c ]]; then test "$nav_ok" = 1; fi
if [[ "$CONFIG" == a || "$CONFIG" == b ]]; then
  grep -F "ANDROID_EMU_read_color_buffer_dma: present" "$out/extensions.txt"
fi

#!/usr/bin/env bash
# What can this machine count? RUNNER_ROOT GUESTS
set -uo pipefail
root=$(realpath "$1"); guests=$(realpath "$2"); run=$root/bin/berberis_program_runner_arm64
export LD_LIBRARY_PATH=$root/lib64
echo "== cpu"; lscpu | grep -E 'Model name|^CPU\(s\)|Hypervisor|L3|MHz'; uname -r; systemd-detect-virt
grep -o -w -E 'arch_perfmon|perfctr_core|perfmon_v2|rdpmc|bmi2|fma|avx512f' /proc/cpuinfo | sort | uniq -c
ls -l /sys/bus/event_source/devices/; ls -l /dev/kvm
echo "== perf"; sudo sysctl -w kernel.perf_event_paranoid=-1
sudo apt-get -q -y install linux-tools-common "linux-tools-$(uname -r)" qemu-user valgrind >/dev/null 2>&1 || echo "apt failed $?"
perf stat -e instructions:u,cycles:u,instructions,branches,cpu-clock,task-clock,page-faults true 2>&1
perf list hw 2>&1 | head -20
cat > pe.c <<'E'
#include <linux/perf_event.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <stdio.h>
#include <errno.h>
#include <string.h>
int main(){ for(int c=0;c<4;c++){ struct perf_event_attr a={.type=PERF_TYPE_HARDWARE,.size=sizeof a,.config=c,.exclude_kernel=1,.exclude_hv=1}; int f=syscall(SYS_perf_event_open,&a,0,-1,-1,0); printf("hardware event %d: fd %d %s\n",c,f,f<0?strerror(errno):"ok"); if(f>=0){ for(volatile int i=0;i<1000000;i++); long v=0; read(f,&v,8); printf("  value %ld\n",v);} } }
E
gcc -O1 pe.c -o pe && ./pe
echo "== guests"
for p in "game 1" "real 1" "cpu" "mc c 2 100" "mc f 2 100" "mc s 2 100" "frame 3000 0 0 20000" "frame 3000 2 2 20000"; do echo "-- $p"; ( time timeout 120 $run $guests/$p ) 2>&1 | tail -24; done
echo "== qemu"; qemu-x86_64 --version | head -1
for api in 1 2 3; do gcc -O2 -shared -fPIC -DPLUGIN_API=$api "$(dirname "$0")/insns.c" -o insns$api.so; done
for api in 1 2 3; do qemu-x86_64 -d plugin -plugin ./insns$api.so /bin/true && { ln -sf insns$api.so insns.so; echo "api $api works"; }; done
unset LD_LIBRARY_PATH
if [[ -e insns.so ]]; then
  for t in 1 1 1 0 0 0; do for k in audio sort; do echo "-- thread=$t $k"
    ( time timeout 300 qemu-x86_64 -cpu max -E LD_LIBRARY_PATH=$root/lib64 -E BERBERIS_OPTIMIZER_THREAD=$t -plugin ./insns.so $run $guests/game 2 $k ) 2>&1 | grep -v -E 'user|sys|^$' | tail -8; done; done
fi
echo "== valgrind"; ( time LD_LIBRARY_PATH=$root/lib64 timeout 200 valgrind --tool=none --smc-check=all $run $guests/game 1 audio ) 2>&1 | tail -15
exit 0

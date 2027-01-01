// Counts the x86-64 instructions QEMU executes, per vCPU (thread). Declarations from qemu-plugin.h, plugin API 2 (QEMU 8.2).
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stddef.h>
typedef uint64_t id_t_;
struct tb;
extern void qemu_plugin_register_vcpu_tb_trans_cb(id_t_, void (*)(id_t_, struct tb*));
extern size_t qemu_plugin_tb_n_insns(const struct tb*);
extern void qemu_plugin_register_vcpu_tb_exec_cb(struct tb*, void (*)(unsigned, void*), int, void*);
extern void qemu_plugin_register_atexit_cb(id_t_, void (*)(id_t_, void*), void*);
__attribute__((visibility("default"))) int qemu_plugin_version = PLUGIN_API;
static struct { uint64_t n; char pad[56]; } count[256];
static void exec(unsigned cpu, void* n) { count[cpu & 255].n += (uintptr_t)n; }
static void trans(id_t_ id, struct tb* tb) { qemu_plugin_register_vcpu_tb_exec_cb(tb, exec, 0, (void*)qemu_plugin_tb_n_insns(tb)); }
static void done(id_t_ id, void* p) { for (int i = 0; i < 256; i++) if (count[i].n) fprintf(stderr, "INSNS %d %" PRIu64 "\n", i, count[i].n); }
__attribute__((visibility("default"))) int qemu_plugin_install(id_t_ id, const void* info, int argc, char** argv) {
  qemu_plugin_register_vcpu_tb_trans_cb(id, trans); qemu_plugin_register_atexit_cb(id, done, 0); return 0;
}

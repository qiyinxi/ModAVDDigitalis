# 性能检查（样例）

新组件比基准慢过 5% 时让 CI 失败。三台 GitHub 机器各跑 15 轮，每轮把基准、基准的副本和新组件打乱顺序各跑一遍，取每轮的比值。一项负载先取每台机器 15 轮的中位数，再取三台的中位数。

| 文件 | 作用 |
|---|---|
| `game.c`、`real.c`、`mc.c`、`frame.c`、`../workloads/cpu.c` | 负载，静态编译，用 `arm64-host-runner` 跑 |
| `build.sh`、`evp.c` | 在 ARM64 Linux 上编负载；`real.c` 用 Ubuntu 的 zlib、SQLite 和 OpenSSL |
| `baseline.py` | 找某个提交（或最近一个有组件的祖先）的 runner，只认 main 和合并队列编的 |
| `measure.py`、`judge.py` | 计时、判定 |
| `codesize.py` | 优化后代码的字节数，只列在报告里 |
| `count.py` | 用 valgrind 数执行的指令，查原因时手动跑 |
| `waivers.tsv` | 放行记录 |

`frame` 只报告不拦：它看缓存里代码怎么摆，AMD 机器上同一份组件自己就能差 13%。两个线程抢同一个计数器或锁的几项晃动更大，没有放进来。

## 放行

维护者同意变慢时，在同一个 PR 的 `waivers.tsv` 里加一行，用制表符隔开：负载、最多慢百分之几、issue 地址、原因。只有这次改动新加的行有效，下一个 PR 不受影响；发版前那一比用的是上一版之后加的全部行。超过写明的百分比仍然失败。

## 接进 ci.yml

`.github/workflows/perf-gate.yml` 是可复用的工作流，`perf-gate-exp.yml` 只是实验用的入口，正式接入时删掉。

1. 加一个 `perf-guests` 任务编负载（约 30 秒），传成同名 artifact。
2. 加 `perf` 任务：`needs: [scripts, component, perf-guests]`，`uses: ./.github/workflows/perf-gate.yml`，`base` 用 PR 或合并队列的 base 提交，`new` 用 `github.sha`，`built-here: true`，权限 `contents: read` 和 `actions: read`。
3. 把两个任务写进 `all-checks` 的 `needs`。组件和基准逐字节相同时检查自己跳过，`all-checks` 已经接受 `skipped`。
4. main 上再调一次，`base` 用最近的 `v*` tag，`new` 用 `github.sha`，作为发版前那一比。

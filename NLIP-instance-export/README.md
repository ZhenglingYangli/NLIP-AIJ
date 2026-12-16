# NLIP 实例转换与计时

本工具调用指定 NLIP-AIJ 仓库的编码器，将原始实例转换为 WCNF/CNF，并记录转换时间。常规模式只导出，不运行优化求解器。`aes-check` 另用 PySAT 的 SAT 求解器检查作者赋值能否扩展到完整公式，并回代原模型和目标。

## NLIP 优化和两阶段交接

单题入口在 `01_codes` 下运行 `python -m nlipsat instance.json --preset optimized --verify`。先设置 `NLIP_WMAXCDCL`。优化预设启用精确共享 BIN+D、变量域投影、区间编码、超额成本与后端超限硬化。通用预设 `mainline` 保留 RC2。

在 `NLIP-instance-export` 中，`bash submit_shell.sh smoke optimized` 只生成 11 个家族的示例计划。多个家族复用同一小例。`optimized` 独立覆盖全部 729 个优化输入，不沿用旧 BIN+D 子集。默认 `all` 是旧配置，包含 SMT。两个矩阵分别生成、计时与汇总。

第二阶段按 `encoding_results.csv` 选取 `ENCODED` 的 WCNF，在作业中先执行 `module load python/3.11.7`，再从 `NLIP-instance-export` 运行 `bash run_wmaxcdcl.sh "$formula"`，其中 `formula` 是导出文件绝对路径。同目录保留 `job.json`、`result.json` 和 `recovery.pkl`，仅使用本项目可信批次。保留失败项及日志，避免只汇总成功任务。

- `unsupported_backends` 记录已知不适用的后端。`hardening_candidates` 标出需尝试精确硬化的后端，仍须运行第二阶段。临时公式仅供求解，代价和原题验解使用原公式。
- 脚本默认写入 `/scratch/$USER/nlip-wmaxcdcl/批次/家族/配置/实例/`，可设置 `NLIP_OUTPUT_ROOT` 改用新的输出根目录。该目录的 `result.json` 保存任务、版本、后端参数、状态、精确目标值、验解和时间。`total_wall_seconds = encode_wall_seconds + solve_wall_seconds`。求解时间包含入口初始化 `setup_seconds`、读入、必要的硬化和后端执行，不能重复相加。求解子进程预算扣除转换和初始化。验解时间 `verify_wall_seconds` 单列，限时 120 秒。
- 原题验解证明返回赋值满足约束且目标值正确。最优性状态由后端报告。求解时只能使用与转换批次匹配的代码与选项。不同后端复用公式时分别计入完整编码时间。

## 文件

| 文件 | 用途 |
|---|---|
| `submit_shell.sh` | 配置代码、数据和 Python 路径，以及分区、并发数和预算 |
| `jobslurm.sh` | 计算节点入口 |
| `convert_instances.py` | 准备任务、调用编码器、记录状态和汇总结果 |
| `check_aes.py`、`aes_reference.json` | AES 完整公式的参考赋值检查及六个作者赋值 |
| `solve_instance.py` | 单实例剩余预算求解、时间统计和原问题验解 |
| `run_wmaxcdcl.sh` | 给外层测试脚本调用的 WMaxCDCL 单实例入口 |
| `results/` | 自动生成的小例与正式转换结果 |

源码使用 `/scratch/scherif/NLIP/AIJ/repo`，数据使用 `/scratch/scherif/NLIP/benchmarks`。Python 依赖沿用原仓库的 `02_jobs/requirements-core.txt`。

代码入口由 `NLIP_REPO` 指定，解释器由脚本的 `PYTHON` 指定，数据根目录可用 `NLIP_BENCHMARK_ROOT` 覆盖。工具只读取指定仓库的核心、矩阵和资源监督代码，没有复制第二套编码算法，也不依赖会议目录、LRN 或筛选脚本。常规导出与 SCIP、Gurobi 及外部求解器安装相互独立。

879个输入的主批对应2,990份编码，加乘法节点共享消融309份，共3,299份。BIN+D覆盖353个输入。接口smoke共44份；AES检查OH／UNA／BIN／BIN+D四种配置，共24份。MatriCS小例44/44通过。AES完整检查20/24份编码成功且参考解检查通过；256support的四种编码在16 GiB下OOM。

正式配置为一个 `bigmem-amd` 节点、60 个单核任务并发、970G 作业内存，每个实例限制 3600 秒和 16 GiB。小例使用较小资源配置。

AES 检查申请一个 `bigmem-amd` 独占节点、18个核、290G内存，每份编码仍为3,600秒和16GiB。编码结束后逐份进行最多120秒、16GiB的参考解检查，检查耗时单独记录，不加入正式编码时间。实际批次记录20项 `CHECKED`、4项 `OOM`，因此 `passed=false`。保持该实例在正式清单中，按统一上限记录失败。

## 输出

每个成功转换的“实例 × 编码配置”保存以下文件，多个求解器可以复用同一份公式。

| 文件 | 内容 |
|---|---|
| `formula.wcnf` 或 `formula.cnf` | 优化问题或判定问题的公式 |
| `recovery.pkl` | 原问题、变量映射和目标值还原信息 |
| `result.json`、`stdout.log` | 单实例状态、时间和日志 |
| 批次下的 `encoding_results.csv`、`summary.json` | 全批次记录与汇总 |

超时、内存超限和错误均保留记录，不保留不完整公式。交接时保留整个批次目录，包括公式、还原信息和时间表。

## 计时

`encode_wall_seconds` 包含子进程启动、读取输入、预处理、编码、文件写出及退出，不含排队和等待并发槽位的时间。

时间随结果文件传递，不写进 WCNF 公式，也不需要人工抄录。每个任务的 `result.json` 保存 `encode_wall_seconds`、`budget_seconds`、`status`、`formula` 和 `recovery`；批次 `encoding_results.csv` 汇总相同时间字段。`formula` 和 `recovery` 路径相对于批次根目录。交接时保留以下结构。

```text
批次目录/
  plan.json
  encoding_results.csv
  summary.json
  任务编号/
    job.json
    result.json
    formula.wcnf       # 判定问题为 formula.cnf
    recovery.pkl
    stdout.log
```

`solve_instance.py` 按以下规则读取和使用时间。

1. 读取任务 `result.json`，只对 `status=ENCODED` 且预算尚有剩余的任务启动求解。编码超时、内存不足等状态直接保留。
2. 正式实验总预算为 3,600 秒，与该批次的 `budget_seconds` 保持一致。求解剩余预算为 `max(0, budget_seconds - encode_wall_seconds)`。剩余为零时直接记为预算耗尽，不启动求解器。
3. 用剩余预算限制整个求解进程树，实际求解墙钟时间包含求解器启动和读取公式。仅设置求解器内部搜索时间不足以保证总预算。
4. 结果中分别保存转换、求解和两者相加的时间。原问题验解沿用单独的 120 秒预算并单列耗时，不重复加入内部 `timings.build_total`，也不计入排队或两阶段之间的等待。

例如转换用时 120 秒，求解可用 3,480 秒。若求解实际用时 800 秒，该方法的总时间为 920 秒。同一公式交给四个后端时，四条结果都计入完整的 120 秒转换时间，不将它平均分摊。

单实例求解入口直接读取既有公式，不重新编码。支持四个外部MaxSAT后端及CaDiCaL，默认读取仓库 `02_jobs/config.json` 的固定参数、版本和种子口径。`--executable` 只替换程序位置，保留参数；`--command` 仅用于显式自定义调用，结果会标记 `custom_command=true`，不能当作标准配置混入统计。直接调用 Python 且未指定 `--output` 时在任务目录的 `solve-SOLVER/` 中保存实际命令、`solver.log`、监督日志和独立 `result.json`，不会覆盖转换记录。同一后端重新运行必须用 `--output` 指定新的结果目录。

`result.json` 保存精确的 `encode_wall_seconds`、`solve_wall_seconds`、`verify_wall_seconds` 和 `total_wall_seconds`。总时间等于转换加求解，验解单列。求解时间包含单实例入口初始化、子进程启动和求解器读取公式。打印的 `c Total time : Ns` 为总时间的整数部分，用于兼容外层脚本；小实例可能显示0秒，论文汇总使用JSON中的精确值。

单实例入口继承外层CPU亲和性，不复用编码节点的CPU编号；内存上限读取编码记录，默认16GiB。求解后在单独120秒预算中检查公式满足性、MaxSAT代价、原变量恢复及原问题约束和目标。`verified=true` 表示返回赋值通过检查，不是独立的最优性证书；UNSAT保留求解器状态且 `verified=false`。

外层测试脚本建议保留4000秒硬上限，并负责并发及绑核。内部仍执行转换加求解3600秒预算，验解另给120秒。SIGTERM/SIGINT会终止被监督进程树并保存 `INTERRUPTED`；SIGKILL无法捕获，应由外层记录强杀状态。完整批量结果汇总仍由外层实验脚本负责，不能给每个求解器重新分配完整3600秒。

具体调用见仓库根目录的 [MatriCS手册](../MATRICS_EXPORT.md#7-交给外层测试脚本的单实例入口)。

## 已有验证

Ubuntu 上 16 个小例转换全部通过，与直接调用原编码器的公式逐字节一致，并通过重新求解和原问题验解。计时、超时、内存超限及仅安装核心依赖的环境也已检查。这些是工具测试，正式性能记录在 MatriCS 上产生。

本轮用一个新的高精度有理系数小模型验证参数从矩阵传入独立导出器，三种编码与直接调用核心的输出逐字节一致，新增参考解检查接口也均通过。

2026-12-07 的单实例接入检查覆盖16项，包括四个真实MaxSAT后端、CaDiCaL、OH／UNA／BIN、无解、原问题验解、剩余预算、进程树终止、内存限制和Shell路径传递。测试结果不计入正式性能记录。

# NLIP 两阶段实验

## 从已有 WCNF 开始

在本目录运行。第一阶段保留原文件，第二阶段按批次、家族、配置和实例 ID 逐题建立独立结果目录。以下示例只准备两道题的试跑计划，生成器不会执行或提交作业。

```bash
module load python/3.11.7
unset PYTHONHOME
PY=/users/scherif/ComputeSpace/solvers/nlip-python311/bin/python
SRC=results/formal/optimized-68cf85a-20261215
"$PY" generate_scripts.py "$SRC" --output results/solving --solver WMAXCDCL \
    --ids minlplib/optimized/nvs13 minlplib/optimized/tln6 --workers 2
```

生成器按源批次的 `plan.json` 核对 `encoding_results.csv`，只选优化任务。指定 `--ids` 或使用小测源批次时写入 `pilot`，其余正式批次写入 `formal`。可用 `--variants oh una bin bin-d` 精确筛选历史配置。输出目录为 `输出根/阶段/后端/源批次名/`。计划保存选中的全部记录、后端命令、来源和版本。输出目录已存在时换新的输出根，不覆盖旧结果。

获准执行后，集群用本次计划目录的 `submit.sh`，本地用 `python goSolver.py run 计划目录`，二者只选其一。第二阶段不使用第一阶段的 `submit_all.sh`。单独运行 `python goSolver.py summarize 计划目录` 可以从原始记录重建汇总，不启动求解器。

- `generate_scripts.py` 准备计划及 Slurm 入口。正式默认最多 60 个单核工作进程，小测默认 2 个。每个计划对应一个后端。每题沿用编码记录中的时间和内存预算，指定两题不会把每题预算改短。
- `goSolver.py` 只调度 ENCODED，使用 `solve_instance.solve_one`，每题即时验解。任务独占分配到的 CPU，线程库限制为 1。单题失败后继续，最后生成 `solving_results.csv` 和 `summary.json`。后者同时报告转换状态与最终状态。
- `encoding_status` 区分转换失败与求解失败。`NOT_RUN` 表示没有第二阶段结果文件，包括整批强杀后无法确认的任务，需结合调度日志判断。异常、错误赋值或缺失记录使批次返回非零，正常返回也需要看逐题状态。超时的墙钟可能含轮询和清理耗时，不计为完成。

## 阅读结果

按 `instance` 配对原题，按 `representation` 区分 OH、UNA、BIN 和 BIN+D，按 `variant` 区分对照与优化。`summary.json` 按配置给出计划数和验解通过的最优数，分母保留转换失败、超时和后端不支持的项。不可行报告另计。

| 统计问题 | 使用字段和口径 |
|---|---|
| 限时内是否得到可核对的最优解 | `verified_optimal` 要求后端报告 OPTIMAL，原题验解通过且两阶段总时间不超 `budget_seconds`。最优性依赖后端，已知参考目标另行核对 |
| 转换加求解花了多久 | `total_wall_seconds = encode_wall_seconds + solve_wall_seconds`。第二阶段包含初始化、硬化和后端。旧一体化分析脚本中同名的 `solve_wall_seconds` 口径不同，不能直接套用 |
| 用户何时拿到验过的解 | `including_verify_seconds = total_wall_seconds + verify_wall_seconds`。后端退出后才开始解析、恢复与核对。验解超时或超内存分别记为 `VERIFY_TIMEOUT`、`VERIFY_OOM`，均不计成功 |
| 有没有留足求解时间 | `remaining_after_encoding_seconds` 是扣除转换后的余额，`solve_budget_seconds` 再扣初始化。硬化和后端时间均在余额内，不能叠加到总时间上 |
| 哪些机制生效 | `domain_before`、`domain_after` 为投影前后各变量域大小之和。另看 `interval_rows`、`fixed_cost`、`decomposition_effective` 和 `hardened_clauses`。缺失表示没有相应记录 |
| 资源是否可比 | 对照两阶段的并发数、主机、CPU 型号及峰值 RSS。进程树按约 50 毫秒间隔采样，历史零读数留空。60 个单核任务按每题 16 GiB 申请 970 GiB，含 10 GiB 余量 |

后端版本、命令与种子在 `plan.json`，原始赋值在 `solver.log`，原题赋值和精确目标在逐题 `result.json`。保留原始转换批次。只有旧计划时，重新生成计划才能从第一阶段补齐新增字段。

验解阶段用高精度计时器记录五段耗时。依赖导入为 `verify_import_seconds`，公式加载为 `formula_read_seconds`，日志解析及布尔模型与代价核对为 `model_check_seconds`，加载恢复信息和换算目标为 `recovery_seconds`，原变量解码与原题检查为 `original_verify_seconds`。这些值已经包含在 `verify_wall_seconds` 中，后者还含进程退出与清理。未执行的步骤留空。无赋值时不执行原题恢复和验解。

## 30 与 60 并发小测

在登录节点的发布仓库根目录执行下列命令。它只生成计划，输出本次专用的 sbatch 命令。获准后执行输出的命令一次。计算节点从计划读取编码版本，避免调用 Git。准备计划到作业结束期间保持同一份代码不变。独立代码归档可在仓库根目录用 `REVISION` 文件提供版本号。

```bash
bash NLIP-instance-export/pilot_concurrency.sh
```

固定清单 [pilot_inputs.txt](pilot_inputs.txt) 包含 16 道 QPLIB 和 6 道三值高阶 MIPO。12 道 QPLIB 在历史 WMaxCDCL 的 OH、UNA、BIN 三组均有超过 60 秒的后端记录且编码不超过 90 秒。另 4 道历史 WMaxCDCL 超时且缺后端分段，只凭 MaxHS 的快速编码记录列为候选。MIPO 用于检查多值变量和实际分解。历史记录仅用于选样。部分二值题的不同编码可能得到相同公式。

同一独占节点先转换 22 题 × OH、UNA、BIN、BIN+D 共 88 项，复用同一批公式。两轮依次为 30 → 60、60 → 30。每项 16 GiB，转换加求解共 120 秒，验解另限 120 秒。全部记录在 `NLIP-instance-export/results/pilot/concurrency-时间戳/`，第一阶段在 `source/`，两轮在 `round-1/` 和 `round-2/`，互不覆盖。该入口不写入正式目录，也不改变 `submit_all.sh`。

每轮按任务 ID 配对，保留转换失败、后端超时与不支持项。日志报告实际后端并发和至少一半工作槽位同时处于后端阶段的时长。对比每秒验解通过的最优数、状态转移和共同成功项耗时。任务结束率包含超时，不能当作解题率。若持续后端负载不足或多数任务均超时，不能据此判断长时间求解公平性。

## 四种编码的配对实验

第一阶段通过 `convert_instances.py prepare` 或 `submit_shell.sh` 选择矩阵。后一入口可在第二个参数后传 `--encodings oh una bin bin-d` 或 `--families mipo`。默认 `all` 仍是历史实验矩阵。旧 `optimized` 保持原 BIN+D 标签。

| 矩阵 | 生成内容 | 用途 |
|---|---|---|
| `optimized` | 默认 BIN+D，可用 `--encodings oh una bin` 只生成另三种 | 复用冻结 BIN+D |
| `control` | 默认四种，关闭域投影、区间行和超额成本 | 与各自优化版配对 |
| `paired` | 默认四种编码各两组 | 新批次的成对小测 |

对照与优化共享常规预处理、族配置、权重约简和必要的硬化。两组都仅在 BIN+D 请求高阶分解，实际发生情况看 `encoding_stats.decomposition_effective`。导出标签为 `control-{oh,una,bin,bin-d}` 和 `optimized-oh`、`optimized-una`、`optimized-bin`、`optimized`。这组比较估计三个开关的共同效果。历史 `main` 的分解子集和开关不同，应单独报告。

## 第一阶段

本工具调用指定 NLIP-AIJ 仓库的编码器，将原始实例转换为 WCNF/CNF，并记录转换时间。常规模式只导出，不运行优化求解器。`aes-check` 另用 PySAT 的 SAT 求解器检查作者赋值能否扩展到完整公式，并回代原模型和目标。

## 本地与发布仓库

`--repo` 指向同时含有 `01_codes` 和 `02_jobs` 两个目录的发布仓库，或含有 `codes` 和 `jobs` 的本地实验根目录。求解参数来自所选仓库的配置，求解器路径可通过 `NLIP_WMAXCDCL` 等环境变量覆盖。本地配置没有 AES 族，发布仓库的实验清单及参数不能从本地小例推断。

发布版使用 `02_jobs/config.json` 固定的参数和种子。本地 `jobs/config.json` 的后端参数可为空，复现时需明确选择发布版仓库。此前站点部署情况见[交接手册](../MATRICS_EXPORT.md)。

`job.json` 的 `options.harden_overflow` 控制超限处理。启用后，求解阶段会在需要时为当前后端生成临时硬化公式。硬化时间计入求解预算，原公式与恢复信息保持不变。未启用、没有可用上界或处理后仍然越界时记为 `UNSUPPORTED`。验解核对原公式、返回代价和原问题，赋值或目标不符记为 `INVALID`。

## 文件

| 文件 | 用途 |
|---|---|
| `submit_shell.sh` | 配置代码、数据和 Python 路径，以及分区、并发数和预算 |
| `jobslurm.sh` | 计算节点入口 |
| `convert_instances.py` | 准备任务、调用编码器、记录状态和汇总结果 |
| `check_aes.py`、`aes_reference.json` | AES 完整公式的参考赋值检查及六个作者赋值 |
| `solve_instance.py` | 单实例剩余预算求解、时间统计和原问题验解 |
| `run_wmaxcdcl.sh` | 可独立转交的 WMaxCDCL 单实例脚本，传原公式路径，结果默认写入 `/scratch/$USER/nlip-wmaxcdcl/批次/家族/配置/实例/` |
| `results/` | 自动生成的小例与正式转换结果 |

源码使用 `/scratch/scherif/NLIP/AIJ/repo`，数据使用 `/scratch/scherif/NLIP/benchmarks`。Python 依赖沿用原仓库的 `02_jobs/requirements-core.txt`。

代码入口由 `NLIP_REPO` 指定，批量转换的解释器由 `submit_shell.sh` 的 `PYTHON` 指定，数据根目录可用 `NLIP_BENCHMARK_ROOT` 覆盖。工具只读取指定仓库的核心、矩阵和资源监督代码，没有复制第二套编码算法，也不依赖会议目录、LRN 或筛选脚本。常规导出与 SCIP、Gurobi 及外部求解器安装相互独立。

原批次 879 个输入产生 3,299 项转换，其中 NLIP 优化 729 个输入、2,549 项 WCNF，含 159 项共享消融。其余 750 项是 SMT 判定。站点小例 44 项全部导出。AES 参考解检查共 24 项，20 项通过，4 项内存超限。批次状态与仅优化的准备命令见 [MatriCS 转换手册](../MATRICS_EXPORT.md)。

正式配置为一个 `bigmem-amd` 节点、60 个单核任务并发、970G 作业内存，每个实例限制 3600 秒和 16 GiB。小例使用较小资源配置。

AES 检查申请一个 `bigmem-amd` 独占节点、18个核、290G内存，每份编码仍为3,600秒和16GiB。编码结束后逐份进行最多120秒、16GiB的参考解检查，检查耗时单独记录，不加入正式编码时间。批次需显示 `AES CHECK PASSED`，`aes-check.json` 中24项全部为 `CHECKED` 才算完成此项验收。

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

发布版 `3d26b1e` 已使用 `68cf85a` 的小测公式通过 MatriCS 单参数调用、验解、内部超时与外层 TERM 检查。`unsupported_backends` 列出已知不支持的后端。`hardening_candidates` 表示需要在求解阶段尝试精确硬化，硬化后仍超限时记录 `UNSUPPORTED`。保留原公式用于代价核对与验解。`setup_seconds` 已计入 `solve_wall_seconds`，子进程预算扣除转换与初始化耗时。详细结果见 [站点手册](../MATRICS_EXPORT.md#当前就绪状态)。

`solve_instance.py` 按以下规则读取和使用时间。

1. 读取任务 `result.json`，只对 `status=ENCODED` 且预算尚有剩余的任务启动求解。编码超时、内存不足等状态直接保留。
2. 正式实验总预算为 3,600 秒，与该批次的 `budget_seconds` 保持一致。求解剩余预算为 `max(0, budget_seconds - encode_wall_seconds)`。剩余为零时直接记为预算耗尽，不启动求解器。
3. 用剩余预算限制整个求解进程树，实际求解墙钟时间包含求解器启动和读取公式。仅设置求解器内部搜索时间不足以保证总预算。
4. 结果中分别保存转换、求解和两者相加的时间。原问题验解沿用单独的 120 秒预算并单列耗时，不重复加入内部 `timings.build_total`，也不计入排队或两阶段之间的等待。

例如转换用时 120 秒，求解可用 3,480 秒。若求解实际用时 800 秒，该方法的总时间为 920 秒。同一公式交给四个后端时，四条结果都计入完整的 120 秒转换时间，不将它平均分摊。

单实例求解入口直接读取既有公式，不重新编码。支持四个外部MaxSAT后端及CaDiCaL，默认读取仓库 `02_jobs/config.json` 的固定参数、版本和种子口径。`--executable` 只替换程序位置，保留参数；`--command` 仅用于显式自定义调用，结果会标记 `custom_command=true`，不能当作标准配置混入统计。直接调用 Python 且未指定 `--output` 时，在任务目录的 `solve-SOLVER/` 中保存实际命令、`solver.log`、监督日志和独立 `result.json`，不会覆盖转换记录。同一后端重新运行必须用 `--output` 指定新的结果目录。

`result.json` 保存精确的 `encode_wall_seconds`、`solve_wall_seconds`、`verify_wall_seconds` 和 `total_wall_seconds`。总时间等于转换加求解，验解单列。求解时间包含单实例入口初始化、子进程启动和求解器读取公式。打印的 `c Total time : Ns` 为总时间的整数部分，用于兼容外层脚本；小实例可能显示0秒，论文汇总使用JSON中的精确值。

单实例入口继承外层CPU亲和性，不复用编码节点的CPU编号；内存上限读取编码记录，默认16GiB。求解后在单独120秒预算中检查公式满足性、MaxSAT代价、原变量恢复及原问题约束和目标。`verified=true` 表示返回赋值通过检查，不是独立的最优性证书；UNSAT保留求解器状态且 `verified=false`。

批量计划按每题预算加 400 秒估算整批作业时长。内部监督器执行转换加求解的 3600 秒预算，验解另给 120 秒。SIGTERM/SIGINT 会通知监督器终止进程树并记录 `INTERRUPTED`。SIGKILL 无法捕获。

具体调用见 [MatriCS 手册第 7 节](../MATRICS_EXPORT.md#7-交给外层测试脚本的单实例入口)。

## 已有验证

Ubuntu 上 16 个小例转换全部通过，与直接调用原编码器的公式逐字节一致，并通过重新求解和原问题验解。计时、超时、内存超限及仅安装核心依赖的环境也已检查。这些是工具测试，正式性能记录在 MatriCS 上产生。

本轮用一个新的高精度有理系数小模型验证参数从矩阵传入独立导出器，三种编码与直接调用核心的输出逐字节一致，新增参考解检查接口也均通过。

2026-12-07 的单实例接入检查覆盖16项，包括四个真实MaxSAT后端、CaDiCaL、OH／UNA／BIN、无解、原问题验解、剩余预算、进程树终止、内存限制和Shell路径传递。测试结果不计入正式性能记录。

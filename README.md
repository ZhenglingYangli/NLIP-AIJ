# NLIP-AIJ experiments

NLIPSat Toolkit core with AIJ statistics and Wallace-tree multiplication. The main experiment has 213 configurations and 14,105 runs over 879 inputs. The separate sharing ablation has 2 configurations and 309 runs.

For formula export on MatriCS, follow [MATRICS_EXPORT.md](MATRICS_EXPORT.md). For the full solver matrix and deployment instructions, use [NLIP_GUIDE.md](NLIP_GUIDE.md). Benchmark scope and source references are in [00_benchmark/README.md](00_benchmark/README.md).

## NLIP 优化和两阶段交接

单题入口在 `01_codes` 下运行 `python -m nlipsat instance.json --preset optimized --verify`。先设置 `NLIP_WMAXCDCL`。优化预设启用精确共享 BIN+D、变量域投影、区间编码、超额成本与后端超限硬化。通用预设 `mainline` 保留 RC2。

在 `NLIP-instance-export` 中，`bash submit_shell.sh smoke optimized` 只生成 11 个家族的示例计划。多个家族复用同一小例。`optimized` 独立覆盖全部 729 个优化输入，不沿用旧 BIN+D 子集。默认 `all` 是旧配置，包含 SMT。两个矩阵分别生成、计时与汇总。

第二阶段按 `encoding_results.csv` 选取 `ENCODED` 的 WCNF，在作业中先执行 `module load python/3.11.7`，再从 `NLIP-instance-export` 运行 `bash run_wmaxcdcl.sh "$formula"`，其中 `formula` 是导出文件绝对路径。同目录保留 `job.json`、`result.json` 和 `recovery.pkl`，仅使用本项目可信批次。保留失败项及日志，避免只汇总成功任务。

- `unsupported_backends` 记录已知不适用的后端。`hardening_candidates` 标出需尝试精确硬化的后端，仍须运行第二阶段。临时公式仅供求解，代价和原题验解使用原公式。
- 脚本默认写入 `/scratch/$USER/nlip-wmaxcdcl/批次/家族/配置/实例/`，可设置 `NLIP_OUTPUT_ROOT` 改用新的输出根目录。该目录的 `result.json` 保存任务、版本、后端参数、状态、精确目标值、验解和时间。`total_wall_seconds = encode_wall_seconds + solve_wall_seconds`。求解时间包含入口初始化 `setup_seconds`、读入、必要的硬化和后端执行，不能重复相加。求解子进程预算扣除转换和初始化。验解时间 `verify_wall_seconds` 单列，限时 120 秒。
- 原题验解证明返回赋值满足约束且目标值正确。最优性状态由后端报告。求解时只能使用与转换批次匹配的代码与选项。不同后端复用公式时分别计入完整编码时间。

## Layout

| Directory | Purpose |
|---|---|
| `00_benchmark/manifests/` | Fixed input lists; data paths are set in the configuration block in `02_jobs/submit_shell.sh` |
| `01_codes/` | Solver core, encoders, parsers and direct baselines |
| `02_jobs/submit_shell.sh` | Prepare a pilot, main or decomposition submission plan |
| `02_jobs/jobslurm.sh` | Shared compute-node entry point |
| `02_jobs/internal/` | Configuration expansion, instance limits, execution and verification |
| `02_jobs/tools/`, `data/` | Environment/configuration helpers and one-time data conversion |
| `03_sumup/` | Summaries, plots and result export |
| `NLIP-instance-export/` | Independent WCNF/CNF export and encoding-time records; uses `01_codes/` |

## Run

Edit only the configuration block at the top of `02_jobs/submit_shell.sh`. It contains Python/module settings, data directories, solver paths, resource requests and budgets. Data can stay outside this repository. Reuse existing software installations.

`NLIP_BENCHMARK_ROOT` contains `qplib_fully_passed/` and `smt_0_10/`; `NLIP_DIVERSE_ROOT` contains CNF files; `NLIP_MIPO_ROOT` contains MIPO JSON files. The JSON family directories `minlplib/`, `ckp_dks/`, `ckp_classical/`, `keeloq/`, `aes/`, `hadamard/`, `vision/`, and `packing3d/` are also under `NLIP_BENCHMARK_ROOT`. The fixed input lists remain in `00_benchmark/manifests/`.

The generated JSON configuration is internal and should not be edited. Each prepared batch saves its own resolved configuration and runtime settings. Local edits to the shell configuration are allowed; solver and internal runner changes still require a commit before formal submission.

```bash
bash 02_jobs/submit_shell.sh pilot
bash 02_jobs/submit_all.sh
```

The first command prepares a plan and checks paths; the second submits it. Pilot runs the Python environment and full Gurobi-license checks, then four fixed real inputs through 63 representative main/ablation configurations, verifies their solutions and compares completed optima. It waits and prints `TEST PASSED` or `TEST FAILED`. Inspect the reported failure before a formal run.

```bash
bash 02_jobs/submit_shell.sh main
bash 02_jobs/submit_all.sh
```

Use `decomposition` in place of `main` for the separate ablation. Formal submission saves job IDs and schedules analysis after the array finishes. Pilot, main and ablation results are separate under `02_jobs/results/`. Each plan has its own timestamp directory and `submit.sh`; `submit_all.sh` points to the most recently prepared plan. Preparation never submits jobs.

The shell entry points reuse the NLIP Python runner for per-instance process-tree memory limits, staged timing and original-problem verification. Formal budgets remain 3,600 seconds for solving, 120 for verification, 4,000 overall, and 16 GiB per instance. Default allocation is 60 workers, 970G, exclusive `bigmem-amd`, at most one concurrent configuration job.

After the formal jobs finish, use the result directory printed during preparation.

```bash
source 02_jobs/submit_shell.sh
"$AIJ_PYTHON" 03_sumup/export_results.py --campaign '02_jobs/results/main/ACTUAL_BATCH' --summarize
```

Raw logs, generated configuration, submission plans, local environments and raw result directories are ignored by Git. Exported result files can be submitted separately using the export tool's `--push` option.

## Deployment status

MatriCS defaults use the supplied standalone WMaxCDCL and CaDiCaL paths. MatriCS reuses the existing UWrMaxSAT 2.0.0 and EvalMaxRes/nuwls binaries. The required SCIP-based MaxHS build and direct-baseline environment remain to be prepared. Competition wrapper scripts are not substitutes for these fixed standalone modes. External arguments and seed policies are centralized in `02_jobs/config.json`; the site generator and exported-formula solver consume the same settings. WMaxCDCL explicitly uses its source default `-rnd-seed=91648253`. This release does not claim that every backend exposes a seed override or is deterministic across repeated executions.

## Integer linear programming baseline

The main optimization matrix includes both `SCIP-NATIVE` and `SCIP-MILP`.
`SCIP-MILP` exactly expands bounded integers into binary variables and linearizes
Boolean products. It uses the existing PySCIPOpt/SCIP installation; no additional
executable is required. Parsing, expansion, model construction and solving share
the same 3,600-second budget. Returned assignments are checked in the original
polynomial model. Model statistics record `route=milp` separately from `native`.

The twelve manifests contain QPLIB 137, DiverseSAT 108, bounded SMT 150, MIPO 261,
MINLPLib 36, CKP-DKS 32, Classical CKP 100, KeeLoq 4, AES 6, Hadamard 6, Vision 9 and 3D packing 30. Only SMT is a
decision task. Data live outside the repository under the directories named in
`02_jobs/config.json`. MINLPLib uses the previously validated exact preprocessing
scale limit of 10**30. Both the experiment and standalone exporter inherit it.
The four-input pilot checks the execution environment; AES full-formula checks
are separate. No formal campaign results are implied by this configuration.

MatriCS data defaults to `/scratch/scherif/NLIP/benchmarks`, with MIPO and DiverseSAT in their corresponding subdirectories. The formal default is one bigmem-amd node with 60 concurrent instances and `NLIP_CONCURRENT_JOBS=1`.

BIN+D covers 353 inputs: MIPO 159, SMT 150, MINLPLib 4, KeeLoq 4, AES 6 and packing 30. The separate multiplication-cache ablation covers MIPO 159 and SMT 150. There are 14,105 main runs plus 309 ablation runs, and 2,990 main formulas plus 309 ablation formulas (3,299 conversions).

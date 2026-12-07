# NLIP-AIJ experiments

NLIPSat Toolkit core with AIJ statistics and Wallace-tree multiplication. The main experiment has 197 configurations and 14,337 runs over 879 inputs. The separate sharing ablation has 2 configurations and 411 runs.

For formula export on MatriCS, follow [MATRICS_EXPORT.md](MATRICS_EXPORT.md). For the full solver matrix and deployment instructions, use [NLIP_GUIDE.md](NLIP_GUIDE.md). Benchmark scope and source references are in [00_benchmark/README.md](00_benchmark/README.md).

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

MatriCS defaults use the supplied standalone WMaxCDCL and CaDiCaL paths. UWrMaxSAT, MaxHS, EvalMaxRes/nuwls and the commercial baseline licenses still need on-site confirmation. Competition wrapper scripts are not substitutes for these fixed standalone modes. External arguments and seed policies are centralized in `02_jobs/config.json`; the site generator and exported-formula solver consume the same settings. WMaxCDCL explicitly uses its source default `-rnd-seed=91648253`. This release does not claim that every backend exposes a seed override or is deterministic across repeated executions.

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

Hadamard, Vision and 3D packing follow the existing default optimization matrix: OH/UNA/BIN with four MaxSAT backends and five direct baselines, giving 17 runs per input. BIN+D remains in the MIPO and SMT formal matrix; the packing BIN+D correctness checks do not add a formal method. The separate ablation remains 411 runs; the combined total is 14,748 runs. Standalone export produces 3,048 main formulas plus 411 ablation formulas, for 3,459 conversions.

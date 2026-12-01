# NLIP-AIJ experiments

NLIPSat Toolkit core with AIJ statistics and Wallace-tree multiplication. The main experiment has 58 configurations and 22,220 runs over 1,265 inputs. The separate sharing ablation has 2 configurations and 1,020 runs.

## Layout

| Directory | Purpose |
|---|---|
| `00_benchmark/manifests/` | Fixed input lists; data paths are set in `matrics.env` |
| `01_codes/` | Solver core, encoders, parsers and direct baselines |
| `02_jobs/submit_shell.sh` | Prepare a pilot, main or decomposition submission plan |
| `02_jobs/jobslurm.sh` | Shared compute-node entry point |
| `02_jobs/internal/` | Configuration expansion, instance limits, execution and verification |
| `02_jobs/tools/`, `data/` | Environment/configuration helpers and one-time data conversion |
| `03_sumup/` | Summaries, plots and result export |

## Run

Copy `matrics.env.example` to `matrics.env` once and fill the actual environment, input and solver paths. Reuse existing installations. An existing env is preserved during updates; check it against the example. Keep existing MIPO data at its current path.

```bash
bash 02_jobs/submit_shell.sh pilot
bash 02_jobs/submit_all.sh
```

The first command prepares a plan and checks paths; the second submits it. Pilot runs the Python environment and full Gurobi-license checks, then four real inputs through all 60 main/ablation configurations, verifies their solutions and compares completed optima. It waits and prints `TEST PASSED` or `TEST FAILED`. Inspect the reported failure before a formal run.

```bash
bash 02_jobs/submit_shell.sh main
bash 02_jobs/submit_all.sh
```

Use `decomposition` in place of `main` for the separate ablation. Formal submission saves job IDs and schedules analysis after the array finishes. Pilot, main and ablation results are separate under `02_jobs/results/`. Each plan has its own timestamp directory and `submit.sh`; `submit_all.sh` points to the most recently prepared plan. Preparation never submits jobs.

The shell entry points reuse the NLIP Python runner for per-instance process-tree memory limits, staged timing and original-problem verification. Formal budgets remain 3,600 seconds for solving, 120 for verification, 4,000 overall, and 16 GiB per instance. Default allocation is 60 workers, 970G, exclusive `bigmem-amd`, at most two concurrent configuration jobs.

After the formal jobs finish, use the result directory printed during preparation.

```bash
source matrics.env
"$AIJ_PYTHON" 03_sumup/export_results.py --campaign '02_jobs/results/main/ACTUAL_BATCH' --summarize
```

Raw logs, generated configuration, submission plans, local environments and raw result directories are ignored by Git. Exported result files can be submitted separately using the export tool's `--push` option.

## Deployment status

The supplied MatriCS CaDiCaL path is filled in the env example. The supplied WMaxCDCL S6 and UWrMaxSAT competition launchers still require interface/mode adaptation before a MatriCS pilot; changing the directory layout does not complete that work. MaxHS and EvalMaxRes paths, site data paths and a full Gurobi license must also be confirmed. This layout change preserves the current solver modes and does not claim a completed cluster run.

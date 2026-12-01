#!/usr/bin/env bash
# 共用计算节点入口。资源由 submit_shell.sh 生成的 sbatch 命令指定。
set -euo pipefail
JOBS=${AIJ_RUNNER_DIR:?请通过生成的提交计划运行，Slurm 会复制本脚本到临时目录}
cd "$JOBS/.."
: "${AIJ_PYTHON:?请通过 submit_shell.sh 生成的计划提交}"
if [[ -n ${ENV_COMMANDS:-} ]]; then eval "$ENV_COMMANDS"; fi
echo "host=$(hostname) job=${SLURM_JOB_ID:-local}"
mode=${1:?缺少作业模式}
batch=${2:?缺少结果目录}
case "$mode" in
    pilot)
        # 一次试跑包含环境、完整规模授权检查、60 个真实配置及原问题验解。
        if ! "$AIJ_PYTHON" "$JOBS/tools/check_environment.py"; then
            printf 'TEST FAILED\nPython 环境检查失败，查看 Slurm 日志。\n' > "$batch/test-result.txt"
            exit 1
        fi
        exec "$AIJ_PYTHON" -u "$JOBS/internal/run.py" pilot \
            --config "${3:?缺少本站配置}" --output "$batch" \
            --workers "${NLIP_PILOT_WORKERS:-2}" --required-cores "${NLIP_WORKERS:-60}" \
            --seconds "${NLIP_PILOT_SECONDS:-60}" --memory-gib "${NLIP_PILOT_MEMORY_GIB:-16}"
        ;;
    campaign)
        exec "$AIJ_PYTHON" -u "$JOBS/internal/run.py" --campaign "$batch" --index "${SLURM_ARRAY_TASK_ID:?}"
        ;;
    analysis)
        export MPLBACKEND=Agg
        exec "$AIJ_PYTHON" "$JOBS/../03_sumup/analyze_campaign.py" "$batch"
        ;;
    *) echo "未知作业模式：$mode" >&2; exit 2;;
esac

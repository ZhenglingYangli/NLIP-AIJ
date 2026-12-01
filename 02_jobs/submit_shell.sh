#!/usr/bin/env bash
# 入口：pilot（默认试跑）、main（正式主批）、decomposition（共享消融）。
# 机器路径和资源只改 matrics.env。生成计划后执行 bash 02_jobs/submit_all.sh。
set -euo pipefail
JOBS=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
ROOT=$(cd "$JOBS/.." && pwd -P)
plan="$JOBS/submit_all.sh"
rm -f -- "$plan"
mode=${1:-pilot}
case "$mode" in pilot|main|decomposition) ;; *) echo '用法：bash 02_jobs/submit_shell.sh [pilot|main|decomposition]' >&2; exit 2;; esac
cd "$ROOT"
if [[ ! -f matrics.env ]]; then
    echo '先复制 matrics.env.example 为 matrics.env，填写数据和程序路径。' >&2
    exit 2
fi
source matrics.env
"$AIJ_PYTHON" "$JOBS/tools/configure_cluster.py"
batch="$JOBS/results/$mode/$(date +%Y%m%d-%H%M%S-%N)"
mkdir -p "$batch" "$JOBS/slurm-logs"
if [[ $mode == pilot ]]; then
    cp "$JOBS/config.cluster.json" "$batch/config.json"
    command=(sbatch --parsable --wait "--export=ALL,AIJ_RUNNER_DIR=$JOBS" --exclusive --nodes=1 --ntasks=1 --hint=nomultithread
        "--partition=$NLIP_PARTITION" "--cpus-per-task=$NLIP_WORKERS" "--mem=${NLIP_JOB_MEMORY_GIB}G"
        --time=01:30:00 "--output=$JOBS/slurm-logs/pilot-$(basename "$batch")-%j.log"
        "$JOBS/jobslurm.sh" pilot "$batch" "$batch/config.json")
    {
        printf '#!/usr/bin/env bash\nset -euo pipefail\ncd %q\nsource matrics.env\n' "$ROOT"
        printf 'export AIJ_PYTHON=%q\n' "$AIJ_PYTHON"
        printf 'export NLIP_PILOT_WORKERS=%q NLIP_PILOT_SECONDS=%q NLIP_PILOT_MEMORY_GIB=%q NLIP_WORKERS=%q\n' \
            "${NLIP_PILOT_WORKERS:-2}" "${NLIP_PILOT_SECONDS:-60}" "${NLIP_PILOT_MEMORY_GIB:-16}" "$NLIP_WORKERS"
        printf '[[ ! -f %q ]] || { echo "本批已提交，另建批次再试跑。" >&2; exit 1; }\n' "$batch/job_id.txt"
        printf 'status=0\njob_id=$('
        printf '%q ' "${command[@]}"
        printf ') || status=$?\nprintf "%%s\\n" "$job_id" > %q\n' "$batch/job_id.txt"
        printf 'if [[ -f %q ]]; then cat %q; else echo "TEST FAILED：查看 02_jobs/slurm-logs 中的作业日志。"; status=1; fi\n' \
            "$batch/test-result.txt" "$batch/test-result.txt"
        printf 'exit "$status"\n'
    } > "$batch/submit.sh"
else
    "$AIJ_PYTHON" "$JOBS/internal/prepare.py" --matrix "$mode" --output "$batch"
fi
{
    printf '#!/usr/bin/env bash\nset -euo pipefail\ncd %q\nsource matrics.env\n' "$ROOT"
    printf 'exec bash %q\n' "$batch/submit.sh"
} > "$plan"
printf '已准备 %s，结果目录：%s\n尚未提交。执行：bash 02_jobs/submit_all.sh\n' "$mode" "$batch"

#!/usr/bin/env bash
# 配置集中在下面；填好后运行本文件生成计划，再 bash 02_jobs/submit_all.sh 提交。
# 模式：pilot（默认试跑）、main（正式主批）、decomposition（共享消融）。
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then set -euo pipefail; fi
JOBS=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
ROOT=$(cd "$JOBS/.." && pwd -P)

# ================= 配置区：通常只修改这里 =================
# 1. 环境。MatriCS先 module load python/3.11.7；项目虚拟环境只隔离依赖。
# 按需先用 module avail python / module avail gcc 查询模块；不用模块则留空。
# 示例 ENV_COMMANDS='module load python/3.11.7'；编译所需模块按本站配置添加。
export ENV_COMMANDS='module load python/3.11.7; unset PYTHONHOME'
export NLIP_PROJECT="$ROOT"
export NLIP_BOOTSTRAP_PYTHON='/softs/new-install/python/3.11.7/bin/python3'
export AIJ_PYTHON='/users/scherif/ComputeSpace/solvers/nlip-python311/bin/python'

# 2. 数据。可放在项目之外，不需要复制进来；名单见 00_benchmark/manifests/。
# BENCHMARK_ROOT 下放各数据家族目录；新增 JSON 目录为 hadamard/、vision/、packing3d/。
# 其余目录名见 config.json，名单见 00_benchmark/manifests/；DiverseSAT 与 MIPO 可单独指定路径。
# 已填 MatriCS 整理后的共享数据位置；数据在别处时改为实际绝对路径。
export NLIP_BENCHMARK_ROOT='/scratch/scherif/NLIP/benchmarks'
export NLIP_DIVERSE_ROOT='/scratch/scherif/NLIP/benchmarks/diverse_sat'
export NLIP_MIPO_ROOT='/scratch/scherif/NLIP/benchmarks/mipo'

# 3. 求解器。优先复用已有安装，新安装仍放在共享 solvers 目录。
# WMaxCDCL 与 CaDiCaL 使用学长提供的独立程序；其余独立程序的位置需现场确认。
# 参数和种子口径统一读取 config.json，不使用竞赛启动脚本替代独立程序。
export NLIP_SOFTWARE='/users/scherif/ComputeSpace/solvers'
export NLIP_MAXHS="$NLIP_SOFTWARE/bin/maxhs"
export NLIP_WMAXCDCL='/scratch/jzhang/SATSolvers/WMaxCDCL_MSE26/bin/wmaxcdcl_static'
export NLIP_UWRMAXSAT="$NLIP_SOFTWARE/UWrMaxSAT_MSE26/bin/uwrmaxsat"
export NLIP_EVALMAXRES="$NLIP_SOFTWARE/EvalMaxRes_MSE26/bin/EvalMaxSAT"
export NLIP_EVALMAXRES_HELPER="$NLIP_SOFTWARE/EvalMaxRes_MSE26/bin/nuwls"
export NLIP_CADICAL='/scratch/jzhang/SATSolvers/Cadical/cadical-rel-3.1.0/build/cadical'

# 4. SCIP 10.1.0 安装根目录；Gurobi 需要计算节点可用的完整授权。
# 已有站点授权则保留注释，文件授权则填写实际路径并取消注释。
export SCIP_ROOT="$NLIP_SOFTWARE/scip"
# export GRB_LICENSE_FILE='/实际位置/gurobi.lic'

# 5. 正式资源与预算。每个配置独占一节点，60 个单核实例并发，最多同时 1 个配置。
# 同账户运行其他项目时协调并发。时间单位为秒，内存单位为 GiB。
export NLIP_PARTITION=bigmem-amd
export NLIP_WORKERS=60
export NLIP_JOB_MEMORY_GIB=970
export NLIP_CONCURRENT_JOBS=1
export NLIP_SOLVE_SECONDS=3600
export NLIP_VERIFY_SECONDS=120
export NLIP_OUTER_SECONDS=4000
export NLIP_MEMORY_GIB=16

# 6. 试跑预算，仅影响 pilot。试跑实际并发 2，申请正式节点资源检查分配。
export NLIP_PILOT_WORKERS=2
export NLIP_PILOT_SECONDS=60
export NLIP_PILOT_MEMORY_GIB=16
# ================= 通用逻辑：通常不用修改 =================
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then rm -f -- "$JOBS/submit_all.sh"; fi
# source 本文件仅加载配置，供安装环境和导出结果使用，不生成计划或提交作业。
if [[ -n $ENV_COMMANDS ]]; then eval "$ENV_COMMANDS"; fi
export PATH="${AIJ_PYTHON%/*}:$PATH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
unset UWRFLAGS
if [[ -f "$SCIP_ROOT/lib/libscip.so" ]]; then
    export SCIP_LIBRARY_DIR="$SCIP_ROOT/lib"
else
    export SCIP_LIBRARY_DIR="$SCIP_ROOT/lib64"
fi
if [[ ${BASH_SOURCE[0]} != "$0" ]]; then return 0; fi
plan="$JOBS/submit_all.sh"
rm -f -- "$plan"
mode=${1:-pilot}
case "$mode" in pilot|main|decomposition|optimized) ;; *) echo '用法：bash 02_jobs/submit_shell.sh [pilot|main|decomposition|optimized]' >&2; exit 2;; esac
cd "$ROOT"
"$AIJ_PYTHON" "$JOBS/tools/configure_cluster.py" "$mode"
batch="$JOBS/results/$mode/$(date +%Y%m%d-%H%M%S-%N)"
mkdir -p "$batch" "$JOBS/slurm-logs"
cp "$JOBS/config.cluster.json" "$batch/config.json"
if [[ $mode == pilot ]]; then
    command=(sbatch --parsable --wait "--export=ALL,AIJ_RUNNER_DIR=$JOBS" --exclusive --nodes=1 --ntasks=1 --hint=nomultithread
        "--partition=$NLIP_PARTITION" "--cpus-per-task=$NLIP_WORKERS" "--mem=${NLIP_JOB_MEMORY_GIB}G"
        --time=01:30:00 "--output=$JOBS/slurm-logs/pilot-$(basename "$batch")-%j.log"
        "$JOBS/jobslurm.sh" pilot "$batch" "$batch/config.json")
    {
        printf '#!/usr/bin/env bash\nset -euo pipefail\ncd %q\n' "$ROOT"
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
    "$AIJ_PYTHON" "$JOBS/internal/prepare.py" --config "$batch/config.json" --matrix "$mode" --output "$batch"
fi
# 保存本批实际设置，稍后改配置不会改变已经生成的提交计划。
{
    printf '#!/usr/bin/env bash\nset -euo pipefail\n'
    for name in ENV_COMMANDS PATH AIJ_PYTHON SCIP_ROOT SCIP_LIBRARY_DIR GRB_LICENSE_FILE \
        OMP_NUM_THREADS OPENBLAS_NUM_THREADS MKL_NUM_THREADS \
        NLIP_PILOT_WORKERS NLIP_PILOT_SECONDS NLIP_PILOT_MEMORY_GIB NLIP_WORKERS; do
        if [[ -v $name ]]; then printf 'export %s=%q\n' "$name" "${!name}"; fi
    done
    printf 'unset UWRFLAGS\n'
    printf 'if [[ -n ${ENV_COMMANDS:-} ]]; then eval "$ENV_COMMANDS"; fi\n'
    cat "$batch/submit.sh"
} > "$batch/submit.tmp"
mv -- "$batch/submit.tmp" "$batch/submit.sh"

{
    printf '#!/usr/bin/env bash\nset -euo pipefail\ncd %q\n' "$ROOT"
    printf 'exec bash %q\n' "$batch/submit.sh"
} > "$plan"
printf '已准备 %s，结果目录：%s\n尚未提交。执行：bash 02_jobs/submit_all.sh\n' "$mode" "$batch"

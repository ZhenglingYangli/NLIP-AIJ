#!/usr/bin/env bash
set -euo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
rm -f -- "$HERE/submit_all.sh"

# ================= 配置区，只修改这里 =================
# 调用指定仓库，不复制编码算法。已有环境可通过环境变量传入。
REPO=${NLIP_REPO:-'/scratch/scherif/NLIP/AIJ/repo'}
PYTHON='/users/scherif/ComputeSpace/solvers/nlip-python311/bin/python'
ENV_COMMANDS='module load python/3.11.7; unset PYTHONHOME'  # 按需填写实际 module load 命令

# 真实数据可在项目之外；smoke 使用原仓库自带小例，不读取下面三个目录。
BENCHMARK_ROOT=${NLIP_BENCHMARK_ROOT:-'/scratch/scherif/NLIP/benchmarks'}
DIVERSE_ROOT="$BENCHMARK_ROOT/diverse_sat"
MIPO_ROOT="$BENCHMARK_ROOT/mipo"

# smoke 为十二家族接口小例；formal 转换全部清单；aes-check 检查六例的24份完整公式。
# all 为历史矩阵。optimized 默认 BIN+D，control 和 paired 默认四种编码。
# 例如 bash submit_shell.sh smoke paired --families mipo --encodings oh una bin bin-d
PROFILE=${1:-smoke}
MATRIX=${2:-all}
PARTITION=bigmem-amd
WORKERS=60
JOB_MEMORY_GIB=970
SECONDS_PER_INPUT=3600
MEMORY_GIB=16
# ================= 通用逻辑，通常不用修改 =================
if [[ -n $ENV_COMMANDS ]]; then eval "$ENV_COMMANDS"; fi
if [[ $PROFILE == smoke ]]; then
    WORKERS=2
    JOB_MEMORY_GIB=4
    SECONDS_PER_INPUT=60
    MEMORY_GIB=1
elif [[ $PROFILE == aes-check ]]; then
    WORKERS=18
    JOB_MEMORY_GIB=290
fi
BATCH="$HERE/results/$PROFILE/$(date +%Y%m%d-%H%M%S-%N)"
"$PYTHON" "$HERE/convert_instances.py" prepare \
    --repo "$REPO" --benchmark "$BENCHMARK_ROOT" --diverse "$DIVERSE_ROOT" --mipo "$MIPO_ROOT" \
    --profile "$PROFILE" --matrix "$MATRIX" --workers "$WORKERS" \
    --seconds "$SECONDS_PER_INPUT" --memory-gib "$MEMORY_GIB" \
    --partition "$PARTITION" --job-memory-gib "$JOB_MEMORY_GIB" \
    --env-commands "$ENV_COMMANDS" --output "$BATCH" "${@:3}"

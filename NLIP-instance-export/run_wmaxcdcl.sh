#!/usr/bin/env bash
# MatriCS job setup: module load python/3.11.7
# Usage: bash run_wmaxcdcl.sh /absolute/path/to/formula.wcnf
# solve_instance.py prints "c Total time : Ns" once, including encoding.
set -euo pipefail
# Each input has the same basename. Preserve batch/family/variant/instance.
formula=$(realpath -- "${1:?Supply the original formula.wcnf path}")
task=${formula%/*}
batch_root=${task%/*/*/*/*}
out=${NLIP_OUTPUT_ROOT:-/scratch/${USER:?}/nlip-wmaxcdcl}
repo=${NLIP_REPO:-/scratch/scherif/NLIP/AIJ/repo}
python=${NLIP_PYTHON:-/scratch/scherif/solvers/nlip-python311/bin/python}
solver=${NLIP_WMAXCDCL:-/scratch/jzhang/SATSolvers/WMaxCDCL_MSE26/bin/wmaxcdcl_static}
unset PYTHONHOME
exec "$python" -B "$repo/NLIP-instance-export/solve_instance.py" "$formula" \
    --repo "$repo" --solver WMAXCDCL --executable "$solver" \
    --output "$out/${task#"$batch_root/"}"

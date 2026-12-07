#!/usr/bin/env bash
set -euo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# The outer test runner supplies one exported WCNF path as $1.
PYTHON=${AIJ_PYTHON:-/users/scherif/ComputeSpace/solvers/nlip-python311/bin/python}
SOLVER=${NLIP_WMAXCDCL:-/scratch/jzhang/SATSolvers/WMaxCDCL_MSE26/bin/wmaxcdcl_static}
exec "$PYTHON" "$HERE/solve_instance.py" "${1:?Supply one exported WCNF}" \
    --solver WMAXCDCL --command "$SOLVER" -verb=0

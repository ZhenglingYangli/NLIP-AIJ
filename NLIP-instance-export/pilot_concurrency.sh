#!/bin/bash
#SBATCH --job-name=nlip-pilot-30-60
#SBATCH --partition=bigmem-amd
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=60
#SBATCH --hint=nomultithread
#SBATCH --exclusive
#SBATCH --mem=970G
#SBATCH --time=00:45:00
#SBATCH --output=nlip-pilot-%j.log
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit from the repository root}/NLIP-instance-export"
module load python/3.11.7
unset PYTHONHOME UWRFLAGS
PY=${NLIP_PYTHON:-/users/scherif/ComputeSpace/solvers/nlip-python311/bin/python}
DATA=${NLIP_BENCHMARK_ROOT:-/scratch/scherif/NLIP/benchmarks}
export NLIP_WMAXCDCL=/scratch/jzhang/SATSolvers/WMaxCDCL_MSE26/bin/wmaxcdcl_static
export PYTHONHASHSEED=0
test -x "$NLIP_WMAXCDCL"
root="$PWD/results/pilot/concurrency-${SLURM_JOB_ID:?}"
echo "WMaxCDCL pilot on $(hostname) at $(git rev-parse HEAD) in $root"
"$PY" convert_instances.py prepare --profile pilot --matrix optimized --families minlplib \
    --encodings oh una bin bin-d --repo .. --benchmark "$DATA" --diverse "$DATA/diverse_sat" \
    --mipo "$DATA/mipo" --seconds 60 --memory-gib 16 --workers 60 --job-memory-gib 970 \
    --output "$root/source"
"$PY" convert_instances.py run "$root/source"
failed=0
for n in 30 60; do
    "$PY" generate_scripts.py "$root/source" --output "$root/$n" --solver WMAXCDCL --workers "$n"
    "$PY" goSolver.py run "$root/$n/pilot/WMAXCDCL/source" || failed=1
done
"$PY" compare_pilot.py "$root"
exit "$failed"

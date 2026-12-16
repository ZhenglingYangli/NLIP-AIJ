#!/bin/bash
#SBATCH --job-name=nlip-pilot-30-60
#SBATCH --partition=bigmem-amd
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=60
#SBATCH --hint=nomultithread
#SBATCH --exclusive
#SBATCH --mem=970G
#SBATCH --time=01:30:00
#SBATCH --output=nlip-pilot-%j.log
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$PWD}/NLIP-instance-export"
module load python/3.11.7
unset PYTHONHOME UWRFLAGS
PY=${NLIP_PYTHON:-/users/scherif/ComputeSpace/solvers/nlip-python311/bin/python}
DATA=${NLIP_BENCHMARK_ROOT:-/scratch/scherif/NLIP/benchmarks}
export NLIP_WMAXCDCL=/scratch/jzhang/SATSolvers/WMaxCDCL_MSE26/bin/wmaxcdcl_static
export PYTHONHASHSEED=0
test -x "$NLIP_WMAXCDCL"
if [[ -z ${SLURM_JOB_ID:-} ]]; then
    root="$PWD/results/pilot/concurrency-$(date +%Y%m%d-%H%M%S-%N)"
    "$PY" convert_instances.py prepare --profile pilot --matrix optimized --families qplib mipo \
        --pilot-inputs pilot_inputs.txt --encodings oh una bin bin-d --repo .. --benchmark "$DATA" \
        --diverse "$DATA/diverse_sat" --mipo "$DATA/mipo" --seconds 120 --memory-gib 16 \
        --workers 60 --job-memory-gib 970 --output "$root/source"
    printf 'sbatch NLIP-instance-export/pilot_concurrency.sh %q\n' "$root"
    exit 0
fi
root=${1:?Prepare the pilot on the login node first}
[[ $root == "$PWD"/results/pilot/concurrency-* ]] || exit 1
echo "WMaxCDCL pilot on $(hostname) in $root"
"$PY" convert_instances.py run "$root/source"
failed=0
for round in 1 2; do
    echo "Round $round"
    order=(30 60)
    if [[ $round == 2 ]]; then order=(60 30); fi
    for n in "${order[@]}"; do
        out="$root/round-$round/$n"
        "$PY" generate_scripts.py "$root/source" --output "$out" --solver WMAXCDCL --workers "$n"
        "$PY" goSolver.py run "$out/pilot/WMAXCDCL/source" || failed=1
    done
    "$PY" compare_pilot.py "$root/round-$round" || failed=1
done
exit "$failed"

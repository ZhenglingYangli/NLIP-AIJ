#!/usr/bin/env bash
set -euo pipefail
# Slurm 会复制脚本，使用提交计划传入的路径定位工具。
: "${EXPORT_ROOT:?Use the generated submit_all.sh}"
: "${EXPORT_PYTHON:?Use the generated submit_all.sh}"
if [[ -n ${ENV_COMMANDS:-} ]]; then eval "$ENV_COMMANDS"; fi
exec "$EXPORT_PYTHON" -u "$EXPORT_ROOT/convert_instances.py" run "${1:?Missing batch directory}"

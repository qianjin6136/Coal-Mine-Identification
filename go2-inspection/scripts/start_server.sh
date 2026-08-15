#!/usr/bin/env bash
set -Eeuo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
project_root="$(cd -- "${script_dir}/.." && pwd -P)"
python_exe="${project_root}/.venv/bin/python"
installer="${project_root}/scripts/install.py"

if [[ ! -x "${python_exe}" ]]; then
    echo "GPU environment not found. Run: bash scripts/install_ubuntu.sh" >&2
    exit 1
fi
if ! "${python_exe}" -c \
    'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)'
then
    echo "GO2 Inspection requires Python 3.12. Rebuild with:" >&2
    echo "  bash scripts/install_ubuntu.sh --recreate-venv" >&2
    exit 1
fi

cd -- "${project_root}"
export LANG="${LANG:-C.UTF-8}"
export YOLO_CONFIG_DIR="${YOLO_CONFIG_DIR:-${project_root}/runtime_data}"

if ! "${python_exe}" "${installer}" --verify; then
    echo "GPU environment verification failed. Repair it with:" >&2
    echo "  bash scripts/install_ubuntu.sh" >&2
    exit 1
fi

host="${GO2_HOST:-0.0.0.0}"
port="${GO2_PORT:-8000}"
exec "${python_exe}" -m uvicorn app.api:app --host "${host}" --port "${port}"

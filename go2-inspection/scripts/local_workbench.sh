#!/usr/bin/env bash
set -euo pipefail
# ROS 工作区可能通过 PYTHONPATH 注入与本服务无关的系统包。
unset PYTHONPATH
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
python=.venv-workbench/bin/python
case "${1:-}" in
    install)
        python3.12 -m venv .venv-workbench
        "$python" -m pip install -e . 'opencv-python-headless>=4.14,<5'
        ;;
    start)
        if [[ ! -x "$python" ]]; then
            echo "请先运行 bash scripts/local_workbench.sh install" >&2
            exit 1
        fi
        exec "$python" -m uvicorn app.api:app --host "${GO2_HOST:-127.0.0.1}" --port "${GO2_PORT:-8000}"
        ;;
    *)
        echo "用法：bash scripts/local_workbench.sh {install|start}" >&2
        exit 2
        ;;
esac

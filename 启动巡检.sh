#!/usr/bin/env bash
cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1
exec bash go2-inspection/scripts/inspection.sh start

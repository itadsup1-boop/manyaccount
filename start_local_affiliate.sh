#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PY="${SCRIPT_DIR}/../TiktokNews/.venv/bin/python"
PORT="${1:-8765}"

exec "${VENV_PY}" "${SCRIPT_DIR}/local_affiliate_server.py" --host 127.0.0.1 --port "${PORT}"

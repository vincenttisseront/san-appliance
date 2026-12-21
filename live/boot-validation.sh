#!/bin/bash
# Build 24.04 live boot-validation fixtures and run Batch A QEMU scenarios.
# The 26.04 installer image is not started.
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then
    printf 'boot-validation: run as root\n' >&2
    exit 1
fi
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
exec python3 "$ROOT/boot-validation/run.py"

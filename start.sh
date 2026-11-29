#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
    echo "Usage: ./start.sh [--port PORT]   (default: 8770)"
    echo "First run installs the models and environments. Stop with Ctrl+C."
    exit 0
fi
if (( $# > 0 )); then
    if [[ $# != 2 || $1 != --port || ! $2 =~ ^[0-9]{1,5}$ ]] || (( 10#$2 < 1 || 10#$2 > 65535 )); then
        echo "Usage: ./start.sh [--port PORT] (1–65535)" >&2
        exit 2
    fi
fi
export UTAWEAVE_RUNTIME
UTAWEAVE_RUNTIME=$(realpath -m "${UTAWEAVE_RUNTIME:-$root/.runtime}")
if [[ ! -f $UTAWEAVE_RUNTIME/active.json ]]; then "$root/install.sh"; fi
exec "${PYTHON:-python3}" "$root/scripts/setup_runtime.py" start "$@"

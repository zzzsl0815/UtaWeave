#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
    echo "Usage: ./install.sh [--reuse /path/to/web.local.json]"
    echo "UTAWEAVE_RUNTIME selects the install directory; PYTHON selects Python 3.11/3.12."
    exit 0
fi
if (( $# > 0 )) && [[ $# != 2 || $1 != --reuse ]]; then
    echo "Usage: ./install.sh [--reuse CONFIG]" >&2
    exit 2
fi
export UTAWEAVE_RUNTIME
UTAWEAVE_RUNTIME=$(realpath -m "${UTAWEAVE_RUNTIME:-$root/.runtime}")
python=${PYTHON:-python3}
"$python" -c 'import sys; assert (3,11) <= sys.version_info[:2] <= (3,12), "Use Python 3.11 or 3.12"'
mkdir -p "$UTAWEAVE_RUNTIME"
exec 9>"$UTAWEAVE_RUNTIME/install.lock"
flock 9
if [[ $# == 2 ]]; then
    exec "$python" "$root/scripts/setup_runtime.py" reuse --config "$2"
fi
for exe in git curl; do command -v "$exe" >/dev/null || { echo "Missing $exe" >&2; exit 1; }; done
weights="$root/weights/v134-step2427/lora_weights.safetensors"
if [[ ! -f $weights || $(wc -c < "$weights") -lt 1024 ]]; then
    git -C "$root" lfs pull --include='weights/v134-step2427/*'
fi
"$python" "$root/scripts/bootstrap_upstreams.py" --out "$UTAWEAVE_RUNTIME/vendor"
"$python" "$root/scripts/download_models.py" --root "$UTAWEAVE_RUNTIME/models"
for profile in web render; do
    venv="$UTAWEAVE_RUNTIME/$profile"
    [[ -x $venv/bin/python ]] || "$python" -m venv "$venv"
    pip=("$venv/bin/python" -m pip --disable-pip-version-check)
    "${pip[@]}" install --upgrade 'pip>=24' 'wheel' 'setuptools>=69,<72'
    "${pip[@]}" install --index-url "${TORCH_INDEX_URL:-https://download.pytorch.org/whl/cu128}" \
        'torch==2.8.0' 'torchaudio==2.8.0' 'torchvision==0.23.0'
    if [[ $profile == web ]]; then
        "${pip[@]}" install -c "$root/configs/torch-constraints.txt" -r "$root/requirements-reference.txt" "$root[ui,audit]"
    else
        "${pip[@]}" install -c "$root/configs/torch-constraints.txt" -r "$root/requirements-render.txt" "$root"
    fi
done
"$UTAWEAVE_RUNTIME/web/bin/python" "$root/scripts/setup_runtime.py" configure

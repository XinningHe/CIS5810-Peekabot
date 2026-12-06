#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$repo"
workstation="$repo/.active-perception"
atlas_checkout="$repo/vendor/robotics"
atlas_root="$atlas_checkout/Atlas"
live_python="$repo/.venv-runtime/bin/python"
map_revision=9d1db2dd728bd8a10e74b15d2eb646e1bf933791
export ATLAS_PYTHON=${ATLAS_PYTHON:-"$workstation/atlas-venv/bin/python"}
export MAPANYTHING_PYTHON=${MAPANYTHING_PYTHON:-"$workstation/map-venv/bin/python"}
export MAPANYTHING_SOURCE=${MAPANYTHING_SOURCE:-"$workstation/map-anything"}
export MAPANYTHING_MODEL=${MAPANYTHING_MODEL:-"$MAPANYTHING_SOURCE/checkpoints/map-anything-apache"}
export MAPANYTHING_REVISION=${MAPANYTHING_REVISION:-"$map_revision"}
export TORCH_HOME=${TORCH_HOME:-"$workstation/torch"}

# Use the exact gitlink recorded by Peekabot; never switch a developer's sibling clone.
sync_atlas() {
    local git_bin=git
    if [[ -x "$HOME/miniforge3/bin/git" ]]; then
        git_bin="$HOME/miniforge3/bin/git"
        export PATH="$HOME/miniforge3/bin:$PATH"
    fi
    # Refuse local tracked/untracked edits instead of discarding them.
    if [[ -e "$atlas_checkout/.git" ]] && [[ -n $("$git_bin" -C "$atlas_checkout" status --porcelain) ]]; then
        printf 'Atlas submodule has local changes; commit or save them before updating.\n' >&2
        exit 1
    fi
    "$git_bin" submodule update --init --checkout -- vendor/robotics
    local expected actual
    expected=$("$git_bin" ls-tree HEAD vendor/robotics | awk '{print $3}')
    actual=$("$git_bin" -C "$atlas_checkout" rev-parse HEAD)
    if [[ -z "$expected" || "$actual" != "$expected" ]]; then
        printf 'Atlas revision mismatch; update the demo checkout.\n' >&2
        exit 1
    fi
    printf 'Atlas demo revision: %s\n' "$actual"
}

bind_atlas_source() {
    "$1" - "$atlas_root" <<'PY'
from pathlib import Path
import sys
import sysconfig
root = Path(sys.argv[1]).resolve() / "src"
Path(sysconfig.get_path("purelib"), "atlas-workstation.pth").write_text(
    "import sys; sys.path.insert(0, " + repr(str(root)) + ")\n")
PY
}

check_python() {
    "$1" "$repo/scripts/workstation_platform.py" --check
}

ensure_venv() {
    if [[ ! -x "$1/bin/python" ]]; then
        "$bootstrap_python" -m venv "$1"
    fi
    check_python "$1/bin/python"
}

install_atlas() {
    "$1" - "$atlas_root" "$2" <<'PY'
from pathlib import Path
import subprocess
import sys
import sysconfig
import tomllib

root = Path(sys.argv[1]).resolve()
project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
requirements = list(project["dependencies"])
if sys.argv[2] == "geometry":
    requirements.extend(project["optional-dependencies"]["dev"])
    requirements.extend(["numpy==1.26.4", "opencv-python==4.11.0.86"])
subprocess.run([sys.executable, "-m", "pip", "install", *requirements], check=True)
Path(sysconfig.get_path("purelib"), "atlas-workstation.pth").write_text(
    "import sys; sys.path.insert(0, " + repr(str(root / "src")) + ")\n")
PY
}

pinned_checkout() {
    local url=$1 path=$2 revision=$3
    if [[ ! -e "$path" ]]; then
        mkdir -p "$(dirname -- "$path")"
        git clone --filter=blob:none --no-checkout "$url" "$path"
        git -C "$path" checkout --detach "$revision"
    fi
    if [[ $(git -C "$path" rev-parse HEAD) != "$revision" ]] || ! git -C "$path" diff --quiet HEAD --; then
        printf 'Expected clean source at %s, revision %s\n' "$path" "$revision" >&2
        exit 1
    fi
}

verify_weight() {
    local actual
    actual=$("$live_python" - "$1" <<'PY'
import hashlib
import sys
with open(sys.argv[1], "rb") as source:
    print(hashlib.file_digest(source, "sha256").hexdigest())
PY
    )
    if [[ ${actual%% *} != "$2" ]]; then
        printf 'Checksum mismatch for %s\n' "$1" >&2
        exit 1
    fi
}

download_weight() {
    local url=$1 path=$2 hash=$3
    if [[ ! -f "$path" ]]; then
        mkdir -p "$(dirname -- "$path")"
        curl --fail --location --retry 3 --output "$path.part" "$url"
        verify_weight "$path.part" "$hash"
        mv "$path.part" "$path"
    fi
    verify_weight "$path" "$hash"
}

install_torchreid() {
    local source="$workstation/torchreid" build
    pinned_checkout https://github.com/KaiyangZhou/deep-person-reid.git "$source" \
        f8cd150fdf77e8d9e1ed143b7f308c2c609ded50
    build=$(mktemp -d "$workstation/torchreid-build.XXXXXXXX")
    (
        trap 'rm -rf -- "$build"' EXIT
        git -C "$source" archive HEAD | tar -x -C "$build"
        "$live_python" - "$build/setup.py" <<'PY'
from pathlib import Path
import sys

setup = Path(sys.argv[1])
source = setup.read_text()
optional_extension = "ext_modules=cythonize(ext_modules)"
if source.count(optional_extension) != 1:
    raise RuntimeError("Unexpected Torchreid build script")
# The Cython extension accelerates offline rank evaluation. FeatureExtractor
# uses the upstream Python implementation and requires no native extension.
setup.write_text(source.replace(optional_extension, "ext_modules=[]"))
PY
        "$live_python" -m pip install -c "$constraints" --no-build-isolation "$build"
    )
}

case ${1:-launch} in
setup)
    if [[ $# -gt 2 || ( $# -eq 2 && $2 != --with-offline-models ) ]]; then
        printf 'Usage: bash scripts/workstation.sh setup [--with-offline-models]\n' >&2
        exit 2
    fi
    offline_models=${2:-}
    bootstrap_python=${PYTHON311:-python3.11}
    check_python "$bootstrap_python"
    selected=$("$bootstrap_python" "$repo/scripts/workstation_platform.py" --profile)
    read -r platform_profile torch_version vision_version torch_index <<< "$selected"
    printf 'Dependency profile: %s\n' "$platform_profile"
    if [[ "$offline_models" == "--with-offline-models" && "$platform_profile" != "mac-arm64" ]]; then
        printf 'Optional offline reconstruction setup is currently Apple Silicon only. Use the imported-scene demo without this flag.\n' >&2
        exit 1
    fi
    sync_atlas
    if [[ ! -f "$atlas_root/pyproject.toml" ]]; then
        printf 'Atlas submodule is required at %s.\n' "$atlas_root" >&2
        exit 1
    fi
    ensure_venv "$repo/.venv-runtime"
    ensure_venv "$(dirname -- "$(dirname -- "$ATLAS_PYTHON")")"

    mkdir -p "$workstation"
    constraints="$workstation/live-constraints.txt"
    printf '%s\n' "torch==$torch_version" "torchvision==$vision_version" 'numpy==1.26.4' 'opencv-python==4.11.0.86' > "$constraints"
    native_torch=("torch==$torch_version" "torchvision==$vision_version")
    if [[ "$torch_index" != "pypi" ]]; then
        "$live_python" -m pip install --index-url "$torch_index" "${native_torch[@]}"
    fi
    "$live_python" -m pip install -c "$constraints" wheel 'setuptools>=68' 'numpy==1.26.4' \
        "${native_torch[@]}" 'opencv-python==4.11.0.86' 'Cython>=3,<4' \
        'scipy>=1.11,<2' 'h5py>=3,<4' 'yacs>=0.1.8,<1' 'gdown>=5,<7' 'tb-nightly==2.21.0a20251023' \
        -e '.[test,video,web,yolo]'
    install_torchreid
    "$live_python" -m pip check
    "$live_python" - <<'PY'
import cv2
import numpy as np
import torch
import torchvision
from torchreid.utils import FeatureExtractor
assert torch.from_numpy(np.ones(1, dtype=np.float32)).item() == 1
assert torchvision.ops.nms(torch.tensor([[0., 0., 1., 1.]]), torch.tensor([1.]), .5).numel() == 1
print("Runtime imports and CPU NMS passed:", torch.__version__, torchvision.__version__, cv2.__version__)
PY

    install_atlas "$ATLAS_PYTHON" geometry
    "$ATLAS_PYTHON" -m pip check
    download_weight https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo11n.pt \
        "$repo/yolo11n.pt" 0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1
    download_weight https://huggingface.co/kaiyangzhou/osnet/resolve/a5c5cc037c24235cda3b21085b93ad77c9616224/osnet_x0_25_msmt17_combineall_256x128_amsgrad_ep150_stp60_lr0.0015_b64_fb10_softmax_labelsmooth_flip_jitter.pth \
        "$repo/.venv-runtime/models/osnet_x0_25_msmt17.pth" cf55163d78fc44c62c82f85ab62d39f10438679b5abe8c698ae08cfa84aa6e18
    if [[ "$offline_models" == "--with-offline-models" ]]; then
        ensure_venv "$(dirname -- "$(dirname -- "$MAPANYTHING_PYTHON")")"
        pinned_checkout https://github.com/facebookresearch/map-anything.git "$MAPANYTHING_SOURCE" "$MAPANYTHING_REVISION"
        pinned_checkout https://github.com/facebookresearch/dinov2.git \
            "$TORCH_HOME/hub/facebookresearch_dinov2_main" 7764ea0f912e53c92e82eb78a2a1631e92725fc8
        "$MAPANYTHING_PYTHON" -m pip install 'torch==2.9.1' 'torchvision==0.24.1' \
            'torchaudio==2.9.1' 'numpy==2.4.6' -e "$MAPANYTHING_SOURCE"
        install_atlas "$MAPANYTHING_PYTHON" reconstruction
        "$MAPANYTHING_PYTHON" -m pip check

        pinned_checkout https://github.com/DepthAnything/Depth-Anything-V2.git \
            "$repo/.depth-models/source" a561b849ebae10a6f5ef49e26c83cbbcd36c71bf
        download_weight https://huggingface.co/depth-anything/Depth-Anything-V2-Metric-Hypersim-Small/resolve/3bc65d4e14a6786a61acec16453c50e12bf5f338/depth_anything_v2_metric_hypersim_vits.pth \
            "$repo/.depth-models/depth_anything_v2_metric_hypersim_vits.pth" b782898d8a3e8be1f639de33837ed85e9b4b73e40f8f5e5cd99067588d722545
        map_hub=https://huggingface.co/facebook/map-anything-apache/resolve/00f9c245bbcb60522d1ed7f9e9d88462c6e3f38a
        download_weight "$map_hub/config.json" "$MAPANYTHING_MODEL/config.json" \
            65701d09d99ed37a21d295f0d138978b3d584ab3bccdbcb4a2853da212b676c5
        download_weight "$map_hub/model.safetensors" "$MAPANYTHING_MODEL/model.safetensors" \
            fa06c0fdccefc5048e072c85935d5789b1e36b307f3859033c17f9dcb9fd5201
    fi
    ;;
launch)
    if [[ ! -x "$live_python" ]]; then
        printf 'Run bash scripts/workstation.sh setup first.\n' >&2
        exit 1
    fi
    check_python "$live_python"
    sync_atlas
    if [[ ! -x "$ATLAS_PYTHON" ]]; then
        printf 'Run bash scripts/workstation.sh setup first (Atlas environment missing).\n' >&2
        exit 1
    fi
    check_python "$ATLAS_PYTHON"
    # Existing editable installs or inherited PYTHONPATH can point at a sibling clone.
    # Prepend the pinned source for this process and all worker subprocesses.
    export PYTHONPATH="$atlas_root/src${PYTHONPATH:+:$PYTHONPATH}"
    bind_atlas_source "$ATLAS_PYTHON"
    if [[ -x "$MAPANYTHING_PYTHON" ]]; then bind_atlas_source "$MAPANYTHING_PYTHON"; fi
    "$ATLAS_PYTHON" - "$atlas_root" <<'PY'
from pathlib import Path
import sys
import atlas.perception.demo_search as search
root = Path(sys.argv[1]).resolve() / "src"
if not Path(search.__file__).resolve().is_relative_to(root):
    raise SystemExit("Atlas import is not the pinned demo source: " + search.__file__)
PY
    if [[ "$(uname -s)" == "Linux" ]] && ! compgen -G '/dev/video*' >/dev/null; then
        printf 'Warning: no /dev/video* camera detected. WSL2 needs a working webcam passthrough for the live demo.\n' >&2
    fi
    export HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
    exec "$live_python" -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port "${PORT:-8000}" --workers 1
    ;;
*)
    printf 'Usage: bash scripts/workstation.sh [setup [--with-offline-models]|launch]\n' >&2
    exit 2
    ;;
esac

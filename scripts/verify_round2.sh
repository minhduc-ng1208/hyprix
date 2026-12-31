#!/usr/bin/env bash
set -euo pipefail

IMAGE_TAG="${1:-vnpt-harness:v1}"
IMPORT_PATH="$(python3 -c "import json; print(json.load(open('submission.json'))['agent_import_path'])")"
PKG_DIR="${IMPORT_PATH%%.*}"

echo "[1/6] Building Docker image ${IMAGE_TAG} (linux/amd64)..."
docker build --platform linux/amd64 -t "${IMAGE_TAG}" .

echo "[2/6] Verifying restricted Round 2 runtime (offline, read-only, uid 65534)..."
docker run --rm --network none --read-only --user 65534:65534 \
  --tmpfs /tmp:size=1g --tmpfs /work:size=1g -e HOME=/work \
  --cap-drop ALL --security-opt no-new-privileges --memory 4g --cpus 2 \
  -e LITELLM_LOCAL_MODEL_COST_MAP=True --entrypoint python "${IMAGE_TAG}" -c "
import importlib, importlib.metadata, platform
from harbor.agents.base import BaseAgent
m, c = '${IMPORT_PATH}'.split(':')
cls = getattr(importlib.import_module(m), c)
assert issubclass(cls, BaseAgent), 'agent class must subclass BaseAgent'
print('OK', platform.python_version(), 'harbor', importlib.metadata.version('harbor'))
"

echo "[3/6] Inspecting architecture and WORKDIR..."
INSPECT_OUT="$(docker image inspect -f '{{.Architecture}} {{.Config.WorkingDir}}' "${IMAGE_TAG}")"
echo "    ${INSPECT_OUT}"
WORKDIR_PATH="${INSPECT_OUT#* }"

echo "[4/6] Checking no secrets inside image..."
docker run --rm --network none --entrypoint sh "${IMAGE_TAG}" -c "
  if find ${WORKDIR_PATH} -name '.env*' -o -name 'api-keys.json' | grep -q .; then
    echo 'ERROR: secret file found in image!' >&2
    exit 1
  fi
"

echo "[5/6] Building code.zip (only required files) and verifying source parity..."
if [ -f bao_cao_ky_thuat.pdf ]; then
  rm -f code.zip
  zip -r code.zip submission.json "${PKG_DIR}" Dockerfile requirements.txt README.md bao_cao_ky_thuat.pdf \
    -x '*/__pycache__/*' '*.pyc'
  IMAGE_HASHES="$(docker run --rm --network none --entrypoint python "${IMAGE_TAG}" -c "
import hashlib, pathlib
root = pathlib.Path('${WORKDIR_PATH}/${PKG_DIR}')
for p in sorted(root.rglob('*')):
    if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc':
        print(hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to('${WORKDIR_PATH}').as_posix())
")"
  ZIP_HASHES="$(python3 -c "
import hashlib, zipfile
with zipfile.ZipFile('code.zip') as zf:
    names = sorted(n for n in zf.namelist() if n.startswith('${PKG_DIR}/') and not n.endswith('/'))
    for n in names:
        print(hashlib.sha256(zf.read(n)).hexdigest(), n)
")"
  if [ "${IMAGE_HASHES}" != "${ZIP_HASHES}" ]; then
    echo "ERROR: ${PKG_DIR}/ differs between code.zip and Docker image!" >&2
    exit 1
  fi
  echo "    Source parity OK."
else
  echo "    WARNING: bao_cao_ky_thuat.pdf not found — skipped code.zip creation."
fi

echo "[6/6] Exporting image.tar.gz and checking sizes..."
docker save "${IMAGE_TAG}" | gzip > image.tar.gz
IMG_SIZE="$(wc -c < image.tar.gz)"
if [ "${IMG_SIZE}" -gt $((2 * 1024 * 1024 * 1024)) ]; then
  echo "ERROR: image.tar.gz exceeds 2 GB limit (${IMG_SIZE} bytes)!" >&2
  exit 1
fi
echo "    image.tar.gz: ${IMG_SIZE} bytes"

if [ -f code.zip ]; then
  ZIP_SIZE="$(wc -c < code.zip)"
  if [ "${ZIP_SIZE}" -gt $((1024 * 1024 * 1024)) ]; then
    echo "ERROR: code.zip exceeds 1 GB limit (${ZIP_SIZE} bytes)!" >&2
    exit 1
  fi
  echo "    code.zip: ${ZIP_SIZE} bytes"
  sha256sum image.tar.gz code.zip
else
  sha256sum image.tar.gz
fi

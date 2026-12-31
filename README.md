# VNPT AI Hackathon 2026 — Track 2 Harness (`vnpt_harness`)

Harbor `BaseAgent` harness (`vnpt_harness.agent:VNPTAgent`) điều khiển 3 mô hình BTC VNPT AI (`v-flash`, `v-swift`, `v-pro`) cho các task CLI, web app, tài liệu/ảnh và GUI.

## Yêu cầu

- Python `>=3.12`
- `harbor==0.27.0`
- `openai>=1.50.0`
- `pillow>=10.0.0`

## Chạy ở Vòng 1 (Public)

Cài editable vào virtualenv của starter kit (đứng trong `vnptai-track2-kit-public-100/kit`):

```bash
pip install -e ../..
track2 doctor
track2 run -p tasks/examples --agent-import-path vnpt_harness.agent:VNPTAgent -n 2 --job-name eval_v0
python ../../scripts/eval_examples.py jobs/eval_v0
```

Chạy batch chính thức:

```bash
track2 batch run --batch-id b0001 --agent-import-path vnpt_harness.agent:VNPTAgent -n 2
track2 submit pack b0001
```

## Đóng gói & tự kiểm ở Vòng 2 (WSL / Linux)

Dựng image từ mã nguồn trong `code.zip`:

```bash
docker build --platform linux/amd64 -t vnpt-harness:v1 .
```

Tự kiểm dưới giới hạn runtime Vòng 2 (offline, read-only, `uid 65534`, 2 vCPU, 4 GB RAM):

```bash
docker run --rm --network none --read-only --user 65534:65534 \
  --tmpfs /tmp:size=1g --tmpfs /work:size=1g -e HOME=/work \
  --cap-drop ALL --security-opt no-new-privileges --memory 4g --cpus 2 \
  -e LITELLM_LOCAL_MODEL_COST_MAP=True --entrypoint python vnpt-harness:v1 -c "
import importlib, importlib.metadata, platform
from harbor.agents.base import BaseAgent
m, c = 'vnpt_harness.agent:VNPTAgent'.split(':')
cls = getattr(importlib.import_module(m), c)
assert issubclass(cls, BaseAgent)
print('OK', platform.python_version(), 'harbor', importlib.metadata.version('harbor'))
"
docker image inspect -f '{{.Architecture}} {{.Config.WorkingDir}}' vnpt-harness:v1
docker save vnpt-harness:v1 | gzip > image.tar.gz
```

Hoặc chạy kịch bản tự động đầy đủ (trong repo gốc):

```bash
bash scripts/verify_round2.sh vnpt-harness:v1
```

---
description: Packaging, Docker image, code.zip, technical report, verification, and submission constraints for Round 1 and Round 2.
---

# Packaging & Submission Constraints

Nguồn: `vnptai-track2-kit-public-100/kit/README.md` và `Tài_liệu_mô_tả_phương_thức_nộp_bài_Track_2_The_Builder_Vòng_2.pdf`.

## 1. Vòng 1 (Public — lệnh `track2`)

- Chỉ dùng các cờ có trong `track2 run --help`, `track2 batch run --help`, `track2 batch resume --help`.
- Kiểm môi trường trước khi chạy batch: `track2 doctor`.
- Một batch là **một lượt chạy liền** qua bộ task (mỗi task public đúng 1 lượt). Không ghép lượt giữa nhiều batch; task có ≥2 lượt làm **cả batch bị từ chối**.
- Bị ngắt giữa chừng → dùng `track2 batch resume <batch-id>`, **không** chạy batch mới để bù.
- Đóng gói: `track2 submit pack <batch-id>` → `batch_<batch-id>.zip`.
- Giới hạn: tối đa **200 MB** / gói, tối đa **5 lần nộp / ngày** (giờ Việt Nam).
- Bảng xếp hạng lấy điểm cao nhất của các batch đã chấm. Mã batch đã qua bước nhận thì không nộp lại được.

## 2. Vòng 2 (Private Test) — Lịch & Hình thức nộp

- Nhận bài: **duy nhất ngày 31/12/2026, từ 00:00 đến 23:59**. Sau 23:59 không sửa/bổ sung được.
- Nộp tối đa **3 lần**; chỉ **lần nộp cuối** được tính.
- Nộp 2 file lên Google Drive (chia sẻ *"Bất kỳ ai có đường liên kết"*, quyền xem): `code.zip` và `image.tar.gz`.
- Điền link file (`https://drive.google.com/file/d/...`, **không** dùng link thư mục) + mã `sha256` của từng file lên portal.
- Không xóa/thay file trên Drive sau khi nộp (lệch `sha256` sẽ không được chấm).

## 3. Cấu trúc bắt buộc của `code.zip` (tối đa 1 GB)

| Thành phần | Bắt buộc | Yêu cầu |
|---|---|---|
| `submission.json` (ở gốc ZIP) | Có | `{"agent_import_path": "<goi>.<module>:<LopAgent>"}` |
| Mã nguồn harness | Có | **Khớp từng file** với mã trong `WORKDIR` của image |
| `Dockerfile` | Có | Đúng Dockerfile đã dùng để build `image.tar.gz` |
| `requirements.txt` hoặc `pyproject.toml` | Có | Phải có `harbor==0.27.0` |
| `README.md` | Có | Cách dựng image từ mã nguồn |
| `bao_cao_ky_thuat.pdf` (ở gốc ZIP) | Có | Tối đa **5 trang** |

- Nội dung bắt buộc của `bao_cao_ky_thuat.pdf` (≤5 trang):
  1. Thông tin đội (email đăng ký, tên đội, thành viên).
  2. Tổng quan harness (kiến trúc, luồng xử lý, cách dùng 3 model, cách tương tác môi trường).
  3. Thành phần bên ngoài (mã nguồn mở/framework, phiên bản, giấy phép, phần đội tự phát triển).
  4. Kết quả vòng 1 (điểm vòng public).
  5. Cam kết (chỉ dùng 3 model BTC qua gateway BTC; không dùng AI/dịch vụ khác; không ghi sẵn đáp án).

## 4. Yêu cầu bắt buộc của `image.tar.gz` (tối đa 2 GB)

- Đúng **1 image** trong `image.tar.gz`.
- Kiến trúc: **`linux/amd64`**.
- Nền: Python **3.12** (khuyến nghị `python:3.12-slim-bookworm`).
- Cài sẵn **`harbor==0.27.0`** và toàn bộ dependency (offline runtime).
- Bắt buộc đặt **`WORKDIR`**. Mã harness nằm ngay trong `WORKDIR` theo đường dẫn `agent_import_path` và đọc được bởi `uid 65534`.
- Tên image: không bắt đầu bằng `btc-` hoặc `doi/`, không dùng tên image chuẩn (`python`, `ubuntu`, ...). Ví dụ hợp lệ: `harness:v1`.
- **Không dùng `VOLUME`**.
- `ENTRYPOINT` / `CMD` không cần (BTC bỏ qua và gọi theo `submission.json`).
- **Khớp từng file** giữa gói harness trong `code.zip` và gói harness trong `WORKDIR` của image.

## 5. Tự kiểm trước khi nộp Vòng 2

Trên Windows, chạy trong **WSL (Ubuntu)** (không chạy bằng PowerShell/CMD):

```bash
docker build --platform linux/amd64 -t harness:v1 .

docker run --rm --network none --read-only --user 65534:65534 \
  --tmpfs /tmp:size=1g --tmpfs /work:size=1g -e HOME=/work \
  --cap-drop ALL --security-opt no-new-privileges --memory 4g --cpus 2 \
  -e LITELLM_LOCAL_MODEL_COST_MAP=True --entrypoint python harness:v1 -c "
import importlib, importlib.metadata, platform
from harbor.agents.base import BaseAgent
m, c = '<agent_import_path>'.split(':')
cls = getattr(importlib.import_module(m), c)
assert issubclass(cls, BaseAgent), 'lớp agent phải là lớp con BaseAgent'
print('OK', platform.python_version(), 'harbor', importlib.metadata.version('harbor'))
"

docker image inspect -f '{{.Architecture}} {{.Config.WorkingDir}}' harness:v1
docker save harness:v1 | gzip > image.tar.gz
sha256sum image.tar.gz code.zip
```

Kết quả mong đợi: `OK 3.12.x harbor 0.27.0` và `amd64 <WORKDIR>`.

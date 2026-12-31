---
description: Strict security rules for VNPT AI API keys, .env.team, api-keys.json, log redaction, and network boundaries.
---

# Security & Secrets Constraints

Nguồn: `VNPT-AI-Hackathon-2026_LLM-API-Integration_v1.2.pdf` (mục 4.3, 4.4), `kit/README.md`, và tài liệu nộp bài Vòng 2 (mục 2, 5, 6.1).

## 1. Bí mật không được phép lộ

- `VNPTAI_API_KEY`, `.env.team`, `api-keys.json`, và mọi token/credential tương tự.
- **Cấm** đưa các giá trị/file này vào:
  - Git repository / commit history (`.gitignore` đã chặn `api-keys.json`, `.env*`, `*.env`).
  - Mã nguồn harness, test, script, tài liệu, hoặc báo cáo kỹ thuật.
  - Log, stdout/stderr, thông báo lỗi, hoặc `trajectory.json`.
  - Docker image (`Dockerfile` chỉ `COPY` đúng thư mục mã harness, **không** `COPY .` từ gốc workspace hay thư mục kit).
  - Gói nộp `batch_<id>.zip` (Vòng 1) hoặc `code.zip` / `image.tar.gz` (Vòng 2).
- Khi `track2 submit pack` phát hiện API key trong file của job, lệnh sẽ **từ chối đóng gói**.

## 2. Cấu hình động qua runtime

- Không hardcode địa chỉ gateway (`VNPTAI_BASE_URL`), API key (`VNPTAI_API_KEY`), hoặc danh sách model cố định trong code chạy thật.
- Luôn nhận cấu hình từ `self.model_connection` (`resolved_base_url`, `api_key`) và `os.environ["VNPTAI_MODELS"]`.

## 3. Redaction & Hỗ trợ kỹ thuật

- Mọi hàm ghi log hoặc lưu `trajectory.json` phải mask/redact giá trị `api_key` (nếu có trong traceback, header, hoặc output lệnh).
- Khi báo lỗi cho BTC (`vnptai@vnpt.vn` / `088 956 1166`): gửi thời điểm, tên model, mã HTTP, nội dung `error`, và `response.id` nếu có — **không gửi API key**.
- Nếu API key bị lộ, phải báo ngay cho BTC để thu hồi.

## 4. Biên giới mạng

- Chỉ được gọi kết nối gateway của BTC (`POST /v1/chat/completions`, `GET /v1/models`).
- Không gọi mạng ngoài, không cài package runtime, không gửi dữ liệu task/log ra dịch vụ bên thứ ba.

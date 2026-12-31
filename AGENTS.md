---
description: Core constraints and conventions for the VNPT AI Hackathon 2026 Track 2 harness project.
---

# AGENTS.md — VNPT AI Hackathon 2026 (Track 2: The Builder)

Dự án xây dựng **harness** (Python 3.12, `harbor==0.27.0`) điều khiển 3 mô hình do BTC VNPT AI cung cấp để giải các task CLI, web app, tài liệu/ảnh và GUI trong môi trường container Docker cô lập.

## Nguồn quy định gốc

- `vnptai-track2-kit-public-100/kit/README.md` — Hướng dẫn starter kit & chạy/đóng gói Vòng 1
- `VNPT-AI-Hackathon-2026_LLM-API-Integration_v1.2.pdf` — Tích hợp LLM API (phiên bản 1.2, 24/12/2026)
- `Tài_liệu_mô_tả_phương_thức_nộp_bài_Track_2_The_Builder_Vòng_2.pdf` — Đóng gói, nộp bài & môi trường Vòng 2 (phiên bản 1.0, 12/2026)

## Ràng buộc chi tiết (`.agents/rules/`)

Đọc và tuân thủ đầy đủ các rule chuyên biệt trong `.agents/rules/`:

- [01-llm-api-and-models.md](.agents/rules/01-llm-api-and-models.md) — Danh sách 3 model, khác biệt thứ tự `VNPTAI_MODELS` giữa Vòng 1 & Vòng 2, `AsyncOpenAI`, tham số suy luận, ảnh/base64, tool calling, quota, mã lỗi & retry.
- [02-harness-and-sandbox.md](.agents/rules/02-harness-and-sandbox.md) — Hợp đồng `BaseAgent`, tương tác container qua `environment.*`, quy định GUI, `trajectory.json`, giới hạn container Vòng 2 (`uid 65534`, read-only FS, offline), cấm sửa kit/job.
- [03-security-and-secrets.md](.agents/rules/03-security-and-secrets.md) — Bảo mật `VNPTAI_API_KEY`, `.env.team`, `api-keys.json`, redaction trong log/trajectory, endpoint cho phép.
- [04-packaging-and-submission.md](.agents/rules/04-packaging-and-submission.md) — Quy trình đóng gói & nộp bài Vòng 1 (`track2`) và Vòng 2 (`code.zip`, `image.tar.gz`, `submission.json`, `Dockerfile`, báo cáo kỹ thuật, tự kiểm bằng WSL).

## Các nguyên tắc bất di bất dịch (Zero-Tolerance)

1. **Chỉ dùng 3 mô hình BTC qua gateway BTC**: `vnptai-hackathon-2026/v-flash`, `vnptai-hackathon-2026/v-swift`, `vnptai-hackathon-2026/v-pro`. Cấm gọi mô hình hoặc dịch vụ AI bên ngoài; cấm ghi sẵn đáp án (hardcode).
2. **Không bao giờ hardcode secret hay thứ tự model**: Đọc `self.model_connection` và `os.environ["VNPTAI_MODELS"]`. Tra cứu model theo suffix (`v-flash`, `v-swift`, `v-pro`), **không** theo chỉ số mảng `[0]`, `[1]`, `[2]`.
3. **Không làm lộ API key**: Cấm đưa `VNPTAI_API_KEY`, `.env.team`, `api-keys.json` vào git, mã nguồn, log, `trajectory.json`, Docker image, hoặc file nộp (`code.zip` / `batch_*.zip`).
4. **Chỉ thao tác container qua Harbor API**: Chỉ dùng `environment.exec`, `upload_file`, `upload_dir`, `download_file`, `download_dir`, và `self.logs_dir`. Không gọi `docker`, không đọc file trên host, không gọi mạng ngoài.
5. **Task GUI chỉ làm qua màn hình**: Chỉ dùng ảnh chụp màn hình và thao tác chuột/bàn phím.
6. **Ghi `trajectory.json` sau mỗi bước**: Phải có nội dung trả lời của model và `response.id`; không để rò rỉ key hoặc làm phình dung lượng (cắt/loại bỏ base64 ảnh thô).
7. **Không sửa file chuẩn của BTC**: Không sửa `track2.json`, `tasks/`, `RELEASE`, `CHECKSUMS.json`, `IMAGES.txt`, hoặc thư mục job đã chạy xong.
8. **Giữ đúng ràng buộc môi trường**: Python `>=3.12`, `harbor==0.27.0` exact pin, `AsyncOpenAI` (không gọi đồng bộ), tương thích container `linux/amd64` offline, read-only FS, non-root `uid 65534`, 2 vCPU, 4 GB RAM.

## Quy ước tổ chức dự án

- **`docs/` chỉ chứa các file riêng lẻ ở cấp gốc** — không tạo thư mục con lồng nhau trong `docs/` (đặt tên file mô tả rõ, ví dụ `docs/YYYY-MM-DD-<ten>.md`).

## Checklist trước khi hoàn thành thay đổi

- Thay đổi có đụng tới `track2.json`, `tasks/`, hoặc file trong `vnptai-track2-kit-public-100/` không? (Phải là **không**.)
- Có hardcode URL, API key, hoặc giả định thứ tự `VNPTAI_MODELS` không? (Phải là **không**.)
- Có lời gọi HTTP/OpenAI đồng bộ (blocking) trong `async def run(...)` không? (Phải là **không**.)
- Tham số suy luận có đúng theo từng model (`enable_thinking` cho Flash/Swift, `reasoning_effort` in `{low, medium, xhigh}` cho Pro, `max_tokens >= 8192` khi bật suy luận) không?
- Nếu thêm dependency Python mới: đã cập nhật cả `pyproject.toml` lẫn `requirements.txt` để đảm bảo đóng gói Docker offline Vòng 2 chưa?
- Các bài test liên quan đã chạy và pass chưa?

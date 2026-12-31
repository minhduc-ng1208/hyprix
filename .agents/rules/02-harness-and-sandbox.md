---
description: Constraints for the Harbor BaseAgent harness interface, container interaction, GUI tasks, trajectory logging, Round 2 runtime limits, and BTC kit immutability.
---

# Harness, Container & Sandbox Constraints

Nguồn: `vnptai-track2-kit-public-100/kit/README.md` và `Tài_liệu_mô_tả_phương_thức_nộp_bài_Track_2_The_Builder_Vòng_2.pdf` (mục 5, 6.1, 6.2).

## 1. Hợp đồng Harbor `BaseAgent`

- Package harness đặt tách biệt khỏi thư mục `vnptai-track2-kit-public-100/kit/` (tránh lộ `.env.team` khi đóng gói Vòng 2).
- Lớp agent kế thừa `harbor.agents.base.BaseAgent`, triển khai `setup()` và `run(self, instruction, environment, context)`.
- Bắt buộc khai báo hỗ trợ override gateway/key, nếu không Harbor sẽ báo lỗi `does not support inference connection overrides`:
  ```python
  MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
  capabilities = AgentCapabilities(base_url=True)
  ```
- Python `>=3.12`, pin chính xác `harbor==0.27.0`.

## 2. Tương tác với container task

- **Chỉ được dùng**: `environment.exec`, `environment.upload_file`, `environment.upload_dir`, `environment.download_file`, `environment.download_dir`.
- `exec` trong container task chạy mặc định bằng `root`; tham số `user` hoạt động như Vòng 1.
- **Cấm**: đọc file trên host, gọi lệnh `docker`, gọi bất kỳ mạng ngoài nào ngoài gateway của BTC.
- **Môi trường task ở Vòng 2 không có mạng ngoài** (không truy cập được PyPI, Debian/apt, v.v.). Nếu cần công cụ bổ sung, đóng sẵn trong image harness và đưa vào container task qua `upload_file` / `upload_dir`.
- Điểm được chấm theo **trạng thái để lại khi kết thúc lượt** (file trong `/app/output`, dữ liệu trên web app, ...), không theo lời tự báo của agent.

## 3. Quy định task GUI

- Task GUI **chỉ được giải qua màn hình**: ảnh chụp màn hình và thao tác chuột/bàn phím.
- **Cấm** gian lận bằng cách sửa trực tiếp backend/file của ứng dụng GUI khi yêu cầu là thao tác GUI — vi phạm sẽ bị loại/gỡ khỏi bảng kết quả.

## 4. `trajectory.json` bắt buộc

- Ghi `trajectory.json` vào `self.logs_dir` **sau mỗi bước** (khuyến nghị ghi atomic qua file tạm + rename).
- Phải chứa nội dung trả lời của model và `id` response (`response.id`) của từng lời gọi.
- Lượt chạy không có `trajectory.json` là **không hợp lệ**.
- Không ghi dữ liệu base64 ảnh thô quá lớn vào `trajectory.json` (dễ vượt ngưỡng 200 MB ở Vòng 1) và luôn redact `VNPTAI_API_KEY`.

## 5. Giới hạn môi trường chạy harness ở Vòng 2

- Mỗi task chạy trong 1 container harness riêng, **không có mạng ngoài** (trừ kết nối model gateway do BTC cấp).
- Hệ thống file **chỉ đọc (read-only)**, chỉ ghi được vào:
  - `/tmp` (tối đa 1 GB)
  - `/work` (tối đa 1 GB, đồng thời là `HOME`)
  - `self.logs_dir`
- Chạy bằng người dùng không phải root: **`uid 65534` (`65534:65534`)** → mã nguồn và file trong `WORKDIR` phải đọc được với uid 65534.
- Tài nguyên tối đa: **2 vCPU**, **4 GB RAM** (dữ liệu ghi vào `/tmp` và `/work` **tính vào 4 GB RAM này**).
- Thời gian tối đa mỗi task theo `task.toml` (giống vòng public).
- Toàn bộ thư viện phải cài sẵn trong Docker image; lúc chạy không thể cài thêm.

## 6. Bảo toàn kit và kết quả chạy

- **Không sửa** các file/thư mục của kit: `track2.json`, `tasks/`, `RELEASE`, `CHECKSUMS.json`, `IMAGES.txt`. Mỗi lượt ghi checksum của task; sửa task sẽ bị **0 điểm**.
- **Không sửa** thư mục job sau khi chạy (kết quả, bài làm, trajectory) — vi phạm thể lệ.

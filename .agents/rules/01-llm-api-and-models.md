---
description: Constraints for calling the VNPT AI LLM API gateway, selecting models, reasoning parameters, vision, tool calling, rate limits, and error handling.
---

# LLM API & Model Constraints

Nguồn: `VNPT-AI-Hackathon-2026_LLM-API-Integration_v1.2.pdf` và `Tài_liệu_mô_tả_phương_thức_nộp_bài_Track_2_The_Builder_Vòng_2.pdf` (mục 6.1, 6.3).

## 1. Ba mô hình được phép sử dụng

| Model key | Tên đầy đủ (`model`) | Ngữ cảnh | Suy luận | Phù hợp với |
|---|---|---|---|---|
| `v-flash` | `vnptai-hackathon-2026/v-flash` | 128K token | Bật / tắt | Lập trình, tác vụ đơn giản |
| `v-swift` | `vnptai-hackathon-2026/v-swift` | 64K token | Bật / tắt | Phần lớn tác vụ |
| `v-pro` | `vnptai-hackathon-2026/v-pro` | 64K token | 3 mức | Tác vụ phức tạp, chuỗi thao tác dài |

- Cả 3 model đều hỗ trợ: văn bản, ảnh (vision), gọi công cụ (tool calling). Suy luận mặc định **tắt**.
- **Cấm** dùng bất kỳ model hoặc dịch vụ AI nào ngoài 3 model trên.

## 2. Thứ tự `VNPTAI_MODELS` khác nhau giữa Vòng 1 và Vòng 2

- **Vòng 1** (ví dụ trong tài liệu API): `v-swift, v-flash, v-pro`
- **Vòng 2** (BTC cố định): `v-flash, v-swift, v-pro` (`model_connection.model_id` = `vnptai-hackathon-2026/v-flash`)
- **Bắt buộc**: Parse `os.environ["VNPTAI_MODELS"].split(",")` và map theo suffix (`name.split("/")[-1]`). Không bao giờ giả định thứ tự index.

## 3. Giao tiếp API & Async

- Dùng `AsyncOpenAI` (không dùng `OpenAI` đồng bộ). Các task chạy song song trong cùng tiến trình — một lời gọi đồng bộ sẽ block toàn bộ task khác.
- Endpoint hợp lệ ở Vòng 2 chỉ có: `POST /v1/chat/completions` và `GET /v1/models`. Đường dẫn khác bị từ chối.
- Đọc `base_url=self.model_connection.resolved_base_url` và `api_key=self.model_connection.api_key`.
- Dùng `"stream": False` để nhận toàn bộ câu trả lời (hoặc nếu dùng stream thì phải bật `stream_options={"include_usage": True}`).
- **Chỉ dùng một tin nhắn `system`**, đặt ở đầu mảng `messages`.
- Giới hạn ngữ cảnh tính trên **toàn bộ**: tin nhắn + ảnh + khai báo tools + reasoning + answer. Phải chủ động rút gọn lịch sử hội thoại trước khi chạm trần 64K/128K.

## 4. Điều khiển suy luận (Reasoning)

- **V Flash & V Swift**: truyền `extra_body={"chat_template_kwargs": {"enable_thinking": True | False}}` (với HTTP trực tiếp, đặt `chat_template_kwargs` ở cấp ngoài cùng của JSON).
- **V Pro**: truyền `reasoning_effort` với giá trị `"low"`, `"medium"`, hoặc `"xhigh"`. Bỏ trống để tắt. **Không hỗ trợ** `minimal`, `high`, `max`.
- Các tham số ngoài chuẩn OpenAI (`top_k`, `repetition_penalty`, `chat_template_kwargs`) phải đặt trong `extra_body` khi dùng SDK `openai`.
- Khi **bật suy luận**, đặt `max_tokens >= 8192` vì token suy luận tính vào `max_tokens`.
- Nếu `content` rỗng/`None` và `finish_reason == "length"`: phần suy luận đã dùng hết `max_tokens` → phải tăng `max_tokens`, giảm mức suy luận, hoặc tắt suy luận rồi gọi lại.

## 5. Gửi ảnh (Vision)

- Mã hóa base64 với đúng MIME type (`data:image/png;base64,...` hoặc `data:image/jpeg;base64,...`).
- Đặt ảnh trong tin nhắn `user` hoặc `tool`. **Không đặt ảnh trong tin nhắn `system`**.
- Ước tính chi phí: ~1 token / 1.024 px (ảnh `1920x1080` ≈ 2.000 token). Nên crop/resize trước khi gửi và giới hạn số ảnh cũ giữ lại trong context.

## 6. Gọi công cụ (Tool Calling)

- Ở chế độ `auto`, model (đặc biệt `v-flash`) có thể trả lệnh dạng text thay vì `tool_calls`. Nếu bước đó bắt buộc gọi tool, đặt `tool_choice="required"`.
- `function.arguments` do model sinh có thể sai JSON hoặc sai tên tham số → luôn validate và trả thông báo lỗi có cấu trúc dưới dạng `role: "tool"` thay vì để crash.
- **Giữ nguyên** tin nhắn `assistant` có `tool_calls` trong lịch sử. Mỗi `tool_call_id` phải có **đúng một** tin nhắn `tool` trả lời.
- Khi rút gọn ngữ cảnh (compaction), **tuyệt đối không** tách rời cặp `assistant(tool_calls)` và các tin nhắn `tool` tương ứng (sẽ gây lỗi 400/500).

## 7. Hạn mức (Quota) & Retry

| Hạn mức | Vòng 1 (chung toàn key/đội) | Vòng 2 (riêng từng task) |
|---|---|---|
| Request / phút | 20 req/phút | 30 req/phút |
| Token / phút | 200.000 token/phút (tỉ lệ 6:5:4 khi dùng cả 3) | 300.000 token/phút |
| Đồng thời | Phụ thuộc `-n` | Tối đa 5 req đồng thời / task |
| Tổng token | 150M/ngày (60M Flash / 50M Swift / 40M Pro) | Theo phản hồi thành công (429/5xx/mất kết nối không tính token) |

- **Timeout bắt buộc**: Đặt `timeout` cho mỗi request (ví dụ `120` giây). Không dùng mặc định 10 phút của SDK `openai` vì mỗi task tối đa chỉ ~10 phút.
- Tính cả thời gian retry vào ngân sách thời gian của task (`timeout=120, max_retries=2` có thể tốn tới 6 phút).
- **Xử lý mã lỗi**:
  - `400 bad_request`: vượt context → rút gọn lịch sử / giảm ảnh.
  - `400 invalid_request` / `IDG-00000418` / `policy_service_error`: kiểm tra request/key/model.
  - `403 IDG-00000403`: key không có quyền dùng model → đối chiếu tên model.
  - `404`: sai endpoint hoặc sai API key.
  - `429`: vượt quota → chờ (lưu ý backoff vài giây của SDK thường chưa qua phút mới) rồi gọi lại.
  - `500`: **không chắc là lỗi server** — tham số sai cũng trả 500. Luôn đọc `error.message` trước khi retry.
  - `503`: gián đoạn tạm thời → chờ rồi gọi lại.
- Ở **Vòng 1**, để `track2 batch` tự động retry lỗi gateway (tối đa 2 lần), chỉ bubble đúng tên lớp lỗi (`ServiceUnavailableError`, `InternalServerError`, `APIConnectionError`, `RateLimitError`) nếu quyết định bỏ lượt; **tuy nhiên** ở **Vòng 2**, BTC **không** retry lỗi gateway (429, 5xx, mất kết nối) hay timeout — do đó harness **phải tự bắt `openai.APIError`**, phục hồi/chuyển model hoặc backoff an toàn trong ngân sách thời gian để không bị 0 điểm.

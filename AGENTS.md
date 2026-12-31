# AGENTS.md — Quy tắc làm việc cho AI Agent

## 1. Quy trình Git & Pull Request (Bắt buộc)
- Luôn tạo và làm việc trên nhánh mới (ví dụ: `feat/...`, `fix/...`, `chore/...`), **tuyệt đối không** push trực tiếp vào `main` hoặc `master`.
- Chỉ dừng ở mức chuẩn bị thay đổi và mở Pull Request (hoặc tóm tắt commit/diff để chủ repo tự thao tác).
- **Tuyệt đối không** tự merge PR, không chạy `git merge`, `gh pr merge`, `git push --force`, hoặc xóa/ghi đè lịch sử nhánh chính.

## 2. Bảo vệ file nhạy cảm & dữ liệu thật
- **Tuyệt đối không** đọc, trích xuất, chỉnh sửa, tạo mới hoặc in nội dung của các tệp/thư mục nhạy cảm:
  - `.env`, `.env.*` (trừ `.env.example` nếu được yêu cầu rõ)
  - `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.crt`, `id_rsa*`, `id_ed25519*`
  - `service-account*.json`, `*credentials*`, `*secret*`, thư mục khóa/chứng chỉ
- Không nhúng token, API key, mật khẩu hoặc dữ liệu khách hàng thật vào code, test, log hay mô tả PR; luôn dùng giá trị giả/ẩn danh.
- Không tự ý sửa các file hạ tầng/quyền nếu không nằm trong phạm vi task (`.github/workflows/**`, `Dockerfile`, `docker-compose*`, IAM/ACL).

## 3. Phạm vi sửa code & an toàn vận hành
- Ưu tiên **patch nhỏ gọn, đúng trọng tâm**, không refactor lan man ngoài yêu cầu.
- Không tự ý thêm/nâng cấp dependency nếu chưa được hỏi; nếu bắt buộc phải đổi, nêu rõ lý do và rủi ro.
- Khi sửa lỗi, **không** nới lỏng bảo mật (không tắt TLS verify, không hardcode secret, không bỏ qua auth/permission check, không nối chuỗi SQL).
- Không tự chạy lệnh có tác dụng phụ trên môi trường thật hoặc gọi công cụ ngoài/MCP nếu chưa được phê duyệt.

## 4. Định dạng báo cáo & bàn giao
- Trình bày ngắn gọn bằng tiếng Việt:
  1. Tóm tắt nguyên nhân / hướng xử lý.
  2. Danh sách file đã sửa và rủi ro/lưu ý cần kiểm tra.
  3. Lệnh kiểm tra (test/lint/build) để chủ repo tự chạy.

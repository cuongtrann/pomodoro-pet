# Kiểm tra ngày 23/12/2026

## Tự động

`rtk proxy .venv/bin/python -m unittest discover -s tests -v`: **15/15 qua**.

Phủ kết thúc đủ giờ/sớm, duration qua nửa đêm, monotonic timer, giới hạn input,
khôi phục crash, hàng chờ lỗi ghi, retry không trùng, không ghi đè nguồn,
và tính nguyên tử khi journal bị lỗi. AppKit callback tests mô phỏng thông báo
sleep, đóng nắp không sleep, thoát app và giải phóng background activity.

## Chạy app thật

Đã dùng giao diện native để nhập task/category, chỉnh phút và chạy:

| Task | Bắt đầu | Kết thúc | Duration | Status |
| --- | --- | --- | --- | --- |
| Test Pomodoro 1 phút | 17:37:04 | 17:38:04 | 1 | completed |
| Test Pomodoro 1 phút | 17:39:18 | 17:40:18 | 1 | completed |
| Test kết thúc sớm | 17:40:42 | 17:40:45 | 0.0395 | interrupted |

Cả ba log tạo trong folder Pomodoro thật, category `test`, giữ nguyên để Kyle xem.
Không cập nhật wiki hoặc sửa các phiên cũ.

Trong lần thử thứ hai, diagnostic ghi `Pet hidden; visible=False` lúc 17:40:15,
`Session finished; status=completed` và `Pet shown; visible=True` lúc 17:40:18.
Đã quan sát màn hình kết thúc `00:00` và thông báo ghi log thành công.
Lệnh phát âm/trackpad đã chạy không lỗi; công cụ thu âm máy không hỗ trợ model
phiên này nên chưa xác nhận được âm thanh thực nghe hoặc rung thực cảm nhận.
Chưa gập nắp Mac thật; hành vi sleep/lid đã kiểm tra bằng mô phỏng callback.

Đã kiểm tra source app cài trong `~/Applications/Pomodoro Pet.app` khớp source
project. Cuối kiểm tra: app đang mở, không có phiên chạy hoặc log chờ,
task/category trống, thời lượng 25 phút.

Bản app tối ưu cache sprite và chỉ cập nhật nội dung timer khi giây thay đổi;
bổ sung background activity được kiểm tra tự động sau hai lần chạy đủ phút.

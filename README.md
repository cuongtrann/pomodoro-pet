# Pomodoro Pet

Đồng hồ Pomodoro dạng pet cà chua pixel cho macOS. Pet nổi trên desktop, có thể ẩn xuống menu bar và ghi phiên tập trung thành file Markdown cho Brain.

![Pet cà chua với đồng hồ đang hiển thị 25 phút](preview.png)

## Chạy từ mã nguồn

Cần macOS 13 trở lên và Python 3.13. Chạy các lệnh sau từ thư mục `pomodoro-pet`:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
mkdir -p "$HOME/Documents/Pomodoro Logs"
POMODORO_DESTINATION="$HOME/Documents/Pomodoro Logs" .venv/bin/python app.py
```

## Dùng app

- Nhập task tại nhãn trên quả cà chua.
- Bấm số trên mặt đồng hồ, sửa các chữ số theo dạng phút:giây rồi nhấn Return. Bạn cũng có thể bấm vạch hoặc kéo quanh mặt số để chọn phút. Kéo tiếp qua mốc 12 giờ để tăng sang vòng kế tiếp, tối đa 180 phút. Bấm cuống xanh để chạy. Bấm lại để kết thúc sớm.
- Cuống, nút reset, ô nhập và menu có tiếng click. Xoay mặt số có tiếng nấc nhẹ riêng. Kéo vỏ để di chuyển pet không phát âm.
- Chọn **Settings…** từ menu bar để chỉnh kích thước pet (20–150%). App nhớ mức đã chọn.
- Kéo phần vỏ cà chua để di chuyển. Pet nổi trên các cửa sổ khác.
- Bấm phải trên vỏ cà chua để mở menu thao tác.
- Chọn **Hide Pet** từ menu để ẩn pet, app và timer vẫn chạy. Menu 🍅 trên menu bar có lệnh hiện lại và hiển thị thời gian đếm ngược khi pet ẩn.
- Mảng màu nâu cam thu dần từ tâm theo thời gian còn lại. Một vòng tương ứng 60 phút; thời gian trên 60 phút tô kín mặt số. Hết giờ: pet hiện lại, cười và tung pháo giấy. Âm Glass, lắc pet và phản hồi Force Touch đều lặp 3 nhịp. Bấm mũi tên cong để tắt báo và quay lại thời lượng đã đặt.
- Bấm cuống khi đang chạy, đóng nắp, máy sleep hoặc thoát app sẽ kết thúc phiên sớm.
- Không có phiên nghỉ hay Pause/Resume. Thời lượng vừa dùng được nhớ lại.

Trackpad do macOS điều khiển; không bảo đảm phản hồi nếu không đặt tay lên,
thiết bị đầu vào khác đang dùng hoặc cài đặt hệ thống tắt haptic. App không đổi âm lượng.
Menu **Test Sound and Trackpad** giúp kiểm tra trực tiếp.

## Log

App thêm file mới vào thư mục `POMODORO_DESTINATION`. Mặc định là
`/Users/kyle/Developer/Brain/raw-source/pomodoro/` trên máy của Kyle.
Không sửa log cũ hay cập nhật wiki. Mỗi file giữ code block và sáu trường hiện tại:
`session_name`, `date`, `start_time`, `end_time`, `duration`, `status`.
Giờ có giây; duration tính phút thực tế, tối đa bốn số lẻ.
Tên file gồm tên task và timestamp đến microsecond; không thêm session_id.
`completed` khi hết giờ; `interrupted` khi kết thúc sớm.

App ghi phiên vào journal cục bộ trước khi tạo Markdown, giữ hàng chờ khi folder
không ghi được và tự thử lại mỗi 10 giây. Ghi file nguyên tử, không ghi đè raw source.
Nếu app bị kill/crash, lần mở kế tiếp ghi `interrupted` tại checkpoint cuối
(mỗi 2 giây), loại thời gian app không chạy. Phiên qua nửa đêm dùng ngày bắt đầu.
Không thể bảo đảm lưu đúng thời điểm mất điện/force quit, nhưng checkpoint giới hạn
phần thời gian thiếu. Đóng nắp dùng thông báo sleep và kiểm tra lid mỗi 2 giây
khi timer chạy, kể cả chế độ dùng màn hình ngoài.

State, hàng chờ và diagnostic log nằm trong
`~/Library/Application Support/Pomodoro Pet/`. Dùng `POMODORO_SUPPORT` nếu cần đổi
thư mục này. File diagnostic không ghi task.
App chạy nền khi ẩn. Mở app thủ công sau khi đăng nhập macOS.

## Build cục bộ

App dùng AppKit qua PyObjC. Lệnh build tạo bundle py2app ở chế độ alias và không cần
Xcode. Bundle dùng mã nguồn và `.venv` tại chỗ, nên hãy giữ nguyên thư mục project
và Python khi còn dùng bản build.

```sh
.venv/bin/python build_app.py
POMODORO_DESTINATION="$HOME/Documents/Pomodoro Logs" \
  "dist/Pomodoro Pet.app/Contents/MacOS/Pomodoro Pet"
```

## Kiểm thử

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Xem [ghi chú kiểm thử](TESTING.md) và [giấy phép font Jersey 10](Jersey10-LICENSE.txt).

## Tài liệu API

- [PyObjC: cửa sổ trong suốt](https://github.com/ronaldoussoren/pyobjc/tree/main/pyobjc-framework-Cocoa/Examples/AppKit/RoundTransparentWindow)
- [Apple: haptic feedback](https://developer.apple.com/documentation/appkit/nshapticfeedbackperformer)
- [Apple: thông báo sleep](https://developer.apple.com/documentation/appkit/nsworkspace/willsleepnotification)

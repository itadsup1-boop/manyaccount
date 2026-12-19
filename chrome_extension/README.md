# Adsup · Flow Studio

Bảng bên Chrome cho quy trình **Google Flow chính** của Video Affiliate. Bản 1.0 dùng máy chủ trên máy tính để điều khiển hồ sơ Chrome riêng, tạo dự án Flow mới, ghép cảnh và lưu thành phẩm. Extension không điều khiển tab bạn đang xem. Bạn cần giữ máy chủ chạy trong lúc xử lý.

## Cài trên máy đang có Video Affiliate

1. Trong Terminal, chạy hai dòng sau và giữ cửa sổ mở.

   ```bash
   cd "/home/giang-adsup/Documents/Tool Media/Video Affiliate"
   ./start_local_affiliate.sh
   ```

   Nếu [Video Affiliate](http://127.0.0.1:8765/) đang chạy ở cổng 8765 thì dùng luôn. Tránh khởi động hai máy chủ cùng dùng một hàng đợi.

2. Trong Chrome thường ngày, mở `chrome://extensions`. Bật **Chế độ dành cho nhà phát triển** rồi bấm **Tải tiện ích đã giải nén**. Chọn thư mục `chrome_extension` chứa `manifest.json`. Nếu bạn dùng file ZIP, giải nén trước và giữ thư mục này ở vị trí cố định.
3. Ghim **Adsup • Flow Studio** từ menu tiện ích rồi bấm biểu tượng để mở bảng bên. Dòng **Đã kết nối** cho biết máy chủ đã trả lời. Trạng thái này chưa xác nhận tài khoản Google.
4. Lần đầu, vào **Cài đặt nâng cao → Mở Chrome để đăng nhập Flow**. Kiểm tra tài khoản trong cửa sổ riêng của tool, sau đó đóng cửa sổ đó để giải phóng hồ sơ. Không cần nhập cookie vào extension.

## Thử quy trình

- **Thử không mất tín dụng** khi hàng đợi đang dừng. Chọn ảnh người mẫu PNG, JPG hoặc WebP, bấm **Dùng mẫu**, nhập một chuyển động rồi bấm **Thêm vào hàng đợi**. Kiểm tra mục mới và chọn **Bỏ khỏi hàng đợi** nếu chỉ thử kết nối. Ảnh đã đưa vào thư viện trên máy vẫn được giữ.
- **Tạo video** bằng cách chọn 8 giây, một ảnh đầu ra và điền chuyển động, ví dụ “Người mẫu bước hai bước, dừng lại rồi xoay nhẹ sang phải. Máy quay cố định, giữ trọn cơ thể trong khung hình.” Bấm **Tạo video** rồi xác nhận. Nếu có việc khác đang chờ, nút chạy sẽ xử lý cả hàng đợi chung. Nếu hàng đợi đang chạy, thêm việc có xác nhận sẽ cho phép chạy tự động khi đến lượt. Google Flow có thể trừ tín dụng.
- **Chỉ tạo ảnh** bỏ qua lệnh chuyển động. Ảnh trang phục là tùy chọn khi đã có mô tả ảnh. Quy trình chính nhận một ảnh người mẫu và tối đa một ảnh trang phục mỗi việc. Số ảnh tạo là thông số của bước ảnh, không phải số bản video.
- **16, 24 hoặc 32 giây** tương ứng 2, 3 hoặc 4 cảnh. Mỗi cảnh dùng khung hình cuối của cảnh trước. Nên nhập đủ các cảnh để không cần Gemini viết tiếp. Thời lượng thành phẩm có thể ngắn hơn tổng số giây do chuyển cảnh chồng nhau.
- **Hàng đợi** hiển thị tiến độ, lỗi và nhật ký chung. Dừng giữa chừng có thể khiến cảnh phải tạo lại. Nếu mất kết nối sau khi gửi, kiểm tra hàng đợi trước khi gửi lại.
- **Thành phẩm** đọc thư mục `Video Affiliate/assets/downloads`. Bấm **Tải về** để lưu thêm một bản bằng Chrome. Không tự tải lên Drive cho việc do extension tạo. Để thêm nhạc, tải tệp lên thư viện âm thanh của Video Affiliate rồi mở lại bảng bên và chọn trong cài đặt nâng cao.

## Phạm vi

- Máy chủ phải có `assets/config/flow_custom_workflow.json` với quy trình Flow chính từ trang chủ. Thao tác chạy dùng bộ xử lý Python, hồ sơ `assets/google_flow`, FFmpeg và cấu hình của dự án. ZIP chỉ chứa extension.
- Bản nháp gồm mô tả và các tùy chọn được lưu trong bộ nhớ cục bộ của extension. Khi mở lại bảng, chọn lại ảnh và âm thanh từ thư viện. Nút **Dùng mẫu** thay mô tả ảnh theo lựa chọn hiện tại.
- Extension dùng quyền bảng bên và lưu trữ. Mã chỉ gọi máy chủ tại `http://127.0.0.1:8765`, không xin quyền đọc cookie hay nội dung các tab. Khi chạy, tool trên máy chuyển ảnh và mô tả tới Google Flow, có thể gọi Gemini nếu để trống cảnh. Chỉ dùng nội dung bạn được phép gửi.
- Giao diện sáng, các biến màu nằm ở đầu `panel.css`. Khi cập nhật mã, vào `chrome://extensions`, bấm **Tải lại** cho tiện ích rồi mở lại bảng bên.

Tài liệu kỹ thuật của Chrome về [bảng bên](https://developer.chrome.com/docs/extensions/reference/api/sidePanel) và [quyền kết nối máy chủ](https://developer.chrome.com/docs/extensions/develop/concepts/network-requests).

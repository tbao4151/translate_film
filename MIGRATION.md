# Chuyển dự án Python sang bản thử nghiệm Windows

## Giữ nguyên bản cũ

1. Dừng tác vụ Python an toàn và đóng phiên biên tập. Sao lưu thư mục dự án có `project.json`, `run.json`, `.cache` và `revisions`. Không di chuyển video gốc.
2. Mở đúng video trong ứng dụng .NET. Tại **Nguồn phim**, chọn SRT tiếng Trung của đúng revision, thường là `auto.zh.srt`. Bấm **Nhận diện hoặc nhập phụ đề**. Không bật kiểm tra bằng âm thanh nếu chỉ muốn giữ nguyên lời Trung đã có.
3. Bấm **Nhập lời Việt** trên thanh công cụ. Chọn `edited.vi.srt` nếu đã biên tập, hoặc `auto.vi.srt`. Xem từng đề xuất trước khi bấm Áp dụng. Hủy để giữ nguyên dự án. Bước này chạy trên máy và không dùng khóa API.
4. Chỉ nhập lời Việt có chữ cái, khớp duy nhất cả đầu và cuối theo mili giây ở hai bên. Bỏ qua bản trùng mốc, câu khóa, nhãn chưa dịch và dòng có chữ Hán. Không đoán theo số dòng. ASS có độ chính xác phần trăm giây nên ưu tiên SRT. Nếu đã sửa thời gian, thêm, tách hoặc gộp trong Python, hãy đối chiếu những câu chưa khớp thủ công. Giữ file cũ cho tới khi đã soát hết.
5. Khóa các câu đã xác nhận. Chọn đích mới khi xuất. Có thể mở SRT Việt vừa xuất bằng các công cụ cũ trên một bản sao của dự án. Không đổi tên tệp xuất đè lên bản biên tập Python.

## Mở lại và sao lưu

Trong bản .NET, **Nhật ký → Lịch sử bản lưu** chỉ liệt kê các lần ghi của nguồn đang mở. Chọn bản cần so sánh, xem trước rồi bấm **Áp dụng** nếu phù hợp. Thao tác thêm một bản lưu mới. Nếu phát hiện thay đổi câu đã khóa, ứng dụng từ chối phục hồi. Nhật ký này không nhập lịch sử của Python.

- Python tiếp tục chạy bằng `run.bat`. Dự án .NET nằm trong `%LOCALAPPDATA%\VietsubStudio\projects-net\<mã video>`. Không dùng chung checkpoint, model, cài đặt, key hay SQLite với Python.
- Chọn lại cùng đường dẫn video để mở bản gần nhất. Dùng lại đúng tệp hoặc track và tùy chọn kiểm tra độ phủ để trở về bản nguồn tương ứng. Đổi kích thước, đường dẫn hoặc thời gian sửa video tạo nhận dạng mới. Không tự di chuyển cache cũ sang nhận dạng mới.
- Nhấn Ctrl+S, đợi hoàn tất và đóng ứng dụng trước khi sao lưu **toàn bộ** thư mục dự án. Không chỉ chép một tệp đang mở khi SQLite có WAL. `previous.sqlite` là bản sao gần nhất trước một số thao tác, không thay thế bản sao lưu độc lập. Giữ nguyên cả bản chính và bản sao khi kiểm tra lỗi.
- Nếu lỗi mất mạng hoặc hết ngân sách, các nhóm đã ghi vẫn còn. Kiểm tra các câu trống, xác nhận lại ngân sách và quyền gửi dữ liệu rồi tiếp tục. Lượt gọi không rõ kết quả có thể đã bị tính phí. Không tự động gửi lại khi mở ứng dụng.
- Chưa tự chuyển nhật ký thay đổi, cấu hình OCR, từ điển JSON hay thông tin xác thực. Nhập thủ công các cặp thuật ngữ cần thiết trong Bộ nhớ phim. Không có bước xóa bản cũ.

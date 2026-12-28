# Hướng dẫn phát triển Vietsub Studio

## Phạm vi

Ứng dụng desktop hỗ trợ tạo và chèn phụ đề tiếng Việt cho phim tiếng Trung. Giữ quy trình xử lý cục bộ; không bổ sung dịch vụ trả phí hoặc gửi dữ liệu phim ra ngoài nếu chưa được người dùng yêu cầu.

## Tài liệu bắt buộc trong mỗi thay đổi

- Đọc README.md và TEST_REPORT.md trước khi thay đổi mã nguồn.
- Cập nhật README.md trong cùng commit hoặc pull request với mọi thay đổi mã nguồn. README là tài liệu giới thiệu, hướng dẫn cài đặt, sử dụng và mô tả trạng thái hiện hành.
- Cập nhật những phần bị ảnh hưởng: tính năng, giao diện, quy trình sử dụng, yêu cầu hệ thống, thư viện, thiết lập, giới hạn và cách khắc phục lỗi. Đổi ảnh minh họa khi giao diện thay đổi đáng kể.
- Ghi rõ nội dung thay đổi vào mục Lịch sử phiên bản trong README; không tự tăng số phiên bản phát hành khi chưa có quyết định phát hành. Với thay đổi nội bộ, ghi chú ngắn gọn nhưng không thay đổi hướng dẫn không liên quan.
- Khi chạy kiểm thử, cập nhật TEST_REPORT.md với môi trường, lệnh thực thi, số bài đạt/thất bại/bỏ qua và giới hạn. Không mô tả AI, Windows, GPU hoặc YouTube là đã kiểm thử nếu chưa thực sự chạy.
- Không đưa video người dùng, token, khóa API, dữ liệu cache, nhật ký cá nhân hoặc môi trường ảo vào repository public.

## Kiểm thử trước khi tích hợp

Kiểm tra cú pháp Python, chạy test_engine.py và test_ui.py; chạy phép thử AI thực tế trên clip được phép sử dụng khi môi trường đáp ứng. Nếu thiếu môi trường hoặc phụ thuộc, báo rõ phần chưa xác minh. Kiểm tra lại README và kết quả kiểm thử trước khi cập nhật nhánh chính.

## Bản Windows .NET

- Giữ mã Python và dự án cũ độc lập. Đọc MIGRATION.md trước khi đổi cơ chế lưu. Ghi lại mọi thay đổi schema và cách phục hồi trong ARCHITECTURE.md.
- Dùng `dotnet build VietsubStudio.sln -c Release -warnaserror` và `dotnet test VietsubStudio.sln -c Release --no-build` trên Windows. Xác nhận số bài thực sự chạy, báo riêng các bài tùy chọn và lỗi nạp DLL. Xem BENCHMARK.md để chạy mẫu AISHELL được phép. Không thay đổi chính sách bảo vệ máy để chạy test.
- Chỉ gửi văn bản phim tới nhà cung cấp đã được chọn và xác nhận. Không đưa khóa, thoại, âm thanh, model hay SQLite cá nhân vào log kiểm thử và Git. Khi test dùng hợp đồng HTTP giả lập, ghi rõ chưa kiểm tra dịch vụ thật.

# Lịch sử thay đổi

## Đang phát triển · Windows .NET 10

- Thêm 10 tình huống nguyên tác với 40 câu để đối chiếu bản dịch, công cụ chấm theo ID và mốc đo NLLB CPU. Điểm ngữ nghĩa còn chờ kiểm duyệt.

- Kiểm tra cài, mở và gỡ trên Windows CI. Thêm xử lý khi MediaElement quay về đầu phim ở lần phát đầu tiên sau khi tua.

- Xem trước và khôi phục bản lưu trong Nhật ký, kiểm tra đúng phim và nguồn trước khi lưu, dịch hoặc xuất. Giữ xác nhận khi hoàn tác xóa câu có bằng chứng.
- Dịch mới khi chủ động chọn lại câu hoặc cảnh, lưu cảnh báo hiệu đính, cập nhật chi phí sau lỗi. Cho phép mũi tên trong thoại SRT và kiểm tra dòng có mốc giả.

- Tách solution WPF khỏi Python, thêm kiểm tra phần cứng, lưu dự án SQLite, checkpoint, bảo vệ khóa Gemini qua DPAPI.
- Nhận diện tiếng Trung cục bộ bằng whisper.cpp, nhập SRT/ASS, chọn track và kiểm tra độ phủ bằng âm thanh tùy chọn.
- Phân tích theo khối, tóm tắt nhiều cấp, ngữ cảnh theo mốc, xác nhận quan sát và dịch thử cảnh trước khi áp dụng.
- Hỗ trợ Gemini, OpenRouter và OpenAI với khóa và ngân sách riêng cho mỗi lượt. Chưa nghiệm thu chất lượng dịch thật.
- Biên tập đồng bộ, khóa, lịch sử thao tác, kiểm tra câu, xuất SRT/ASS/MP4/MKV. Thêm CI Windows, script đóng gói độc lập và bộ cài Inno Setup.
- Xem [kết quả kiểm thử](TEST_REPORT.md), [đánh giá mẫu giọng](BENCHMARK.md) và [kiểm kê](docs/AUDIT.md).

## Python 2.1.0 RC1 và các mốc trước

Giữ nguyên [lịch sử đầy đủ trong README](README.md#8-lịch-sử-phiên-bản) cùng dữ liệu đối chiếu trong TEST_REPORT.md. Nhánh này kế thừa thay đổi tự chọn nguồn của PR #4.

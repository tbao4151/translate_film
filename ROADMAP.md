# Vietsub Studio — lộ trình 3.0

## Phạm vi

Phim tiếng Trung thuộc nhiều thể loại (người đóng, hoạt hình, phim AI) sang tiếng Việt. Ưu tiên chất lượng phụ đề: đúng nghĩa, tự nhiên, đúng nhân vật, vai vế, quan hệ và bối cảnh. Không mở rộng sang nguồn ngôn ngữ khác. Hai chế độ đầu ra dự kiến: phụ đề và lồng tiếng; lồng tiếng chỉ triển khai sau khi lõi dịch ổn định. Ưu tiên chạy cục bộ trên Windows, không bắt buộc API trả phí.

## Các mốc

| Mốc | Công việc | Điều kiện nghiệm thu |
|---|---|---|
| 1 | Nguồn tự động, không gắn cấu hình một phim | Phim có track, không track, track sai nhãn; SRT thủ công ưu tiên; cache không lẫn nguồn; CI xanh |
| 2 | Chuẩn hóa ASR/OCR, báo cáo độ tin cậy, căn chỉnh thời gian, phân cảnh | So sánh CER với mẫu Trung được kiểm duyệt, không sinh thoại giả trong mẫu im lặng; không mất lời khi hợp nhất |
| 3 | Film Context Engine: hồ sơ phim, sự kiện, nhân vật, thuật ngữ có bằng chứng | Lưu riêng từng phim, checkpoint, sửa/khóa bằng tay, không gán chắc chắn cho suy luận mơ hồ |
| 4 | Quan hệ và người nói theo timeline, xưng hô động | Kiểm thử hội thoại đa thể loại, thay đổi vai vế, giọng chồng lấn; có trạng thái chưa biết |
| 5 | Dịch nhiều lượt, kiểm định ngữ nghĩa, nhất quán và khả năng học từ chỉnh sửa đã xác nhận | So sánh bản 2.1 trên dữ liệu chung, giảm sai nghĩa/tên/xưng hô, không ghi đè bản chỉnh tay |
| 6 | Tích hợp bàn biên tập, tối ưu RAM/VRAM, phim dài, nghiệm thu | Windows/Linux CI, phim thật được phép dùng, ghi số liệu chất lượng và thời gian |
| 7 | Lồng tiếng Việt | TTS đa nhân vật, thời lượng, tách và phối âm; dùng chung kịch bản và bộ nhớ phim |

## Nguyên tắc

- Bảo toàn revision, dữ liệu nguồn, phụ đề chỉnh tay và checkpoint; không thay đổi cache identity nếu nội dung đầu vào tương đương.
- Không xem subtitle metadata hoặc suy luận LLM là sự thật đã xác minh. OCR là tùy chọn; audio luôn là nguồn khả dụng nếu phim có lời thoại.
- Thử nghiệm mô hình và phương pháp bằng đoạn có quyền sử dụng, bao gồm phim không phụ đề, hiện đại, cổ trang, tu tiên, xuyên không, phương ngữ và phim dài.
- Đánh giá riêng CER, sai nghĩa/xưng hô/tên, bỏ sót/thêm thắt, độ tự nhiên tiếng Việt, timeline, tốc độ và tài nguyên. Không hứa chính xác 100%.
- Mỗi thay đổi cập nhật README.md, TEST_REPORT.md; không nâng version phát hành trước khi nghiệm thu.

## Tiến độ nhánh Windows .NET

Đây là bản phát triển kế thừa PR #4. [Kiểm kê](docs/AUDIT.md), [thiết kế](ARCHITECTURE.md), [chuyển dự án](MIGRATION.md), [kiểm thử](TEST_REPORT.md) và [đánh giá mẫu](BENCHMARK.md) ghi lại những gì có thể tái hiện. Không nâng số phiên bản.

| Giai đoạn | Đã triển khai trên nhánh | Còn phải nghiệm thu hoặc phát triển |
|---|---|---|
| 0–1 | Kiểm kê lịch sử, mốc Python, solution .NET 10, SQLite từng phim, tiến trình nền, xem trước và khôi phục bản lưu, khóa | Quản lý danh sách dự án, diễn tập sự cố nguồn điện và hết đĩa |
| 2 | Gemini, OpenAI và OpenRouter qua HTTPS, xác nhận gửi văn bản, kiểm thử hợp đồng, DPAPI cho Gemini | API thật có ngân sách, chọn dịch vụ khác nhau cho từng tác vụ, endpoint ngoài danh sách, streaming khi cần |
| 3 | FFmpeg, FFprobe, Whisper.cpp CPU, SRT/ASS, track, VAD tùy chọn, bổ sung đoạn thiếu, cảnh báo chồng lấn | OCR .NET và ONNX sau benchmark, cloud ASR, phương ngữ, phân biệt nhạc và giọng, đo chất lượng qua biên đoạn |
| 4–5 | Tóm tắt nhiều cấp, cảnh theo văn bản, bằng chứng quan hệ có hướng, xác nhận theo thời gian, ba cấu hình dịch, kiểm tra JSON và QC | ID nhân vật xuyên bí danh, diarization, kiểm định toàn phim độc lập, kiểm duyệt ngữ nghĩa đa thể loại |
| 6–8 | WPF sáng/tối, editor, kiểm tra cảnh trước khi thay, nhập bản Việt, SRT/ASS/MP4/MKV | Kiểm thử phát liên tục trên nhiều codec Windows, dạng sóng, tùy biến kiểu chữ nâng cao, giao diện dự án gần đây |
| 9–10 | Thử remux tới 121 phút, đo CER mẫu, CI Windows, publish x64, thử cài và gỡ trên máy ảo CI | Benchmark phim dài có quyền dùng, độ bền, ký số, thử trên máy không có SDK và có chính sách chặn mã chưa ký, kiểm tra license trước phân phối |
| 11 | Hợp đồng dữ liệu kịch bản và giọng | Chỉ làm TTS, tách và phối âm sau nghiệm thu phụ đề |

Ưu tiên tiếp theo là kiểm định lời thoại, thời gian và cách xưng hô trên phim có quyền sử dụng. Chỉ chạy kiểm thử API thật khi có khóa, quyền dùng dữ liệu và chi phí được phép.

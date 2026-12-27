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

Trạng thái: mốc 1 đang triển khai; các mốc khác là kế hoạch, chưa phải tính năng hoàn tất.

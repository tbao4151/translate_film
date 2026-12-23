# Báo cáo kiểm thử — Vietsub Studio 2.0.0 RC

Môi trường: Linux, Python 3.13.5, Tk 8.6, FFmpeg 7.1.5; Xvfb dùng để chạy cửa sổ desktop. Đây không phải kiểm thử trên Windows. Python 3.11 là cấu hình đề xuất khi cài trên Windows.

## Kết quả kiểm thử cuối

| Nhóm | Số bài | Kết quả |
|---|---:|---|
| Lõi và tích hợp FFmpeg | 21 | Đạt |
| Giao diện desktop | 4 | Đạt |
| Tổng | 25 | Đạt, không skip |

Đã kiểm tra cú pháp của app.py, engine.py, smoke_ai.py, test_engine.py và test_ui.py.

### Những tình huống đã chạy

- Mốc SRT vượt 60 phút, unicode tiếng Việt, phát hiện dữ liệu thời gian sai.
- Xác thực URL, yêu cầu xác nhận quyền tải; không thực hiện tải YouTube thật.
- Phân đoạn 5 phút, chuẩn hóa biên, checkpoint nhận diện và dịch độc lập, lỗi giữa hai batch, khôi phục không gọi lại phần đã xong, khóa tiến trình, tách revision và giữ bản đã sửa.
- Kiểm tra JSON của Ollama bằng phản hồi giả lập, kiểm tra ID, retry, chia nhỏ batch và ngữ cảnh. Không gọi Ollama thật.
- Video tổng hợp 3662 giây (1 giờ 1 phút 2 giây): nạp SRT nguồn, dịch giả lập, remux MKV bằng FFmpeg, đọc lại phụ đề với `-copyts`; câu cuối đúng mốc 01:01:00,000. Đây không phải benchmark dịch AI phim một giờ.
- Video mẫu 62 giây: trích xuất âm thanh thật bằng FFmpeg, nhận diện qua test double, dừng và tiếp tục giữa hai đoạn.
- Xuất MP4 có âm thanh, phụ đề tiếng Việt trên khung ngang/dọc, tạo PNG preview; từ chối ghi đè nguồn, sai đuôi, hoặc phụ đề vượt thời lượng.
- Mở các trang ở 1040×720, sửa và tự áp dụng câu khi đổi lựa chọn, tìm kiếm, lưu/reopen SRT, danh sách dự án, preview bất đồng bộ, trạng thái worker, báo lỗi trước khi tải YouTube.

### Chưa xác minh

- Không thể tải mô hình AI vì kết nối từ môi trường chạy mã tới Hugging Face báo lỗi DNS. Do đó chưa chạy Whisper/NLLB/Ollama thật, chưa đánh giá chất lượng dịch của bộ phim thực tế. `smoke_ai.py` và `test_ai.bat` dành cho phép kiểm tra thật trên máy đích.
- Chưa tải video YouTube XeRUKsAiDS4; chưa kiểm tra độ dài thực tế của link.
- Chưa chạy Windows, chưa thử driver NVIDIA/CUDA, NVENC, installer winget và cài đặt dependencies trên Windows.
- Một thử nghiệm bổ sung tạo audio tổng hợp dài 61 phút vượt giới hạn thời gian thực thi, được loại khỏi bộ test chính. Không tính là test đạt; kiểm thử remux video dài và checkpoint theo đoạn đã chạy riêng và đạt.
- Tại thời điểm chạy kiểm thử gốc, thao tác ghi repo bị chặn. Sau đó mã nguồn 2.0.0 RC đã được nhập vào nhánh `main` trên GitHub và đối chiếu mã băm của cả 19 tệp. Việc nhập mã nguồn không đồng nghĩa với phát hành production.

## Nhật ký chạy cuối

```text
test_ass_aspect_and_escape (test_engine.Core.test_ass_aspect_and_escape) ... ok
test_cancel (test_engine.Core.test_cancel) ... ok
test_glossary_replacement (test_engine.Core.test_glossary_replacement) ... ok
test_normalize (test_engine.Core.test_normalize) ... ok
test_ollama_structured_and_split_retry (test_engine.Core.test_ollama_structured_and_split_retry) ... ok
test_project_lock (test_engine.Core.test_project_lock) ... ok
test_quality_flags (test_engine.Core.test_quality_flags) ... ok
test_ranges_long (test_engine.Core.test_ranges_long) ... ok
test_settings (test_engine.Core.test_settings) ... ok
test_srt_rejects_invalid (test_engine.Core.test_srt_rejects_invalid) ... ok
test_srt_unicode_roundtrip (test_engine.Core.test_srt_unicode_roundtrip) ... ok
test_time_invalid (test_engine.Core.test_time_invalid) ... ok
test_timestamp_long (test_engine.Core.test_timestamp_long) ... ok
test_url_validation (test_engine.Core.test_url_validation) ... ok
test_youtube_requires_permission (test_engine.Core.test_youtube_requires_permission) ... ok
test_chunk_checkpoint_cancel_resume (test_engine.Integration.test_chunk_checkpoint_cancel_resume) ... ok
test_long_video_61_minutes_soft_remux (test_engine.Integration.test_long_video_61_minutes_soft_remux) ... ok
test_project_listing (test_engine.Integration.test_project_listing) ... ok
test_render_guards (test_engine.Integration.test_render_guards) ... ok
test_render_landscape_and_portrait (test_engine.Integration.test_render_landscape_and_portrait) ... ok
test_translation_retry_and_revision_isolation (test_engine.Integration.test_translation_retry_and_revision_isolation) ... ok

----------------------------------------------------------------------
Ran 21 tests in 6.587s

OK
test_edit_filter_save_reopen (test_ui.UI.test_edit_filter_save_reopen) ... ok
test_navigation_minimum_layout (test_ui.UI.test_navigation_minimum_layout) ... ok
test_preflight_error_message (test_ui.UI.test_preflight_error_message) ... ok
test_preview_and_worker_completion (test_ui.UI.test_preview_and_worker_completion) ... ok

----------------------------------------------------------------------
Ran 4 tests in 2.493s

OK
```

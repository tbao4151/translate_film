# Kiểm kê trước khi chuyển sang .NET · 28/12/2026

Sau `git fetch --all --tags`, máy ở `main` sạch, trùng `origin/main` tại e952a6d. Có 40 commit, 5 nhánh remote thực, không có bản sửa cục bộ. Ba PR #1–3 đã hợp nhất, các nhánh synchronized-video-review (902fb9e), video-timeline-editor (2e70a87), video-cue-delete (bb1174d) còn lưu lịch sử kiểm thử. Đã đọc log toàn bộ nhánh, 4 PR, diff 7 file và danh sách 22 lượt CI. Các lỗi CI ban đầu gồm đường dẫn Windows, CSP và ResizeObserver đã có lần chạy xanh sau sửa.

[PR #4](https://github.com/tbao4151/translate_film/pull/4) đang mở, không xung đột tại thời điểm kiểm tra. [CI 52191432956](https://github.com/tbao4151/translate_film/actions/runs/52191432956) thành công Windows và Ubuntu. Nhánh phát triển .NET tách từ e4b787a của PR đó để giữ nguyên bước chọn SRT, track Trung hợp lệ, fallback audio, tách cache và bỏ preset gắn phim. PR .NET nhắm vào nhánh nền khi #4 còn mở. Không hợp nhất vào main.

## Hệ thống đối chiếu

- `run.bat` chạy Tk trong `.venv`. `engine.py` điều phối FFprobe, FFmpeg, Faster Whisper, NLLB hoặc Ollama. `ocr_subtitles.py`, `ocr_runtime.py` và `subtitle_pipeline.py` xử lý OCR, gộp câu và QC. Có cache theo đoạn, khóa dự án, revision và xuất SRT/ASS/MP4/MKV.
- `context_review.py` và `repair_subtitles.py` hỗ trợ hiệu đính theo nhóm, chia nhỏ khi lỗi, phục hồi qua checkpoint. `manual_subtitles.py`, `video_review.py` và HTML mở bàn biên tập qua loopback, bảo vệ tệp chỉnh tay. Các thử nghiệm kỹ thuật không chứng minh chất lượng ngữ nghĩa.
- Rủi ro chính là timeout model cục bộ trên phim dài, ngữ cảnh chỉ theo cửa sổ, thông tin nhân vật chưa có bằng chứng theo thời gian, thiếu kiểm định độ phủ track, codec phụ thuộc trình phát và nhiều model tranh VRAM. NLLB có giới hạn giấy phép. Không sao chép model, bí mật, dữ liệu người dùng hoặc môi trường Python vào sản phẩm mới.
- Tách solution và kho dữ liệu mới. Tái sử dụng FFmpeg, SRT/ASS và hành vi an toàn làm mốc so sánh. Chỉ đọc nguồn do người dùng chọn. Xem TEST_REPORT.md cho baseline và MIGRATION.md cho cách dùng song song.

# Báo cáo kiểm thử Vietsub Studio

## Kết quả gần nhất của ứng dụng Windows · fef7802

Đã đọc TRX và nhật ký trên hai máy ảo Windows. Lượt đầy đủ cũng qua kiểm tra cài đặt, khởi động và đóng ứng dụng, gỡ và giữ tệp đánh dấu dự án. Nhật ký còn cảnh báo về môi trường Node của các action checkout và upload-artifact. Chưa ký bản thử nghiệm hoặc hợp nhất nhánh.

- [Lượt đầy đủ trên Windows](https://github.com/tbao4151/translate_film/actions/runs/52344088012) ghi nhận **117 đạt, 0 lỗi, 0 bỏ qua** trong TRX. Chạy cùng lệnh Release và môi trường CI như mốc 6295bae bên dưới, có hai script tải mẫu công khai và model. Nhận diện thật mất 24,134 giây cho mẫu 13 giây, cho 3 câu, CER 10/38. Máy ảo này dùng xem trước khung hình FFmpeg.
- [Lượt PR](https://github.com/tbao4151/translate_film/actions/runs/52344099120) chạy **116 đạt, 0 lỗi, 1 bỏ qua** (Whisper). Riêng máy ảo này mở được MediaElement với cả luồng hình và tiếng. TRX ghi nhận sau tua 2,8 giây và bấm phát, thanh thời gian vượt 3,1 giây trong dưới 2 giây. Âm thanh đã tắt. Ảnh chụp ngay sau tua còn hiển thị khung đầu nên chưa chứng minh từng khung đã đồng bộ khi tạm dừng. Cả hai lượt đều qua ca lỗi mạng trước đó. Đây chưa phải kiểm thử tải kéo dài.
- Đóng gói x64 cục bộ bằng SDK 10.0.405 và ISCC 7.1.1 thành công. Windows build 26300 chặn Start-Process trước khi mở cửa sổ, Code Integrity 3077 đối với EXE chưa ký. Bộ cài trên máy phát triển chưa được chạy tại đây. Không thay đổi chính sách máy. Cần chữ ký được hệ thống tin cậy và nghiệm thu trực tiếp trước khi phát hành.

## Kiểm thử đối thoại nguyên tác · 29/12/2026

Windows, Python 3.12.9, FFmpeg 9.1, môi trường và lệnh trong [BENCHMARK.md](BENCHMARK.md). `python -m compileall -q -l . benchmarks` và `python check_audio_decode.py` đạt. Lệnh unittest đầy đủ bên dưới thêm `benchmarks.test_dialogue` đạt **162, 0 lỗi, 0 bỏ qua** trong 24,336 giây. Trong đó có 4 bài kiểm tra bộ chấm, gồm trường hợp không chấm điểm khi chưa có người đánh giá, dữ liệu sai ID và lệch mốc.

Chạy `benchmarks/dialogue.py --out artifacts/dialogue-v1-cpu --video --nllb`, FFprobe xác nhận 10/10 clip thử có thời lượng 16 giây. Đo tiến trình model Python bằng PeakWorkingSet64, tách khỏi launcher. Đọc lại 10 SRT bằng `--candidate` và tổng hợp bằng `--review`, 40/40 dòng giữ mốc, 0 dòng đã có đánh giá độc lập. Chỉ dùng model NLLB đã lưu trên máy. Không gọi nhà cung cấp bên ngoài hay dùng phim cá nhân.

## Mốc 29/12/2026 · kiểm tra phục hồi, bộ cài và tua

Sau thay đổi tua tại `b758534`, [CI tiêu chuẩn](https://github.com/tbao4151/translate_film/actions/runs/52343529039) thành công. [Lượt có Whisper](https://github.com/tbao4151/translate_film/actions/runs/52343520830) đạt 116, 1 lỗi, 0 bỏ qua. Ca lỗi mạng khi xem trước cảnh thỉnh thoảng ghi đồng thời vào ObservableCollection trong môi trường không có WPF Dispatcher. Đã đổi báo tiến độ sang đồng bộ theo tác vụ ở môi trường này và giữ điều phối qua Dispatcher khi chạy WPF. Build Release đạt. Trên máy cục bộ, Windows chặn tệp thực thi chưa ký của gói này và tiếp tục chặn DLL xUnit, 0 bài chạy. Chưa xác minh tua trên trình phát thật sau sửa.

Kiểm tra lại mốc Python bằng lệnh bên dưới, compileall cả `benchmarks` và giải mã WAV đạt, 158 đạt, 0 lỗi, 0 bỏ qua, 41,416 giây.

Tại `6295bae`, [Windows CI có Whisper](https://github.com/tbao4151/translate_film/actions/runs/52342139181) đạt **115/115**, 0 lỗi, 0 bỏ qua. [CI của PR](https://github.com/tbao4151/translate_film/actions/runs/52342146404) đạt 114, 0 lỗi, bỏ qua 1 bài Whisper. Windows 2025 VS2026, SDK 10.0.405, FFmpeg full 9.1. Lệnh `dotnet build VietsubStudio.sln -c Release -warnaserror`, `dotnet test VietsubStudio.sln -c Release --no-build --logger "trx;LogFileName=studio.trx" --results-directory artifacts/results`. Có kiểm tra khôi phục sau mở lại, giữ xác nhận sau khi hoàn tác, từ chối sai nguồn, dịch lại, chi phí sau lỗi, SRT và WPF. Nhận diện 3 câu trong 25,066 giây, CER 10/38. TRX xác nhận đã dùng khung hình FFmpeg vì thiếu phát MediaElement trên runner. `scripts/verify-installer.ps1` đã cài theo tài khoản, kiểm tra lối tắt và mục gỡ, mở ứng dụng WPF, đóng mã 0, gỡ và giữ nguyên tệp đánh dấu trong thư mục dự án. Máy ảo này có sẵn công cụ phát triển.

Máy cục bộ Windows build 26300 chặn `VietsubStudio.dll` chưa ký của gói x64 `6295bae` (Code Integrity 3077, 0x800711C7). Kiểm tra riêng bản `757728c` khởi động được. Dùng UI Automation với comtypes 1.5.1 trong thư mục thử riêng, chỉ điều khiển cửa sổ thử của trình biên tập. Nạp video AISHELL-1 13 giây và SRT bằng hộp thoại, đặt âm lượng về 0. Hai lần tua 3500 ms trước khi phát lần đầu, sau 1,7 giây thanh thời gian chỉ đạt 1662 và 1646 ms. Tua lại ở 6000, 11000, 3800 ms sau khi đã phát hoạt động. Đã sửa bước bắt đầu phát và thêm kiểm tra thời gian. Lệnh build trên máy đạt, 0 cảnh báo. Lượt test cục bộ sau sửa vẫn bị chặn DLL, 0 bài chạy. Chưa kiểm định âm thanh bằng tai.

Mẫu ngoài Git dùng cùng bộ lọc FFmpeg, base và Silero, `benchmarks/measure_asr.py --srt` cho 3 cue và 10/38. Bản Việt mẫu được viết theo lời chuẩn, dùng mốc nhận diện. Đã gắn phụ đề bằng FFmpeg, đọc bằng FFprobe, giải mã hết MP4 H.264/AAC 13 giây và xem khung hình ở giây thứ 5. Không dùng mẫu này để chấm chất lượng dịch của dịch vụ AI.

## Windows .NET 10 và bộ cài thử nghiệm

Kiểm tra bổ sung sau `7142d9b` dùng PowerShell Parser.ParseFile cho `scripts/verify-installer.ps1` và yaml.safe_load cho workflow Windows, 2 đạt, 0 lỗi, 0 bỏ qua. Kiểm tra cài và gỡ chỉ chạy trong máy ảo GitHub-hosted Windows dùng một lần, với tệp đánh dấu trong thư mục dự án thử.

Tại `757728c`, [CI với Whisper](https://github.com/tbao4151/translate_film/actions/runs/52340966637) có **102 đạt, 0 lỗi, 0 bỏ qua**. Mẫu AISHELL-1 tạo 3 câu trong 24,352 giây nhận diện, CER 10/38. [CI của PR](https://github.com/tbao4151/translate_film/actions/runs/52340974409) đạt 101, 0 lỗi, bỏ qua 1 phép thử Whisper. Cả hai kiểm tra đóng gói x64, nhập lời Việt, xem trước, hủy, áp dụng và xuất. Đã đối chiếu ảnh hai giao diện màu và trang biên tập với clip tổng hợp. Chưa khẳng định MediaElement phát liên tục trên runner.

Trên Windows cá nhân, `dotnet publish src/VietsubStudio.App/VietsubStudio.App.csproj -c Release -r win-x64 --self-contained true` với thư mục xuất riêng và tắt PDB. Kiểm tra danh sách tệp và giấy phép, mở VietsubStudio.exe bằng Start-Process, cửa sổ phản hồi và đóng bình thường với mã 0. Dùng ISCC 7.1.1 với `installer/VietsubStudio.iss` tạo bộ cài thử nghiệm chưa ký. Không cài lên máy cá nhân.

Sau khi thêm lịch sử, kiểm tra nguồn, dịch lại và xử lý SRT, `dotnet build VietsubStudio.sln -c Release --no-restore -warnaserror` đạt, 0 cảnh báo. Lượt `dotnet test -c Release --no-build --logger "trx;LogFileName=complete.trx" --results-directory artifacts/results` trên máy bị Windows Application Control chặn DLL kiểm thử (0x800711C7), 0 bài được phát hiện. Các lần thử riêng nhóm media (8 lỗi) và nhóm dịch (17 lỗi mỗi lần) cũng bị chặn tải DLL. Cần kiểm tra TRX trên CI. Không gọi API thật.

## Mốc đối chiếu 28/12/2026 · e4b787a

Windows x64 build 26300, RAM 16 GB, RTX 3050 Laptop 4096 MiB, driver 610.91, FFmpeg/FFprobe 9.1 full, Python 3.12.9, PyAV 18.1.1. [CI của PR #4](https://github.com/tbao4151/translate_film/actions/runs/52191432956) cũng đã xanh trên Windows và Ubuntu.

Trong PowerShell dùng Python của `.venv` và `$env:PYTHONUTF8=1`. Kiểm tra cú pháp `python -m compileall -q -l .` đạt. `python check_audio_decode.py` đạt với WAV thật. Lượt đầu 157 đạt, 1 lỗi thiếu Playwright, 0 bỏ qua. Cài riêng bằng `python -m pip install --target "$env:LOCALAPPDATA\VietsubDev\browser-test" playwright`, đặt PYTHONPATH đến thư mục đó, chạy lại:

```powershell
.\.venv\Scripts\python.exe -m unittest test_engine test_ui test_ocr test_pipeline test_ollama_recovery test_repair_subtitles test_context_review test_manual_subtitles test_video_review test_video_review_browser
```

**158 đạt, 0 lỗi, 0 bỏ qua**, 34,776 giây. Có Chrome thật với video tổng hợp, FFmpeg và Tk, dùng model giả lập. Không kiểm thử YouTube. Các mục lịch sử bên dưới phản ánh môi trường từng lần chạy.

## Kiểm tra ban đầu bản .NET trên Windows

SDK 10.0.405, runtime 10.0.16, Microsoft.Data.Sqlite.Core 10.0.16, SQLitePCLRaw.bundle_winsqlite3 2.1.11, Microsoft.NET.Test.Sdk 18.13.0, xUnit 2.9.3, runner 3.1.5. `dotnet build -c Release -warnaserror` đạt. `dotnet list package --vulnerable --include-transitive` chưa thấy cảnh báo qua NuGet. `dotnet test -c Release --no-build` ở mốc đầu đạt 35/35 bài media và provider, 0 bỏ qua, 0 lỗi. Sau mở rộng, Windows Application Control chặn tải một số DLL chưa ký (0x800711C7), một lượt 29 đạt, 32 lỗi tải DLL, 0 bỏ qua. Lượt không phát hiện được bài nào không tính đạt. Không thay đổi chính sách hệ thống. Không gọi API Gemini thật.

[Windows CI 52338276228](https://github.com/tbao4151/translate_film/actions/runs/52338276228) tại `917c63e` với FFmpeg essentials 9.1 đạt 60 bài, 0 lỗi, bỏ qua 1 bài Whisper cần trọng số. Đã mở cửa sổ WPF thật, nhập phụ đề, kiểm tra tự lưu, overlay, mở lại và xuất. Chưa bật phép đo phát hình và âm thanh MediaElement. Kiểm tra đóng gói x64 đạt. Ảnh UI phát hiện lỗi tương phản chữ trên nền tối.

Tại `799e8ef`, [CI Windows thông thường](https://github.com/tbao4151/translate_film/actions/runs/52339592232) đạt 71, 0 lỗi, bỏ qua 1 Whisper. [CI có mẫu thật](https://github.com/tbao4151/translate_film/actions/runs/52339583619) đạt **72/72**, 0 lỗi, 0 bỏ qua. Cả hai build Release, chạy WPF, kiểm tra đóng gói. Mẫu AISHELL-1 dài 13 giây không có phụ đề, nhận diện qua StudioService và bộ lọc Whisper thực, kiểm tra cache, SQLite, dịch mô phỏng, sửa khóa câu và xuất SRT. Ghi nhận 3 cue, 23,373 giây, CER 10/38 khi giữ nguyên giản thể và phồn thể. Không phải đo chất lượng phim. Đã kiểm tra ảnh chụp hai giao diện màu và trang biên tập.

Tại [b2f5287](https://github.com/tbao4151/translate_film/actions/runs/52340340304), 91/91 bài Windows CI đạt, 0 lỗi, 0 bỏ qua. Có kiểm tra đổi dịch vụ, reset quyền gửi, xem trước cảnh, thời điểm xác nhận theo bằng chứng, import track nhúng với PCM im lặng, 37 bài HTTP giả lập và lưu khóa thử nghiệm. ASR thực 19,576 giây, 3 câu, 10/38. Chi phí, hóa đơn, khả năng model bên ngoài và chất lượng biên dịch chưa được xác minh qua API thật.

Lặp lại lệnh Python như trên sau khi bổ sung `benchmarks/measure_asr.py`, `python -m compileall -q -l . benchmarks` đạt, 158/158 đạt, 0 lỗi, 0 bỏ qua, 24,112 giây. Decoder WAV đạt. NumPy 2.5.5, Playwright 1.66.1, Faster Whisper 1.2.1, Torch 2.16.0, Transformers 4.57.6. Với `HF_HUB_OFFLINE=1`, `python smoke_ai.py <mẫu AISHELL 13 giây> --seconds 13 --output <thư mục thử riêng>` đạt 1/1 kỹ thuật với Faster Whisper small và NLLB CPU, 3 cue và MP4, có sai nghĩa. `python benchmarks/measure_asr.py --video <mẫu>` và `--srt <bản nhận diện>` cho các phép đo trong [BENCHMARK.md](BENCHMARK.md). Đã thử trực tiếp FFmpeg trên MP4 mẫu bằng h264_nvenc và libx264, MKV mềm cùng video tổng hợp 5/30/90/121 phút. Không đo nhận diện phim nhiều giờ, CUDA ASR, YouTube hoặc OCR mới.

## Báo cáo cũ

Môi trường: Linux, Python 3.13.5, Tk 8.6, FFmpeg 7.1.5; Xvfb dùng để chạy cửa sổ desktop. Đây không phải kiểm thử trên Windows. Python 3.11 là cấu hình đề xuất khi cài trên Windows.

## Kiểm thử trên Windows và bản sửa encoding (23/12/2026)

Người dùng báo cài đặt thành công Python 3.12.9, FFmpeg 9.1, Deno 2.9.10 và các thư viện Python; cần bổ sung thư mục WinGet thực tế vào PATH. Chạy `test.bat` trước bản sửa: 24/25 đạt, 1 lỗi, không skip (9.352 giây). Bài `test_ass_aspect_and_escape` lỗi UnicodeDecodeError do `Path.read_text()` dùng cp1258. Engine đã ghi ASS bằng UTF-8; sửa test đọc UTF-8 rõ ràng và kiểm tra thêm nội dung `Xin chào`, không thay đổi engine.

Sau sửa: kiểm tra cú pháp Python và chạy `xvfb-run -a python -m unittest -v test_engine test_ui` trên Linux, Python 3.13.5, FFmpeg 7.1.5: 25/25 đạt, không skip (9.038 giây). Chạy riêng bài ASS với mock `Path.read_text` sử dụng cp1258 khi không truyền encoding: đạt 1/1. Đây là mô phỏng encoding, không phải chạy Windows thực tế. Chờ người dùng `git pull` và chạy lại `test.bat`. AI thật và YouTube thật vẫn chưa kiểm thử.

## Kiểm thử video thật và sửa tương thích PyAV (23/12/2026)

- Người dùng xác nhận bộ test Windows đã chạy lại thành công sau bản sửa UTF-8, nhưng không cung cấp log đầy đủ của lần chạy lại.
- Video cục bộ dài 01:32:47,936: đọc thông tin và trích xuất đoạn đầu thành công; Faster Whisper small được nạp nhưng nhận diện dừng ngay khi giải mã WAV. Faster Whisper 1.2.1 gọi `av.open(metadata_errors=...)` với PyAV 19.1.0, đã bỏ tham số này. Chưa có phụ đề hoàn chỉnh.
- Cách sửa: thêm `av>=11,<19` vào requirements, theo [báo cáo upstream #1589](https://github.com/SYSTRAN/faster-whisper/issues/1589). Thêm `check_audio_decode.py` chạy bộ giải mã thật trên một WAV PCM mono 16 kHz tự tạo, kiểm tra số mẫu và biên độ; setup.bat và test.bat báo lỗi nếu phép thử không đạt. Không tải model và không dùng video người dùng trong phép thử.
- Kiểm thử sau sửa trên Linux: kiểm tra cú pháp script mới đạt; mô phỏng bộ giải mã để kiểm tra nhánh thành công và nhánh dữ liệu sai đều đạt. Chạy `xvfb-run -a python -m unittest -q test_engine test_ui`: 25/25 đạt, 8.775 giây. Môi trường Linux không có PyAV/Faster Whisper và không tải được các gói từ pip, nên chưa chạy phép thử bộ giải mã thật tại đây.
- Cần chạy lại phép thử WAV thật và dịch clip/video trên Windows sau khi cài PyAV tương thích. Chưa xác minh NLLB, Ollama hoặc tải YouTube thực tế.

## Nâng cấp ngữ cảnh và che phụ đề gốc (23/12/2026)

Người dùng xác nhận sau sửa PyAV đã nhận diện, dịch NLLB và xuất video cục bộ dài hơn 1 giờ 30 phút trên Windows. Ảnh kết quả cho thấy dịch chưa tự nhiên theo ngữ cảnh và chữ Trung chồng chữ Việt. Không có video gốc hoặc SRT của phim trong môi trường phát triển, nên không thể định lượng chất lượng ngữ nghĩa hoặc thử che mọi cảnh phim thật.

Bản nâng cấp giữ cache ASR và cache NLLB hiện có; đổi version ngữ cảnh riêng cho Ollama, đưa ghi chú phim vào khóa bản dịch Ollama, phục hồi bản dịch đã chốt khi chạy tiếp, thêm thử dịch 12 câu, điều hướng dịch lại và hộp thoại xuất MP4 có xem trước dải che 0–40%.

Kiểm thử trên Linux, Python 3.13.5, FFmpeg 7.1.5, Xvfb:

- `python -m py_compile engine.py app.py test_engine.py test_ui.py`: đạt.
- `xvfb-run -a python -m unittest -v test_engine test_ui`: **29/29 đạt, không skip**, 5.715 giây (lần chạy cuối).
- Test mới: ngữ cảnh trước/sau và lịch sử đã dịch; phục hồi lịch sử từ checkpoint sau gián đoạn và thay ghi chú tạo revision riêng; kiểm tra pixel vùng trắng giả lập chữ gốc biến thành đen sau khi xuất FFmpeg, vùng hình ngoài dải che giữ màu; UI điều hướng dịch lại giữ cấu hình ASR và mở/xem trước/đóng hộp thoại xuất.
- Ảnh giao diện được chụp từ ứng dụng chạy trên Linux với video tổng hợp và bản dịch giả lập, không sử dụng video cá nhân.
- Các phản hồi Ollama trong test là giả lập. Chưa chạy model thật, chưa kiểm chứng chất lượng trên bộ phim, chưa chạy bản nâng cấp trên Windows hoặc xác minh tải YouTube thực tế. Phép thử giải mã audio riêng không chạy lại trong môi trường thiếu các thư viện AI. Dải che cố định không tự tìm chữ gốc và không phục hồi nền bị che.

## OCR thử nghiệm theo dòng thời gian (23/12/2026)

- Người dùng báo RapidOCR 3.10.1 và ONNX Runtime chạy được trên Windows. Thử 5 khung hình ở vùng đáy 25%: 4 khung hình nhận diện có chữ, điểm nhận diện 99,79–99,99%; 1 khung hình không phát hiện chữ. OCR sửa được lỗi từ đồng âm trong câu về liều thuốc giảm đau. Đây là thử nghiệm 5 ảnh, không phải chỉ số độ chính xác của cả phim.
- Thêm CLI `ocr_subtitles.py`, yêu cầu OCR tùy chọn và `test_ocr.py`; không đổi engine.py, app.py hay cache hiện tại.
- Môi trường phát triển Linux, Python 3.13.5: `python -m py_compile ocr_subtitles.py test_ocr.py` đạt; `python -m unittest -v test_ocr`: **6/6 đạt, 0 skip, 0,594 giây**. Kiểm tra lọc dòng chữ Hán bằng kết quả giả lập, gộp mẫu, phân biệt khoảng trống và nội dung khác, giới hạn thời lượng, SRT UTF-8 và lấy mẫu/cắt vùng đáy bằng FFmpeg thật trên video tổng hợp.
- Chưa có RapidOCR trong môi trường phát triển nên chưa chạy model OCR thật qua CLI, chưa xác minh mốc thời gian trên phim thật hoặc chất lượng dịch từ SRT mới. Không chạy lại bộ 29 test cũ trong lượt này; bộ test đó đã đạt ở bản cập nhật trước. Cần chạy `test.bat` và thử clip 90 giây trên Windows. Công cụ thử nghiệm không nhận diện mọi kiểu phụ đề, không xử lý xoay bằng metadata, không tích hợp UI hay đối chiếu Whisper.

## Tối ưu tốc độ OCR (23/12/2026)

- Kết quả người dùng trên RTX 3050 4 GB, RAM 16 GB, ONNX Runtime CPU: bản OCR cũ mất 1.568 giây cho 54,75 giây phim (219 mẫu), sau đó dừng. Kiểm thử riêng 5 ảnh với ONNX intra-op 4, inter-op 1, tắt classifier: ba ảnh sau khi nạp model mất 1,99–2,03 giây/ảnh. Đây là phép đo của người dùng trước khi cập nhật thuật toán nhanh.
- Bản tối ưu dùng ROI trung tâm, giới hạn chiều rộng, heuristic dòng chữ trắng viền đen, Recognition Only khi xác định được một dòng, fallback OCR đầy đủ nếu không đủ điều kiện, so sánh mặt nạ với lần OCR gần nhất, kiểm tra định kỳ 2 giây và lưu checkpoint. Chế độ full giữ quét đầy đủ, không dùng heuristic tái sử dụng mẫu.
- Kiểm tra thực tế vùng ảnh bằng OpenCV trên năm ảnh người dùng đã cung cấp: với ROI 1024 × 100 của video 1280 × 720, xác định được vùng dòng chữ ở cả năm ảnh, kể cả dòng hai ký tự trước đó bị bộ phát hiện chữ bỏ sót. Không chạy model RapidOCR trên năm ảnh ở môi trường phát triển, nên chưa xác nhận đọc đúng nội dung trong chế độ Recognition Only. Không đưa ảnh cá nhân lên repo.
- Linux Python 3.13.5, FFmpeg, OpenCV: `python -m py_compile ocr_subtitles.py test_ocr.py` đạt; `python -m unittest -v test_ocr`: **13/13 đạt, không skip**, 0,974 giây. Kiểm tra cắt/resize bằng FFmpeg thật; kiểm tra dòng chữ ngắn, nền thay đổi, ký tự thay đổi, refresh, fallback và full mode bằng OCR giả lập; checkpoint khi dừng và tiếp tục không OCR lại mẫu cũ. Trong bài kiểm thử tổng hợp, tám mẫu chữ lặp chỉ gọi OCR một lần. Đây không phải benchmark mô hình thật.
- Không đổi engine, UI, thư viện AI hoặc cấu hình GPU. Chưa chạy lại 29 bài lõi/UI trong lượt này, chưa có RapidOCR/ONNX Runtime tại môi trường Linux để đo tốc độ thật; cần thử 60 giây trên máy Windows và kiểm tra lại SRT. Tổng bộ test hiện có 42 bài (29 lõi/UI, 13 OCR). Sáu bài dùng OpenCV sẽ skip nếu chưa cài tùy chọn OCR. Chưa kết hợp Whisper tự động hoặc hỗ trợ OCR toàn phim.

## Sửa ba lỗi OCR khi kiểm thử Windows (23/12/2026)

- Log người dùng: bản `96d857a` chạy 42 test, 39 đạt, 3 lỗi, không skip (14,993 giây). Cả 29 bài lõi/UI đạt; ba bài OCR không đạt là `test_fast_reuse_and_refresh`, `test_full_fallback_and_full_profile`, `test_short_line_and_change_detection`. Các assertion cho thấy line_candidate không xác định được dòng chữ tổng hợp và FastScanner chuyển thẳng sang full OCR. Máy người dùng đã báo OpenCV 5.1.0.95. Chưa tái hiện được lỗi với đúng phiên bản Windows/OpenCV nên không khẳng định nguyên nhân cấp thư viện.
- Thay bộ tạo mặt nạ, phép giãn/co hình chữ nhật và phân tích thành phần liên thông 8 hướng bằng NumPy và thuật toán hàng-run với điều kiện biên rõ ràng. Giữ các ngưỡng hình học, fallback, refresh và cơ chế so sánh chữ. Thay fixture chữ vẽ bằng OpenCV bằng glyph pixel cố định; vẫn giữ các assertion về nhận diện dòng ngắn, thay đổi chữ, tái sử dụng, refresh và fallback. Bổ sung hai bài kiểm thử hình thái/biên/liên thông và trường hợp vùng chữ mơ hồ hoặc trống.
- Linux Python 3.13.5, NumPy 2.3.5, OpenCV 4.13.0: chạy `python -m py_compile ocr_subtitles.py test_ocr.py` thành công; `python -m unittest -v test_ocr`: **15/15 đạt, 0 skip (1,187 giây)**. Trước khi đổi fixture, bản thuật toán mới cũng đạt 13/13 test dùng fixture OpenCV cũ. So sánh 100 mặt nạ ngẫu nhiên với OpenCV 4.13: kết quả liên thông và giãn/co khớp trong các phép thử. Năm ảnh mẫu phim cho cùng tọa độ vùng chữ như phiên bản trước. Thời gian riêng bước xác định vùng chữ trên ảnh mẫu khoảng 2–2,7 ms ở môi trường Linux; không phải thời gian nhận diện RapidOCR.
- Không thay đổi engine/UI hay phiên bản dependency. Không chạy lại 29 bài lõi/UI trong lượt sửa này; người dùng vừa xác nhận nhóm đó đạt. Tổng bộ test hiện có 44 bài. Chưa có môi trường Windows/OpenCV 5.1 để kiểm chứng bản sửa hoặc model OCR thật. Cần chạy lại test.bat trên Windows rồi đo tốc độ clip 60 giây nếu đạt.
- Thêm định danh thuật toán `portable-mask-v2` vào checkpoint. Nếu đã có checkpoint từ phiên bản OCR trước, dùng tên đầu ra mới hoặc --restart để tránh trộn mẫu giữa hai thuật toán.

## Nâng cấp toàn bộ pipeline 2.1.0 RC1 (23/12/2026)

- Người dùng đã xác nhận CPU OCR bản trước: clip 60 giây, 76,9 giây xử lý, 180 mẫu, 36 cue. SRT có các lỗi từ đồng âm đã sửa so với mẫu Whisper. Đây là phép đo trước bản 2.1.
- Bản mới: OCR toàn phim, lưu tiến độ, OCR + Whisper (ưu tiên OCR, bổ sung cue ASR không chồng; báo cáo phần chồng/mâu thuẫn), gộp câu smart/AI có giới hạn, kiểm định/sửa Ollama auto/full, xem trước ROI, đề xuất dải che, môi trường GPU riêng có probe và NVENC auto. Mặc định của dự án cũ vẫn là Whisper, không gộp/không sửa, giữ cache cũ. Revision và cache mới tách theo cấu hình.
- Linux Python 3.13.5, FFmpeg 7.1.5, Xvfb: kiểm tra cú pháp tệp Python; chạy `xvfb-run -a python -u -m unittest -v test_engine test_ui test_ocr test_pipeline`: **62/62 đạt, không skip, 18,374 giây**. Gồm 24 bài lõi/tích hợp engine, 6 UI, 16 OCR và 16 pipeline. Các model ASR, OCR, Ollama và phiên CUDA được giả lập ở test tương ứng; FFmpeg thật. Test OCR CLI toàn phim giả lập timeline 3.665 giây, SRT giữ đúng mốc trên 1 giờ; engine có bài FFmpeg thật dài 61 phút. Test UI xác nhận preset hybrid, ROI preview, đề xuất vùng che và điều hướng cũ. Test hybrid xác nhận cache, báo cáo, nhóm và revision; test review giữ bản nháp tốt nếu lượt sửa làm lỗi.
- Chạy quy tắc smart grouping trên file SRT người dùng đã cung cấp: 36 cue → 17 nhóm, kiểm tra ID liền nhau và mốc đầu/cuối. Đã bổ sung rào chắn cho lượt thoại ngắn và dấu hiệu đổi người nói như lời gọi, câu trả lời. Không tải file của người dùng lên GitHub, không khẳng định nhóm hoàn toàn đúng người nói.
- Chưa chạy OCR/Whisper/Qwen thật cho toàn phim với pipeline mới, chưa chạy probe CUDA/NVENC trên RTX 3050, chưa xác minh tải YouTube thật hoặc bản 2.1 trên Windows. Phần GPU cài riêng; nếu thiếu DLL/VRAM, auto fallback CPU. Không thay đổi môi trường AI của người dùng. Chưa chạy check_audio_decode.py trong môi trường Linux vì không có bộ PyAV/Faster Whisper thật. Cần chạy test.bat và clip thử trên Windows; test GPU bằng setup_ocr_gpu.bat trước khi chọn cuda.

## Sửa timeout Ollama trên phim dài (24/12/2026)

- Người dùng xác nhận bản 2.1 RC1: probe detector/recognizer CUDA với RTX 3050 trả OCRGPU123; 62/62 test Windows đạt (16,181 giây), Audio decoder OK (PyAV 18.1.1). Sau khi chạy phim dài 01:32:47,936, UI tới 57% và Ollama báo timed out sau 240 giây ở lần thử thứ hai. Traceback ở bước dịch, không phải OCR.
- Nguyên nhân trực tiếp: timeout cứng 240 giây và nhánh chia batch chỉ hỗ trợ lỗi dữ liệu. Bản sửa giới hạn mỗi yêu cầu pipeline 4 cue, giảm xuống 2/1 và ngữ cảnh 6 cue/num_ctx 4096 khi timeout; tăng thời gian chờ câu đơn thu gọn lên 600 giây, không lặp lại ngay yêu cầu lớn đã timeout. Không đổi VERSION, SOURCE_VERSION, OLLAMA_CONTEXT_VERSION, khóa nhận diện, khóa bản dịch hay kích thước checkpoint hoàn chỉnh 16 cue. Thêm sidecar prefix vào cache hiện tại; không thay đổi các file hoàn chỉnh cũ.
- Linux Python 3.13.5: `python -m py_compile ollama_recovery.py test_ollama_recovery.py` đạt; `python -m unittest -v test_ollama_recovery`: **10/10 đạt, 0 skip (0,014 giây)**. Dùng timeout và phản hồi giả lập, kiểm tra tự giảm kích thước, lỗi kết nối khác timeout, không retry hủy, checkpoint prefix, tiếp tục không dịch lại prefix, từ chối kết quả rỗng.
- Thêm một bài integration test vào test_engine kiểm tra chia timeout, context nhỏ và resume prefix từ dự án; chưa chạy test đó hoặc toàn bộ bộ test sau tích hợp trong môi trường hiện tại vì không thể clone mã nguồn mới nhất (DNS GitHub bị chặn). Tổng bộ test dự kiến 73. Chưa chạy Ollama thật sau sửa; không bảo đảm hết timeout. Người dùng cần đóng ứng dụng, cập nhật, chạy test.bat, rồi tiếp tục đúng dự án và giữ cấu hình.

## Chống treo một câu Ollama (24/12/2026)

- Nhật ký phim thật: 968 câu đã checkpoint; các câu trước mất khoảng 4 giây, 12,1 token/s; câu tiếp theo timeout sau 600 giây và lại chờ ở lần thử thứ hai. Không đủ log server để khẳng định nguyên nhân; code cũ không đặt num_predict, nên sinh không giới hạn là một khả năng.
- Đặt giới hạn sinh token 160–2048 tùy độ dài nguồn, timeout I/O 120/180 giây, chặn phản hồi bị cắt hoặc chưa hoàn thành; khi câu đơn lỗi timeout hoặc dữ liệu, thử một lần với cùng model, prompt gọn không ép JSON, context 4096, giới hạn 512 token, kiểm tra đầu ra. Không đổi VERSION, OLLAMA_CONTEXT_VERSION, recognition_id, translation_id hoặc cơ chế lưu checkpoint. Không tự chuyển model hoặc tự điền phụ đề giả.
- Linux Python 3.13.5: `python -m py_compile ollama_recovery.py test_ollama_recovery.py` đạt; `python -m unittest -v test_ollama_recovery`: **16/16 đạt, 0 skip, 0,006 giây**. Thử giới hạn token, timeout, dữ liệu sai, fallback, hủy, checkpoint; dùng phản hồi giả lập.
- Thêm hai test vào test_engine để xác minh payload giới hạn và fallback, từ chối kết quả bị cắt. Đã chạy lại hai tình huống trên đoạn mã ollama_response và OllamaTranslator._request trích nguyên văn từ bản staged, với các phụ thuộc xung quanh và HTTP giả lập: 2/2 đạt. Đối chiếu độ dài 8271 ký tự và fingerprint của đoạn mã với bản staged trùng khớp. Chạy cả helper và test trích đoạn: 18/18 đạt, 0 skip, 0,011 giây. Chưa chạy toàn bộ suite (81 bài) với mã nguồn hiện hành trên Linux/Windows vì môi trường không clone được repo qua DNS; chưa thử model Ollama thật với câu 969. Người dùng cần chạy test.bat, tiếp tục đúng dự án. Nếu vẫn kẹt, cần kiểm tra văn bản nguồn và server.log.

## Cô lập lỗi nội dung ở một câu (24/12/2026)

- Ảnh người dùng: phim đã qua câu 969, dừng ở 66%, lỗi Invalid plain translation tại câu 1199 sau khi tách nhóm 1197–1200. Chưa có văn bản nguồn/đầu ra model để xác định lý do chính xác.
- Bản sửa phân loại lỗi nội dung tại cue đơn, giữ nguyên lời gốc với nhãn [CHƯA DỊCH] trong bản nháp có đủ timeline. Không đổi khóa nhận diện/dịch, không đổi model, không thay bản dịch đã checkpoint. Không dùng nhãn chưa dịch làm lịch sử dịch hoặc tự kiểm định lại ngay. Ba lỗi nội dung liên tiếp trong cùng lượt chạy dừng để kiểm tra hệ thống. Lỗi timeout kéo dài, kết nối, lỗi server/cancel vẫn dừng. Không coi nhãn là dịch thành công.
- Khi hoàn tất, translation_qc.json có deferred và meta có unresolved_count (tính trên bản nháp tự động); UI lọc câu lỗi và cho sửa tay. MP4/MKV tự động bị bỏ qua khi còn nhãn, engine.render và hộp thoại xuất chặn nếu SRT đang dùng còn nhãn. Không tự dịch lại marker đã checkpoint.
- Linux Python 3.13.5: py_compile helper/test thành công; chạy python -m unittest -v test_ollama_recovery test_request_extract: **25/25 đạt, 0 skip, 0,022 giây** (20 helper, 5 test đoạn mã request với HTTP giả lập). Đoạn trích request đối chiếu 8926 ký tự, fingerprint 7c319e7a với bản cập nhật. Kiểm tra lỗi riêng lẻ, giữ các cue sau, loại khỏi history, giới hạn ba lỗi, checkpoint, phân biệt lỗi hệ thống. Bổ sung một bài tích hợp test_engine về xử lý cả video, QC, giữ cache và chặn xuất; chưa chạy bài tích hợp và toàn bộ 86 bài sau cập nhật do clone repo bị chặn DNS. Chưa chạy Ollama thật ở cue 1199. Cần test.bat và tiếp tục dự án trên Windows.

## Dịch lại chọn lọc (24/12/2026)

- Ảnh người dùng: phim hoàn tất 1.932 cue, 911 cần rà soát theo nhiều loại cảnh báo, có một số dòng còn nguyên chữ Trung. Nhu cầu sửa đúng câu thay vì chạy lại toàn bộ.
- Thêm nút Dịch lại chọn lọc, chọn nhiều dòng bằng Ctrl/Shift, khoảng câu hoặc câu có lỗi nội dung cơ bản. Khớp chính xác mốc thời gian duy nhất; tránh suy đoán khi người dùng đổi timeline. Dùng prompt văn bản theo ngữ cảnh 4096, hai lượt có giới hạn, từ điển, và chỉ ghi câu hợp lệ. Sao lưu bản đang mở trước ghi đầu, atomic edited.vi.srt sau mỗi câu, phát hiện thay đổi file bên ngoài, không đổi auto.vi.srt/cache. Giữ câu lỗi, dừng sau ba lỗi liên tiếp. Không cam kết dịch đúng nghĩa.
- Linux Python 3.13.5: py_compile repair_subtitles.py test_repair_subtitles.py đạt; python -m unittest -v test_repair_subtitles: **10/10 đạt, 0 skip, 0,007 giây**. Test scope, đối chiếu thời gian, nội dung và ngữ cảnh, retry, giữ câu ngoài phạm vi, dừng, sao lưu, file bị thay đổi và lỗi ghi. HTTP/model giả lập; test file sử dụng callback đọc/ghi thử nghiệm. Phép thử hộp thoại Tk độc lập qua xvfb-run: đạt, chọn hai dòng không liền nhau, gọi HTTP giả lập và dùng bộ đọc/ghi SRT thật từ bản gốc; bảo toàn dòng ở giữa, bản auto và đường dẫn nạp lại. Đối chiếu nguyên văn method repair_dialog (4551 ký tự, fingerprint 3ace17fd) với mã staged. App xung quanh và khóa dự án trong harness giả lập; chưa kiểm thử poll/nạp lại trong toàn bộ app. Thêm một bài test UI kiểm tra luồng chọn hai câu và nạp lại bản sửa; chưa chạy bài UI mới và toàn bộ 97 test với repo hiện hành do DNS không cho clone. Chưa chạy model thật hoặc đo số câu sửa được trên phim của người dùng. Ảnh giao diện README vẫn là bản trước.
 
## Kết hợp Ollama và NLLB khi sửa chọn lọc (24/12/2026)

- Nhật ký người dùng: câu 11 ban đầu không qua kiểm tra nội dung nhưng lần sau sửa thành công; nhiều câu khác cũng đã sửa, riêng câu 148 và 186 còn lỗi tại thời điểm ghi log. Không có văn bản đầu ra thật để xác định chính xác nguyên nhân.
- Hộp thoại có ba chế độ: Ollama + NLLB (mặc định), chỉ Ollama, chỉ NLLB CPU. Chế độ kết hợp lưu ngay các câu Ollama hợp lệ; xử lý câu còn lỗi bằng NLLB ở lượt riêng, lazy load CPU, dùng lại một instance, đóng sau khi hoàn tất. Ollama lỗi ba câu liên tiếp thì chuyển phần còn lại sang NLLB. NLLB lỗi ba câu liên tiếp thì dừng, giữ nguyên các câu chưa sửa. Không đổi cache/dữ liệu gốc/timeline; chỉ ghi edited.vi.srt có sao lưu. Không bảo đảm chất lượng bản dịch dự phòng; nhật ký ghi backend và số câu sửa bằng NLLB.
- Linux Python 3.13.5: py_compile module/test thành công; python -m unittest -v test_repair_subtitles: **16/16 đạt, 0 skip, 0,007 giây**, gồm 10 test cũ và 6 test mới (chỉ fallback câu lỗi, không nạp nếu không cần, NLLB-only, chuyển sau ba lỗi Ollama, dừng NLLB và lỗi lưu). Hộp thoại Tk độc lập qua xvfb-run: đạt, chọn hai câu, một câu Ollama thành công và một câu được NLLB giả lập cứu, kiểm tra CPU, đóng model, SRT thật và bảo toàn dòng khác. Đối chiếu repair_dialog 6410 ký tự, fingerprint 4f9c7cd5. App xung quanh/lock trong harness giả lập; đã cập nhật test UI để kiểm tra luồng kết hợp trong app đầy đủ nhưng chưa chạy test đó hoặc toàn bộ 103 test trên Windows. Chưa chạy model NLLB thật trên các câu 148/186, chưa đo mức tăng tỷ lệ dịch thành công. Không cần cập nhật trong lúc lượt sửa hiện tại đang chạy.

## Hiệu đính chuyên sâu theo đoạn 100 câu (24/12/2026)

- Nhu cầu người dùng: sau khi đã dịch phần chữ Trung còn sót, một số lời thoại vẫn thiếu nhất quán; muốn hiệu đính theo đoạn 100 câu. Thêm chế độ độc lập trong Biên tập phụ đề, phạm vi hoặc cả phim; chuyển tiếp 10 câu, phân tích theo cửa sổ có giới hạn và ghi chú cuốn chiếu, hiệu đính 4 câu/lượt, kiểm tra ID/nội dung, thử nhóm nhỏ hoặc văn bản đơn. Không sửa timeline, auto.vi.srt hay cache. NLLB chỉ dự phòng câu còn lỗi nội dung sau lượt Ollama. Không bảo đảm chất lượng ngữ nghĩa.
- Checkpoint riêng có mã băm nguồn/bản hiện tại và cấu hình. Journal trước/sau đối chiếu trạng thái khi SRT đã ghi nhưng tiến độ chưa ghi; nếu không khớp thì từ chối tiếp tục. Sao lưu bản trước lần ghi đầu; giữ câu ngoài phạm vi và các câu bị từ chối.
- Linux Python 3.13.5: py_compile module mới và repair_subtitles.py đạt; python -m unittest -v test_repair_subtitles test_context_review: **29/29 đạt, 0 skip, 0,220 giây**, gồm 16 test cũ + 13 test mới. Test phân tích đủ 100 cue và biên, nhiều đoạn, liền kề, sai ID, fallback, cảnh báo mới, hủy và tiếp tục, journal trước/sau lỗi ghi, thay đổi bên ngoài, HTTP lỗi, timeline, phân tích thất bại, sao lưu. Các bộ dịch/HTTP giả lập.
- Hộp thoại Tk độc lập qua xvfb-run: đạt, chạy nguyên method context_review_dialog (7394 ký tự, fingerprint 1ff32c2c), chọn phạm vi ba câu; model giả lập, NLLB CPU giả lập, đọc/ghi SRT thật từ bản gốc; xác nhận checkpoint, bảo toàn câu ngoài phạm vi và auto.vi.srt, nút chạy hiển thị trong hộp thoại. App xung quanh và lock giả lập. Thêm một test UI đầy đủ nhưng chưa chạy test đó và toàn bộ 117 test do không clone được repo hiện hành (DNS). Chưa kiểm chứng model thật hay chất lượng xưng hô/ngữ cảnh trên phim 1.932 câu; ảnh giao diện README vẫn là phiên bản trước.

## Sửa phụ đề thủ công sau hiệu đính (24/12/2026)

- Thêm hộp thoại từ nút Sửa thủ công hoặc nhấp đúp dòng; lọc lỗi nội dung, sao chép lời Trung đúng timeline và tối đa ba câu lân cận mỗi phía, nhập bản dịch mới, Lưu câu hoặc Lưu và câu tiếp. Hỏi trước khi bỏ bản gõ chưa lưu, không gọi dịch AI. Lưu từng câu qua khóa dự án và atomic SRT, sao lưu một lần mỗi phiên, từ chối khi nguồn hoặc bản dịch bị đổi ngoài ứng dụng. Không đổi thời gian, bản tự động hoặc cache; không có cơ chế khóa dòng chống AI sửa lại.
- Linux Python 3.13.5: py_compile manual_subtitles.py, test_manual_subtitles.py và method mới đạt. `python -m unittest -v test_manual_subtitles test_repair_subtitles test_context_review`: **39/39 đạt, 0 skip, 0,227 giây**, gồm 10 test sửa thủ công và 29 test cũ. Các module sửa chọn lọc/hiệu đính đối chiếu đúng blob hiện hành. Test thủ công kiểm tra timeline, sao lưu, re-open, Unicode/số, khớp nguồn, phát hiện sửa ngoài, lỗi ghi và phạm vi thay đổi.
- `xvfb-run -a -s '-screen 0 1280x900x24' python check_dialog.py` trong harness Linux: đạt. Method manual_dialog nguyên văn (7594 ký tự, fingerprint c26092c2) chạy trên App từ ZIP gốc 2.0, dùng Tk, khóa dự án, SRT thực tế và dữ liệu mẫu. Kiểm tra lọc hai câu lỗi, clipboard, Lưu và câu tiếp, sửa câu tiếng Việt, giữ dòng khác/timeline/bản auto, backup và mở lại. Ảnh chụp hộp thoại mẫu lưu screenshots/05-sua-thu-cong-mau.png. Chưa chạy test UI mới trên bản 2.1 tích hợp hoặc toàn bộ 128 test, do không clone được GitHub qua DNS. Chưa kiểm tra Windows; không thay đổi thuật toán dịch. Không cần cập nhật khi hiệu đính đang chạy.

## Khôi phục hiệu đính khi chạm giới hạn token (24/12/2026)

- Nhật ký người dùng: hiệu đính cả phim đã qua 300 cue, dừng ở cửa sổ 49–64/120 của đoạn 301–400 do hai lần chạm num_predict. Nhiều lỗi JSON Extra data/thiếu ID làm tăng số yêu cầu; tốc độ model cũng giảm trong quá trình chạy, chưa xác định nguyên nhân phần cứng.
- Giới hạn mặc định 250 cue mới/lượt (có thể tắt), không đổi chữ ký checkpoint VERSION=1, phạm vi/model/cấu hình hoặc timeline. Giữ ghi chú đoạn đang xử lý nếu tiếp tục. NLLB chỉ dự phòng câu chưa dịch thuộc phần đã kiểm tra; checkpoint tiếp tục cả phần chưa xử lý. Dùng prompt phân tích ngắn hơn; lỗi nội dung/giới hạn token hoặc TimeoutError chia cửa sổ nhỏ, không chấp nhận đầu ra bị cắt. Lỗi hệ thống hoặc cửa sổ đơn thất bại vẫn dừng an toàn. Dùng định dạng dòng ID | nội dung, chấp nhận JSON tương thích chỉ khi đúng tập ID; câu đơn gọi trực tiếp văn bản.
- Linux Python 3.13.5: py_compile context_review.py test_context_review.py đạt; python -m unittest -v test_context_review test_repair_subtitles test_manual_subtitles: **46/46 đạt, 0 skip, 0,418 giây**. 7 test mới: chia cửa sổ khi giới hạn token (kể cả lỗi do engine ném), timeout, dừng lỗi máy chủ, giao thức ID/JSON và từ chối ID sai, câu đơn, khôi phục checkpoint version 1 đã xong 300 cue rồi tạm dừng chính xác sau 250 cue mới, NLLB không sửa câu chưa kiểm tra. Các model giả lập.
- Hộp thoại Tk độc lập qua xvfb-run: đạt, method context_review_dialog 7621 ký tự, fingerprint 2b301126; nút và checkbox mới hiển thị, kiểm tra lưu SRT thật với 3 cue và NLLB giả lập, giữ bản auto. App xung quanh/khóa trong harness giả lập. Chưa chạy toàn bộ 135 test trên bản tích hợp Windows, chưa chạy Ollama thật hoặc khẳng định tốc độ tăng. Ảnh README cũ chưa thể hiện tùy chọn mới.

## Hiệu đính thích ứng khi định dạng nhóm không hợp lệ (24/12/2026)

- Nhật ký người dùng: checkpoint 300 cue đã tiếp tục thành công qua bước phân tích đoạn 301–400. Các phản hồi nhóm liên tục bị từ chối Invalid ID line format, câu đơn có lỗi nội dung hoặc cảnh báo chất lượng mới. Dừng sau câu 332; tổng kết 41 đã sửa, 25 chưa sửa, 266 giữ nguyên, 1600 chưa xử lý. Chưa có phản hồi thô của model để xác định chính xác dạng sai.
- Bản sửa giữ nguyên điều kiện kiểm định/ID, ghi nhớ hai phản hồi nhóm không hợp lệ liên tiếp trong mỗi lượt và chuyển sang từng câu, vẫn dùng ghi chú đoạn cùng tối đa sáu câu lân cận mỗi phía theo giới hạn byte. Không tăng bộ đếm dừng khi bản sửa bị từ chối nhưng câu cũ không có lỗi nội dung cơ bản; giữ nguyên bản cũ, vẫn ghi ID vào failed để rà soát. Ba lỗi liên tiếp trên câu thực sự chưa dịch khi tắt NLLB, lỗi máy chủ/kết nối, và ba lỗi NLLB liên tiếp vẫn dừng an toàn. Không đổi VERSION, chữ ký checkpoint, timeline, auto SRT, hay giới hạn 250 câu mới.
- Linux Python 3.13.5: py_compile context_review.py test_context_review.py đạt; `python -m unittest -v test_context_review test_repair_subtitles test_manual_subtitles`: **50/50 đạt, 0 skip, 0,354 giây** (46 test trước và 4 mới). Test 12 đề xuất gây cảnh báo bị từ chối không làm dừng; thích ứng sau hai lỗi định dạng, vẫn truyền ghi chú; dừng khi ba câu trở lên thực sự chưa dịch và không có fallback; checkpoint version 1 giả lập đã kiểm tra 332 câu, tiếp tục chính xác 333–582 dù các đề xuất mới bị từ chối, không thay bản cũ, tạm dừng sau 250 câu mới. Model giả lập. Không chạy lại toàn bộ 139 test hoặc UI Windows; không thay UI. Chưa kiểm chứng tốc độ/độ chính xác bằng Ollama thật.

## Biên tập đồng bộ video và phụ đề (24/12/2026, nhánh thử)

- Thêm video_review.py và video_review.html; dùng máy chủ loopback theo phiên, HTTP Range, overlay phụ đề theo currentTime, gọi ManualSession để lưu với khóa dự án. Tích hợp nút Biên tập cùng video và cập nhật bảng desktop khi kết thúc. Không tăng phiên bản phát hành.
- Linux, Python 3.13.5, Node.js 22.16.0: `python -m py_compile video_review.py` và kiểm tra cú pháp đoạn method Tk mới: đạt. Trích script từ video_review.html rồi `node --check`: đạt.
- `python -m unittest -v test_video_review`: 5/5 đạt, không skip; chạy lại sau sửa callback đóng trang: 5/5 đạt. Test dùng session giả lập và dữ liệu byte, kiểm tra trang/state, HTTP Range/HEAD/416, lưu dưới khóa, giữ cue khác/timestamp/video, chống draft cũ, token/Host/Origin và dừng phiên. Đây không phải kiểm thử playback hay lưu SRT thật đầu-cuối.
- Tạo clip mẫu 8 giây MP4 H.264/AAC bằng FFmpeg với hình tổng hợp và âm sine. Phép thử Playwright/Chromium bị chặn ở bước mở localhost (`ERR_BLOCKED_BY_ADMINISTRATOR`), chưa chạy qua các thao tác phát tiếng/hình, overlay, lặp và lưu từ trình duyệt. Không có ảnh giao diện mới đã kiểm chứng.
- Thêm bài test_video_review_dialog trong test_ui.py để kiểm tra liên kết với ManualSession, lưu SRT thật, giữ timeline và đồng bộ bảng Tk. Chưa chạy bài tích hợp này hoặc bộ test_engine/test_ui đầy đủ vì môi trường container không truy cập được GitHub để checkout repo. Cần chạy test.bat (145 test dự kiến) và thử video có tiếng bằng Chrome/Edge trên Windows trước khi merge main. Không kiểm thử AI/GPU/YouTube trong lần thay đổi này.

## Kiểm thử lại bàn biên tập (24/12/2026)

- Chạy lại `python -m unittest -v test_video_review` trong container Linux Python 3.13.5: 5/5 đạt, không skip (0,557 giây). Chạy lại browser_check.py bằng Chromium: vẫn bị chính sách môi trường chặn loopback (ERR_BLOCKED_BY_ADMINISTRATOR); quyền GitHub admin/push đã được xác nhận và không liên quan hạn chế này.
- Bổ sung workflow GitHub Actions cho Ubuntu và Windows, dùng video tổng hợp và model giả lập. `test_video_review_browser.py` yêu cầu Chrome + Playwright, thử giải mã tín hiệu audio thực, tua/lặp/overlay và lưu SRT qua HTTP. Chưa có kết quả CI tại thời điểm commit. Không tuyên bố đã kiểm thử phát phim người dùng.

- CI Ubuntu, Python 3.12.16, lần chạy [51541077949](https://github.com/tbao4151/translate_film/actions/runs/51541077949): toàn bộ 145/145 bài offline đạt, 11,955 giây, không skip. Smoke test Chrome mở được localhost nhưng lỗi tại Playwright wait_for_function do cơ chế eval bị CSP từ chối. Thay wait_for_function bằng polling từ Python qua page.evaluate; không thay CSP hoặc logic ứng dụng. Chưa xác nhận playback cho đến khi chạy lại.

- CI Windows lần chạy [51541077173](https://github.com/tbao4151/translate_film/actions/runs/51541077173): 143/145 bài đạt, 2 bài thất bại (20,189 giây), không skip. Hai lỗi tại test_chunk_checkpoint_cancel_resume và test_project_listing do cùng đường dẫn được biểu diễn dạng 8.3 (RUNNER~1) và dạng đầy đủ (runneradmin). Sửa hai assertion dùng Path.samefile để xác minh chính xác cùng đối tượng trên hệ thống tệp, không thay đổi engine, cơ chế checkpoint hoặc đường dẫn lưu dự án. Các bài mới của bàn biên tập đều đạt. Smoke test Chrome Windows chưa chạy do bộ offline thất bại; sẽ chạy lại trong CI.

### Kết quả cuối (commit 1e7672f)

[GitHub Actions run 51541436848](https://github.com/tbao4151/translate_film/actions/runs/51541436848) kết thúc thành công trên cả hai hệ điều hành, Python 3.12.16.

| Môi trường | Offline suite | Chrome smoke test |
|---|---:|---:|
| Ubuntu | 145/145, 11,260 giây, không skip | 1/1 |
| Windows | 145/145, 21,736 giây, không skip | 1/1 |

Chrome thật trên CI phát clip tổng hợp MP4 H.264/AAC, tua đúng câu, giải mã tín hiệu audio không im lặng bằng Web Audio API, overlay theo văn bản sửa trực tiếp, dừng/lặp đoạn, che chữ, lưu và chuyển câu, kết thúc phiên; không phát sinh page error. SRT thật lưu đúng nội dung/timestamp, có backup, bản auto và SHA-256 video gốc giữ nguyên. Các kiểm thử AI trong offline suite dùng mock; không chạy lại model, GPU, check_audio_decode.py (probe Faster Whisper) hoặc YouTube. Không có dữ liệu phim thật của người dùng để xác nhận chất lượng dịch, timing hay codec cụ thể. Bản cập nhật báo cáo này chỉ thay tài liệu, không thay mã đã được CI xác minh.

## Kết quả kiểm thử gốc trên Linux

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
- Đã có log kiểm thử ngoại tuyến và cài đặt trên Windows do người dùng cung cấp (xem mục cập nhật). Chưa xác nhận kết quả Windows sau bản sửa, driver NVIDIA/CUDA và NVENC.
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

## Cỡ chữ và chỉnh timeline cùng video (24/12/2026)

- Thêm cỡ chữ 18–64 theo chuẩn ASS PlayResY=720, điều chỉnh preview và áp dụng khi xuất; thêm mốc bắt đầu/kết thúc, tách và chèn cue với kiểm tra biên và overlap. Bảo toàn nguồn/auto/backup, tái tính ánh xạ chính xác, từ chối ghi bằng revision cũ. Không thay đổi pipeline nhận diện/dịch.
- Thêm 4 bài offline (2 ManualSession, 2 HTTP), mở rộng kiểm thử Tk và Chrome trên video tổng hợp. Tổng dự kiến 149 bài offline + 1 Chrome trên mỗi hệ điều hành. Chờ CI thực tế. Không kiểm thử lại model AI, GPU, codec khác hoặc phim người dùng.

- Cải thiện chọn câu tại playhead không tua lại; tách tự chọn cue đang phát khi ô sửa đang ở câu khác, giữ xác nhận bản nháp. Mở rộng Chrome test cho trường hợp lệch câu đang phát/câu đang chọn.

- CI lần đầu [51556382160](https://github.com/tbao4151/translate_film/actions/runs/51556382160), Ubuntu: 149/149 offline, 11,558 giây, không skip. Chrome thao tác thêm/tách/sửa mốc và cỡ chữ xong nhưng phát sinh pageerror khi kết thúc: ResizeObserver đọc control đã bị tháo. Thêm kiểm tra closed và disconnect observer trước khi thay DOM, dọn segment. Chờ kết quả CI của commit sửa.

- CI sau sửa, commit `63768b4`, [51556629028](https://github.com/tbao4151/translate_film/actions/runs/51556629028): thành công toàn bộ. Linux: 149/149 offline (9,303 giây), 1/1 Chrome (6,752 giây). Windows: 149/149 offline (21,746 giây), 1/1 Chrome (13,090 giây). Không có test bị bỏ qua trong các bộ chạy trên từng hệ điều hành. Kiểm thử video/audio thật với clip tổng hợp, không dùng phim người dùng; không chạy lại model AI/GPU hoặc benchmark tốc độ.

## Xóa phụ đề trực tiếp trong bàn biên tập video

- Xóa theo chỉ số câu được xác nhận và revision; giữ nguyên playhead, nguồn Trung, auto SRT, video, timestamp câu khác; sao lưu trước thay đổi. Hoàn tác một lần xóa gần nhất trong phiên trước thay đổi phụ đề khác. Chặn xóa câu cuối vì parser hiện tại yêu cầu ít nhất một cue; không thay đổi pipeline AI.
- Bổ sung 3 test offline (2 ManualSession, 1 HTTP), mở rộng Tk và Chrome cho xác nhận/hủy, xóa, hoàn tác, chèn lại mốc cũ, đồng bộ và lưu SRT. Tổng dự kiến 152 offline + 1 Chrome mỗi hệ điều hành. Chưa có kết quả CI bản này. Video tổng hợp, không dùng phim người dùng.

- CI commit `a731d5d`, [51600029906](https://github.com/tbao4151/translate_film/actions/runs/51600029906): thành công toàn bộ. Linux 152/152 offline (8,533 giây), 1/1 Chrome (14,872 giây); Windows 152/152 offline (18,558 giây), 1/1 Chrome (12,873 giây). Không có test bị bỏ qua trong các bộ kiểm thử chạy. Xác nhận xóa, hủy, hoàn tác, chèn thay thế, giữ mốc thời gian/playhead và ghi SRT đúng; video mẫu tổng hợp. Chưa kiểm thử phim thật của người dùng hoặc chạy lại AI/GPU.

## Nền tảng 3.0 — bước 1: nhận diện tự động và dữ liệu độc lập

- Thêm 5 kiểm thử ngoại tuyến: chọn track văn bản tiếng Trung và từ chối track không phù hợp; trích track SRT thật bằng FFmpeg, tái sử dụng cache và ưu tiên SRT nhập tay; phim chỉ có audio dùng cache Whisper; track gắn nhãn sai chuyển Whisper; UI preset auto giữ SRT và không tự thêm dải che. Các phép thử nhận diện/dịch sử dụng model giả lập.
- Dự kiến 157 test offline và bài Chrome hiện có trên mỗi hệ điều hành. Môi trường tác giả không thể clone repo do DNS github.com; chưa chạy bộ test mới, chờ CI của PR. Không khẳng định chất lượng nhận diện âm thanh thật, dịch thuật hoặc hiệu năng GPU đã được kiểm chứng.
- Chưa tự phát hiện phụ đề gắn trên hình, chưa kiểm định mức đầy đủ của track nhúng, chưa thêm diarization hoặc bộ nhớ toàn phim. Các mode và cache cũ vẫn được giữ theo thiết kế; cần xác minh bằng test hồi quy.

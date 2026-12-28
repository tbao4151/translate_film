# Đánh giá chất lượng và hiệu năng

## Mốc ngày 28/12/2026

Đối chiếu cùng ba câu phổ thông thoại trên [AISHELL-1, Apache 2.0](https://www.openslr.org/33/), [bản sao tập test, dòng 0–2](https://huggingface.co/datasets/AudioLLMs/aishell_1_zh_test). Script kiểm tra SHA-256 mẫu giọng trước khi ghép với hình màu thành MP4 H.264/AAC 13 giây không có phụ đề. Không lưu media trong Git.

| Cấu hình thực tế | Số cue | CER chưa đổi hệ chữ | Thời gian đo |
|---|---:|---:|---|
| Python e4b787a, Faster Whisper 1.2.1 small CPU int8 | 3 | 2/38 (5,26%) | 7,660 giây ở recognize_asr |
| FFmpeg 9.1, whisper.cpp base CPU và Silero | 3 | 10/38 (26,32%) | 16,913 giây chạy bộ lọc |
| FFmpeg 9.1, whisper.cpp small CPU và Silero | 2 | 8/38 (21,05%) | 20,743 giây chạy bộ lọc |
| [C# 799e8ef, Windows CI](https://github.com/tbao4151/translate_film/actions/runs/52339583619), FFmpeg và whisper.cpp base CPU | 3 | 10/38 (26,32%) | 23,373 giây ở StudioService.RecognizeAsync |

Ba dòng đầu đo trên cùng Windows x64 16 GB RAM. Tính khoảng cách Levenshtein sau khi giữ các ký tự U+3400–U+9FFF. Không chuẩn hóa phồn thể về giản thể, vì vậy nhiều khác biệt là cách viết. Ví dụ, kết quả small ghép hai câu cuối thành một cue và có chữ phồn thể. Các mốc bắt đầu và kết thúc phép đo, cách lọc tín hiệu, lượng tử hóa và phần cứng CI khác nhau. Mỗi cấu hình chỉ chạy một lần cho phép đo. Không suy ra tốc độ tương đối của C# và Python. Không coi ngắt câu khác là mất lời. Chưa có mốc thời gian chuẩn do người nghe duyệt.

Bản Python smoke_ai.py dùng Faster Whisper và NLLB thực, tạo được SRT và MP4. Kiểm tra sơ bộ cho thấy câu đầu nói về giao dịch gần như đình trệ nhưng NLLB lại diễn đạt về dịch vụ kinh doanh. Chưa có bản dịch Gemini hoặc kết quả kiểm duyệt độc lập để tính tỷ lệ sai nghĩa.

## Cách tái hiện

Trên Windows với FFmpeg đầy đủ, .NET 10 SDK và model cục bộ. Hai script PowerShell có tải tệp công khai từ Hugging Face. Công cụ Python chỉ dùng nội bộ, cần môi trường cũ và model small đã có trong cache.

```powershell
.\scripts\whisper-models.ps1
.\scripts\whisper-smoke.ps1
dotnet test -c Release --filter FullyQualifiedName~MediaWhisperTests --logger "console;verbosity=detailed"
.\.venv\Scripts\python.exe benchmarks\measure_asr.py --video $env:VSS_WHISPER_VIDEO
```

Để đo small, dùng `whisper-models.ps1 -Size small` và `whisper-smoke.ps1 -ModelPath "$env:LOCALAPPDATA\VietsubStudio\models\ggml-small.bin"`. Để chấm SRT tiếng Trung cùng mẫu, thay `--video` bằng `--srt` và đường dẫn SRT. Tệp tổng hợp trong thư mục tạm chỉ dành cho kiểm thử.

## Điều kiện trước khi phát hành

- Hiện mới có mốc kỹ thuật. Bắt buộc có bộ phim được phép dùng, bản lời chuẩn theo thời gian, người kiểm duyệt Trung–Việt và mẫu đủ nhiều thể loại trước khi đặt ngưỡng chất lượng.
- Cùng video, track, đoạn, bản chuẩn và cấu hình máy cho các bộ nhận diện. Đo cả tỷ lệ bỏ sót, thêm lời, CER nguyên bản và CER chuẩn hóa, độ lệch đầu/cuối cue. Đối chiếu riêng khoảng im lặng, phương ngữ, nhạc nền và chồng lời.
- So sánh dịch trên cùng lời Trung. Chấm mù sai nghĩa, tên, vai vế, thuật ngữ, nhất quán qua các giai đoạn và độ tự nhiên. Ghi kèm model, prompt, cache nóng/lạnh, thời gian, peak RAM/VRAM, retry, token và phí thực nếu có quyền dùng API. Chưa có số liệu cho các mục này.
- Chặn tích hợp nếu mất câu đã khóa, sai ID, sửa timeline ngoài yêu cầu, mất checkpoint đã commit, tự dùng cloud hoặc ghi đè đầu ra. Các thử nghiệm 5, 30, 90, 121 phút chỉ dùng hình tổng hợp thưa để kiểm tra mốc cuối và remux.

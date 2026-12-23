# Vietsub Studio 2.0.0 — Release candidate

Ứng dụng desktop Windows chuyên tạo phụ đề tiếng Việt cho phim tiếng Trung. Không cần tài khoản, server hoặc API trả phí. Nguồn phim và kết quả xử lý nằm trên máy của bạn. Đây là bản ứng viên phát hành: các bài kiểm thử lõi và giao diện ngoại tuyến đã đạt; AI thật, YouTube thật và Windows chưa được xác minh trong môi trường bàn giao.

## 1. Cài đặt (Windows 10/11, 64-bit)

1. Giải nén toàn bộ thư mục. Cài Python 3.11 64-bit từ https://www.python.org/downloads/windows/ (3.12 cũng được dự kiến hỗ trợ). Giữ Python Launcher `py` khi cài.
2. Mở `install_tools.bat` để cài FFmpeg và Deno qua winget nếu chưa có. Hoặc tự cài `winget install --id Gyan.FFmpeg -e` và `winget install --id DenoLand.Deno -e`. Đóng cửa sổ cũ sau khi cài để làm mới PATH. Deno chỉ cần cho YouTube.
3. Mở `setup.bat`: tạo `.venv` và cài thư viện từ `requirements.txt`. Cần Internet và dung lượng trống cho PyTorch và các mô hình. Không chạy bằng quyền admin nếu không cần.
4. Mở `test.bat` để chạy kiểm tra ngoại tuyến. Kết quả `OK` và không có test bị bỏ qua là điều kiện tiếp theo. Các bài kiểm thử tự tạo video mẫu; không cần tải phim thật. Sau đó mở `run.bat`.
5. Trước khi xử lý cả phim dài, kéo một video cục bộ được phép sử dụng, có lời thoại tiếng Trung rõ ngay 30 giây đầu, vào `test_ai.bat`. Bước này chạy **Whisper, NLLB và FFmpeg thật** trên clip thử. Lần đầu sẽ tải mô hình. Kiểm tra file MP4 kết quả và lời dịch mẫu; nếu không đạt, xem lỗi và khắc phục trước khi chạy dài. Nếu đoạn đầu chưa có thoại, dùng lệnh dưới để chọn vị trí khác.

```powershell
.\.venv\Scripts\python.exe smoke_ai.py "D:\Phim\tap1.mp4" --start 60 --seconds 30
```

Đối với Ollama đã cài và tải model cục bộ:

```powershell
ollama pull qwen2.5:7b
.\.venv\Scripts\python.exe smoke_ai.py "D:\Phim\tap1.mp4" --start 60 --translator ollama
```

`test_ai.bat` không được chạy trong môi trường bàn giao do không thể tải model; đây là phép thử người dùng có thể chạy để xác minh cấu hình thực tế. PASS xác nhận luồng kỹ thuật, không bảo đảm từng câu được dịch chính xác.

## 2. Quy trình hằng ngày

- Trang **Tạo phụ đề**: nhập video MP4/MKV/MOV/WEBM, thư mục video hoặc link YouTube mà bạn có quyền tải và xử lý theo điều khoản nền tảng. Link ví dụ được điền sẵn từ yêu cầu. Ứng dụng không vượt DRM/đăng nhập/chặn truy cập. Nếu tải thất bại, thử cập nhật `update_youtube.bat`, hoặc dùng file cục bộ đã được phép tải.
- Chọn **Cân bằng · NLLB** (mặc định, CPU) hoặc **Ngữ cảnh · Ollama**. NLLB dịch từng dòng; Ollama dùng các dòng lân cận, từ điển và chỉ dẫn bối cảnh. Không tự chuyển dịch vụ nếu có lỗi.
- Chọn **SRT / ASS — kiểm tra trước**. Bấm Bắt đầu. Đổi sang trang Nhật ký để theo dõi. Có thể dừng an toàn sau mỗi phần đã lưu; khi đang chạy model hoặc đang đợi Ollama, thao tác dừng có thể phải chờ phần hiện tại.
- Trang **Biên tập phụ đề**: tìm tiếng Trung/Việt hoặc mốc bắt đầu, lọc câu cần rà soát, sửa câu và thời gian, thêm/xóa, thay thế văn bản, xem khung hình tại câu đã chọn, Ctrl+Enter để áp dụng và Ctrl+S để lưu. Phần mềm chỉ xem khung hình tĩnh, không phải trình phát phim tích hợp; nút Mở video dùng trình phát hệ thống.
- Chọn Xuất video: **MP4** gắn chữ cố định, mã hóa lại hình ảnh; **MKV** chứa phụ đề bật/tắt, sao chép luồng video/audio. Kiểu chữ và dải che phụ đề gốc chỉ áp dụng khi xuất MP4. Dải che là hình chữ nhật đen, không phải xóa chữ AI.
- Thư viện dự án: mở bản dịch mới nhất, tiếp tục lần xử lý dở, mở bản dịch cũ, mở thư mục dự án. Khi nguồn video thay đổi kích thước/thời điểm sửa, tạo dự án mới để tránh cache sai. Không di chuyển nguồn hay thư mục kết quả khi đang xử lý.

## 3. Phim dài hơn một giờ

Không có giới hạn 60 phút do ứng dụng đặt ra. Mặc định chia âm thanh thành đoạn 5 phút và thêm vùng chồng 3 giây ở biên; thời gian lời thoại được chuyển về timeline gốc. Mỗi đoạn WAV chỉ được tạo tạm. Nhận diện và dịch lưu cache riêng, thay bộ dịch hoặc từ điển không phải nhận diện lại nếu cấu hình ASR và nguồn không đổi. Mỗi revision giữ bản đã sửa riêng. Khôi phục bằng **Thư viện dự án → Tiếp tục xử lý → Bắt đầu** hoặc chọn đúng nguồn và cấu hình cũ.

| Độ dài phim | Số đoạn (5 phút) |
|---|---:|
| 1 giờ | 12 |
| 1 giờ 30 phút | 18 |
| 2 giờ | 24 |
| 4 giờ | 48 |

Thời gian thực tế phụ thuộc CPU/GPU, model, lượng lời thoại, độ phân giải, tốc độ tải và dung lượng đĩa. Chưa có benchmark trên máy của bạn. Nên dành khoảng 15–30 GB trống lúc bắt đầu, nhiều hơn với phim 1080p dài hoặc nhiều revision. Nếu chỉ xem phim, MKV/SRT thường tiết kiệm thời gian hơn MP4.

## 4. Thiết lập nâng cao

- Whisper: `small` CPU mặc định; `medium` hoặc `large-v3` có thể tăng chất lượng nhưng cần nhiều RAM/VRAM và thời gian. CUDA cần driver NVIDIA và các thư viện tương thích CTranslate2 (CUDA 12 cuBLAS, cuDNN 9 theo tài liệu Faster Whisper); GPU không bắt buộc. PyTorch CUDA cho NLLB là cấu hình riêng. Kiểm tra môi trường chỉ xác nhận thư viện/chương trình có mặt, không chứng minh CUDA hoạt động; chạy smoke test `--device cuda` để xác nhận.
- `audio_track=0` mặc định nhận diện luồng âm thanh đầu. Chọn track khác nếu có nhiều ngôn ngữ. Video xuất giữ các luồng audio; MKV sẽ giữ codec nguồn nếu tương thích.
- Chọn SRT tiếng Trung UTF-8 nếu đã có: bỏ qua Whisper, dịch theo timeline SRT. Nguồn SRT chỉ dành cho một video, không phải cả thư mục. Chú ý SRT sai hoặc vượt quá thời lượng sẽ báo lỗi.
- Ollama cần chạy trên `127.0.0.1:11434`, model cục bộ được tải trước. Chế độ `auto`, `modern`, `historical` thay đổi cách xưng hô. Bộ dịch xác minh đủ ID, thử lại và chia nhỏ batch nếu JSON không hợp lệ. Không dùng tên model cloud.
- Từ điển mẫu dành cho phim 转移体感: `names` dùng trong prompt Ollama; `replace_vi` là thay cụm từ kết quả cho cả hai bộ dịch. NLLB không đảm bảo giữ đúng mọi tên gốc. Chỉnh trong giao diện rồi dịch lại; bản dịch cũ vẫn được giữ. Không áp đặt từ điển phim này cho phim khác nếu không phù hợp.
- Cỡ chữ dùng hệ quy chiếu 720 dòng, tự điều chỉnh theo tỷ lệ phim ngang/dọc. Rà lại dải che chữ bằng Xem khung hình. QC cảnh báo chữ Hán còn sót, đọc nhanh, quá dài, quá ngắn, chồng thời gian và vượt thời lượng; không tự sửa hoặc đảm bảo đúng ngữ nghĩa.

## 5. Dữ liệu và cấu trúc

```text
app.py                  Giao diện desktop
engine.py               Nhận diện, dịch, lưu trạng thái, FFmpeg, QC
smoke_ai.py             Test AI thật với clip cục bộ do người dùng chọn
test_engine.py          Kiểm thử lõi và tích hợp FFmpeg
test_ui.py              Kiểm thử thao tác giao diện
setup.bat / run.bat     Cài đặt / khởi chạy
install_tools.bat       Cài công cụ hệ thống theo yêu cầu
update_youtube.bat      Cập nhật yt-dlp
test.bat / test_ai.bat  Test ngoại tuyến / test AI thật
glossary.json           Từ điển mẫu
TEST_REPORT.md          Kết quả kiểm thử và giới hạn
```

Mặc định dự án lưu tại `~/VietsubStudio/output`. Mỗi video có thư mục riêng, `.cache/` chứa checkpoint, `run.json` lưu lần chạy dở, `project.json` trỏ bản dịch hoàn chỉnh, `revisions/<id>/` chứa SRT/ASS và video đã xuất. File `edited.vi.srt` không bị ghi đè khi đổi bộ dịch. Nhật ký và thiết lập lưu ở `%LOCALAPPDATA%/VietsubStudio` trên Windows. Không tự xóa cache hoặc video nguồn. Chỉ xóa dữ liệu dự án khi đã sao lưu những phụ đề cần giữ.

## 6. Kiểm thử và nguồn tham khảo

Xem `TEST_REPORT.md`. Cài FFmpeg và Python rồi chạy `python -m unittest -v test_engine test_ui`. Linux chạy GUI test qua `xvfb-run -a python -m unittest -v test_ui`. Các bài test kiểm tra luồng kỹ thuật với test double ASR/dịch, không chấm độ chính xác mô hình.

Mã tích hợp tham khảo tài liệu công khai, không sao chép mã dự án bên ngoài:
- [Faster Whisper](https://github.com/SYSTRAN/faster-whisper): VAD, CUDA, INT8.
- [VideoLingo](https://github.com/Huanshere/VideoLingo): thiết kế phân đoạn, ngữ cảnh, thuật ngữ và checkpoint.
- [Ollama Structured Outputs](https://docs.ollama.com/capabilities/structured-outputs): schema JSON.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) / [EJS](https://github.com/yt-dlp/ejs): tiếp nhận video được phép tải.
- [FFmpeg](https://ffmpeg.org/): render và remux.
- [NLLB-200 distilled 600M](https://huggingface.co/facebook/nllb-200-distilled-600M): giấy phép CC-BY-NC-4.0, dùng phi thương mại. Nếu dùng thương mại, thay bằng mô hình có giấy phép phù hợp. Các model Ollama có giấy phép riêng.

## 7. GitHub

Repo mục tiêu: `https://github.com/tbao4151/translate_film`. Lần ghi trước bị công cụ chặn, vì vậy bản này được cung cấp dưới dạng mã nguồn ZIP, chưa có commit trên repo. Có `.gitignore` để loại dữ liệu phim, môi trường ảo và cache. Kiểm tra mã và chính sách sử dụng trước khi commit lên repo public. Không có token hoặc API key trong mã nguồn.

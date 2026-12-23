# Vietsub Studio 2.0.0 — Release candidate

Ứng dụng desktop Windows chuyên tạo phụ đề tiếng Việt cho phim tiếng Trung. Không cần tài khoản, server hoặc API trả phí. Nguồn phim và kết quả xử lý nằm trên máy của bạn. Đây là bản ứng viên phát hành: 25/25 bài kiểm thử lõi và giao diện ngoại tuyến đã đạt trên Linux. Lần kiểm thử đầu trên Windows với Python 3.12.9 và FFmpeg 9.1 đạt 24/25; lỗi đọc ASS theo encoding mặc định cp1258 đã được sửa, người dùng xác nhận đã chạy lại thành công. Lần xử lý video thật đầu tiên phát hiện xung đột Faster Whisper 1.2.1 / PyAV 19.1.0; đã giới hạn PyAV dưới 19 và thêm phép thử giải mã WAV. Chưa xác nhận xử lý AI thật thành công sau bản sửa; YouTube thật chưa được xác minh.

## Tải mã nguồn

Tải ZIP từ [GitHub](https://github.com/tbao4151/translate_film) (Code → Download ZIP) và giải nén, hoặc clone repository:

```powershell
git clone https://github.com/tbao4151/translate_film.git
cd translate_film
```

## Giao diện

[Xem trang tạo phụ đề](screenshots/01-tao-phu-de.png) · [Xem trang biên tập](screenshots/02-bien-tap.png) · [Xem trang cài đặt](screenshots/03-cai-dat.png).

![Giao diện tạo phụ đề](screenshots/01-tao-phu-de.png)

## 1. Cài đặt (Windows 10/11, 64-bit)

1. Mở thư mục mã nguồn đã giải nén hoặc clone. Cài Python 3.11 64-bit từ https://www.python.org/downloads/windows/ (3.12 cũng được dự kiến hỗ trợ). Giữ Python Launcher `py` khi cài.
2. Mở `install_tools.bat` để cài FFmpeg và Deno qua winget nếu chưa có. Hoặc tự cài `winget install --id Gyan.FFmpeg -e` và `winget install --id DenoLand.Deno -e`. Đóng cửa sổ cũ sau khi cài để làm mới PATH. Deno chỉ cần cho YouTube.
3. Mở `setup.bat`: tạo `.venv`, cài thư viện từ `requirements.txt` và chạy phép thử giải mã WAV thực tế (không tải mô hình). Cần Internet và dung lượng trống cho PyTorch và các mô hình. Không chạy bằng quyền admin nếu không cần.
   Nếu đã cài bằng WinGet nhưng CMD không tìm thấy công cụ, kiểm tra `where ffmpeg`, `where ffprobe` và `where deno`; mở lại VS Code hoặc bổ sung đúng thư mục chứa executable vào PATH của người dùng. Không cần cài lại nếu executable đã tồn tại.
4. Mở `test.bat` để chạy kiểm tra ngoại tuyến. Kết quả `OK` và không có test bị bỏ qua là điều kiện tiếp theo. 25 bài kiểm thử lõi/giao diện tự tạo video mẫu, sau đó script kiểm tra bộ giải mã audio thật. Cần thấy cả `OK` và `Audio decoder OK`. Không cần tải phim thật. Sau đó mở `run.bat`.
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

### Khắc phục lỗi `metadata_errors`

Faster Whisper 1.2.1 chưa tương thích PyAV 19.x ([lỗi upstream #1589](https://github.com/SYSTRAN/faster-whisper/issues/1589)). Dự án giới hạn `av>=11,<19` cho tới khi có bản Faster Whisper ổn định tương thích. Nếu môi trường cũ đang bị lỗi, đóng ứng dụng, cập nhật mã nguồn rồi chạy:

~~~cmd
.\.venv\Scripts\python.exe -m pip install "av>=11,<19"
.\.venv\Scripts\python.exe check_audio_decode.py
~~~

Khi thấy `Audio decoder OK`, mở lại ứng dụng và tiếp tục dự án. Không cần xóa mô hình đã tải hoặc dữ liệu checkpoint.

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
check_audio_decode.py   Kiểm tra giải mã WAV thật, không tải mô hình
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

Repository chính thức: [tbao4151/translate_film](https://github.com/tbao4151/translate_film), nhánh `main`. Bản 2.0.0 RC đã được nhập lên GitHub từ gói ZIP gốc (19 tệp). Có `.gitignore` để loại dữ liệu phim, môi trường ảo và cache. Không đưa token, API key, dữ liệu phim hoặc thiết lập cá nhân lên repo public.

## 8. Lịch sử phiên bản

| Phiên bản | Thay đổi | Trạng thái |
|---|---|---|
| 2.0.0 RC | Giao diện desktop, xử lý theo đoạn và checkpoint, NLLB/Ollama, biên tập SRT/ASS, xuất MP4/MKV, thư viện dự án và kiểm tra chất lượng. Nhập mã nguồn lên GitHub, bổ sung hướng dẫn tải/cài đặt và quy định bảo trì tài liệu. | 25 bài test lõi/giao diện trên Linux đạt; chưa xác minh AI thật, YouTube thật và Windows. |

| 2.0.0 RC — 23/12/2026 | Sửa bài test đọc ASS bằng UTF-8 thay vì encoding hệ thống, thêm kiểm tra nội dung tiếng Việt. Ghi nhận cài đặt trên Windows Python 3.12.9 và cách khắc phục PATH WinGet. | 25/25 test trên Linux sau sửa; test ASS đạt khi mô phỏng cp1258; chờ kiểm thử lại Windows. |

| 2.0.0 RC — sửa tương thích PyAV | Giới hạn PyAV dưới 19; thêm kiểm tra bộ giải mã WAV trong setup và test; hướng dẫn phục hồi môi trường cũ. | 25/25 test Linux, kiểm tra logic phép thử bằng decoder giả lập đạt; chưa chạy bộ giải mã thật sau sửa trên Windows. |

## 9. Quy định cập nhật tài liệu

`README.md` là tài liệu giới thiệu, cài đặt, sử dụng và trạng thái hiện hành của ứng dụng. Mỗi lần cập nhật mã nguồn phải rà soát và cập nhật README trong cùng thay đổi: chức năng, thao tác giao diện, yêu cầu cài đặt, cấu hình, giới hạn, lịch sử phiên bản và trạng thái kiểm thử tương ứng. Với sửa lỗi nội bộ, ghi ngắn gọn nội dung sửa trong lịch sử thay đổi, không sửa các hướng dẫn không bị ảnh hưởng. Xem [AGENTS.md](AGENTS.md) để biết quy trình dành cho lập trình viên và agent. Kết quả kiểm thử chi tiết lưu tại [TEST_REPORT.md](TEST_REPORT.md); không ghi nhận tính năng hoặc bài kiểm thử chưa thực hiện là đã hoàn thành.

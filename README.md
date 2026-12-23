# Vietsub Studio 2.0.0 — Release candidate

Ứng dụng desktop Windows chuyên tạo phụ đề tiếng Việt cho phim tiếng Trung. Không cần tài khoản, server hoặc API trả phí. Nguồn phim và kết quả xử lý nằm trên máy của bạn. Đây là bản ứng viên phát hành. Người dùng đã xác nhận nhận diện, dịch NLLB và xuất được một video cục bộ dài hơn 1 giờ 30 phút trên Windows Python 3.12.9, sau khi sửa encoding ASS và tương thích PyAV. Bản cập nhật mới nâng cấp dịch theo ngữ cảnh và giao diện che phụ đề gốc; 29/29 test lõi/giao diện trên Linux đã đạt ở bản nâng cấp ngữ cảnh. Người dùng đã thử Ollama thật và OCR trên ảnh tại Windows; chất lượng dịch vẫn cần cải thiện. Bản tối ưu OCR đầu tiên đạt 39/42 test trên Windows (ba lỗi phát hiện vùng dòng chữ); bản sửa tính tương thích dùng NumPy đạt 15/15 test OCR riêng trên Linux, đang chờ kiểm thử lại trên Windows. Chưa xác minh tải YouTube thật.

## Tải mã nguồn

Tải ZIP từ [GitHub](https://github.com/tbao4151/translate_film) (Code → Download ZIP) và giải nén, hoặc clone repository:

```powershell
git clone https://github.com/tbao4151/translate_film.git
cd translate_film
```

## Giao diện

[Xem trang tạo phụ đề](screenshots/01-tao-phu-de.png) · [Xem trang biên tập](screenshots/02-bien-tap.png) · [Xem trang cài đặt](screenshots/03-cai-dat.png) · [Xem hộp thoại xuất video](screenshots/04-xuat-video.png). Ảnh minh họa mới dùng video thử tổng hợp trên Linux.

![Giao diện tạo phụ đề](screenshots/01-tao-phu-de.png)

## 1. Cài đặt (Windows 10/11, 64-bit)

1. Mở thư mục mã nguồn đã giải nén hoặc clone. Cài Python 3.11 64-bit từ https://www.python.org/downloads/windows/ (3.12 cũng được dự kiến hỗ trợ). Giữ Python Launcher `py` khi cài.
2. Mở `install_tools.bat` để cài FFmpeg và Deno qua winget nếu chưa có. Hoặc tự cài `winget install --id Gyan.FFmpeg -e` và `winget install --id DenoLand.Deno -e`. Đóng cửa sổ cũ sau khi cài để làm mới PATH. Deno chỉ cần cho YouTube.
3. Mở `setup.bat`: tạo `.venv`, cài thư viện từ `requirements.txt` và chạy phép thử giải mã WAV thực tế (không tải mô hình). Cần Internet và dung lượng trống cho PyTorch và các mô hình. Không chạy bằng quyền admin nếu không cần.
   Nếu đã cài bằng WinGet nhưng CMD không tìm thấy công cụ, kiểm tra `where ffmpeg`, `where ffprobe` và `where deno`; mở lại VS Code hoặc bổ sung đúng thư mục chứa executable vào PATH của người dùng. Không cần cài lại nếu executable đã tồn tại.
4. Mở `test.bat` để chạy kiểm tra ngoại tuyến. Kết quả `OK` và không có test bị bỏ qua là điều kiện tiếp theo. 29 bài kiểm thử lõi/giao diện và 15 bài kiểm thử OCR timeline/FFmpeg tự tạo video mẫu (tổng 44 bài; cần NumPy, đã là phụ thuộc của bộ AI), sau đó script kiểm tra bộ giải mã audio thật. Cần thấy cả `OK` và `Audio decoder OK`. Các bài kiểm thử OCR ngoại tuyến sử dụng NumPy và FFmpeg, không cần tải model OCR. Không cần tải phim thật. Sau đó mở `run.bat`.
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
- Chọn **Cân bằng · NLLB** (mặc định, CPU) hoặc **Ngữ cảnh · Ollama**. NLLB dịch từng dòng; Ollama dùng tối đa 12 câu trước, 12 câu sau, 12 bản dịch đã chốt gần nhất, từ điển và ghi chú bối cảnh phim. Ngữ cảnh được phục hồi từ checkpoint khi chạy tiếp; không đồng nghĩa với hiểu toàn bộ phim hoặc luôn dịch đúng. Không tự chuyển dịch vụ nếu có lỗi.
- Chọn **SRT / ASS — kiểm tra trước**. Bấm Bắt đầu. Đổi sang trang Nhật ký để theo dõi. Có thể dừng an toàn sau mỗi phần đã lưu; khi đang chạy model hoặc đang đợi Ollama, thao tác dừng có thể phải chờ phần hiện tại.
- Trang **Biên tập phụ đề**: tìm tiếng Trung/Việt hoặc mốc bắt đầu, lọc câu cần rà soát, sửa câu và thời gian, thêm/xóa, thay thế văn bản, xem khung hình tại câu đã chọn, Ctrl+Enter để áp dụng và Ctrl+S để lưu. Phần mềm chỉ xem khung hình tĩnh, không phải trình phát phim tích hợp; nút Mở video dùng trình phát hệ thống.
- Chọn Xuất video: **MP4** gắn chữ cố định, mã hóa lại hình ảnh; **MKV** chứa phụ đề bật/tắt, sao chép luồng video/audio. Kiểu chữ và dải che phụ đề gốc chỉ áp dụng khi xuất MP4. Khi chọn MP4, nếu vùng che cũ là 0, ứng dụng đề xuất 16% tính từ đáy. Chỉnh 0–40% ngay ở trang tạo phụ đề hoặc hộp thoại xuất; 0 tắt. Trong hộp thoại xuất, bấm Xem trước vùng che để xem khung hình thật tại câu đang chọn. Tăng tỷ lệ nếu còn chữ Trung và kiểm tra nhiều cảnh. Dải che đen phủ kín vùng chọn, không phải OCR, inpainting hay xóa chữ AI; có thể che hình ảnh bên dưới. MKV sao chép hình ảnh nên không che chữ đã gắn.
- Thư viện dự án: mở bản dịch mới nhất, tiếp tục lần xử lý dở, mở bản dịch cũ, mở thư mục dự án. Khi nguồn video thay đổi kích thước/thời điểm sửa, tạo dự án mới để tránh cache sai. Không di chuyển nguồn hay thư mục kết quả khi đang xử lý.

### Dịch phim theo ngữ cảnh bằng Ollama

1. Cài [Ollama cho Windows](https://ollama.com/download/windows), mở Ollama và terminal mới, tải model:

~~~cmd
ollama pull qwen2.5:7b
ollama list
~~~

Model 7B có dung lượng tải khoảng 4,7 GB. Nếu phần cứng hạn chế, có thể thử `qwen2.5:3b` (khoảng 1,9 GB, chất lượng có thể thấp hơn; xem giấy phép model). Đặt đúng tên model trong Cài đặt nâng cao. Ollama sử dụng CPU/GPU theo cấu hình máy; không cần thay thiết lập Whisper đã dùng trước đó.

2. Mở dự án đã nhận diện trong Thư viện dự án → Mở phụ đề. Trong Cài đặt nâng cao, chọn bối cảnh auto/modern/historical, điền ghi chú phim tối đa 1500 ký tự và chỉnh từ điển tên nhân vật nếu cần.
3. Trở về Biên tập phụ đề, chọn câu đại diện rồi bấm **Dịch thử 12 câu (Ollama)**. So sánh lời thoại gốc và kết quả trong Nhật ký; phép thử không thay đổi bản dịch đang lưu.
4. Nếu chấp nhận chất lượng, quay về Biên tập phụ đề, bấm **Dịch lại ngữ cảnh** → Bắt đầu / Tiếp tục xử lý. Không đổi video nguồn, thư mục dự án, nguồn SRT hoặc thiết lập Whisper để tái sử dụng nhận diện cũ. Bản dịch mới có revision riêng; bản cũ được giữ. Sau khi dịch, kiểm tra những đoạn quan trọng rồi xuất MP4 có dải che.
5. Nếu chỉ muốn sửa vùng che, mở ngay bản dịch hiện có, chọn câu tại cảnh có chữ gốc, bấm Xuất video → MP4 → chỉnh tỷ lệ che → Xem trước vùng che → xuất. Không cần dịch lại.

![Hộp thoại xem trước và xuất MP4](screenshots/04-xuat-video.png)

### Thử OCR phụ đề Trung có sẵn trên hình ảnh (thử nghiệm)

RapidOCR chạy cục bộ qua ONNX Runtime. Không cần VideoSubFinder, ứng dụng EXE OCR bên ngoài hoặc thay đổi Smart App Control. Nếu chưa cài OCR, dùng:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ocr.txt
~~~

**Chế độ nhanh (fast)** phù hợp với phụ đề trắng viền đen, một dòng nằm gần giữa theo chiều ngang ở vùng đáy. Mặc định giới hạn ONNX CPU 4 luồng, OpenCV 1 luồng và tắt nhận diện hướng xoay. Vùng quét rộng 80% ở giữa, cao 14% với khoảng trống 2% phía dưới, giới hạn chiều rộng ảnh OCR 1024 pixel. Với video 1280 × 720, vùng này có tọa độ x=128, y=604, kích thước 1024 × 100; giảm khoảng 56% diện tích so với vùng đáy 25% rộng toàn khung.

Khi hình dạng chữ đủ rõ, thử Recognition Only trên vùng dòng chữ. Nếu độ tin cậy dưới 0,90, không thấy chữ Hán hoặc không xác định được một dòng phù hợp, dùng OCR đầy đủ trên vùng quét đã chọn. So sánh mặt nạ chữ với lần nhận diện gần nhất để tận dụng kết quả khi chữ gần như không đổi; kiểm tra độ khác biệt cả cục bộ lẫn toàn vùng. Mặc định bắt buộc nhận diện lại sau tối đa 2 giây video. Các mẫu tái sử dụng vẫn giữ mốc thời gian gốc.

Thử 60 giây đầu trên clip cục bộ (ví dụ clip 300 giây đã tạo):

~~~powershell
.\.venv\Scripts\python.exe -X utf8 ocr_subtitles.py "E:\Phim\ocr_clip_300.mp4" --seconds 60 --fps 3 --profile fast --min-hits 1 --output "E:\Phim\ocr_fast_60.zh.srt"
~~~

Terminal hiển thị số mẫu, số lần gọi OCR, số mẫu tái sử dụng, tốc độ và ETA ước tính. Kiểm tra chất lượng SRT và thời gian chạy trước khi tăng `--seconds 300`. `--min-hits 1` giúp giữ câu ngắn nhưng có thể tăng nhiễu; mặc định là 2. Có thể chỉnh `--threads 4`, `--center-width 80`, `--bottom 14`, `--bottom-offset 2`, `--max-width 1024`, `--refresh-seconds 2`. Thông số bottom là chiều cao vùng quét, bottom-offset là khoảng trống bên dưới vùng quét.

Nếu phụ đề dài bị cắt, nhiều dòng, khác màu hoặc nằm cao, mở rộng vùng quét hoặc chuyển về chế độ đầy đủ, không dùng lại kết quả khung hình gần trùng. Ví dụ:

~~~powershell
.\.venv\Scripts\python.exe -X utf8 ocr_subtitles.py "E:\Phim\ocr_clip_300.mp4" --seconds 60 --fps 3 --profile full --min-hits 1 --output "E:\Phim\ocr_full_60.zh.srt"
~~~

Chế độ full mặc định quét toàn chiều rộng và 25% vùng đáy, vẫn tối ưu luồng CPU. Có thể chọn `--bottom 10` đến `--bottom 60` và điều chỉnh vùng theo phim.

Bộ phát hiện vùng dòng chữ sử dụng phép toán mặt nạ nhị phân và liên thông 8 hướng bằng NumPy với biên ảnh xác định rõ, không phụ thuộc các phép phát hiện thành phần liên thông của OpenCV. Sau bản sửa tương thích này, checkpoint tạo bởi thuật toán cũ không được dùng lại âm thầm: chọn đầu ra mới hoặc `--restart` để bắt đầu lại đúng phiên bản.

**Dừng và tiếp tục:** Ctrl+C giữ các mẫu đã hoàn thành trong file `<output>.ocr-checkpoint.json`. Checkpoint lưu định kỳ (20 mẫu hoặc 15 giây) và khi dừng có kiểm soát; chạy lại cùng lệnh, video và đường dẫn đầu ra để tiếp tục. Video được giải mã lại để đến mốc đã lưu nhưng không OCR lại mẫu đã hoàn thành. Dùng tên SRT khác hoặc `--restart` nếu muốn bắt đầu lại với thiết lập khác; `--overwrite` chỉ cho phép thay file SRT cuối đã tồn tại. File SRT hoàn chỉnh được ghi khi quét xong và checkpoint được xóa. Nếu mất điện đột ngột, có thể mất các mẫu sau lần lưu gần nhất.

SRT tiếng Trung được xuất UTF-8, gộp mẫu trùng và có thể nối một mẫu trống nếu chữ trở lại. Chỉ đưa SRT vào Vietsub Studio cùng video hoặc clip có timeline tương ứng; không dùng SRT 60 giây làm nguồn đầy đủ cho phim dài. Nếu thử 60 giây, hãy tạo clip 60 giây tương ứng trước khi dịch toàn clip. Nhập SRT nguồn ở Cài đặt nâng cao để bỏ qua Whisper.

Giới hạn: CLI thử nghiệm 1–300 giây; chế độ nhanh có thể bỏ sót thay đổi chữ nhỏ, câu ngắn, chữ ngoài vùng quét hoặc nhầm chữ nền phim. Độ tin cậy OCR không đảm bảo đúng nội dung. Chưa xác minh tốc độ và chất lượng model thật sau bản tối ưu trên Windows, chưa dùng GPU, chưa tích hợp OCR vào UI, chưa kết hợp Whisper tự động hoặc xác định vùng che động. Không thay đổi môi trường AI hiện có.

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
- Ollama cần chạy trên `127.0.0.1:11434`, model cục bộ được tải trước. Chế độ `auto`, `modern`, `historical` định hướng cách xưng hô. Thay ghi chú phim tạo revision Ollama riêng nhưng giữ cache nhận diện. Bộ dịch xác minh đủ ID, thử lại và chia nhỏ batch nếu JSON không hợp lệ. Không dùng tên model cloud.
- Từ điển mẫu dành cho phim 转移体感: `names` dùng trong prompt Ollama; `replace_vi` là thay cụm từ kết quả cho cả hai bộ dịch. NLLB không đảm bảo giữ đúng mọi tên gốc. Chỉnh trong giao diện rồi dịch lại; bản dịch cũ vẫn được giữ. Không áp đặt từ điển phim này cho phim khác nếu không phù hợp.
- Cỡ chữ dùng hệ quy chiếu 720 dòng, tự điều chỉnh theo tỷ lệ phim ngang/dọc. Rà lại dải che chữ bằng Xem khung hình. QC cảnh báo chữ Hán còn sót, đọc nhanh, quá dài, quá ngắn, chồng thời gian và vượt thời lượng; không tự sửa hoặc đảm bảo đúng ngữ nghĩa.

## 5. Dữ liệu và cấu trúc

```text
app.py                  Giao diện desktop
engine.py               Nhận diện, dịch, lưu trạng thái, FFmpeg, QC
ocr_subtitles.py        Thử OCR clip ngắn và xuất SRT tiếng Trung
requirements-ocr.txt    Thư viện OCR tùy chọn
test_ocr.py             Kiểm thử timeline OCR và lấy mẫu FFmpeg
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
- [RapidOCR](https://rapidai.github.io/RapidOCRDocs/main/en/install_usage/rapidocr/usage/): API nhận diện dòng chữ, chế độ Recognition Only và nhận diện đầy đủ.
- [NLLB-200 distilled 600M](https://huggingface.co/facebook/nllb-200-distilled-600M): giấy phép CC-BY-NC-4.0, dùng phi thương mại. Nếu dùng thương mại, thay bằng mô hình có giấy phép phù hợp. Các model Ollama có giấy phép riêng.

## 7. GitHub

Repository chính thức: [tbao4151/translate_film](https://github.com/tbao4151/translate_film), nhánh `main`. Bản 2.0.0 RC đã được nhập lên GitHub từ gói ZIP gốc (19 tệp). Có `.gitignore` để loại dữ liệu phim, môi trường ảo và cache. Không đưa token, API key, dữ liệu phim hoặc thiết lập cá nhân lên repo public.

## 8. Lịch sử phiên bản

| Phiên bản | Thay đổi | Trạng thái |
|---|---|---|
| 2.0.0 RC | Giao diện desktop, xử lý theo đoạn và checkpoint, NLLB/Ollama, biên tập SRT/ASS, xuất MP4/MKV, thư viện dự án và kiểm tra chất lượng. Nhập mã nguồn lên GitHub, bổ sung hướng dẫn tải/cài đặt và quy định bảo trì tài liệu. | 25 bài test lõi/giao diện trên Linux đạt; chưa xác minh AI thật, YouTube thật và Windows. |
| 2.0.0 RC — 23/12/2026 | Sửa bài test đọc ASS bằng UTF-8 thay vì encoding hệ thống, thêm kiểm tra nội dung tiếng Việt. Ghi nhận cài đặt trên Windows Python 3.12.9 và cách khắc phục PATH WinGet. | 25/25 test trên Linux sau sửa; test ASS đạt khi mô phỏng cp1258; chờ kiểm thử lại Windows. |
| 2.0.0 RC — sửa tương thích PyAV | Giới hạn PyAV dưới 19; thêm kiểm tra bộ giải mã WAV trong setup và test; hướng dẫn phục hồi môi trường cũ. | 25/25 test Linux, kiểm tra logic phép thử bằng decoder giả lập đạt; chưa chạy bộ giải mã thật sau sửa trên Windows. |
| 2.0.0 RC — nâng cấp ngữ cảnh và vùng che | Bối cảnh phim, 12 câu trước/sau và bản dịch trước, thử dịch 12 câu, dịch lại dùng cache, chỉnh dải che và xem trước trong hộp thoại xuất MP4. | 29/29 test Linux đạt; kiểm tra pixel FFmpeg đạt; chưa chạy Ollama thật và UI mới trên Windows. |
| 2.0.0 RC — OCR thử nghiệm | Thêm CLI trích SRT từ clip ngắn bằng RapidOCR, gộp mẫu lặp và hiển thị tiến trình. Không thay đổi pipeline ASR/dịch hiện có. | 6/6 test OCR mới đạt trên Linux; người dùng đã thử OCR trên 5 khung hình; chưa chạy OCR toàn clip thật. |

| 2.0.0 RC — OCR nhanh | Vùng chữ hẹp, tối ưu luồng CPU, Recognition Only có fallback, tái sử dụng mẫu ổn định, checkpoint và ETA. | 13/13 test OCR trên Linux đạt; kiểm tra hình dạng chữ trên 5 ảnh mẫu đạt; chưa benchmark RapidOCR thật trên Windows. |

| 2.0.0 RC — sửa tương thích OCR | Thay phép hình thái và thành phần liên thông bằng NumPy, dữ liệu kiểm thử pixel cố định, kiểm tra biên và vùng mơ hồ. Đổi nhận dạng phiên bản checkpoint. | 15/15 test OCR Linux đạt; bản cũ có 3 lỗi trong 42 test trên Windows; cần chạy lại 44 test trên Windows. |

## 9. Quy định cập nhật tài liệu

`README.md` là tài liệu giới thiệu, cài đặt, sử dụng và trạng thái hiện hành của ứng dụng. Mỗi lần cập nhật mã nguồn phải rà soát và cập nhật README trong cùng thay đổi: chức năng, thao tác giao diện, yêu cầu cài đặt, cấu hình, giới hạn, lịch sử phiên bản và trạng thái kiểm thử tương ứng. Với sửa lỗi nội bộ, ghi ngắn gọn nội dung sửa trong lịch sử thay đổi, không sửa các hướng dẫn không bị ảnh hưởng. Xem [AGENTS.md](AGENTS.md) để biết quy trình dành cho lập trình viên và agent. Kết quả kiểm thử chi tiết lưu tại [TEST_REPORT.md](TEST_REPORT.md); không ghi nhận tính năng hoặc bài kiểm thử chưa thực hiện là đã hoàn thành.

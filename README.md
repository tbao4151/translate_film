# Vietsub Studio · Phụ đề Trung – Việt

## Bản phát triển Windows .NET

Chạy song song với Python 2.1.0 RC1. Không cần Python, pip, Ollama hoặc tải phim lên mạng để nhận diện, biên tập và xuất. Dịch tự động cần khóa của một dịch vụ văn bản đã chọn. Chưa phát hành 3.0. Xem [kiến trúc](ARCHITECTURE.md), [quyền riêng tư](SECURITY.md), [báo cáo kiểm thử](TEST_REPORT.md) và [lộ trình](ROADMAP.md).

Đã có phụ đề Việt trong bản Python thì xem [nhập bản đã biên tập](MIGRATION.md). Xem [kết quả đối chiếu nhận diện](BENCHMARK.md) và [lịch sử thay đổi](CHANGELOG.md).

Để thử dịch và kiểm tra xưng hô, xem [10 tình huống đối thoại tự soạn và cách tạo clip thử](BENCHMARK.md#chạy-thử-và-chấm-độc-lập). Mẫu gồm 40 câu có gợi ý soát nghĩa. Công cụ đo dùng Python riêng, không cần cài khi chạy ứng dụng .NET.

![Biên tập trên Windows với video thử, lời Trung, lời Việt và mốc thời gian](screenshots/08-studio-bien-tap.png)

Ảnh chụp WPF với dữ liệu tổng hợp. Xem trang chọn nguồn ở [chế độ tối](screenshots/06-studio.png) và [chế độ sáng](screenshots/07-studio-sang.png).

### Chạy từ mã nguồn

Windows x64, .NET 10 SDK và FFmpeg/FFprobe đầy đủ trong PATH. Kiểm tra bằng PowerShell trong thư mục gốc. Các script tải model cần mạng. Nếu máy không cho chạy script, dùng gói công cụ đã được quản trị viên phê duyệt và chọn đường dẫn model trong ứng dụng.

```powershell
dotnet --version
ffprobe -version
ffmpeg -filters | Select-String 'whisper|dynaudnorm|ass'
dotnet build VietsubStudio.sln -c Release
.\scripts\whisper-models.ps1
dotnet run --project src/VietsubStudio.App -c Release --no-build
```

Nhập SRT/ASS hoặc track văn bản không cần tải model. Nhận diện giọng nói dùng [whisper.cpp](https://github.com/ggml-org/whisper.cpp) tích hợp trong FFmpeg khi để trống đường dẫn CLI. Nếu FFmpeg thiếu bộ lọc whisper, chọn whisper-cli.exe tin cậy. Script tải trọng số base đa ngôn ngữ và Silero VAD vào `%LOCALAPPDATA%\VietsubStudio\models`, kiểm tra SHA-256. Có thể dùng `-Size small` rồi chọn lại model. ASR dùng CPU. Không dùng model chỉ có tiếng Anh.

Đóng gói chạy độc lập bằng `.\scripts\publish.ps1` hoặc thêm `-Installer` khi có Inno Setup 7. Xem [hướng dẫn bộ cài và giấy phép](installer/NOTICE.md). Bản phát triển chưa ký số, không chứa FFmpeg hoặc trọng số AI. Chạy kiểm thử với `dotnet test VietsubStudio.sln -c Release`. Để thử thêm giọng nói thật, chạy `.\scripts\whisper-smoke.ps1` sau khi tải model rồi chạy lại kiểm thử trong cùng phiên PowerShell.

### Từ phim đến phụ đề

1. **Mở video** MP4, MKV, MOV, AVI, WEBM hoặc TS cục bộ. Chọn đúng luồng tiếng Trung ở **Nguồn phim**. Không có chữ Trung thì giữ lựa chọn nhận diện giọng nói. Nếu chọn cả tệp và track, SRT/ASS ngoài được ưu tiên. Tệp nhập cần UTF-8, đúng thời lượng và không chồng lấn. Tùy chọn **Dùng Whisper bổ sung lời thoại thiếu** chạy nhận diện trên toàn bộ luồng tiếng, thêm câu vào khoảng trống và gắn cảnh báo tại chỗ bất đồng. Không tự thay lời trong tệp. Đây là một bản nguồn riêng. **Nhật ký** cho biết RAM, ổ tạm, GPU NVIDIA khi đọc được, bộ lọc và encoder có trong FFmpeg.
2. Bấm **Nhận diện hoặc nhập phụ đề** để làm việc trên máy. Mở **Bộ nhớ phim** để thêm ghi chú và các cặp thuật ngữ như `中文=Tiếng Việt` trước khi dịch. Mở lại cùng video để xem bản lưu gần nhất. Chọn lại đúng nguồn để tiếp tục nhận diện dở.
3. Trong **Dịch vụ AI**, chọn Gemini, OpenRouter hoặc OpenAI rồi nhập khóa. Tải danh sách model và chọn model dịch hỗ trợ JSON Schema, tùy chọn model phân tích và hiệu đính riêng. Chỉ Gemini cho lưu khóa bằng Windows. Chọn hạn mức số lượt cho mỗi lần chạy, nhập giá USD mỗi triệu token đầu vào và đầu ra cao nhất trong các model đã chọn cùng trần USD. Riêng Gemini cho xác nhận tài khoản miễn phí sau khi tự kiểm tra. Đây là dự toán, không đảm bảo hóa đơn. Retry cũng tính lượt. Xác nhận gửi **văn bản** trong từng lượt. Chọn **Dịch các câu trống** hoặc **Nhận diện và dịch**. Đổi dịch vụ sẽ xóa lựa chọn model, đơn giá, nội dung ô khóa và đồng ý trước đó.
4. Fast phân tích và dịch theo cảnh. Balanced thêm hiệu đính nhóm có rủi ro theo từ khóa, độ dài và cảnh báo. Professional thêm đề xuất sửa tiếng Trung, hiệu đính và rà tính nhất quán theo ngữ cảnh. Chưa có benchmark chứng minh chế độ nào dịch tốt hơn. Nếu hết lượt hoặc mất mạng, mở lại, kiểm tra ngân sách rồi tiếp tục dịch các câu trống. Các nhóm đã lưu được giữ lại.
5. **Biên tập** để tua, lặp đoạn, chỉnh tốc độ, sửa chữ và mốc, thêm, xóa, tách, gộp, tìm và xem trước thay thế, khóa câu hoặc dịch lại dòng chọn. Ctrl+S lưu, Ctrl+Enter chuyển tiếp. Tự lưu sau khoảng 1,2 giây, hoàn tác/làm lại tối đa 50 thao tác trong phiên. Xem trước bằng MediaElement phụ thuộc codec Windows và phát track mặc định. Ưu tiên MP4 H.264/AAC. Kiểm tra lại dự án nếu chuyển sang tệp video khác.
6. **Xuất kết quả** ra tên tệp mới. SRT, ASS, MP4 gắn chữ hoặc MKV có track ASS, tùy chọn song ngữ. Phải nhập đủ lời Việt. MP4 dùng AAC, tùy chọn NVENC hoặc x264 dự phòng, cỡ chữ 18–64, dải đen đáy 0–40% mặc định tắt. MKV giữ luồng hình và âm thanh. Không có inpainting.

**Nhập lời Việt** nhận SRT hoặc ASS sau khi nạp nguồn Trung. Chỉ áp dụng sau khi xem trước. Câu phải khớp duy nhất cả hai mốc và chưa khóa. Kiểm tra câu còn trống nếu bản cũ có chỉnh timeline hoặc chứa nhãn chưa dịch.

**Nhật ký → Lịch sử bản lưu** cho phép xem lại phiên bản của nguồn đang mở, kể cả sau khi đóng ứng dụng. Chọn bản, kiểm tra các câu, ghi chú và xác nhận sẽ đổi, sau đó bấm **Áp dụng** để ghi thành bản mới. Nếu bản cũ làm thay đổi câu đang khóa, ứng dụng dừng khôi phục. Hãy kiểm tra câu đó trước khi mở khóa. Chi phí đã ghi và lịch sử vẫn được giữ. Khi thay đổi lời Trung hoặc mốc thời gian, cần phân tích lại ngữ cảnh.

Khi chọn **Dịch lại** hoặc **Dịch thử và xem trước**, ứng dụng gửi yêu cầu dịch mới cho các câu đã chọn, kể cả khi đã có bản dịch trong bộ nhớ đệm. Lượt này có thể tính phí. Chọn **Dịch các câu trống** khi muốn tiếp tục lượt tự động bị gián đoạn.

Nếu trình phát Windows chưa giải mã được hình, khi dừng tua ứng dụng thử lấy khung hình bằng FFmpeg. Chế độ này chỉ xem từng ảnh, không phát âm thanh. Để xem liên tục, kiểm tra codec Windows và thử MP4 H.264/AAC.

Nếu Windows báo mã `0x800711C7`, chính sách máy đã chặn một thành phần chưa ký. Giữ nguyên chính sách bảo vệ và sử dụng bản được quản trị viên cho phép. Có thể tiếp tục dùng Python trong thời gian chờ bản Windows được ký. Kiểm thử cài và gỡ trên máy ảo CI chưa bao quát mọi chính sách máy cá nhân.

Trong **Bộ nhớ phim → Nhân vật và sự kiện**, chọn một quan sát rồi bấm **Đến câu** để đối chiếu nguồn. Xác nhận hoặc bỏ xác nhận cho những lần dịch sau từ mốc có bằng chứng. Phần trăm do AI tự đánh giá. **Cảnh → Dịch thử và xem trước** cần xác nhận dịch vụ và ngân sách trước. So sánh lời cũ và mới, chỉ ghi thay đổi khi bấm Áp dụng. Từ chối vẫn có thể tốn phí API. Câu khóa luôn được giữ nguyên. Đổi timeline làm ẩn phân tích cũ đến khi chạy phân tích trong lượt dịch kế tiếp.

Chưa tích hợp OCR, YouTube, cloud ASR hoặc TTS vào bản .NET. Xem phần Python cho OCR và công cụ cũ. Không nhập trực tiếp DB hoặc checkpoint giữa hai phiên bản.

## Bản Python 2.1.0 RC1 — Hybrid OCR & Whisper

Nhánh phát triển .NET cho Windows xuất phát từ [PR #4](https://github.com/tbao4151/translate_film/pull/4). Xem [kiểm kê mã nguồn](docs/AUDIT.md) và [kết quả kiểm thử](TEST_REPORT.md). Hướng dẫn Python bên dưới vẫn dùng được độc lập.

Ứng dụng desktop Windows tạo phụ đề tiếng Việt cho phim tiếng Trung, xử lý cục bộ không cần API trả phí. Bản 2.1 RC1 tích hợp OCR toàn phim, OCR + Whisper, gộp câu theo ngữ cảnh, kiểm định/sửa bản dịch Ollama, xem trước vùng OCR và tăng tốc CUDA/NVENC tùy chọn. Bản ổn định trước thay đổi này đạt 152/152 kiểm thử ngoại tuyến và 1/1 kiểm thử Chrome trên từng hệ điều hành Linux và Windows. Bước đầu lộ trình 3.0 bổ sung lựa chọn nguồn tự động, không phụ thuộc phụ đề gắn trên phim; xem [ROADMAP.md](ROADMAP.md). Người dùng đã xác nhận bản OCR CPU trước đó xử lý clip 60 giây trong 76,9 giây, tạo 36 đoạn SRT; bản 2.1 gom mẫu đó thành 17 đoạn. Người dùng xác nhận probe OCR CUDA và 62/62 test trên Windows; phim dài đã đến bước dịch nhưng Ollama timeout. Xem TEST_REPORT.md.

## Tải mã nguồn

Tải ZIP từ [GitHub](https://github.com/tbao4151/translate_film) (Code → Download ZIP) và giải nén, hoặc clone repository:

```powershell
git clone https://github.com/tbao4151/translate_film.git
cd translate_film
```

## Giao diện

[Xem trang tạo phụ đề](screenshots/01-tao-phu-de.png) · [Xem trang biên tập](screenshots/02-bien-tap.png) · [Xem trang cài đặt](screenshots/03-cai-dat.png) · [Xem hộp thoại xuất video](screenshots/04-xuat-video.png). Ảnh minh họa được chụp từ bản 2.0 trên Linux; bản 2.1 bổ sung preset và mục cài đặt OCR mô tả bên dưới.

![Giao diện tạo phụ đề](screenshots/01-tao-phu-de.png)

## 1. Cài đặt (Windows 10/11, 64-bit)

1. Mở thư mục mã nguồn đã giải nén hoặc clone. Cài Python 3.11 64-bit từ https://www.python.org/downloads/windows/ (3.12 cũng được dự kiến hỗ trợ). Giữ Python Launcher `py` khi cài.
2. Mở `install_tools.bat` để cài FFmpeg và Deno qua winget nếu chưa có. Hoặc tự cài `winget install --id Gyan.FFmpeg -e` và `winget install --id DenoLand.Deno -e`. Đóng cửa sổ cũ sau khi cài để làm mới PATH. Deno chỉ cần cho YouTube.
3. Mở `setup.bat`: tạo `.venv`, cài thư viện từ `requirements.txt` và chạy phép thử giải mã WAV thực tế (không tải mô hình). Cần Internet và dung lượng trống cho PyTorch và các mô hình. Không chạy bằng quyền admin nếu không cần.
   Nếu đã cài bằng WinGet nhưng CMD không tìm thấy công cụ, kiểm tra `where ffmpeg`, `where ffprobe` và `where deno`; mở lại VS Code hoặc bổ sung đúng thư mục chứa executable vào PATH của người dùng. Không cần cài lại nếu executable đã tồn tại.
4. Mở `test.bat` để chạy kiểm tra ngoại tuyến. Kết quả `OK` và không có test bị bỏ qua là điều kiện tiếp theo. 157 bài kiểm thử ngoại tuyến dự kiến (152 bài của bản trước, 5 bài mới), bao gồm kiểm thử lõi, giao diện, OCR, hybrid pipeline và khôi phục Ollama (cần NumPy, đã là phụ thuộc của bộ AI), sau đó script kiểm tra bộ giải mã audio thật. Cần thấy cả `OK` và `Audio decoder OK`. Các bài kiểm thử OCR ngoại tuyến sử dụng NumPy và FFmpeg, không cần tải model OCR. Không cần tải phim thật. Sau đó mở `run.bat`.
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

- Trang **Tạo phụ đề**: nhập video MP4/MKV/MOV/WEBM, thư mục video hoặc link YouTube mà bạn có quyền tải và xử lý theo điều khoản nền tảng. Mặc định ô nguồn trống, không gắn với một phim cụ thể. Ứng dụng không vượt DRM/đăng nhập/chặn truy cập. Nếu tải thất bại, thử cập nhật `update_youtube.bat`, hoặc dùng file cục bộ đã được phép tải.
- Chọn **Tự động · Ollama** (SRT đã chọn, hoặc track văn bản tiếng Trung phù hợp, hoặc Whisper từ âm thanh), **Cân bằng · NLLB** (Whisper, mặc định CPU), **Ngữ cảnh · Ollama**, **OCR + Whisper · Ollama** (khuyến nghị với phụ đề Trung gắn sẵn), hoặc **OCR · Ollama** (chỉ đọc chữ trong hình). NLLB dịch từng dòng; Ollama dùng tối đa 12 câu trước, 12 câu sau, 12 bản dịch đã chốt gần nhất, từ điển và ghi chú bối cảnh phim. Ngữ cảnh được phục hồi từ checkpoint khi chạy tiếp; không đồng nghĩa với hiểu toàn bộ phim hoặc luôn dịch đúng. Không tự chuyển dịch vụ nếu có lỗi.
- Chọn **SRT / ASS — kiểm tra trước**. Bấm Bắt đầu. Đổi sang trang Nhật ký để theo dõi. Có thể dừng an toàn sau mỗi phần đã lưu; khi đang chạy model hoặc đang đợi Ollama, thao tác dừng có thể phải chờ phần hiện tại.
- Trang **Biên tập phụ đề**: tìm tiếng Trung/Việt hoặc mốc bắt đầu, lọc câu cần rà soát, sửa câu và thời gian, thêm/xóa, thay thế văn bản, xem khung hình tại câu đã chọn, Ctrl+Enter để áp dụng và Ctrl+S để lưu. Phần mềm chỉ xem khung hình tĩnh, không phải trình phát phim tích hợp; nút Mở video dùng trình phát hệ thống.
- Chọn Xuất video: **MP4** gắn chữ cố định, mã hóa lại hình ảnh; **MKV** chứa phụ đề bật/tắt, sao chép luồng video/audio. Kiểu chữ và dải che phụ đề gốc chỉ áp dụng khi xuất MP4. Khi chọn MP4, nếu vùng che cũ là 0, ứng dụng đề xuất 16% tính từ đáy. Chỉnh 0–40% ngay ở trang tạo phụ đề hoặc hộp thoại xuất; 0 tắt. Trong hộp thoại xuất, bấm Xem trước vùng che để xem khung hình thật tại câu đang chọn. Tăng tỷ lệ nếu còn chữ Trung và kiểm tra nhiều cảnh. Dải che đen phủ kín vùng chọn, không phải OCR, inpainting hay xóa chữ AI; có thể che hình ảnh bên dưới. MKV sao chép hình ảnh nên không che chữ đã gắn.
- Thư viện dự án: mở bản dịch mới nhất, tiếp tục lần xử lý dở, mở bản dịch cũ, mở thư mục dự án. Khi nguồn video thay đổi kích thước/thời điểm sửa, tạo dự án mới để tránh cache sai. Không di chuyển nguồn hay thư mục kết quả khi đang xử lý.

### Nguồn tự động: phim có hoặc không có chữ Trung

Chọn **Tự động · Ollama** trên trang Tạo phụ đề, hoặc đặt Nguồn nhận diện = `auto` trong Cài đặt. SRT tiếng Trung nhập tay được ưu tiên và không bị xóa khi chọn preset. Nếu không có SRT, ứng dụng chỉ tự chọn khi có đúng một track phụ đề văn bản với nhãn tiếng Trung rõ ràng (ví dụ `zho`, `chi`, `zh`), không phải track forced/comment/cho người khiếm thính hoặc phụ đề dạng ảnh. Track được trích bằng FFmpeg; nếu không phù hợp, không đọc được, không đủ chữ Hán hoặc có lời thoại khác nhau chồng thời gian, chương trình chuyển sang Whisper. Nếu không có audio, hãy chọn OCR với phim có chữ gắn trên hình, hoặc cung cấp SRT.

- Phim không có phụ đề: nhận diện lời thoại từ audio bằng Faster Whisper; không cần OCR.
- Track tiếng Trung có nhãn đúng có thể vẫn thiếu lời thoại hoặc chứa lỗi: chế độ auto không xác minh độ đầy đủ bằng âm thanh. Khi nghi ngờ, chọn `whisper` hoặc `hybrid` thủ công. Track không nhãn hoặc nhiều track Trung không được tự đoán.
- Phim có chữ gắn trên hình: chọn **OCR + Whisper · Ollama** để đối chiếu; auto chưa tự phát hiện chữ gắn trên hình. Auto không mặc định thêm dải che đen MP4.
- Nguồn thực tế được ghi trong `recognition_report.json`. Cache Whisper cũ giữ nguyên; track nhúng dùng cache riêng theo video và chỉ số stream. Nếu một track trước đó không đọc được nhưng sau này trích được, bản nhận diện mới sẽ có revision riêng. Tất cả preset cũ vẫn hoạt động.
- Ứng dụng mới không tự nạp từ điển mẫu hoặc URL của phim trước. Thiết lập cũ vẫn được khôi phục để không làm mất ngữ cảnh/checkpoint. Khi chuyển phim, kiểm tra và bỏ SRT, ghi chú, từ điển cũ nếu không phù hợp. Nút **Bỏ từ điển** xóa lựa chọn hiện tại, không xóa file. Khi sửa từ điển trong giao diện, mỗi nội dung được lưu thành file riêng để không ghi đè từ điển của revision cũ.

### Dịch phim theo ngữ cảnh bằng Ollama

1. Cài [Ollama cho Windows](https://ollama.com/download/windows), mở Ollama và terminal mới, tải model:

~~~cmd
ollama pull qwen2.5:7b
ollama list
~~~

Model 7B có dung lượng tải khoảng 4,7 GB. Nếu phần cứng hạn chế, có thể thử `qwen2.5:3b` (khoảng 1,9 GB, chất lượng có thể thấp hơn; xem giấy phép model). Đặt đúng tên model trong Cài đặt nâng cao. Ollama sử dụng CPU/GPU theo cấu hình máy; không cần thay thiết lập Whisper đã dùng trước đó.

2. Mở dự án đã nhận diện trong Thư viện dự án → Mở phụ đề. Trong Cài đặt nâng cao, chọn bối cảnh auto/modern/historical, điền ghi chú phim tối đa 1500 ký tự và chỉnh từ điển tên nhân vật nếu cần.
3. Trở về Biên tập phụ đề, chọn câu đại diện rồi bấm **Dịch thử 12 câu (Ollama)**. So sánh lời thoại gốc và kết quả trong Nhật ký; phép thử không thay đổi bản dịch đang lưu.
4. Nếu chấp nhận chất lượng, quay về Biên tập phụ đề, bấm **Dịch lại cả phim** → Bắt đầu / Tiếp tục xử lý. Không đổi video nguồn, thư mục dự án, nguồn SRT hoặc thiết lập Whisper để tái sử dụng nhận diện cũ. Bản dịch mới có revision riêng; bản cũ được giữ. Sau khi dịch, kiểm tra những đoạn quan trọng rồi xuất MP4 có dải che.
5. Nếu chỉ muốn sửa vùng che, mở ngay bản dịch hiện có, chọn câu tại cảnh có chữ gốc, bấm Xuất video → MP4 → chỉnh tỷ lệ che → Xem trước vùng che → xuất. Không cần dịch lại.

![Hộp thoại xem trước và xuất MP4](screenshots/04-xuat-video.png)

### Dịch lại chọn lọc trong Biên tập phụ đề

Sau khi tạo xong SRT, mở đúng bản dịch trong Thư viện dự án. Chọn câu bằng chuột, Ctrl hoặc Shift để chọn nhiều câu, sau đó bấm **Dịch lại chọn lọc** cạnh ô tìm kiếm. Hộp thoại cho phép chọn các dòng đang chọn, khoảng câu theo số thứ tự hoặc tự lọc các câu còn chữ Hán, nhãn [CHƯA DỊCH], rỗng hoặc không có chữ cái. Chế độ tự lọc không dịch lại câu chỉ có cảnh báo tốc độ đọc hoặc thời gian. Có thể nhập model Ollama cục bộ khác đã tải; thay đổi này chỉ dùng cho lượt sửa, không đổi cấu hình/cache nhận diện hay bản dịch tự động.

**Bộ dịch** mặc định là **Kết hợp Ollama + NLLB**. Lượt đầu dùng Ollama theo ngữ cảnh, thử lại với prompt gọn khi cần. Lượt hai chỉ nạp NLLB-200 trên CPU và dịch các câu chưa sửa được; nếu Ollama lỗi ba câu liên tiếp trong lượt đầu, chuyển phần còn lại của phạm vi chọn sang NLLB. Chọn **Chỉ Ollama** để giữ cơ chế cũ hoặc **Chỉ NLLB (CPU)** để bỏ qua Ollama, kể cả khi Ollama chưa khởi động. Lượt kết hợp cần Ollama hoạt động khi bắt đầu; nếu không, chọn Chỉ NLLB. NLLB chỉ nạp khi thực sự cần, có thể tải model ở lần đầu nếu chưa có cache. Không tự đóng Ollama của hệ thống; yêu cầu kết hợp dùng keep_alive 15 giây để model có thể giải phóng sau khi không hoạt động. Hai bộ dịch chạy theo lượt, không suy luận đồng thời. Vẫn cần đủ RAM. Nhật ký ghi câu nào do NLLB sửa; cần rà soát vì NLLB dịch từng câu, không có ngữ cảnh như Ollama. Không tự động thay những câu Ollama đã sửa thành công bằng NLLB.

Mỗi câu được ghép với nguồn bằng cặp mốc bắt đầu/kết thúc chính xác đến mili giây và duy nhất; nếu đã chỉnh thời gian, thêm hoặc gộp câu làm mất khớp nguồn thì bỏ qua để tránh dịch nhầm. Dùng tối đa 6 câu gốc trước/sau và các bản Việt lân cận không còn chữ Hán làm ngữ cảnh, từ điển và ghi chú phim. Chỉ yêu cầu một câu; prompt văn bản không JSON, context 4096, giới hạn 160–512 token, timeout I/O 90 giây, thử lần hai với ngữ cảnh ngắn nếu cần. Không ghi kết quả bị cắt, rỗng, còn chữ Hán hoặc sai định dạng. Kiểm tra này không bảo đảm đúng ngữ nghĩa tiếng Việt. Chỉ Ollama hoặc lượt NLLB dừng an toàn sau ba lỗi liên tiếp; lượt Ollama của chế độ kết hợp chuyển các câu chưa sửa sang NLLB. Câu cả hai bộ dịch không sửa được giữ nguyên. Nhật ký ghi loại lỗi nội dung và phản hồi HTTP có giới hạn. Không khẳng định đầu ra vượt kiểm tra hình thức là đúng ngữ nghĩa.

Câu sửa thành công lưu nguyên tử vào edited.vi.srt ngay; auto.vi.srt và checkpoint OCR/Whisper/dịch không bị ghi đè. Trước lần ghi đầu tạo repair-backup-*.srt trong thư mục revision từ bản đang mở. Dừng hoặc lỗi vẫn giữ các câu đã sửa, nạp lại bản biên tập khi kết thúc. Nếu file bị thay đổi từ bên ngoài, dừng thay vì ghi đè. Bấm xuất video từ Biên tập phụ đề sẽ sử dụng bản edited.vi.srt. Nút cũ **Dịch lại cả phim** vẫn dành cho quy trình dịch toàn bộ. Không cần nhận diện lại phim để sửa câu. Ảnh minh họa giao diện trước đó chưa có nút mới; xem hướng dẫn trên.

### Hiệu đính theo đoạn 100 câu

Đây là hậu kỳ trên bản SRT đã tạo, không nhận diện lại OCR/Whisper. Mở Biên tập phụ đề → **Hiệu đính 100 câu**. Mặc định chọn đoạn 100 câu quanh vị trí đang chọn; có thể nhập khoảng câu tùy ý hoặc chọn Cả phim. Phạm vi được chia thành đoạn tối đa 100 câu, có 10 câu nguồn chuyển tiếp ở mỗi biên nếu tồn tại. Với 1.932 cue, cả phim gồm 20 đoạn. Chọn 1–100 trước để nghe/xem lại chất lượng; đoạn kế tiếp được đề xuất khi đoạn trước hoàn tất. Mặc định bật **Tạm dừng sau 250 câu mới (giữ checkpoint)**. Với phạm vi cả phim, mỗi lượt kiểm tra tối đa 250 câu mới; các cửa sổ phân tích vẫn thuộc đoạn 100 câu. NLLB dự phòng cho câu chưa dịch trong phần đã kiểm tra trước khi tạm dừng. Mở lại Hiệu đính 100 câu và bấm Bắt đầu / Tiếp tục hiệu đính với cùng phạm vi, model và NLLB, không tích bắt đầu lượt mới. Bỏ chọn giới hạn 250 nếu muốn chạy liên tục. Giới hạn này không tham gia chữ ký checkpoint, nên checkpoint cũ vẫn tiếp tục được; không đổi phạm vi đang dở.

- Phân tích toàn đoạn qua các cửa sổ nhỏ tối đa 25 cue, giới hạn kích thước UTF-8 đầu vào, tóm tắt cuốn chiếu các sự kiện, cách xưng hô và tên. Yêu cầu ghi chú tối đa 50 từ; khi lỗi nội dung, chạm num_predict hoặc timeout dạng TimeoutError, chia đôi cửa sổ và dùng prompt gọn hơn (30 từ, không kèm bản Việt cũ). Không nhận ghi chú bị cắt. Nếu một câu vẫn không phân tích được thì dừng an toàn; lỗi HTTP/kết nối vẫn dừng. Câu nguồn bất thường rất dài chỉ trích đoạn cho bước ghi chú; không cắt nguồn khi hiệu đính. Ghi chú được chuyển sang đoạn kế tiếp, kể cả lượt chọn phạm vi liền kề nếu SRT và cấu hình vẫn khớp. AI không có nhận dạng người nói độc lập; ghi chú có thể sai, không coi là sự thật về nhân vật.
- Hiệu đính tối đa 4 câu mỗi yêu cầu Ollama, context 4096, đầu ra có giới hạn, kèm ghi chú đoạn, từ điển, bản Việt hiện có và câu lân cận. Dùng định dạng dòng ID | bản dịch thay cho JSON phức tạp, vẫn chấp nhận JSON cũ hoặc nhiều đối tượng JSON hoàn chỉnh nếu toàn bộ ID khớp duy nhất. Không nhận thiếu/trùng ID, văn bản thừa hoặc phản hồi bị cắt. Chia nhỏ nhóm lỗi; một câu chuyển thẳng sang yêu cầu văn bản, không thử lại JSON đơn trước đó. Nếu hai phản hồi nhóm liên tiếp không hợp lệ, tự chuyển sang hiệu đính từng câu cho phần còn lại của lượt (tối đa 250 câu mới theo mặc định); vẫn dùng ghi chú đoạn 100 câu và ngữ cảnh lân cận trong giới hạn đầu vào. Không suy đoán ID, không nới điều kiện kiểm tra nội dung. Lượt tiếp theo thử nhóm lại. Không ghi đầu ra rỗng, có chữ Hán hoặc bị cắt; tránh phát sinh cảnh báo định lượng mới trên câu đã dịch. Lỗi máy chủ/kết nối dừng an toàn thay vì gửi hàng loạt yêu cầu. Giới hạn byte là heuristic, không phải tokenizer chính xác.
- Tùy chọn NLLB CPU chỉ xử lý những câu vẫn chưa dịch hợp lệ sau lượt Ollama; không thay câu Việt hợp lệ bằng bản dịch thiếu ngữ cảnh. Nạp model khi cần, đóng khi xong. Các câu bị từ chối giữ nguyên và vẫn ghi vào danh sách failed của checkpoint để rà soát. Nếu bản dịch cũ không còn lỗi nội dung cơ bản thì việc từ chối đề xuất mới không làm tăng bộ đếm dừng; ba câu liên tiếp thực sự chưa dịch được khi tắt NLLB vẫn có thể dừng. Lỗi hệ thống/HTTP/kết nối vẫn dừng, và lượt NLLB vẫn dừng khi ba câu liên tiếp thất bại. Số chưa sửa được trong tổng kết không đồng nghĩa số còn chữ Trung. Chất lượng ngữ nghĩa, ngôi xưng hô và số liệu vẫn cần người dùng xem lại.
- Khớp thời gian nguồn chính xác và duy nhất; câu đã đổi timeline không khớp bị bỏ qua. Lưu từng nhóm vào edited.vi.srt; auto.vi.srt, các câu ngoài phạm vi và cache nhận diện giữ nguyên. Tự sao lưu trước lần ghi đầu.
- Checkpoint riêng context-review-state.json trong revision lưu phạm vi, cấu hình, tiến độ, ghi chú và mã băm nội dung. Journal trước/sau giúp nhận diện lần ghi SRT đã hoàn thành khi bị ngắt giữa hai lần ghi nguyên tử. Mở lại đúng dự án, chọn cùng phạm vi/model và tiếp tục; nếu thay SRT hay cấu hình, cần tích **Bắt đầu lượt mới (không xóa SRT đã sửa)**. Nếu muốn hiệu đính lại phạm vi đã hoàn tất cũng chọn lượt mới. Không cập nhật code hoặc thao tác file khi tác vụ đang chạy.

Ảnh minh họa README là giao diện trước khi thêm nút này; chưa có ảnh app tích hợp hoàn chỉnh trên Windows.

### Sửa phụ đề thủ công sau hiệu đính

Đợi tác vụ đang chạy kết thúc hoặc dừng tại checkpoint an toàn. Mở bản dịch trong Thư viện dự án → Biên tập phụ đề → chọn một dòng và bấm **Sửa thủ công** ở thanh dưới (hoặc nhấp đúp vào dòng). Hộp thoại hiển thị số câu, thời gian, lời Trung gốc, bản Việt đang dùng và tối đa 3 câu trước/sau. Có thể **Sao chép tiếng Trung** hoặc **Sao chép cả ngữ cảnh** để gửi người hỗ trợ dịch; ứng dụng chỉ ghi vào clipboard, không tự gửi dữ liệu ra ngoài.

![Hộp thoại sửa thủ công với dữ liệu mẫu](screenshots/05-sua-thu-cong-mau.png)

Ảnh trên là hộp thoại mới chạy trên Tk/Linux cùng app 2.0 làm harness, với lời thoại tổng hợp, không phải ảnh phim của người dùng hoặc kiểm thử bản tích hợp đầy đủ trên Windows.

- Bật **Chỉ câu chưa dịch / còn chữ Trung** để duyệt riêng lỗi nội dung (cũng gồm câu không có chữ cái). Bỏ chọn để sửa cả các câu đã có tiếng Việt. Nếu nguồn không khớp đúng thời gian, thông báo rõ và không suy đoán câu Trung; vẫn cho sửa tiếng Việt.
- Gõ hoặc dán lời dịch mới. **Lưu câu** (Ctrl+S) ghi ngay, **Lưu và câu tiếp** (Ctrl+Enter) ghi rồi chuyển câu phù hợp bộ lọc. Câu trước/câu tiếp/đóng hỏi nếu nội dung chưa lưu. Dòng ngoài phạm vi và mốc thời gian giữ nguyên. Nội dung không được rỗng; vẫn cho nhập số, từ riêng, hoặc chữ Hán nếu người dùng chủ động muốn giữ, các cảnh báo QC vẫn áp dụng.
- Chỉ ghi edited.vi.srt bằng khóa dự án và ghi nguyên tử; sao lưu manual-backup-*.srt trước lần thay đổi đầu tiên trong mỗi phiên mở hộp thoại. Kiểm tra snapshot nguồn/bản tự động/bản biên tập, từ chối nếu tệp đã đổi bên ngoài. Không thay auto.vi.srt, cache hay gọi AI. Đóng hộp thoại để cập nhật bảng chính; xuất video dùng bản đã sửa.
- Nên sửa thủ công sau khi hoàn tất hiệu đính. Nếu tiếp tục hiệu đính một phạm vi đã sửa thủ công, AI vẫn có thể sửa lại các dòng trong phạm vi; chưa có tính năng khóa từng câu. Checkpoint hiệu đính cũ có thể không còn khớp hash SRT; không xóa SRT, chọn lượt mới nếu muốn hiệu đính tiếp trên bản đã sửa.

### Biên tập cùng video

Mở dự án đã tạo SRT, chọn câu trong trang **Biên tập phụ đề**, rồi bấm **Biên tập cùng video** dưới phần xem khung hình. Cửa sổ desktop mở một tab trên trình duyệt mặc định (Chrome/Edge hoặc trình duyệt tương thích) qua địa chỉ loopback 127.0.0.1 với cổng và mã phiên ngẫu nhiên; giữ cửa sổ ứng dụng mở. Không cần cài thêm thư viện Python hoặc máy chủ ngoài. Video và phụ đề không được gửi lên mạng; chỉ file video của dự án được phục vụ qua phiên cục bộ, không mở cả thư mục.

- Bấm dòng phụ đề để tua đến đúng mốc. Bên trái là phim gốc có tiếng, bên phải là tiếng Trung khớp timeline, ô sửa tiếng Việt và danh sách câu. Dùng **Nghe câu đang chọn**, **Nghe thêm ngữ cảnh** (thêm khoảng 2 giây mỗi phía), **Lặp đoạn**, tốc độ và âm lượng. Khi phát liên tục, câu đang hiện được đánh dấu; **Chọn câu tại vị trí phát** đưa ô sửa về câu tương ứng mà không tua lại đầu câu. Không tự chuyển ô sửa để tránh mất bản nháp.
- Gõ tiếng Việt để xem lớp chữ ngay trên video ở thời điểm câu xuất hiện. Có thể bật/tắt chữ Việt và dải đen che chữ Trung, chỉnh độ cao 0–40% để đối chiếu hình ảnh gốc. Đây là mô phỏng trình bày, không phải bản render ASS chính xác từng pixel; vùng che chỉ có hiệu lực trong preview, khi xuất vẫn dùng hộp thoại Xuất video.
- Thanh **Cỡ chữ** 18–64 điều chỉnh trực tiếp chữ Việt, tính theo chiều cao khung hình (ASS chuẩn 720). **Dùng cỡ chữ khi xuất** chuyển lựa chọn về desktop khi kết thúc phiên; hộp thoại Xuất video cũng cho chỉnh cỡ chữ. Mở lại dự án có thể nạp lại cấu hình cũ từ metadata; xác nhận cỡ chữ trước khi xuất. Preview không bảo đảm giống render ASS từng pixel.
- **Lưu câu / Ctrl+S** ghi vào edited.vi.srt, **Lưu và câu tiếp / Ctrl+Enter** ghi rồi chọn câu kế theo bộ lọc. Có thể chỉnh Bắt đầu/Kết thúc (HH:MM:SS,mmm hoặc giây), bấm **Lấy vị trí video**, rồi lưu. Mốc đã sửa có hiệu lực sau khi lưu; không tự dịch hoặc kéo giãn các câu khác.
- **Tách câu tại vị trí phát**: chọn câu dài, phát/tua và dừng tại điểm cần tách, bấm nút, chỉnh mốc chính xác và nhập lời Việt cho hai phần rồi lưu. Nếu video đang ở một câu khác, nút tách sẽ chọn câu tại vị trí phát và hỏi trước khi bỏ bản nháp cũ. Câu thứ hai được chọn sau khi lưu. Hai phần phủ đúng khoảng thời gian cũ. **Thêm câu** tạo phụ đề trong khoảng trống theo thời gian do người dùng nhập. Lùi/tiến 0,1 giây giúp chọn mốc. Không tự tách theo cảnh hoặc dịch nội dung mới; hai phần cần lời thoại không rỗng. Thêm/đổi mốc không được tạo chồng thời gian, tách giữ nguyên phạm vi (kể cả chồng lấn đã tồn tại). Câu đã đổi timeline có thể không còn khớp chính xác nguồn Trung; đối chiếu video gốc, không suy đoán nguồn theo số dòng.
- **Xóa câu**: chọn đúng dòng cần bỏ, bấm Xóa câu, kiểm tra nội dung và timestamp trong hộp xác nhận. Chỉ xóa câu Việt đang chọn (không tự chọn theo video), lưu ngay, đánh lại số thứ tự; giữ nguyên vị trí phát và mốc thời gian các câu khác. Nếu dừng trong khoảng vừa xóa, bấm Thêm câu để điền sẵn mốc cũ và nhập lời mới. **Hoàn tác xóa** khôi phục lần xóa gần nhất trong cùng phiên, trước khi lưu bất kỳ thay đổi phụ đề nào khác. Không xóa câu cuối cùng để tránh SRT rỗng không mở được; thêm câu khác trước hoặc sửa nội dung. Các bản sao lưu vẫn giữ nguyên.
- Tìm theo số câu, thời gian, Trung/Việt; có bộ lọc câu lỗi. Chuyển câu hoặc kết thúc khi còn bản nháp sẽ hỏi trước khi bỏ. Lưu dùng ManualSession, sao lưu trước lần ghi đầu, khóa dự án, kiểm tra bản cũ và phiên bản danh sách để tránh ghi nhầm dòng khi nhiều tab. Chỉ thay edited.vi.srt; video, SRT Trung, auto.vi.srt, cache và các câu không được chọn không bị sửa. Sau chỉnh timeline, checkpoint hiệu đính AI cũ có thể không còn khớp; nếu cần chạy AI lại hãy lưu bản sao và bắt đầu lượt mới, không xóa SRT.
- Bấm **Kết thúc biên tập** để desktop cập nhật bảng SRT; nếu đóng tab trước, dùng **Mở lại trình duyệt** hoặc **Đóng phiên** trong ứng dụng. Chỉ nội dung đã bấm Lưu được giữ. Không chia sẻ địa chỉ phiên; không đóng ứng dụng trong khi đang lưu.
- Playback phụ thuộc codec do trình duyệt hỗ trợ, ưu tiên MP4 H.264 + AAC. Một số MKV, HEVC hoặc codec audio không phát được; vẫn dùng được biên tập văn bản cũ. Chưa có tự động chuyển mã hoặc chọn track audio trong chế độ mới. Gộp câu và xuất video tiếp tục thực hiện ở desktop. Không chạy lại OCR/Whisper/Ollama khi biên tập. Ảnh giao diện README hiện là phiên bản trước chế độ này.

Đã kiểm thử qua [GitHub Actions](https://github.com/tbao4151/translate_film/actions/runs/51600029906): 152/152 bài ngoại tuyến và 1/1 bài Chrome trên mỗi hệ điều hành Windows và Linux; bao gồm cỡ chữ, thêm/tách/xóa phụ đề, hoàn tác xóa và chỉnh timeline. Video tổng hợp H.264/AAC có tín hiệu audio đã được kiểm tra đầu-cuối (tua, giải mã audio, overlay, lặp đoạn, lưu SRT và bảo toàn video gốc). Chưa kiểm chứng phim thật hoặc codec ngoài cấu hình mẫu trên máy người dùng.

### Khôi phục khi Ollama báo timed out

Nếu nhật ký báo Ollama timed out, không xóa cache hoặc đổi preset. Đóng Vietsub Studio, cập nhật mã nguồn, chạy `ollama ps` và nếu không còn phiên xử lý nào cần giữ, `ollama stop qwen2.5:7b` để giải phóng model đang chạy. Mở lại app, chọn Thư viện dự án → phim đang dở → Tiếp tục xử lý → Bắt đầu. Giữ nguyên nguồn, model, thiết bị, gộp câu, kiểm định và từ điển để dùng đúng cache.

Bản sửa giữ checkpoint hoàn chỉnh 16 cue của Ollama và mọi khóa cache cũ; gửi yêu cầu tối đa 4 cue trong pipeline, tự giảm xuống 2/1 khi timeout; giảm ngữ cảnh từ 12 xuống 6 cue mỗi phía và num_ctx 8192 xuống 4096 khi timeout. Mỗi yêu cầu hiện có giới hạn sinh token theo độ dài nguồn (160–2048 token với JSON), timeout I/O 180 giây cho batch và 120 giây cho một cue. Nếu một cue lỗi timeout/JSON, thử lại một lần với cùng model, prompt ngắn, không ép JSON, tối đa 512 token. Phản hồi bị cắt bởi giới hạn token, rỗng hoặc fallback còn chữ Hán bị từ chối. Không bảo đảm hết treo do server/driver. Nếu hai lần trả nội dung không hợp lệ ở một câu trong pipeline chính, phần mềm giữ câu gốc với nhãn [CHƯA DỊCH], lưu bản nháp và tiếp tục. Câu này không được dùng làm lịch sử bản dịch hay gửi kiểm định lại ngay; ba lỗi nội dung liên tiếp trong một lượt chạy sẽ dừng an toàn. Lỗi timeout kéo dài, kết nối hoặc server vẫn dừng, không đánh dấu hàng loạt. Sau khi xử lý hết, mở Biên tập phụ đề, bật Chỉ câu cần kiểm tra hoặc tìm [CHƯA DỊCH], thay bằng lời dịch đúng và Lưu SRT. Báo cáo translation_qc.json có danh sách deferred (số câu, thời gian, lời gốc). Xuất MP4/MKV bị chặn khi bản phụ đề sử dụng còn nhãn [CHƯA DỊCH]; không tự dịch lại các nhãn đã checkpoint khi chạy tiếp. Không tự điền lời giả. Prefix đã hoàn thành của batch được lưu bằng file .partial.json trong thư mục translation cache; chỉ xóa sau khi checkpoint đầy đủ được ghi. Không tự chuyển sang NLLB, không tự bịa bản dịch. Nếu vẫn lỗi, xem `ollama ps`, RAM/VRAM và `%LOCALAPPDATA%/Ollama/server.log`; xem câu lỗi trong `revisions/<id>/auto.zh.srt`; có thể chọn model nhỏ hơn (tạo revision dịch mới nhưng giữ cache nhận diện nếu các thiết lập nguồn không đổi). Không có cam kết tốc độ model thật.

### Pipeline OCR + Whisper (2.1 RC1)

1. Cập nhật mã nguồn, cài OCR CPU nếu chưa có: `python -m pip install -r requirements-ocr.txt` bằng Python của `.venv`. Khởi chạy Ollama và kiểm tra model `qwen2.5:7b` đã tải.
2. Trang Tạo phụ đề: chọn video và preset **OCR + Whisper · Ollama**. Preset đặt OCR 3 mẫu/giây, fast, 4 luồng, thiết bị auto; smart grouping; kiểm định auto; encoder auto và dải che 16%. SRT nguồn nhập tay bị bỏ chọn khi áp dụng preset để tránh bỏ qua nhận diện.
3. Cài đặt nâng cao → **OCR, hợp nhất nguồn & kiểm định**: bấm **Xem vùng OCR**, nhập các mốc giây khác nhau và xác nhận chữ nằm trong khung xanh. Vùng mặc định phù hợp phim chữ một dòng ở đáy; phim nhiều dòng hoặc vị trí khác cần chọn full và tăng chiều cao/chiều rộng, chỉnh khoảng cách đáy.
4. Chọn **SRT / ASS — kiểm tra trước**, bấm Bắt đầu / Tiếp tục xử lý. OCR quét hết phim; với hybrid, Whisper nhận diện toàn bộ âm thanh (hoặc dùng cache Whisper hợp lệ), OCR giữ lời thoại có chữ, Whisper bổ sung các cue không chồng OCR. Chồng một phần hoặc mâu thuẫn được ghi vào báo cáo, không tự cắt lời hoặc đoán chữ thiếu. Không có âm thanh thì dùng OCR.
5. Gộp câu `smart` dùng quy tắc ngữ pháp, dấu câu, khoảng nghỉ và giới hạn độ dài. `ai` gọi Ollama chọn nhóm ID, kiểm tra đủ ID, đúng thứ tự/timeline và tự fallback smart nếu model lỗi. `off` giữ cue ban đầu. Gộp câu vẫn có thể nhầm người nói vì không có diarization; hãy rà soát.
6. Kiểm định `auto` sửa các câu bị đánh dấu; `full` kiểm định toàn bộ câu bằng Ollama; `off` không tự sửa. Các cảnh báo còn lại xuất hiện ở trình biên tập và báo cáo. Không bảo đảm dịch đúng nghĩa hay mọi lỗi đều được phát hiện.
7. Biên tập phụ đề rồi xuất MP4. Nút **Dùng vùng OCR để che MP4** đề xuất dải đen từ đáy theo ROI (tối đa 40%); xem trước vùng che trước khi xuất. Encoder auto kiểm tra NVENC bằng phép mã hóa một frame thật, fallback libx264 nếu phép thử không đạt. Đây không phải xóa chữ bằng AI.

Bản dịch mỗi revision có `raw.zh.srt` (lời thoại trước khi gộp), `auto.zh.srt`, `auto.vi.srt`, `recognition_report.json` (mâu thuẫn/đoạn chồng một phần), `groups.json` (khi bật gộp), và `translation_qc.json` (cảnh báo còn lại). OCR, ASR, nhóm AI và dịch có cache riêng. Giữ nguyên video và cài đặt để tiếp tục; bản dịch cũ không bị ghi đè bởi revision mới. SRT nguồn nhập tay luôn ưu tiên nếu được chọn lại.

### Tăng tốc GPU NVIDIA (tùy chọn)

RTX 3050 4 GB: ưu tiên một model mỗi lần; OCR chạy trong tiến trình riêng để giải phóng VRAM trước Whisper/Ollama. Không cài onnxruntime-gpu vào `.venv` CPU.

~~~powershell
.\setup_ocr_gpu.bat
~~~

Script tạo `.venv-ocr-gpu`, cài ONNX Runtime GPU và CUDA/cuDNN DLL tùy chọn qua pip, kiểm tra phụ thuộc và chạy phép thử detector/recognizer thực trên ảnh tổng hợp. Cần driver NVIDIA tương thích CUDA 12/cuDNN 9, dung lượng đĩa và kết nối tải thư viện/model. Nếu setup/probe thất bại, giữ CPU; không cần cài lại môi trường chính.

Chọn OCR `cuda` nếu probe báo thành công; `auto` thử CUDA nếu môi trường riêng tồn tại, nếu không dùng CPU và ghi log. Khi CUDA lỗi, auto dùng checkpoint CPU riêng; CUDA chỉ định rõ sẽ báo lỗi thay vì âm thầm fallback. CUDA provider được kiểm tra trên phiên model thật. Nếu dự án auto đã hoàn thành bằng CPU, đổi sang cuda để tạo nhận diện GPU riêng, hoặc tiếp tục dùng bản CPU đã có. Whisper CUDA có yêu cầu CTranslate2 riêng; không bắt buộc bật. Ollama tự phân bổ CPU/GPU theo cấu hình máy. Đóng chương trình nặng GPU nếu thiếu VRAM. Kiểm tra bằng `nvidia-smi` khi chạy.

Chưa đo tốc độ RTX 3050 thực tế và chưa xác nhận tất cả phiên bản driver/phụ thuộc Windows. Chỉ bật GPU sau khi phép thử thật thành công.

### OCR bằng dòng lệnh (độc lập, toàn phim hoặc đoạn thử)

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

Terminal hiển thị số mẫu, số lần gọi OCR, số mẫu tái sử dụng, tốc độ và ETA ước tính. Kiểm tra chất lượng SRT và thời gian chạy trước khi tăng `--seconds 300` hoặc đặt `--seconds 0` để quét cả phim. `--min-hits 1` giúp giữ câu ngắn nhưng có thể tăng nhiễu; mặc định là 2. Có thể chỉnh `--threads 4`, `--center-width 80`, `--bottom 14`, `--bottom-offset 2`, `--max-width 1024`, `--refresh-seconds 2`. Thông số bottom là chiều cao vùng quét, bottom-offset là khoảng trống bên dưới vùng quét.

Nếu phụ đề dài bị cắt, nhiều dòng, khác màu hoặc nằm cao, mở rộng vùng quét hoặc chuyển về chế độ đầy đủ, không dùng lại kết quả khung hình gần trùng. Ví dụ:

~~~powershell
.\.venv\Scripts\python.exe -X utf8 ocr_subtitles.py "E:\Phim\ocr_clip_300.mp4" --seconds 60 --fps 3 --profile full --min-hits 1 --output "E:\Phim\ocr_full_60.zh.srt"
~~~

Chế độ full mặc định quét toàn chiều rộng và 25% vùng đáy, vẫn tối ưu luồng CPU. Có thể chọn `--bottom 10` đến `--bottom 60` và điều chỉnh vùng theo phim.

Bộ phát hiện vùng dòng chữ sử dụng phép toán mặt nạ nhị phân và liên thông 8 hướng bằng NumPy với biên ảnh xác định rõ, không phụ thuộc các phép phát hiện thành phần liên thông của OpenCV. Sau bản sửa tương thích này, checkpoint tạo bởi thuật toán cũ không được dùng lại âm thầm: chọn đầu ra mới hoặc `--restart` để bắt đầu lại đúng phiên bản.

**Dừng và tiếp tục:** Ctrl+C giữ các mẫu đã hoàn thành trong file `<output>.ocr-checkpoint.json`. Checkpoint lưu định kỳ (100 mẫu hoặc 10 giây) và khi dừng có kiểm soát; chạy lại cùng lệnh, video và đường dẫn đầu ra để tiếp tục. Video được giải mã lại để đến mốc đã lưu nhưng không OCR lại mẫu đã hoàn thành. Dùng tên SRT khác hoặc `--restart` nếu muốn bắt đầu lại với thiết lập khác; `--overwrite` chỉ cho phép thay file SRT cuối đã tồn tại. File SRT hoàn chỉnh được ghi khi quét xong và checkpoint được xóa. Nếu mất điện đột ngột, có thể mất các mẫu sau lần lưu gần nhất.

SRT tiếng Trung được xuất UTF-8, gộp mẫu trùng và có thể nối một mẫu trống nếu chữ trở lại. Chỉ đưa SRT vào Vietsub Studio cùng video hoặc clip có timeline tương ứng; không dùng SRT 60 giây làm nguồn đầy đủ cho phim dài. Nếu thử 60 giây, hãy tạo clip 60 giây tương ứng trước khi dịch toàn clip. Nhập SRT nguồn ở Cài đặt nâng cao để bỏ qua Whisper.

Giới hạn: `--seconds 0` hỗ trợ toàn bộ video; mặc định CLI thử 90 giây. Chế độ nhanh có thể bỏ sót thay đổi chữ nhỏ, câu ngắn, chữ ngoài ROI hoặc nhầm chữ nền phim. Độ tin cậy OCR không bảo đảm đúng nội dung. Vùng che là dải đen cố định đề xuất từ ROI; chưa xóa chữ bằng inpainting. Không có giới hạn 300 giây, nhưng thời gian và tài nguyên phụ thuộc phim.

## 3. Phim dài hơn một giờ

Không có giới hạn 60 phút do ứng dụng đặt ra. Mặc định chia âm thanh thành đoạn 5 phút và thêm vùng chồng 3 giây ở biên; thời gian lời thoại được chuyển về timeline gốc. Mỗi đoạn WAV chỉ được tạo tạm. Nhận diện và dịch lưu cache riêng, thay bộ dịch hoặc từ điển không phải nhận diện lại nếu cấu hình ASR và nguồn không đổi. Mỗi revision giữ bản đã sửa riêng. Khôi phục bằng **Thư viện dự án → Tiếp tục xử lý → Bắt đầu** hoặc chọn đúng nguồn và cấu hình cũ.

| Độ dài phim | Số đoạn (5 phút) |
|---|---:|
| 1 giờ | 12 |
| 1 giờ 30 phút | 18 |
| 2 giờ | 24 |
| 4 giờ | 48 |

Thời gian thực tế phụ thuộc CPU/GPU, model, lượng lời thoại, độ phân giải, tốc độ tải và dung lượng đĩa. Mẫu CPU trước bản 2.1: 60 giây phim trong 76,9 giây; không ngoại suy thành tốc độ GPU hoặc cam kết thời gian toàn phim. Nên dành khoảng 15–30 GB trống lúc bắt đầu, nhiều hơn với phim 1080p dài hoặc nhiều revision. Nếu chỉ xem phim, MKV/SRT thường tiết kiệm thời gian hơn MP4.

## 4. Thiết lập nâng cao

- Whisper: `small` CPU mặc định; `medium` hoặc `large-v3` có thể tăng chất lượng nhưng cần nhiều RAM/VRAM và thời gian. CUDA cần driver NVIDIA và các thư viện tương thích CTranslate2 (CUDA 12 cuBLAS, cuDNN 9 theo tài liệu Faster Whisper); GPU không bắt buộc. PyTorch CUDA cho NLLB là cấu hình riêng. Kiểm tra môi trường chỉ xác nhận thư viện/chương trình có mặt, không chứng minh CUDA hoạt động; chạy smoke test `--device cuda` để xác nhận.
- `audio_track=0` mặc định nhận diện luồng âm thanh đầu. Chọn track khác nếu có nhiều ngôn ngữ. Video xuất giữ các luồng audio; MKV sẽ giữ codec nguồn nếu tương thích.
- Chọn SRT tiếng Trung UTF-8 nếu đã có: bỏ qua cả Whisper và OCR, dịch theo timeline SRT (có thể gộp câu nếu bật). Nguồn SRT chỉ dành cho một video, không phải cả thư mục. Chú ý SRT sai hoặc vượt quá thời lượng sẽ báo lỗi.
- Ollama cần chạy trên `127.0.0.1:11434`, model cục bộ được tải trước. Chế độ `auto`, `modern`, `historical` định hướng cách xưng hô. Thay ghi chú phim tạo revision Ollama riêng nhưng giữ cache nhận diện. Bộ dịch xác minh đủ ID, thử lại và chia nhỏ batch nếu JSON không hợp lệ hoặc timeout; lưu tiến độ theo yêu cầu nhỏ. Không dùng tên model cloud.
- Từ điển mẫu `glossary.json` dành cho phim 转移体感 (chọn thủ công nếu phù hợp, không còn tự nạp khi cài mới): `names` dùng trong prompt Ollama; `replace_vi` là thay cụm từ kết quả cho cả hai bộ dịch. NLLB không đảm bảo giữ đúng mọi tên gốc. Chỉnh trong giao diện rồi dịch lại; bản dịch cũ vẫn được giữ. Không áp đặt từ điển phim này cho phim khác nếu không phù hợp.
- Cỡ chữ dùng hệ quy chiếu 720 dòng, tự điều chỉnh theo tỷ lệ phim ngang/dọc. Rà lại dải che chữ bằng Xem khung hình. QC cảnh báo chữ Hán còn sót, đọc nhanh, quá dài, quá ngắn, chồng thời gian và vượt thời lượng; Ollama có thể kiểm định/sửa với auto hoặc full; không bảo đảm đúng ngữ nghĩa.

## 5. Dữ liệu và cấu trúc

```text
app.py                  Giao diện desktop
engine.py               Nhận diện, dịch, lưu trạng thái, FFmpeg, QC
ocr_subtitles.py        OCR clip hoặc toàn phim, checkpoint và SRT tiếng Trung
subtitle_pipeline.py    Hợp nhất nguồn, gộp câu, kiểm định
repair_subtitles.py     Dịch lại chọn lọc, đối chiếu timeline và sao lưu
context_review.py       Hiệu đính theo đoạn, ghi chú cuốn chiếu và checkpoint
manual_subtitles.py     Sửa thủ công, sao chép ngữ cảnh và lưu an toàn
video_review.py         Máy chủ loopback cho bàn biên tập video
video_review.html       Giao diện đồng bộ video, âm thanh và phụ đề
test_video_review.py    Kiểm thử giao thức, tua và lưu phụ đề
test_repair_subtitles.py Kiểm thử sửa chọn lọc
ollama_recovery.py      Retry thích ứng và checkpoint dịch nhỏ
test_ollama_recovery.py Kiểm thử retry/khôi phục Ollama
ocr_runtime.py          Cấu hình OCR CPU/CUDA, xác minh provider
setup_ocr_gpu.bat       Cài môi trường GPU riêng và chạy probe
requirements-ocr-gpu.txt Thư viện OCR GPU tùy chọn
check_ocr_gpu.py        Probe detector và recognizer CUDA thật
test_pipeline.py        Kiểm thử hybrid, gộp câu, sửa bản dịch, GPU guard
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
glossary.json           Từ điển mẫu (không tự nạp)
ROADMAP.md              Phạm vi và lộ trình nâng cấp 3.0
TEST_REPORT.md          Kết quả kiểm thử và giới hạn
```

Mặc định dự án lưu tại `~/VietsubStudio/output`. Mỗi video có thư mục riêng, `.cache/` chứa checkpoint, `run.json` lưu lần chạy dở, `project.json` trỏ bản dịch hoàn chỉnh, `revisions/<id>/` chứa SRT/ASS và video đã xuất. File `edited.vi.srt` không bị ghi đè khi đổi bộ dịch. Nhật ký và thiết lập lưu ở `%LOCALAPPDATA%/VietsubStudio` trên Windows. Không tự xóa cache hoặc video nguồn. Chỉ xóa dữ liệu dự án khi đã sao lưu những phụ đề cần giữ.

## 6. Kiểm thử và nguồn tham khảo

Xem `TEST_REPORT.md`. Cài FFmpeg và Python rồi chạy `python -m unittest -v test_engine test_ui test_ocr test_pipeline test_ollama_recovery test_repair_subtitles test_context_review test_manual_subtitles`. Linux chạy GUI test qua `xvfb-run -a python -m unittest -v test_ui`. Các bài test kiểm tra luồng kỹ thuật với test double ASR/dịch, không chấm độ chính xác mô hình.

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
| Đang phát triển · .NET | Thêm bộ đánh giá 10 tình huống, 40 câu, kiểm tra lệch mốc và lưu số đo NLLB CPU. Ghi kết quả kiểm thử Windows và bộ cài. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Sửa lỗi ghi đồng thời vào nhật ký khi chạy tác vụ ngoài luồng giao diện WPF. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Giữ mốc tua khi bắt đầu phát, thử lại một lần nếu đồng hồ trình phát quay về đầu phim. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Thêm kiểm tra cài đặt, khởi động, gỡ cài đặt và bảo toàn tệp dự án thử trên Windows CI. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Khôi phục bản lưu có xem trước, bảo vệ nguồn đã mở, dịch mới khi chọn câu hoặc cảnh, giữ cảnh báo và sửa nhập lại SRT. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Nhập SRT/ASS Việt theo cặp mốc duy nhất, xem trước bản nhập, lấy khung hình khi trình phát chưa sẵn sàng, thêm công cụ đo CER. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Xác nhận thông tin nhân vật theo mốc, xem trước thay đổi theo cảnh, chọn Gemini, OpenAI hoặc OpenRouter với khóa và ngân sách riêng. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Bổ sung kiểm tra độ phủ lời thoại bằng ASR, chẩn đoán phần cứng, sửa tương phản tab và tiêu đề, thêm phép thử nhận diện thật qua .NET. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Thêm kiểm thử Windows và quy trình đóng gói tự chứa .NET cho Windows x64. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | WPF có hai giao diện, biên tập cùng video, kiểm tra lỗi, khóa câu, tự lưu và thiết lập Gemini. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Phân tích nhiều cấp, ngữ cảnh theo mốc tiết lộ, sửa có chọn lọc, QC, SQLite và khôi phục. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | FFprobe, Whisper.cpp cục bộ, checkpoint từng đoạn, nhập SRT/ASS hoặc track và xuất SRT/ASS/MP4/MKV. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Kết nối Gemini theo model do người dùng chọn, giới hạn lượt gọi và dự toán, lưu khóa bằng DPAPI. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · .NET | Thiết lập .NET 10 LTS và hợp đồng dữ liệu, khóa câu, thời gian, QC và bộ nhớ riêng cho phim. | Xem TEST_REPORT.md, chưa phát hành. |
| Đang phát triển · Windows | Kiểm kê PR #4 và xác lập mốc đối chiếu trước khi chuyển sang .NET. | 158/158 bài Python đạt trên Windows. Chưa phát hành. |
| 2.0.0 RC | Giao diện desktop, xử lý theo đoạn và checkpoint, NLLB/Ollama, biên tập SRT/ASS, xuất MP4/MKV, thư viện dự án và kiểm tra chất lượng. Nhập mã nguồn lên GitHub, bổ sung hướng dẫn tải/cài đặt và quy định bảo trì tài liệu. | 25 bài test lõi/giao diện trên Linux đạt; chưa xác minh AI thật, YouTube thật và Windows. |
| 2.0.0 RC — 23/12/2026 | Sửa bài test đọc ASS bằng UTF-8 thay vì encoding hệ thống, thêm kiểm tra nội dung tiếng Việt. Ghi nhận cài đặt trên Windows Python 3.12.9 và cách khắc phục PATH WinGet. | 25/25 test trên Linux sau sửa; test ASS đạt khi mô phỏng cp1258; chờ kiểm thử lại Windows. |
| 2.0.0 RC — sửa tương thích PyAV | Giới hạn PyAV dưới 19; thêm kiểm tra bộ giải mã WAV trong setup và test; hướng dẫn phục hồi môi trường cũ. | 25/25 test Linux, kiểm tra logic phép thử bằng decoder giả lập đạt; chưa chạy bộ giải mã thật sau sửa trên Windows. |
| 2.0.0 RC — nâng cấp ngữ cảnh và vùng che | Bối cảnh phim, 12 câu trước/sau và bản dịch trước, thử dịch 12 câu, dịch lại dùng cache, chỉnh dải che và xem trước trong hộp thoại xuất MP4. | 29/29 test Linux đạt; kiểm tra pixel FFmpeg đạt; chưa chạy Ollama thật và UI mới trên Windows. |
| 2.0.0 RC — OCR thử nghiệm | Thêm CLI trích SRT từ clip ngắn bằng RapidOCR, gộp mẫu lặp và hiển thị tiến trình. Không thay đổi pipeline ASR/dịch hiện có. | 6/6 test OCR mới đạt trên Linux; người dùng đã thử OCR trên 5 khung hình; chưa chạy OCR toàn clip thật. |
| 2.0.0 RC — OCR nhanh | Vùng chữ hẹp, tối ưu luồng CPU, Recognition Only có fallback, tái sử dụng mẫu ổn định, checkpoint và ETA. | 13/13 test OCR trên Linux đạt; kiểm tra hình dạng chữ trên 5 ảnh mẫu đạt; chưa benchmark RapidOCR thật trên Windows. |
| 2.0.0 RC — sửa tương thích OCR | Thay phép hình thái và thành phần liên thông bằng NumPy, dữ liệu kiểm thử pixel cố định, kiểm tra biên và vùng mơ hồ. Đổi nhận dạng phiên bản checkpoint. | 15/15 test OCR Linux đạt; bản cũ có 3 lỗi trong 42 test trên Windows; cần chạy lại 44 test trên Windows. |
| 2.1.0 RC1 — pipeline tích hợp | OCR toàn phim, hybrid Whisper, smart/AI grouping, kiểm định/sửa, UI OCR, GPU OCR riêng và NVENC auto. | 62/62 test Linux đạt; 36 → 17 đoạn trên SRT người dùng; chờ test model thật Windows/GPU. |

| 2.1.0 RC1 — sửa timeout Ollama | Chia yêu cầu 4/2/1, giảm ngữ cảnh khi timeout, tăng thời gian chờ câu đơn, checkpoint nhỏ giữ tương thích cache cũ. | 10/10 test helper đạt; chờ chạy 73 test và khôi phục phim thật trên Windows. |

| 2.1.0 RC1 — giới hạn sinh token | Giới hạn num_predict, timeout ngắn hơn, thử lại một câu không ép JSON, báo số câu lỗi; giữ khóa cache và checkpoint cũ. | 16/16 test helper và 2/2 test đoạn mã request đạt trên Linux; cần chạy 81 test toàn bộ trên Windows. |

| 2.1.0 RC1 — cô lập câu dịch lỗi | Giữ bản nháp chưa dịch có nhãn, tiếp tục các câu khác, loại khỏi lịch sử, báo cáo QC, chặn xuất phim khi còn nhãn. | 20/20 test helper và 5/5 test trích đoạn request đạt; cần chạy 86 test toàn bộ trên Windows. |

| 2.1.0 RC1 — dịch lại chọn lọc | Chọn dòng/phạm vi/câu còn chữ Trung, dịch theo ngữ cảnh, lưu edited.vi.srt sau mỗi câu, sao lưu và giữ nguyên timeline/cache. | 10/10 test module và phép thử hộp thoại Tk độc lập đạt trên Linux; cần chạy toàn bộ 97 test trên Windows. |

| 2.1.0 RC1 — dịch dự phòng NLLB | Dịch lại chọn lọc có ba chế độ, ưu tiên Ollama rồi NLLB CPU cho câu còn lỗi; giữ timeline, sao lưu và lưu từng câu. | 16/16 test module và hộp thoại Tk độc lập đạt với model giả lập; cần chạy toàn bộ 103 test trên Windows. |

| 2.1.0 RC1 — hiệu đính theo đoạn | Ngữ cảnh 100 cue, chuyển tiếp 10 cue, hiệu đính 4 cue/lượt, kiểm tra ID, NLLB dự phòng câu chưa dịch, journal khôi phục. | 29/29 test sửa chọn lọc và hiệu đính đạt trên Linux; hộp thoại Tk độc lập đạt; cần chạy 117 test toàn bộ Windows. |

| 2.1.0 RC1 — sửa thủ công | Hộp thoại sửa từng câu, lọc câu chưa dịch, sao chép Trung/ngữ cảnh, lưu và chuyển câu, sao lưu, giữ timeline. | 39/39 test ba module sửa phụ đề đạt trên Linux; hộp thoại chạy cùng app gốc với SRT thật; cần chạy 128 test toàn bộ Windows. |

| 2.1.0 RC1 — ổn định hiệu đính theo lượt | Tạm dừng sau 250 câu mới, giữ checkpoint cũ; chia cửa sổ phân tích khi lỗi token, định dạng ID đơn giản, NLLB cho phần đã kiểm tra. | 46/46 test module đạt trên Linux; hộp thoại Tk độc lập đạt; cần chạy 135 test toàn bộ Windows. |

| 2.1.0 RC1 — thích ứng hiệu đính | Tự chuyển sang từng câu sau hai phản hồi nhóm không hợp lệ; bảo toàn bản cũ khi đề xuất bị từ chối, không dừng nhầm; giữ checkpoint 250 câu/lượt. | 50/50 test module đạt trên Linux; cần chạy 139 test toàn bộ Windows. |

| 2.1.0 RC1 — biên tập cùng video | Bàn biên tập loopback, phát phim gốc, tua theo câu, lặp ngữ cảnh, xem trước chữ Việt và lưu từng câu. | 145/145 bài offline + 1/1 smoke test Chrome trên cả Windows và Linux; video mẫu. |

| 2.1.0 RC1 — CI kiểm tra bàn biên tập | Thêm kiểm thử Chrome thực tế với clip tổng hợp H.264/AAC, kiểm tra tín hiệu audio, overlay, lặp đoạn và ghi SRT; workflow Linux/Windows. | CI xanh cả Windows/Linux; đã sửa hai assertion đường dẫn 8.3 và harness CSP mà không thay logic sản phẩm. |

| 2.1.0 RC1 — cỡ chữ và timeline | Cỡ chữ preview/MP4, sửa mốc thời gian, thêm câu trong khoảng trống, tách câu tại vị trí phát; kiểm tra chồng thời gian và revision. | 149/149 offline + 1/1 Chrome trên mỗi hệ điều hành Windows và Linux; video tổng hợp, không kiểm thử phim thật. |

| 2.1.0 RC1 — xóa câu cùng video | Xóa câu đã chọn có xác nhận, giữ playhead, chèn thay thế từ mốc cũ, hoàn tác lần xóa gần nhất, chống ghi nhầm dòng; không cho SRT rỗng. | 152/152 offline và 1/1 Chrome trên mỗi hệ điều hành Windows/Linux; video mẫu tổng hợp. |

| 2.1.0 RC1 — nền tảng 3.0, bước 1 | Nguồn auto: SRT/track Trung văn bản/Whisper, giữ OCR tùy chọn; từ điển mặc định trống, lưu từ điển theo nội dung, không tự che khi auto. | Thêm 5 test offline, chờ CI Windows/Linux và kiểm chứng AI thật. |

## 9. Quy định cập nhật tài liệu

`README.md` là tài liệu giới thiệu, cài đặt, sử dụng và trạng thái hiện hành của ứng dụng. Mỗi lần cập nhật mã nguồn phải rà soát và cập nhật README trong cùng thay đổi: chức năng, thao tác giao diện, yêu cầu cài đặt, cấu hình, giới hạn, lịch sử phiên bản và trạng thái kiểm thử tương ứng. Với sửa lỗi nội bộ, ghi ngắn gọn nội dung sửa trong lịch sử thay đổi, không sửa các hướng dẫn không bị ảnh hưởng. Xem [AGENTS.md](AGENTS.md) để biết quy trình dành cho lập trình viên và agent. Kết quả kiểm thử chi tiết lưu tại [TEST_REPORT.md](TEST_REPORT.md); không ghi nhận tính năng hoặc bài kiểm thử chưa thực hiện là đã hoàn thành.

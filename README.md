# Vietsub Studio 2.1.0 RC1 — Hybrid OCR & Whisper

Ứng dụng desktop Windows tạo phụ đề tiếng Việt cho phim tiếng Trung, xử lý cục bộ không cần API trả phí. Bản 2.1 RC1 tích hợp OCR toàn phim, OCR + Whisper, gộp câu theo ngữ cảnh, kiểm định/sửa bản dịch Ollama, xem trước vùng OCR và tăng tốc CUDA/NVENC tùy chọn. Bản tích hợp trước đạt 62/62 kiểm thử tự động trên Linux và Windows; bản sửa chống treo mới có 16/16 kiểm thử helper trên Linux, chờ kiểm thử toàn bộ trên Windows. Người dùng đã xác nhận bản OCR CPU trước đó xử lý clip 60 giây trong 76,9 giây, tạo 36 đoạn SRT; bản 2.1 gom mẫu đó thành 17 đoạn. Người dùng xác nhận probe OCR CUDA và 62/62 test trên Windows; phim dài đã đến bước dịch nhưng Ollama timeout. Xem TEST_REPORT.md.

**cre: NVTBao & Vmnghia** trong Vietsub Studio. Có bàn dựng video thử nghiệm với bố cục lấy cảm hứng từ CapCut Desktop; Concat vẫn có nút mở riêng cho dự án và thao tác cũ. Không chèn credit của Vietsub vào video xuất.

## Tải mã nguồn

Tải ZIP từ [GitHub](https://github.com/tbao4151/translate_film) (Code → Download ZIP) và giải nén, hoặc clone repository:

```powershell
git clone https://github.com/tbao4151/translate_film.git
cd translate_film
```

## Giao diện

[Tạo phụ đề](screenshots/01-tao-phu-de.png) · [Biên tập phụ đề](screenshots/02-bien-tap.png) · [Cài đặt nâng cao](screenshots/03-cai-dat.png) · [Xuất video Vietsub](screenshots/04-xuat-video.png) · [Bàn dựng thử nghiệm](screenshots/18-giong-viet.png) · [Phụ đề trên timeline](screenshots/17-phu-de.png) · [Tốc độ và keyframe](screenshots/16-toc-do.png) · [Trình biên tập Concat](screenshots/09-concat-mau.png) · [00 Cài đặt AI](screenshots/07-cai-dat-ai.png). Ảnh bàn dựng và Concat dùng clip tổng hợp trên Windows; ảnh cài đặt AI không có khóa thật. Ba ảnh desktop đầu là ảnh bản 2.0 trên Linux.

![Giao diện tạo phụ đề](screenshots/01-tao-phu-de.png)

## 1. Cài đặt (Windows 10/11, 64-bit)

1. Giải nén hoặc clone mã nguồn vào thư mục bạn có quyền ghi. Chạy **`install_tools.bat`** để cài các công cụ còn thiếu qua WinGet: Visual C++ Redistributable x64, Python 3.12 x64 (dùng lại Python 3.11/3.12 x64 tương thích nếu có), FFmpeg đầy đủ (`ffmpeg`, `ffprobe`, `ffplay`), Deno cho YouTube và Ollama để dịch theo ngữ cảnh cục bộ. Nếu Windows chưa có `winget`, cài hoặc cập nhật **App Installer** từ Microsoft Store. Không cần chạy cả script bằng quyền quản trị; bộ cài Windows có thể hỏi quyền khi cần.
2. `install_tools.bat` tự gọi `setup.bat` để tạo hoặc dùng lại `.venv`, cài Faster-Whisper/PyAV, PyTorch, Transformers/SentencePiece, yt-dlp, **RapidOCR CPU, ONNX Runtime và OpenCV**. OpenCV dùng gói `opencv-python-headless` (vẫn có `cv2` và dò QR; không cần cửa sổ riêng của OpenCV). Setup chạy `pip check`, giải mã WAV thử, kiểm tra Tk và nạp bộ dò QR/OCR. Nếu công cụ hệ thống đã có sẵn và chỉ cần bổ sung thư viện, chạy riêng `setup.bat`.
3. Sau khi cài, đóng và mở lại CMD/VS Code để cập nhật PATH. Nếu vẫn thiếu, dùng `where ffmpeg`, `where ffprobe`, `where ffplay`, `where deno` và `where ollama`; thêm thư mục chứa đúng executable vào PATH người dùng rồi chạy lại. Khi Deno hoặc Ollama lỗi, bộ cài vẫn thử cài thư viện cho nguồn cục bộ và báo bước còn thiếu. Nếu `.venv` cũ dùng Python không tương thích hoặc chứa nhiều bản OpenCV, đổi tên riêng thư mục `.venv` rồi chạy lại `setup.bat`; không cần xóa dự án hay phụ đề.
4. Mở `test.bat`, kiểm tra `OK` và `Audio decoder OK`, rồi mở `run.bat`. Bộ cài cần Internet và dung lượng cho thư viện nhưng không tải trọng số Whisper/NLLB/Ollama: Whisper/NLLB tải theo lần sử dụng đầu, còn Ollama cần được mở và chạy `ollama pull qwen2.5:7b` nếu muốn dùng preset Ollama. [OCR GPU](#tăng-tốc-gpu-nvidia-tùy-chọn) và [OmniVoice](#lồng-tiếng-việt-bằng-omnivoice-tùy-chọn) giữ môi trường riêng, không bắt buộc để tạo Vietsub.
5. Trước khi xử lý cả phim dài, kéo video cục bộ được phép sử dụng, có lời thoại tiếng Trung rõ trong 30 giây đầu, vào `test_ai.bat`. Bước này chạy **Whisper, NLLB và FFmpeg thật**. Kiểm tra MP4 và lời dịch mẫu trước khi chạy dài. Nếu đoạn đầu chưa có thoại, dùng lệnh dưới để chọn vị trí khác.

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

- Trang **Tạo phụ đề**: nhập video MP4/MKV/MOV/WEBM, thư mục video hoặc link YouTube mà bạn có quyền tải và xử lý theo điều khoản nền tảng. Link ví dụ được điền sẵn từ yêu cầu. App vẫn tải bằng yt-dlp; khi nhận biết lỗi mạng tạm thời, app chạy lại yt-dlp thêm một lần và giữ phần tải dở nếu có. Nếu tải vẫn lỗi, app đưa bạn về **Tạo phụ đề → Chọn video đã tải** để chọn tệp cục bộ được phép sử dụng. Cấu hình phụ đề giữ nguyên; bấm **Bắt đầu / Tiếp tục xử lý** để chạy với nguồn mới. Có thể cập nhật yt-dlp bằng `update_youtube.bat`. Nếu YouTube yêu cầu đăng nhập, báo video bị hạn chế hoặc giới hạn lượt yêu cầu, app dừng và báo lý do thay vì tự thử lại hoặc đổi cách tải. Ứng dụng không vượt DRM/đăng nhập/chặn truy cập.
- Chọn **Cân bằng · NLLB** (Whisper, mặc định CPU), **Ngữ cảnh · Ollama**, **OCR + Whisper · Ollama** (khuyến nghị với phụ đề Trung gắn sẵn), hoặc **OCR · Ollama** (chỉ đọc chữ trong hình). NLLB dịch từng dòng; Ollama dùng tối đa 12 câu trước, 12 câu sau, 12 bản dịch đã chốt gần nhất, từ điển và ghi chú bối cảnh phim. Ngữ cảnh được phục hồi từ checkpoint khi chạy tiếp; không đồng nghĩa với hiểu toàn bộ phim hoặc luôn dịch đúng. Không tự chuyển dịch vụ nếu có lỗi.
- Chọn **SRT / ASS — kiểm tra trước**. Bấm Bắt đầu. Đổi sang trang Nhật ký để theo dõi. Có thể dừng an toàn sau mỗi phần đã lưu; khi đang chạy model hoặc đang đợi Ollama, thao tác dừng có thể phải chờ phần hiện tại.
- Trang **Biên tập phụ đề**: tìm tiếng Trung/Việt hoặc mốc bắt đầu, lọc câu cần rà soát, sửa câu và thời gian, thêm/xóa, thay thế văn bản, xem khung hình tại câu đã chọn, Ctrl+Enter để áp dụng và Ctrl+S để lưu. Phần mềm chỉ xem khung hình tĩnh, không phải trình phát phim tích hợp; nút Mở video dùng trình phát hệ thống.
- Chọn **Xuất video**: **MP4** gắn chữ cố định với nền mờ ôm sát chữ Việt, mã hóa lại hình ảnh; **MKV** chứa phụ đề bật/tắt, sao chép luồng video/audio. Hộp thoại MP4 không tự bật dải đen, kể cả khi dự án có tỷ lệ che cũ. Chỉ chọn **Bật dải đen cố định ở đáy** nếu muốn phủ đen ngang khung hình; chỉnh 0–40% (0 là tắt) và bấm **Xem trước vùng che**. Với xuất trực tiếp từ trang **Tạo phụ đề**, tỷ lệ tại ô **Che đáy MP4 (%)** vẫn có hiệu lực. Để chỉnh vùng mờ, logo và cắt ghép mới, mở [Concat](#biên-tập-video-bằng-concat) và xuất từ Concat. Xuất MP4 trong Vietsub vẫn có thể áp dụng kế hoạch làm sạch Vietsub đã lưu. MKV không làm mờ hay che chữ đã gắn.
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
4. Nếu chấp nhận chất lượng, quay về Biên tập phụ đề, bấm **Dịch lại cả phim** → Bắt đầu / Tiếp tục xử lý. Không đổi video nguồn, thư mục dự án, nguồn SRT hoặc thiết lập Whisper để tái sử dụng nhận diện cũ. Bản dịch mới có revision riêng; bản cũ được giữ. Sau khi dịch, kiểm tra những đoạn quan trọng rồi xuất MP4 với vùng làm mờ đã duyệt hoặc dải đen nếu cần.
5. Nếu chỉ muốn đổi dải đen, mở bản dịch hiện có, chọn câu tại cảnh có chữ gốc rồi bấm **Xuất video → MP4 → Bật dải đen cố định ở đáy → Xem trước vùng che**. Không cần dịch lại.

![Hộp thoại xem trước và xuất MP4](screenshots/04-xuat-video.png)

### 00 Cài đặt — AI cloud cho dịch và hiệu đính (tùy chọn)

1. Mở **00 Cài đặt**, chọn **Qwen (Alibaba Model Studio quốc tế)**, **DeepSeek**, **Gemini**, **OpenAI** hoặc **Claude**. Nhập API key riêng của nhà cung cấp rồi bấm **Lưu / thay khóa**. Có thể **Xóa khóa** ở bất kỳ lúc nào không chạy tác vụ; xóa trong app không thu hồi khóa ở nhà cung cấp. Khóa nằm trong **Windows Credential Manager**, không vào tệp dự án, cấu hình JSON, nhật ký hay trình duyệt. Trên hệ điều hành khác không lưu khóa ra tệp thay thế.
2. Bấm **Tải danh sách model** để lấy danh sách trực tiếp từ API của [OpenAI](https://developers.openai.com/api/reference/resources/models/methods/list), [Claude](https://platform.claude.com/docs/en/api/models/list), [Gemini](https://aistudio.google.com/api-reference/models/list-models) hoặc [DeepSeek](https://api-docs.deepseek.com/api/list-models). OpenAI và Claude trả mục mới trước; với hai hãng còn lại, app giữ thứ tự API, không tự đoán model mới nhất. App không điền model mặc định và không tự đổi model đã lưu. Có thể dừng tải danh sách bằng nút **Dừng và lưu tiến trình**; app bỏ kết quả của yêu cầu đang chạy. Riêng Qwen quốc tế, bấm **Danh mục chính thức của Qwen** để mở [danh mục Alibaba Cloud](https://www.alibabacloud.com/help/en/model-studio/models) rồi sao chép ID của model hỗ trợ chat văn bản cho vùng quốc tế; chưa xác minh được API danh sách cho endpoint tích hợp.
3. Chọn hoặc nhập **ID model** hỗ trợ sinh văn bản qua API rồi bấm **Lưu nhà cung cấp và model**. **Tải danh sách model** và **Kiểm tra khóa đã lưu** chỉ dùng GET, không gửi lời thoại hay tạo nội dung. Model xuất hiện trong danh sách không bảo đảm quyền sinh, khả năng tương thích với API hiệu đính hoặc hạn mức. Nếu API báo model không còn khả dụng, tải lại danh sách và chọn ID khác. API có thể tính phí riêng, không đồng nghĩa với gói thuê bao ChatGPT/Claude. Mở **Biên tập phụ đề → Hiệu đính 100 câu**, chọn thử một phạm vi nhỏ. Mỗi lượt bắt đầu hoặc tiếp tục đều hỏi đồng ý gửi lời thoại Trung, bản nháp Việt, ghi chú, từ điển liên quan và ngữ cảnh lân cận đến đúng nhà cung cấp đã chọn. Không gửi video, audio, ảnh, tệp SRT hay đường dẫn. Dữ liệu văn bản chịu chính sách của nhà cung cấp; chỉ dùng với nội dung bạn được phép chia sẻ.
4. Hiệu đính dùng ngữ cảnh để rà cách xưng hô, tên và mạch thoại; AI không xác định chắc chắn quan hệ nhân vật. Mốc phụ đề và cơ chế sao lưu/kiểm tra bản cũ giữ nguyên. Cloud có checkpoint riêng theo nhà cung cấp và model; lỗi dịch vụ dừng, không tự chuyển nhà cung cấp. Chọn **Ollama trên máy** trong **00 Cài đặt** để hiệu đính cục bộ. **Dịch lại chọn lọc** không dùng các khóa này.
5. Để AI cloud **dịch từ tiếng Trung sang tiếng Việt ngay khi tạo phụ đề**, vào **01 Tạo phụ đề → Dịch lời thoại bằng AI cloud** rồi bấm Bắt đầu. Hộp xác nhận cho biết nhà cung cấp, ID model và dữ liệu văn bản có thể được gửi; hủy thì không chạy. OCR/Whisper vẫn chạy trên máy; không gửi media hoặc tệp SRT. Lượt này không bật kiểm định Ollama và dùng gộp Smart thay cho gộp bằng AI Ollama nếu đã chọn. Không có fallback sang nhà cung cấp khác. Bỏ chọn ô AI cloud để trở lại bộ dịch cục bộ. Dịch văn bản và tổng hợp giọng là hai bước riêng: phần giọng Việt dùng OmniVoice trên máy.

### Kiểm định bản dịch Ollama bằng câu gốc

Trong **Cài đặt nâng cao → Kiểm định Ollama**, chọn `auto` để kiểm tra các câu có cảnh báo hoặc `full` để kiểm tra tất cả (chậm hơn). Ollama dùng câu Trung, bản nháp, từ điển và lời thoại trước/sau để tìm lỗi về người nói/người thực hiện, phủ định, số liệu và xưng hô. Lấy ý tưởng sửa từng cụm từ [bước rà soát của AutoTranslate](https://github.com/PhucPM89/AutoTranslate/blob/a8bce2359bd6f12c1b931e8e80f93aee32355ec7/server/web-translation-review.js#L87-L123), triển khai riêng cho phụ đề và chạy qua Ollama cục bộ, không dùng Gemini hay gửi dữ liệu phim ra ngoài.

Đề xuất chỉ được áp dụng khi trích dẫn khớp nguyên văn câu Trung, cụm cần thay xuất hiện đúng một lần trong câu Việt và kết quả không làm mất thuật ngữ đã có. Câu đúng, đề xuất không đủ căn cứ hoặc phản hồi lỗi giữ nguyên bản nháp. Không đổi timeline hay chuyển từ giữa các câu. Khớp dẫn chứng không bảo đảm AI hiểu đúng nghĩa: hãy đối chiếu các đoạn quan trọng trước khi xuất. Khi chạy lại với `auto`/`full`, cơ chế mới dùng revision dịch riêng, giữ bản dịch cũ và dùng lại kết quả nhận diện nếu nguồn và cấu hình nhận diện không đổi. **Dịch lại chọn lọc** và **Hiệu đính 100 câu** là hai công cụ hậu kỳ riêng. Cấu hình cloud ở **00 Cài đặt** được dùng cho **Hiệu đính 100 câu** và lượt tạo phụ đề có bật **Dịch lời thoại bằng AI cloud**.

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

### BaoNghia EditVideo — bàn dựng thử nghiệm

1. Mở một bản dịch rồi vào **Biên tập phụ đề → Bàn dựng video · Thử nghiệm**. Bản dựng đầu tiên tự đưa video nguồn của bản dịch xuống timeline. Bố cục gồm kho video bên trái, khung xem giữa, thông số clip bên phải và timeline ở dưới. Không cần cài hay đăng nhập CapCut.
2. Bấm **Nhập video / ảnh** để chọn thêm tệp cục bộ. Chọn tệp và bấm **Đưa xuống timeline**, hoặc bấm đúp vào tệp trong kho. Các clip này nối tiếp trên V1, không để khoảng trống. Bấm hoặc kéo trên thước thời gian để tua; bấm **Phát** để xem hình và nghe bản trộn theo từng làn và mốc cắt. Bấm **Tắt tiếng / Bật tiếng** để đổi tiếng trong khung xem mà không dừng hình hay thay đổi bản xuất. Tua sẽ tạm dừng; bấm **Phát** để nghe từ mốc mới.
3. Chọn clip, đặt vạch ở bên trong clip rồi bấm **Tách tại vạch**. Kéo mép trái/phải của clip để cắt đầu/cuối; khung xem hiện hình tại biên nguồn đang kéo, còn timeline chỉ đổi khi thả ở làn video. Nhấn `Esc` hoặc thả ra ngoài làn để hủy. Các clip sau tự dồn sát, không để khoảng trống. Nếu clip quá hẹp để thấy tay nắm, bấm **+** hoặc nhập mốc giây từ đầu *tệp nguồn* (ví dụ `1,250`) rồi bấm **Áp dụng cắt đầu / cuối**. Kéo ở giữa thân clip sang clip đích hoặc dùng **Dời trái / Dời phải** để đổi thứ tự. **Hoàn tác** hoặc `Ctrl+Z` hoàn tác trong phiên đang mở.
4. Bấm **Lưu timeline** (`Ctrl+S`) để áp dụng các mốc cắt hoặc FX vừa nhập và lưu. Mở lại bằng chính nút bàn dựng của bản dịch đó. Timeline nằm trong `video-edit/timeline.json` và chỉ lưu đường dẫn, không sao chép video. Nếu video bị dời, đưa tệp về vị trí cũ để xem lại. Không ghi đè video nguồn, SRT hay dự án Concat. Nếu timeline đã bị sửa bên ngoài, đóng và mở lại bản mới trước khi chỉnh tiếp.

5. **Hiệu ứng theo đoạn:** tua đến mốc bắt đầu, chọn **Tông ấm**, **Tông lạnh**, **Đơn sắc** hoặc **Làm mờ**, rồi bấm **+ FX tại vạch**. Khối mới dài tối đa 3 giây, dừng ở cuối video hoặc trước khối kế tiếp. Kéo thân khối để dời, kéo hai mép để đổi độ dài, hoặc nhập giây trong tab **FX** và bấm **Đặt mốc**. Nhấn `Esc` hoặc thả ngoài làn để hủy kéo; bấm **Xóa FX** để bỏ khối. Các khối trên làn FX không chồng nhau: kéo sẽ dừng trước khối lân cận; muốn chuyển qua khối khác, nhập mốc của khoảng trống đích. Trong lúc kéo, khung xem lấy hình trong đoạn FX đang kéo mà chưa đổi vạch phát. Nếu hai khối quá hẹp để chọn riêng, phóng to rồi chọn khối và dùng tay nắm hoặc ô nhập mốc. Mốc FX tính từ đầu bản dựng, không đi theo clip khi tách, cắt hay đổi thứ tự; phần vượt cuối video được giữ trong dự án nhưng không xuất.
6. **Chỉnh cường độ:** chọn khối FX hoặc clip rồi mở tab **Hiệu ứng**. Kéo thanh 0–100% để xem thay đổi, thả chuột để áp dụng; hoặc nhập số và nhấn **Đặt**. Chọn clip nếu muốn áp dụng preset cho cả clip; nút **Gốc** chỉ bỏ hiệu ứng của clip. Mức 0% không áp dụng preset đang chọn nhưng vẫn giữ lớp còn lại. Nếu có cả hai, hiệu ứng clip chạy trước, FX theo đoạn chạy sau. Có thể hoàn tác cả lượt kéo một lần. Timeline phiên bản 1–3 vẫn mở được và giữ hiệu ứng của clip; khi lưu, dự án đơn giản dùng phiên bản 4 kèm làn FX.
7. Bấm **Xuất MP4** và chọn tên tệp mới. Bản xuất dùng thứ tự, mốc cắt và hiệu ứng đang có trên timeline tại lúc bấm, kể cả thay đổi chưa lưu; thao tác xuất không tự lưu dự án. Có thể bấm **Dừng xuất**. MP4 dùng H.264 1280×720, 30 fps, giữ tỉ lệ hình với viền đen nếu cần và trộn tiếng AAC stereo 48 kHz (ảnh và clip không tiếng không phát âm). Khi chỉ cắt nối video đơn giản, mốc cắt được làm tròn tích lũy theo khung hình đầu ra, ít nhất một khung mỗi clip. Với nhiều clip cực ngắn, mốc nối hoặc độ dài có thể lệch so với khung xem. Khối FX ngắn hơn một khung có thể không hiện trong MP4. Cần đủ dung lượng cho tệp trung gian tại thư mục đích. Nếu tên đã tồn tại, chọn tên khác.

Kéo hai vách dọc để đổi độ rộng kho video hoặc bảng thuộc tính; kéo vách ngang để đổi chiều cao timeline. Đường chỉ dẫn hiện khi kéo, kích thước đổi khi thả. Cửa sổ có kích thước tối thiểu 840 × 690 để giữ các điều khiển trong tầm nhìn; kích thước các vùng chưa được lưu giữa các lần mở. Khung xem dùng cùng cường độ với bản xuất, nhưng độ mờ nhìn thấy có thể khác do kích thước khung hình.

8. **Lớp phủ:** nhập video hoặc PNG/JPEG tĩnh (tối đa 32 triệu điểm ảnh; ảnh dài 5 giây, có thể cắt ngắn). Đặt vạch, chọn tệp, bấm **+ Lớp phủ tại vạch**. V2–V8 ở trên V1, làn cao hơn che làn thấp hơn. Mặc định lớp mới ở giữa và bằng 50% khung. Trong tab **Lớp**, nhập tâm X/Y và độ hiện 0–100%, kích thước 1–200%, bấm **Áp dụng lớp**. Bấm **Xóa clip** để bỏ khỏi timeline. Kéo thân để dời thời điểm hoặc chuyển giữa các làn đang có; thả về V1 sẽ nối vào cuối. Lăn chuột hoặc kéo thanh dọc để xem các làn khuất. Không cho hai clip cùng làn phủ đè nhau. V1 tự dồn, các lớp giữ mốc riêng; phim dài tới cuối lớp cuối cùng, nền trống có màu đen. Ảnh cần timeline từ v5; dự án có lớp phủ mới cần v6. Chạy lại `setup.bat` để cài Pillow nếu vừa nâng cấp.

Khung xem giữ tối đa 8 ảnh đã co (tổng điểm ảnh RGBA tối đa 12 MiB) để tua lại nhanh hơn. Nếu thay ảnh bên ngoài mà vẫn giữ nguyên kích thước tệp và thời điểm sửa, đóng rồi mở lại bàn dựng để nạp ảnh mới.

9. **Keyframe:** chọn clip, đặt vạch, nhập tâm X/Y và độ hiện trên tab **Lớp**, nhấn **◆ Đặt mốc**. Lặp lại ở mốc khác. Bấm hình thoi để tới mốc, đặt lại hoặc **Bỏ mốc**. Nội suy tuyến tính, giữ giá trị ngoài hai đầu. Mốc bám thời gian nguồn khi tách/cắt, tối đa 64 mốc mỗi clip; kích thước vẫn cố định. Nếu thêm mốc vượt giới hạn sau khi tách hoặc cắt, bàn dựng chỉ giữ mốc ẩn gần nhất ở mỗi đầu để nội suy. Các mốc ẩn xa hơn sẽ không trở lại khi kéo dài clip; dùng **Hoàn tác** nếu cần lấy lại. Khi đã có mốc, dùng **Đặt mốc** thay vì **Áp dụng lớp** cho ba giá trị động.

10. **Trộn tiếng:** chọn clip, mở tab **Âm**, đặt âm lượng hoặc đánh dấu **Tắt tiếng** cho clip hoặc cả làn V1–V8, bấm **Áp dụng âm lượng**. Hai mức 0–200% nhân với nhau: 50% × 50% còn 25%. Mức clip đi theo clip khi tách hoặc dời; mức làn ở lại với làn. Bản nghe thử và MP4 đều cộng luồng tiếng đầu tiên của mỗi clip, có giới hạn đỉnh; hình bị che vẫn có tiếng. Nút tắt tiếng dưới khung xem chỉ tắt loa khi dựng. Dự án có lớp phủ hoặc đã chỉnh tiếng lưu ở v6; khi mở v5, tiếng các clip lớp phủ cũ mặc định tắt để giữ bản phối cũ.

11. **Chuyển cảnh:** chọn clip **sau** ở V1. Trên thanh cạnh **+ FX tại vạch**, chọn **Hòa tan** hoặc **Quét trái**, nhập 100–10.000 ms rồi bấm **Chuyển cảnh**. Vệt tím đánh dấu phần chồng; hình và tiếng chuyển dần, V1 ngắn đi tương ứng, lớp phủ và FX không dời. Chọn **Không nối** và bấm lại để bỏ. Hai vùng chuyển không được chiếm hết clip giữa; nếu không cắt/tách/dời/xóa được, giảm hoặc bỏ chuyển cảnh liên quan trước. Dự án có chuyển cảnh cần timeline v7.

12. **Tốc độ:** chọn clip, mở tab **Tốc độ**, nhập phần trăm đầu và cuối (25–400) rồi bấm **Áp dụng tốc độ**. Ví dụ `200 → 200` phát nhanh gấp đôi, `50 → 150` tăng dần từ 0,5× tới 1,5× theo thời gian phát, `100 → 100` trở về bình thường. Khi tách, hai phần giữ đường tốc độ cũ; kéo dài quá đoạn đã đặt thì giữ tốc độ ở đầu tương ứng. Áp dụng lại sẽ đặt đường mới cho phần đang chọn. Mốc cắt và keyframe bám nguồn, độ dài chuyển cảnh vẫn tính theo thời gian phát. Dự án đổi tốc độ dùng timeline v8.

Hình dùng đường tốc độ hai đầu, chưa có tay nắm đường cong nhiều điểm. Tiếng dùng `atempo` theo tối đa 48 đoạn mỗi clip để hạn chế đổi cao độ; ở tốc độ cực chậm hoặc ramp dài có thể nghe sai khác tại mốc nối, hoặc tiếng lệch nhẹ so với hình. Nếu nghe thử dự án có nhiều ramp bị lỗi, kiểm tra phiên bản FFmpeg có hỗ trợ `-/filter_complex`.

13. **Phụ đề Việt:** sau khi dựng hình, bấm **Nhập phụ đề** để chép bản dịch đã lưu vào làn **Phụ đề**. Chỉ các đoạn của video gốc trên V1 nhận câu. Mỗi lần lặp có bản sao riêng; tách liền mạch không nhân đôi lời. Mốc tính theo phần nguồn còn lại và tốc độ, đổi câu ở giữa vùng chuyển cảnh. Dấu `!` báo lời bị cắt một phần: kiểm tra và sửa nội dung. Nếu SRT có câu chồng nhau, sửa mốc ở bản dịch rồi nhập lại.
14. **Sửa hoặc thêm câu:** chọn một khối phụ đề hoặc đặt vạch ở khoảng trống rồi bấm **+ Câu**. Sửa chữ và mốc giây từ đầu bản dựng trong **Thuộc tính**, bấm **Áp dụng câu** hoặc Enter. Kéo thân để dời, kéo mép để đổi mốc; không cho chồng câu. Dùng **Xóa câu**, **Hoàn tác** và **Lưu timeline** như khi chỉnh clip. Timeline có phụ đề dùng v9, không ghi ngược vào SRT. Sau khi chỉnh hình, tự căn lại câu hoặc xác nhận nhập lại để thay toàn bộ bản sao. Phụ đề không kéo dài video.

Có thể nhập câu có nhãn `[CHƯA DỊCH]` để sửa, nhưng phải dịch hoặc xóa câu đó trước khi tạo giọng cho câu hoặc xuất MP4. Chữ được ghép sau FX vào khung xem 16:9 và in trực tiếp lên hình MP4, không phải một luồng có thể tắt. Câu ngắn hơn một khung hình có thể không hiện khi xuất. Kiểu chữ cố định, tự ngắt dòng thay cho xuống dòng gốc; cần Arial, DejaVu Sans hoặc Liberation Sans **đậm** trên máy. Nếu chữ bị thu quá nhỏ, chia câu và chỉnh lại mốc.

15. **Tạo giọng Việt:** chọn khối phụ đề, sửa phần lời có dấu `!` và bấm **Áp dụng câu**. Chọn mẫu OmniVoice và tốc độ đọc 0,70–5,00× trong **Thuộc tính**, bấm **Tạo giọng** cho một câu hoặc **Tất cả câu** để thay giọng toàn timeline sau xác nhận. Cần [OmniVoice CPU cục bộ](#lồng-tiếng-việt-bằng-omnivoice-tùy-chọn) khi tạo, không cần khi mở lại WAV đã lưu. Có thể bấm **Dừng giọng**. Mỗi lượt xử lý tối đa 64 câu, tự chia lô; mỗi câu tối đa 500 ký tự. Đợi tạo xong trước khi chỉnh lời hoặc mốc: nếu dữ liệu đã đổi, bàn dựng bỏ kết quả cũ.
16. **Dời và trộn giọng:** trên làn **Giọng Việt**, kéo cả khối hoặc nhập giây bắt đầu, đặt âm lượng 0–200% hay **Tắt tiếng**, bấm **Áp dụng giọng**. Bấm **Phát** để nghe từ vạch. Lời không tự dời theo phụ đề hay hình; các đoạn giọng không chồng nhau. Bấm **Tạo lại giọng** để thay đúng đoạn, giữ mốc và âm lượng. Mẫu và tốc độ là lựa chọn cho lần tạo, không thay đổi WAV có sẵn. **Xóa giọng** giữ chữ; **Xóa câu + giọng** hoặc nhập lại phụ đề bỏ cả giọng liên kết, có thể hoàn tác. MP4 trộn giọng vào cùng luồng AAC với tiếng gốc, khác với hai track riêng của quy trình lồng tiếng Vietsub.

Nếu giọng dài hơn thời lượng câu, bàn dựng thử tăng tốc thêm tối đa 1,6× để vừa, không cắt lời. Nếu vẫn quá dài hoặc chồng đoạn khác, sửa lời, mốc hoặc tốc độ rồi tạo lại. Khối đỏ báo lời đã sửa, WAV thiếu/sai khi mở hoặc vượt cuối hình: nghe thử bỏ qua đoạn lỗi, còn MP4 yêu cầu dời, tạo lại, tắt hoặc xóa giọng đó. Lưu timeline có giọng dùng v10. Giữ cả `video-edit/voices/` cạnh `timeline.json`; mỗi lần tạo có WAV riêng trên ổ hỗ trợ liên kết cứng (như NTFS). WAV đã nhận không tự xóa sau khi thay hay hoàn tác. Cần thêm dung lượng tạm khi xuất (riêng làn giọng khoảng 346 MB/giờ tới hết câu cuối).

![BaoNghia EditVideo trên Windows: giọng Việt đặt ở 2,250 giây và 85%, độc lập với chữ](screenshots/18-giong-viet.png)

Dùng FFmpeg, FFprobe, FFplay và PyAV từ bộ cài hiện có; mọi thao tác chạy cục bộ. Hỗ trợ các tệp video đơn như MP4, MOV, MKV và WebM; không nhận URL hay danh sách phát. Clip đã xác định không có luồng tiếng sẽ phát im lặng. Nếu có hình nhưng không có tiếng, kiểm tra nút **Bật tiếng**, âm lượng trên tab **Âm**, thiết bị phát mặc định và `where ffplay`. Khi thiếu FFplay hoặc tiến trình âm thanh trả mã lỗi, bàn dựng báo ở thanh trạng thái và vẫn phát hình. Không cần tạo tệp nghe thử. Tiếng có thể vào trễ hoặc ngắt ngắn tại điểm nối do hình và tiếng dùng bộ đệm riêng; clip rất ngắn có thể hết trước khi tiếng kịp phát.

Bản dựng nhiều đoạn được phát và xuất theo từng phần để tránh vượt giới hạn lệnh của Windows. Bàn dựng lưu các phần trung gian ở định dạng NUT với tiếng PCM và chỉ mã hóa AAC một lần khi ghép thành MP4. Nếu gặp cảnh báo quá nhiều đoạn cực ngắn hoặc tên đường dẫn quá dài, hãy gộp bớt các đoạn sát nhau hoặc chuyển nguồn sang thư mục có tên ngắn **trước khi nhập**. Có thể nghe ngắt ngắn giữa các phần khi máy không giải mã kịp.

**Chưa có chồng nhiều khối FX, ramp đầu/cuối hiệu ứng, đường tốc độ nhiều điểm, nhập tệp âm thanh rời hoặc làm mờ theo vùng/thay logo trong bàn dựng mới.** Tiếp tục dùng quy trình xuất Vietsub hoặc Concat cho các tác vụ tương ứng; chúng không đọc timeline mới. Xem [đối chiếu thao tác trên cùng một clip](docs/concat-editor-parity.md#thử-trực-tiếp-trên-cùng-một-video-cục-bộ).

### Biên tập video bằng Concat

1. Mở bản dịch đã có SRT trong **Biên tập phụ đề** và bấm **Biên tập video · Concat**. Không cần cài CapCap hoặc tự tìm tệp `concat.exe`. Lần đầu trên Windows x64, Vietsub tự tải [Concat 0.2.15 chính thức](https://github.com/jub0t/concat/releases/tag/v0.2.15) (~124 MiB), kiểm tra SHA-256 và giải nén bằng Windows Installer vào `%LOCALAPPDATA%\VietsubStudio\editors`. Bước này cần Internet và dung lượng tạm; các lần sau dùng bản đã có. Video và phụ đề không được gửi trong bước tải.
2. Vietsub tạo dự án Concat ngay trong thư mục bản dịch (`concat-edit/Vietsub`), đưa video nguồn và SRT Việt đã lưu lên timeline. Concat mở trong cửa sổ native với đầy đủ công cụ của bản upstream. Dùng **Export** trong Concat để xuất các hiệu ứng, cắt ghép và tốc độ đã chỉnh ở đó. [Giấy phép và mã nguồn của bản Concat được dùng](https://github.com/jub0t/concat/tree/v0.2.15) thuộc dự án Concat; Vietsub không đóng gói lại bộ cài hay DLL vào repo.
3. Để lồng tiếng ngay trên timeline, lưu phụ đề và đóng dự án trong Concat nếu đang mở. Trong **Biên tập phụ đề** của Vietsub, bấm **Thêm giọng Việt vào timeline**. Mặc định **Toàn bộ phụ đề** tạo giọng từ câu đầu đến câu cuối trong SRT đã lưu; chọn **Chỉ các câu đang chọn** nếu muốn lồng một đoạn. Chọn giọng và tốc độ 0,70×–5×, rồi bấm **Tạo và mở Concat**. Vietsub chia lời thoại thành nhóm tối đa 64 câu cho [OmniVoice cục bộ](#lồng-tiếng-việt-bằng-omnivoice-tùy-chọn) và chỉ lưu timeline khi mọi nhóm đã xong. Mỗi câu là một clip WAV có thể dời mốc, chỉnh tốc độ hoặc âm lượng; khoảng không có phụ đề không được tạo thêm lời. Giữ thư mục `audio` trong dự án để mở lại còn tiếng.
4. Vietsub kiểm tra các câu `[CHƯA DỊCH]` trong phạm vi đã chọn và kiểm tra SRT đã lưu trước khi tạo timeline mới. Nếu SRT thay đổi trong lúc hộp thoại đang mở, hãy mở lại dự án Vietsub và chọn lại phạm vi. SRT lớn được chia lô khi nhập nhưng vẫn giữ nguyên làn của mỗi nhóm câu không chồng mốc. Khi lồng tiếng, Vietsub đối chiếu lời và mốc bắt đầu; nếu nhiều clip trùng cả hai, dùng mốc kết thúc để phân biệt. Nếu vẫn không khớp duy nhất, app báo lỗi thay vì đặt giọng sai chỗ. Nếu lời dài hơn mốc phụ đề, app không cắt giọng; nếu vượt cuối timeline, chọn tốc độ cao hơn hoặc rút ngắn lời. Tạo lại là thêm clip mới, không tự thay bản cũ; hãy tắt tiếng hoặc xóa clip cũ để tránh chồng tiếng. Khi dừng trước lúc gửi lệnh lưu, app dọn WAV của lượt đó. Nếu app báo chưa xác nhận được việc lưu, mở timeline để kiểm tra trước khi tạo lại.
5. Mở lại cùng bản dịch dùng dự án Concat đã lưu, không tự ghi đè SRT, video nguồn hay chỉnh sửa trong Concat. Chưa có bảng tạo/thay giọng ngay trong cửa sổ Concat, chưa gộp mã nguồn CapCap vào Concat, và chưa chuyển kế hoạch làm sạch của Vietsub vào timeline mới. **Xuất video** trong Vietsub vẫn dùng kế hoạch và thiết lập riêng, không đọc timeline Concat. Xem [đối chiếu Concat, CapCap và Vietsub](docs/concat-editor-parity.md) để phân biệt phần đã tích hợp với phần chưa làm.

- **Chỉ nghe được câu đầu sau khi cập nhật:** Lưu và đóng dự án trong Concat, thoát hẳn Vietsub Studio rồi mở lại bằng `run.bat` trong thư mục bản mới. Cửa sổ Vietsub mở từ trước không tự nạp mã vừa cập nhật. Chọn lại **Thêm giọng Việt vào timeline → Toàn bộ phụ đề** và kiểm tra số câu trước khi bấm **Tạo và mở Concat**. Mở lại dự án hoặc xuất lại MP4 không tự tạo các câu còn thiếu; nếu còn clip giọng cũ ở câu đầu, tắt tiếng clip đó để tránh chồng hai giọng.
- **Nghe mẫu giọng** trong hộp lồng tiếng phát một câu mẫu cố định, không dùng lời phim. Lần đầu với một bộ giọng/tốc độ có thể phải chờ OmniVoice; những lần sau Vietsub dùng WAV đã lưu trong `%LOCALAPPDATA%\VietsubStudio\voice-sample-cache` (hoặc `VIETSUB_DATA\voice-sample-cache` nếu đặt). Đổi giọng, tốc độ hoặc model có thể cần tạo mẫu mới. Có thể xóa thư mục cache để dọn mẫu; không ảnh hưởng giọng đã đưa vào timeline. Cần `ffplay` để nghe.
- **Nền chữ Việt:** Dự án Concat mới giữ ngắt dòng từ SRT và dùng nền đen bán trong suốt ôm từng dòng trong preview và MP4. Nền biến mất khi hết câu; không crop, không tạo dải đen toàn chiều ngang và không làm mờ chữ gốc. Dự án cũ giữ nguyên chỉnh sửa: để đổi nền, chọn clip phụ đề trong Concat, mở **Text → Background**, bật nền, chọn đen, đặt độ đục khoảng 60% và chọn **Per line**, rồi lưu và xuất lại nếu cần.
- **Thông tin từng câu:** Trong Concat 0.2.15, mở **Library → Captions → Caption list** để xem mốc bắt đầu và sửa lời Việt. Muốn kiểm tra mốc cuối trên timeline, chọn clip phụ đề, mở **Keyframes** và bấm cuối thước của clip để đọc đồng hồ ở khung xem trước (độ chính xác theo khung hình). Tiếng Trung và cảnh báo QC vẫn xem ở **Biên tập phụ đề** của Vietsub; Concat không đồng bộ ngược các sửa đổi vào bảng đó. [Bản vá mã nguồn](docs/concat-caption-details.patch) thêm số thứ tự, mốc kết thúc và thời lượng vào danh sách Concat nhưng chưa được biên dịch hoặc tích hợp vào bản chạy.

![Hộp thoại chọn phạm vi lồng tiếng và nghe mẫu giọng](screenshots/10-giong-viet-concat.png)

![Nền chữ ôm từng dòng và danh sách Caption list của Concat 0.2.15](screenshots/12-concat-phu-de.png)

![Concat đang phát video và giọng Việt: WAV ở thư viện, đồng hồ âm lượng đang lên](screenshots/11-concat-clip-giong-viet.png)

<details><summary>Tài liệu tham khảo cho dự án từng dùng bàn biên tập cũ</summary>

Giao diện trình duyệt cũ đã bỏ khỏi các nút trong ứng dụng. Các phần sau mô tả khả năng của phiên bản trước, không phải thao tác trong Concat. Trước đây, khi mở bàn biên tập cục bộ: Cửa sổ desktop mở một tab trên trình duyệt mặc định (Chrome/Edge hoặc trình duyệt tương thích) qua địa chỉ loopback 127.0.0.1 với cổng và mã phiên ngẫu nhiên; giữ cửa sổ ứng dụng mở. Không cần cài thêm thư viện Python hoặc máy chủ ngoài. Video và phụ đề không được gửi lên mạng; chỉ file video của dự án được phục vụ qua phiên cục bộ, không mở cả thư mục.

- Bấm dòng phụ đề để tua đến đúng mốc. Bên trái là phim gốc có tiếng, bên phải là tiếng Trung khớp timeline, ô sửa tiếng Việt và danh sách câu. Dùng **Nghe câu đang chọn**, **Nghe thêm ngữ cảnh** (thêm khoảng 2 giây mỗi phía), **Lặp đoạn**, tốc độ và âm lượng. Khi phát liên tục, câu đang hiện được đánh dấu; **Chọn câu tại vị trí phát** đưa ô sửa về câu tương ứng mà không tua lại đầu câu. Không tự chuyển ô sửa để tránh mất bản nháp.
- Gõ tiếng Việt để xem lớp chữ ngay trên video. Nền bán trong suốt chỉ ôm sát từng dòng chữ Việt và biến mất khi hết câu; không phủ hết chiều ngang. MP4 gắn phụ đề dùng nền tương tự; MKV vẫn do trình phát quyết định cách hiển thị. **Dải đen đáy** là tùy chọn riêng, mặc định tắt, không cần bật để có nền chữ Việt. Nếu kế hoạch cũ có mục **Che kín** đã duyệt thì mục đó vẫn phủ đen vùng đã vẽ; chuyển mục đó sang **Bỏ qua** nếu không muốn dùng. MP4 đã xuất cần xuất lại để đổi nền chữ hoặc bỏ vùng che cũ. **Tốc độ xem** 0,5×–5× trong bàn biên tập chỉ đổi cách phát, không đổi thời lượng hay mốc của file xuất. Trình duyệt có thể tắt tiếng ở tốc độ rất cao; chọn lại 1× nếu cần nghe rõ. Preview không khớp từng pixel với ASS.
- Thanh **Cỡ chữ** 18–64 điều chỉnh trực tiếp chữ Việt, tính theo chiều cao khung hình (ASS chuẩn 720). **Dùng cỡ chữ khi xuất** chuyển lựa chọn về desktop khi kết thúc phiên; hộp thoại Xuất video cũng cho chỉnh cỡ chữ. Mở lại dự án có thể nạp lại cấu hình cũ từ metadata; xác nhận cỡ chữ trước khi xuất. Preview không bảo đảm giống render ASS từng pixel.
- **Lưu câu / Ctrl+S** ghi vào edited.vi.srt, **Lưu và câu tiếp / Ctrl+Enter** ghi rồi chọn câu kế theo bộ lọc. Có thể chỉnh Bắt đầu/Kết thúc (HH:MM:SS,mmm hoặc giây), bấm **Lấy vị trí video**, rồi lưu. Mốc đã sửa có hiệu lực sau khi lưu; không tự dịch hoặc kéo giãn các câu khác.
- **Tách câu tại vị trí phát**: chọn câu dài, phát/tua và dừng tại điểm cần tách, bấm nút, chỉnh mốc chính xác và nhập lời Việt cho hai phần rồi lưu. Nếu video đang ở một câu khác, nút tách sẽ chọn câu tại vị trí phát và hỏi trước khi bỏ bản nháp cũ. Câu thứ hai được chọn sau khi lưu. Hai phần phủ đúng khoảng thời gian cũ. **Thêm câu** tạo phụ đề trong khoảng trống theo thời gian do người dùng nhập. Lùi/tiến 0,1 giây giúp chọn mốc. Không tự tách theo cảnh hoặc dịch nội dung mới; hai phần cần lời thoại không rỗng. Thêm/đổi mốc không được tạo chồng thời gian, tách giữ nguyên phạm vi (kể cả chồng lấn đã tồn tại). Câu đã đổi timeline có thể không còn khớp chính xác nguồn Trung; đối chiếu video gốc, không suy đoán nguồn theo số dòng.
- **Xóa câu**: chọn đúng dòng cần bỏ, bấm Xóa câu, kiểm tra nội dung và timestamp trong hộp xác nhận. Chỉ xóa câu Việt đang chọn (không tự chọn theo video), lưu ngay, đánh lại số thứ tự; giữ nguyên vị trí phát và mốc thời gian các câu khác. Nếu dừng trong khoảng vừa xóa, bấm Thêm câu để điền sẵn mốc cũ và nhập lời mới. **Hoàn tác xóa** khôi phục lần xóa gần nhất trong cùng phiên, trước khi lưu bất kỳ thay đổi phụ đề nào khác. Không xóa câu cuối cùng để tránh SRT rỗng không mở được; thêm câu khác trước hoặc sửa nội dung. Các bản sao lưu vẫn giữ nguyên.
- Tìm theo số câu, thời gian, Trung/Việt; có bộ lọc câu lỗi. Chuyển câu hoặc kết thúc khi còn bản nháp sẽ hỏi trước khi bỏ. Lưu dùng ManualSession, sao lưu trước lần ghi đầu, khóa dự án, kiểm tra bản cũ và phiên bản danh sách để tránh ghi nhầm dòng khi nhiều tab. Chỉ thay edited.vi.srt; video, SRT Trung, auto.vi.srt, cache và các câu không được chọn không bị sửa. Sau chỉnh timeline, checkpoint hiệu đính AI cũ có thể không còn khớp; nếu cần chạy AI lại hãy lưu bản sao và bắt đầu lượt mới, không xóa SRT.
- Bấm **Kết thúc biên tập** để desktop cập nhật bảng SRT; nếu đóng tab trước, dùng **Mở lại trình duyệt** hoặc **Đóng phiên** trong ứng dụng. Chỉ nội dung đã bấm Lưu được giữ. Không chia sẻ địa chỉ phiên; không đóng ứng dụng trong khi đang lưu.
- Playback phụ thuộc codec do trình duyệt hỗ trợ, ưu tiên MP4 H.264 + AAC. Một số MKV, HEVC hoặc codec audio không phát được; vẫn dùng được biên tập văn bản cũ. Chưa có tự động chuyển mã hoặc chọn track audio trong chế độ mới. Gộp câu và xuất video tiếp tục thực hiện ở desktop. Không chạy lại OCR/Whisper/Ollama khi biên tập. Ảnh bàn biên tập bên dưới minh họa chế độ **Làm sạch video**.

Đã kiểm thử qua [GitHub Actions](https://github.com/tbao4151/translate_film/actions/runs/51600029906): 152/152 bài ngoại tuyến và 1/1 bài Chrome trên mỗi hệ điều hành Windows và Linux; bao gồm cỡ chữ, thêm/tách/xóa phụ đề, hoàn tác xóa và chỉnh timeline. Video tổng hợp H.264/AAC có tín hiệu audio đã được kiểm tra đầu-cuối (tua, giải mã audio, overlay, lặp đoạn, lưu SRT và bảo toàn video gốc). Chưa kiểm chứng phim thật hoặc codec ngoài cấu hình mẫu trên máy người dùng.

### Nghe giọng Việt trong editor và mở CapCap/Concat

- **Biên tập cùng video → Tùy chọn phát và chữ Việt → Tạo giọng Việt cho câu** tạo WAV cho câu phụ đề Việt đã lưu bằng OmniVoice cục bộ. Video gốc tạm dừng để nghe riêng giọng Việt. Nếu trình duyệt không tự phát, bấm Phát trên thanh âm thanh. Bấm **Dừng giọng thử** để hủy hoặc tắt tiếng; khi sửa phụ đề hoặc đổi câu, bản nghe thử không còn được dùng. Nút **Nghe câu đang chọn** ở cạnh điều khiển phát vẫn là tiếng gốc. Giọng thử dùng cấu hình mặc định, không cần `ffplay`, không tạo track timeline và không thay audio của bản xuất.

### Làm sạch video trước khi xuất

1. Mở **Biên tập cùng video → Làm sạch video** trong **BaoNghia EditVideo**. Trong tab **Hiệu ứng**, bấm **Quét / danh sách** để đến phần quét. Chọn **Quét toàn phim** hoặc nhập mốc đầu/cuối rồi chọn **Quét khoảng đã nhập**. Quét lấy mẫu thưa: chi tiết đứng yên trên nền chuyển động có thể là logo ở bất kỳ vị trí nào; OCR/QR tìm chữ và dấu hiệu quảng cáo khi có thư viện cục bộ. Với bản đồ, tải mẫu PNG/JPEG toàn khung để tìm hình gần giống. Không tìm thấy đề xuất không có nghĩa là phim không có quảng cáo hoặc nội dung cần che. Kiểm tra cảnh báo về bộ dò chưa có.
2. Chọn từng mục để xem khung bằng chứng và mốc trước/sau. Với nội dung phản cảm, sai lệch hoặc quảng bá trong cảnh, có thể nhập khoảng thời gian, **Vẽ vùng** rồi **Thêm mục thủ công**. Có thể tạo nhiều vùng cùng thời điểm. Đây không phải công cụ nhận diện mọi dạng đường chín đoạn hay đánh giá tính pháp lý của nội dung.
3. Đánh dấu đúng các mục cần xử lý rồi xác nhận **Tự làm mờ**, **Che kín** hoặc **Tự cắt bỏ**. Chỉ cắt khi muốn bỏ cả đoạn; dùng che/mờ vùng để giữ cảnh. Tải PNG/JPEG của mình rồi dùng **Thay bằng logo của tôi** (mờ vùng cũ trước) hoặc **Chèn ảnh của tôi** (không làm mờ nền); có thể đưa chữ vào dưới dạng ảnh. Hai thao tác duyệt này dùng ảnh logo chung; đổi logo chỉ đưa những mục dùng logo chung về chờ duyệt, không ảnh hưởng đến ảnh chèn riêng. Kế hoạch lưu riêng cho mỗi bản dịch, có thể nhập các mục đã duyệt từ bản dịch tương thích cùng dự án. Các đề xuất chưa duyệt không đi vào bản xuất.
   Với đề xuất **Chữ trên hình**, **Tự làm mờ** dùng ô chữ nhật thay đổi vị trí và kích thước theo các mốc OCR (mặc định lấy mẫu mỗi giây). Giữa hai mốc, ô giữ vị trí của mẫu trước; đây không phải bám chữ từng khung. Hình ngoài ô không bị che, khung giữ nguyên kích thước. **Che kín** vẫn phủ đen vùng cố định; **Tự cắt bỏ** bỏ cả đoạn. Vẽ lại vùng để thay bằng ô cố định. Nếu đã duyệt vùng chữ trên bản cũ, đưa mục đó về chờ duyệt hoặc bỏ qua để tránh chồng hai ô, rồi quét lại và duyệt đề xuất mới.
4. Để cắt trực tiếp, dùng **Công cụ timeline → Tạo khoảng mới**, điều chỉnh hai mốc rồi bấm **Cắt khoảng này** và xác nhận. Khoảng xuất hiện ngay ở làn **Cắt bỏ**; không cần quét, tạo đề xuất rồi đánh dấu. Lệnh cắt trực tiếp kiểm tra lưới khung hình CFR: nếu hai mốc không bỏ được khung nào, hãy nới khoảng; nếu các khoảng đã duyệt cộng lại xóa hết video, hãy rút ngắn khoảng. Để bỏ quyết định, đánh dấu mục cắt trong danh sách và chọn **Đưa về chờ duyệt**. Bấm mục trên **Timeline hiệu ứng**, kéo mép đầu/cuối ở làn **Chỉnh khoảng** hoặc nhập mốc chính xác trong tab **Hiệu ứng**. Bấm thước để tua; chọn 60/10/2 giây rồi bấm **Đến vị trí phát** nếu cần chỉnh đoạn ngắn. Ngay dưới khung xem, bấm **Kéo vị trí trên video** để dời vùng mà không đổi kích thước, hoặc dùng **Vẽ vùng** để vẽ lại. Kéo chỉ đổi bản nháp. Bấm **Lưu hiệu ứng đã duyệt** và xác nhận để đổi một vùng đã duyệt; đoạn cắt đã duyệt phải đưa về chờ duyệt trước khi sửa. Đổi vùng của mục OCR sẽ thay các vị trí OCR bằng vùng cố định.
5. Để đặt logo từ đầu, tải ảnh trong tab **Tài nguyên**, bấm **Tạo khoảng mới**, rồi kéo hai mép hoặc bấm **Toàn bộ video**. Vẽ vùng, trở lại **Hiệu ứng**, bấm **Thêm mục thủ công**, đánh dấu mục và chọn **Chèn ảnh của tôi** (không mờ nền) hoặc **Thay bằng logo của tôi** (mờ vùng trước khi đặt). Muốn đổi góc theo cảnh, tạo các mục ở các đoạn khác nhau. Timeline dùng thời gian video gốc và chỉ hiện các mục hiệu ứng của trang đang xem; khung xem mô phỏng hiệu ứng đang chọn, không cộng dồn hiệu ứng hoặc bỏ qua đoạn cắt lúc phát.
6. Bấm **Kết thúc biên tập → Xuất video → MP4**, giữ **Áp dụng kế hoạch làm sạch đã duyệt** rồi kiểm tra số đoạn cắt, vùng chỉnh và các câu bị cắt một phần ở hộp xác nhận. Có thể xuất kèm SRT theo timeline mới. Nguồn, phụ đề dự án và bản xuất đã có không bị ghi đè khi xuất làm sạch. Bỏ chọn kế hoạch để xuất theo cách cũ. Cắt theo biên khung hình, không theo từng mili giây; ưu tiên MP4 H.264 tốc độ khung hình cố định, khung không xoay, kích thước chẵn, timeline bắt đầu từ 0 và tiếng AAC-LC hoặc không có audio. MKV không áp dụng làm sạch. Bản đầu chưa phân tích liên tiếp các khung và lời thoại dịch để xác định biên quảng cáo.

Không gian làm sạch có khung xem bên trái, bảng chỉnh sửa bên phải với ba tab **Hiệu ứng**, **Tài nguyên**, **Phụ đề**, và timeline chạy dưới cả hai. Trên cửa sổ hẹp, trình biên tập xếp dọc theo thứ tự khung xem, timeline, bảng chỉnh sửa. Timeline có thước và vạch phát chung cho các làn **Video nguồn**, **Phụ đề Việt**, **Vùng che / mờ**, **Logo / ảnh**, **Cắt bỏ**, **Đề xuất** và **Chỉnh khoảng**. Bấm một khối phụ đề để tua tới câu và mở tab sửa phụ đề. Bố cục và các làn hiệu ứng tham khảo [CapCap](https://github.com/notepower2k1/CapCap); các làn xếp tầng, thước và thao tác kéo mốc tham khảo [Concat](https://github.com/jub0t/concat). Không sao chép mã hay ảnh của hai dự án. Trình biên tập hỏi trước khi thao tác sẽ bỏ bản nháp, kể cả khoảng mới chưa thêm. Tải mẫu bản đồ giữ nguyên trang hiệu ứng đang xem; nếu thay ảnh logo làm mất chỉnh sửa chưa lưu của mục dùng ảnh đó, hộp xác nhận sẽ báo trước. Khi kéo vùng bám chữ, thao tác bắt đầu từ ô đang hiện và lưu vùng mới dưới dạng ô cố định.

![Bàn duyệt làm sạch trên clip tổng hợp](screenshots/06-lam-sach-video-mau.png)

#### Chèn nhiều ảnh riêng

1. Mở **Tài nguyên → Tải ảnh chèn riêng (PNG/JPEG)**. Có thể tải lần lượt nhiều ảnh và chọn lại ảnh đã tải. Mỗi bản dịch giữ tối đa 24 ảnh riêng (mỗi tệp tối đa 4 MiB, mỗi cạnh tối đa 2.048 pixel). Nếu cần dùng lại ảnh cũ, hãy chọn từ danh sách thay vì tải lại; hiện chưa có nút xóa ảnh đã tải.
2. Chọn ảnh, bấm **Tạo khoảng mới**, đặt mốc và **Vẽ vùng**. Trong **Hiệu ứng**, bấm **Chèn ảnh đã chọn** để lưu và duyệt ảnh cho khoảng đó. Có thể dùng cùng ảnh ở nhiều khoảng hoặc chồng nhiều ảnh. Chọn một khối trong làn **Logo / ảnh** để chỉnh mốc/vị trí rồi lưu thay đổi như với hiệu ứng hình khác.
3. **Xuất MP4** với kế hoạch làm sạch: ảnh giữ tỷ lệ trong vùng vẽ và không làm mờ nền; nếu chồng nhau, mục thêm sau nằm trên mục trước. Khung xem chỉ hiển thị mục đang chọn. Đưa mục ảnh về chờ duyệt sẽ gỡ ảnh khỏi khoảng nhưng vẫn giữ tệp trong thư viện. Khi nhập quyết định từ bản dịch cũ, chỉ sao chép những ảnh riêng còn được dùng bởi mục đã duyệt.

![Thư viện ảnh riêng và các khoảng ảnh chồng nhau trên clip tổng hợp](screenshots/08-chen-anh.png)

Đây là lớp ảnh phủ theo mốc video nguồn, chưa phải chèn ảnh thành cảnh hay ghép, đổi thứ tự nhiều clip. Xem [đối chiếu chức năng Concat](docs/concat-editor-parity.md) để biết phạm vi của bàn cũ.

</details>

### Lồng tiếng Việt bằng OmniVoice (tùy chọn)

1. Trong **Biên tập phụ đề**, chọn câu muốn nghe rồi mở **Xuất video → MP4**. Mặc định vẫn là **Chỉ Vietsub**. Chọn **Vietsub + lồng tiếng Việt** để bật **Giọng Việt** và **Tốc độ giọng (×)**. Chọn **Tự động**, một trong **33 mẫu**, hoặc **Tự thiết kế** để phối giới tính, năm mức tuổi, năm mức cao độ và kiểu nói thì thầm. Có thể để từng mục ở **Không chỉ định**. Các mẫu là tổ hợp thuộc tính để một model OmniVoice sinh giọng, không phải 33 người đã thu âm; chưa có tuỳ chọn giọng Bắc/Trung/Nam hoặc giọng tham chiếu. Tốc độ nói từ 0,70× đến 5× (mặc định 1×; có thể nhập `0,70` hoặc `0.70`), độc lập với **Tốc độ xem** và không đổi thời lượng phim. Ở mức rất nhanh lời có thể khó nghe; hãy nghe thử trước khi xuất.
2. Bấm **Nghe thử câu đang chọn** để tạo và phát câu đã lưu bằng cùng mẫu giọng và tốc độ dùng khi xuất. Có thể dừng thử. Nghe thử cần `ffplay` đi kèm FFmpeg trên PATH và thiết bị phát âm thanh; xuất video không cần `ffplay`. OmniVoice CPU cần nạp model mỗi lượt, nên có thể mất một lúc mới phát; mẫu thử chưa áp dụng bước căn thời lượng từng câu, và các lần sinh không nhất thiết cho WAV giống hệt nhau. Nút này không lưu WAV của lời phim; cache **Nghe mẫu giọng** trong hộp thoại Concat là tính năng riêng.
3. Khi xuất, app tạo thêm một track AAC tiếng Việt từ SRT đã lưu bằng OmniVoice cục bộ. Nếu một câu dài hơn mốc, app có thể phát sớm tối đa 0,10 giây, chỉ trong khoảng trống sau câu trước và không vượt điểm cắt video. Nếu cần, app tăng tốc riêng câu đó thêm tối đa 1,6× bằng FFmpeg, giữ cao độ và kiểm tra độ dài thực tế. Chỉ câu quá dài mới được phát sớm; không cắt lời, đổi mốc phụ đề hoặc lấn sang câu sau. Giảm tốc độ giọng từ 0,90× xuống 0,70× làm lời nói chậm hơn; nếu vẫn không vừa, hãy tăng tốc độ giọng, rút ngắn lời hoặc nới mốc mà không chồng câu. Câu bị cắt một phần hoặc chồng mốc vẫn cần sửa trước khi lồng tiếng; câu bị cắt trọn được bỏ qua. Không xuất file lồng tiếng dở.
4. Khi hoàn tất, chọn mở **video vừa xuất** ngay trong hộp thông báo. Track **Lồng tiếng Việt** (`vie`) là mặc định; các track gốc vẫn được giữ để chọn trong trình phát. Nếu trình phát ưu tiên ngôn ngữ khác hoặc nếu đang xem bản xuất cũ, chọn **Lồng tiếng Việt** trong menu âm thanh. Nút **Mở video** ở trang biên tập vẫn mở video nguồn. Track Việt chỉ có lời ở các khoảng phụ đề, không trộn với nhạc nền hay sao chép giọng diễn viên; không gửi dữ liệu ra ngoài.

Môi trường Windows đã cài dùng [OmniVoice 0.2.1](https://github.com/k2-fsa/OmniVoice) và PyTorch 2.8.0 CPU. Trên máy khác, cài theo hướng dẫn upstream vào môi trường Python riêng `%LOCALAPPDATA%\VietsubStudio\omnivoice-0.2.1-cpu` (không cài vào `.venv` của app), và tải đầy đủ [trọng số cùng tokenizer](https://huggingface.co/k2-fsa/OmniVoice/tree/3fc979d1cd72492cd679c5ac2611e0d7ac047ba1) vào `%LOCALAPPDATA%\VietsubStudio\omnivoice-model-3fc979d`. Không tải lại lúc xuất. Mã OmniVoice là Apache-2.0, trọng số là CC-BY-NC; không dùng trọng số cho mục đích thương mại nếu chưa có quyền phù hợp. Chỉ Vietsub không cần cài OmniVoice. Gemini và các AI cloud khác chỉ dùng cho văn bản, không dùng để lồng tiếng. Chưa có từ điển hot trend.

### Khi thiếu model Ollama

Nếu muốn tiếp tục mà chưa tải model Ollama, vào **04 Cài đặt nâng cao → Dùng NLLB không cần Ollama**. Nút này chọn rõ ràng NLLB cục bộ, tắt lựa chọn cloud và kiểm định Ollama, đổi gộp câu bằng AI sang Smart nếu cần. Kiểm tra thiết lập rồi bấm Bắt đầu; app không tự chuyển bộ dịch khi lỗi. NLLB vẫn cần thư viện và model riêng.

Nếu preset yêu cầu `qwen2.5:7b` nhưng Ollama chưa có model đó, ứng dụng mở **Cài đặt nâng cao → Model Ollama** và hiển thị danh sách đã cài. Chọn đúng model muốn dùng, lưu thiết lập rồi chạy lại. Nút **Kiểm tra model đã tải** cập nhật danh sách mà không đổi lựa chọn. Nếu muốn dùng model của preset, chạy `ollama pull qwen2.5:7b` trong Terminal rồi cập nhật danh sách. App không tự tải model hay tự đổi bộ dịch. Thay model tạo bản dịch riêng và giữ cache nhận diện nếu nguồn/cấu hình nhận diện không đổi.

### Khôi phục khi Ollama báo timed out

Nếu nhật ký báo Ollama timed out, không xóa cache hoặc đổi preset. Đóng Vietsub Studio, cập nhật mã nguồn, chạy `ollama ps` và nếu không còn phiên xử lý nào cần giữ, `ollama stop qwen2.5:7b` để giải phóng model đang chạy. Mở lại app, chọn Thư viện dự án → phim đang dở → Tiếp tục xử lý → Bắt đầu. Giữ nguyên nguồn, model, thiết bị, gộp câu, kiểm định và từ điển để dùng đúng cache.

Bản sửa giữ checkpoint hoàn chỉnh 16 cue của Ollama và mọi khóa cache cũ; gửi yêu cầu tối đa 4 cue trong pipeline, tự giảm xuống 2/1 khi timeout; giảm ngữ cảnh từ 12 xuống 6 cue mỗi phía và num_ctx 8192 xuống 4096 khi timeout. Mỗi yêu cầu hiện có giới hạn sinh token theo độ dài nguồn (160–2048 token với JSON), timeout I/O 180 giây cho batch và 120 giây cho một cue. Nếu một cue lỗi timeout/JSON, thử lại một lần với cùng model, prompt ngắn, không ép JSON, tối đa 512 token. Phản hồi bị cắt bởi giới hạn token, rỗng hoặc fallback còn chữ Hán bị từ chối. Không bảo đảm hết treo do server/driver. Nếu hai lần trả nội dung không hợp lệ ở một câu trong pipeline chính, phần mềm giữ câu gốc với nhãn [CHƯA DỊCH], lưu bản nháp và tiếp tục. Câu này không được dùng làm lịch sử bản dịch hay gửi kiểm định lại ngay; ba lỗi nội dung liên tiếp trong một lượt chạy sẽ dừng an toàn. Lỗi timeout kéo dài, kết nối hoặc server vẫn dừng, không đánh dấu hàng loạt. Sau khi xử lý hết, mở Biên tập phụ đề, bật Chỉ câu cần kiểm tra hoặc tìm [CHƯA DỊCH], thay bằng lời dịch đúng và Lưu SRT. Báo cáo translation_qc.json có danh sách deferred (số câu, thời gian, lời gốc). Xuất MP4/MKV bị chặn khi bản phụ đề sử dụng còn nhãn [CHƯA DỊCH]; không tự dịch lại các nhãn đã checkpoint khi chạy tiếp. Không tự điền lời giả. Prefix đã hoàn thành của batch được lưu bằng file .partial.json trong thư mục translation cache; chỉ xóa sau khi checkpoint đầy đủ được ghi. Không tự chuyển sang NLLB, không tự bịa bản dịch. Nếu vẫn lỗi, xem `ollama ps`, RAM/VRAM và `%LOCALAPPDATA%/Ollama/server.log`; xem câu lỗi trong `revisions/<id>/auto.zh.srt`; có thể chọn model nhỏ hơn (tạo revision dịch mới nhưng giữ cache nhận diện nếu các thiết lập nguồn không đổi). Không có cam kết tốc độ model thật.

### Pipeline OCR + Whisper (2.1 RC1)

1. Cập nhật mã nguồn và chạy `setup.bat` để bổ sung OCR CPU và OpenCV vào `.venv` nếu chưa có. Khởi chạy Ollama và kiểm tra model `qwen2.5:7b` đã tải.
2. Trang Tạo phụ đề: chọn video và preset **OCR + Whisper · Ollama**. Preset đặt OCR 3 mẫu/giây, fast, 4 luồng, thiết bị auto; smart grouping; kiểm định auto và encoder auto; preset không bật dải đen. SRT nguồn nhập tay bị bỏ chọn khi áp dụng preset để tránh bỏ qua nhận diện.
3. Cài đặt nâng cao → **OCR, hợp nhất nguồn & kiểm định**: bấm **Xem vùng OCR**, nhập các mốc giây khác nhau và xác nhận chữ nằm trong khung xanh. Vùng mặc định phù hợp phim chữ một dòng ở đáy; phim nhiều dòng hoặc vị trí khác cần chọn full và tăng chiều cao/chiều rộng, chỉnh khoảng cách đáy.
4. Chọn **SRT / ASS — kiểm tra trước**, bấm Bắt đầu / Tiếp tục xử lý. OCR quét hết phim; với hybrid, Whisper nhận diện toàn bộ âm thanh (hoặc dùng cache Whisper hợp lệ), OCR giữ lời thoại có chữ, Whisper bổ sung các cue không chồng OCR. Chồng một phần hoặc mâu thuẫn được ghi vào báo cáo, không tự cắt lời hoặc đoán chữ thiếu. Không có âm thanh thì dùng OCR.
5. Gộp câu `smart` dùng quy tắc ngữ pháp, dấu câu, khoảng nghỉ và giới hạn độ dài. `ai` gọi Ollama chọn nhóm ID, kiểm tra đủ ID, đúng thứ tự/timeline và tự fallback smart nếu model lỗi. `off` giữ cue ban đầu. Gộp câu vẫn có thể nhầm người nói vì không có diarization; hãy rà soát.
6. Kiểm định `auto` sửa các câu bị đánh dấu; `full` kiểm định toàn bộ câu bằng Ollama; `off` không tự sửa. Các cảnh báo còn lại xuất hiện ở trình biên tập và báo cáo. Không bảo đảm dịch đúng nghĩa hay mọi lỗi đều được phát hiện.
7. Biên tập phụ đề rồi xuất MP4. Nút **Dùng vùng OCR để che MP4** đề xuất dải đen từ đáy theo ROI (tối đa 40%); xem trước vùng che trước khi xuất. Đây không phải xóa chữ bằng AI. Trong **Cài đặt nâng cao → Kiểu phụ đề và xuất MP4 → Encoder**, `auto` thử mã hóa H.264 thật theo thứ tự NVIDIA NVENC → Intel Quick Sync → libx264 (CPU). Phép thử dùng mức chất lượng và định dạng pixel của encoder đã chọn; nút **Dừng** cũng dừng được phép thử. Có thể chọn `h264_qsv`, `h264_nvenc` hoặc `libx264` trực tiếp. Nếu phép thử thành công nhưng video thực tế không mã hóa được với GPU (ví dụ độ phân giải hoặc tài nguyên vượt khả năng), chọn `libx264` rồi xuất lại. Mức chất lượng 16–30 tương ứng CRF/CQ/ICQ tùy bộ mã hóa; cùng một số không bảo đảm cùng chất lượng hay dung lượng. MKV chỉ gắn phụ đề mềm, không mã hóa lại hình.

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
- Từ điển mẫu dành cho phim 转移体感: `names` dùng trong prompt Ollama; `replace_vi` là thay cụm từ kết quả cho cả hai bộ dịch. NLLB không đảm bảo giữ đúng mọi tên gốc. Chỉnh trong giao diện rồi dịch lại; bản dịch cũ vẫn được giữ. Không áp đặt từ điển phim này cho phim khác nếu không phù hợp.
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
video_edit_ui.py        Bàn dựng thử nghiệm với làn hình, FX, phụ đề và giọng Việt
video_edit_project.py   Dữ liệu timeline, chỉnh sửa, hoàn tác và lưu JSON
video_edit_preview.py   Giải mã và ghép khung hình cục bộ cho timeline
video_edit_audio.py     Trộn tiếng nhiều làn cho FFplay và MP4
video_edit_captions.py  Ánh xạ câu SRT và vẽ chữ trong khung xem và MP4
video_edit_voice.py     Tạo, kiểm tra và xếp giọng OmniVoice theo mốc riêng
video_edit_effects.py   Bộ lọc dùng chung giữa xem trước và xuất
video_edit_export.py    Cắt, ghép và xuất timeline ra MP4 bằng FFmpeg
test_repair_subtitles.py Kiểm thử sửa chọn lọc
ollama_recovery.py      Retry thích ứng và checkpoint dịch nhỏ
test_ollama_recovery.py Kiểm thử retry/khôi phục Ollama
ocr_runtime.py          Cấu hình OCR CPU/CUDA, xác minh provider
setup_ocr_gpu.bat       Cài môi trường GPU riêng và chạy probe
requirements-ocr-gpu.txt Thư viện OCR GPU tùy chọn
check_ocr_gpu.py        Probe detector và recognizer CUDA thật
test_pipeline.py        Kiểm thử hybrid, gộp câu, sửa bản dịch, GPU guard
requirements-ocr.txt    OCR CPU, ONNX Runtime và OpenCV (nạp từ requirements.txt)
test_ocr.py             Kiểm thử timeline OCR và lấy mẫu FFmpeg
check_audio_decode.py   Kiểm tra giải mã WAV thật, không tải mô hình
smoke_ai.py             Test AI thật với clip cục bộ do người dùng chọn
test_engine.py          Kiểm thử lõi và tích hợp FFmpeg
test_ui.py              Kiểm thử thao tác giao diện
setup.bat / run.bat     Cài đặt / khởi chạy
install_tools.bat       Cài công cụ Windows và gọi setup.bat
update_youtube.bat      Cập nhật yt-dlp
test.bat / test_ai.bat  Test ngoại tuyến / test AI thật
glossary.json           Từ điển mẫu
TEST_REPORT.md          Kết quả kiểm thử và giới hạn
```

Mặc định dự án lưu tại `~/VietsubStudio/output`. Mỗi video có thư mục riêng, `.cache/` chứa checkpoint, `run.json` lưu lần chạy dở, `project.json` trỏ bản dịch hoàn chỉnh, `revisions/<id>/` chứa SRT/ASS và video đã xuất. File `edited.vi.srt` không bị ghi đè khi đổi bộ dịch. Nhật ký và thiết lập lưu ở `%LOCALAPPDATA%/VietsubStudio` trên Windows. Không tự xóa cache hoặc video nguồn. Chỉ xóa dữ liệu dự án khi đã sao lưu những phụ đề cần giữ.

## 6. Kiểm thử và nguồn tham khảo

Xem `TEST_REPORT.md`. Trên Windows, chạy `test.bat` cho bộ hồi quy ngoại tuyến. Để kiểm tra riêng bàn dựng, chạy `.venv\Scripts\python.exe -m unittest -v test_video_edit_project test_video_edit_keyframes test_video_edit_ui test_video_edit_export test_video_edit_audio test_video_edit_voice`. Các bài phát tiếng tự động dùng SDL dummy và PCM tổng hợp thay cho model giọng, không kiểm tra loa thật. Trên Linux có thể dùng `xvfb-run -a python -m unittest -v test_ui test_video_edit_ui` cho các bài giao diện. Các bài kiểm tra ASR/dịch giả lập trong bộ ngoại tuyến không chấm độ chính xác mô hình.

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

| 2.1.0 RC1 — đang phát triển | Thêm bàn duyệt làm sạch, xuất MP4 áp dụng mục đã duyệt và tùy chọn thêm track Việt bằng OmniVoice CPU cục bộ. Dùng bộ mã hóa AAC two-loop cho track Việt để tránh lỗi treo đã tái hiện trên FFmpeg 9.1. | Xem cách sử dụng, định dạng được hỗ trợ và kết quả trên clip tổng hợp trong TEST_REPORT.md. |

| 2.1.0 RC1 — tải YouTube | Giữ yt-dlp, thử lại một lần khi nhận biết lỗi mạng tạm thời; cho chọn video cục bộ mà không đổi cấu hình phụ đề nếu tải thất bại. Lỗi đăng nhập hoặc hạn chế truy cập được báo riêng. | Kiểm thử ngoại tuyến; xem TEST_REPORT.md. |

| 2.1.0 RC1 — làm mờ theo mốc OCR | Vùng làm mờ chữ đổi vị trí và kích thước theo mẫu OCR; dải đen đáy chỉ bật khi chọn trong hộp xuất; bản lồng tiếng có lời nhắc chọn track Việt và mở đúng file vừa xuất. | Windows: kiểm tra pixel, Chrome và OmniVoice CPU thật trên clip tổng hợp; xem TEST_REPORT.md. |

| 2.1.0 RC1 — nền phụ đề và tùy chỉnh giọng | Nền mờ ôm sát chữ Việt trong trình biên tập và MP4; thêm tốc độ xem 0,5×–2×, mẫu giọng OmniVoice, chỉnh tốc độ nói và nghe thử câu đang chọn. Tự căn câu lồng tiếng quá dài trong giới hạn, không cắt lời. | Chi tiết và giới hạn kiểm thử trong TEST_REPORT.md. |

| 2.1.0 RC1 — bộ cài Windows | `install_tools.bat` cài công cụ còn thiếu qua WinGet và tự gọi `setup.bat`; cài sẵn OCR CPU và OpenCV để dò QR. Báo lỗi cài đặt thay vì thông báo thành công khi còn thiếu. | Xem kiểm tra trên Windows, QR thật và luồng OCR/NLLB trên clip tổng hợp trong TEST_REPORT.md. |

| 2.1.0 RC1 — thêm giọng và tốc độ 5× | 14 mẫu giọng OmniVoice cùng chế độ Tự động; tốc độ giọng và tốc độ xem lên đến 5×. Thêm credit ứng dụng, không chèn vào video. | Xem TEST_REPORT.md. |

| 2.1.0 RC1 — kiểm định bản dịch có đối chiếu | Ollama cục bộ sửa theo cụm, đối chiếu trích dẫn câu Trung, vị trí trong bản nháp và thuật ngữ; giữ nguyên timeline và bản dịch cũ. Không thêm Gemini. | Xem TEST_REPORT.md; kết quả kiểm tra cấu trúc không thay cho rà soát ngữ nghĩa. |

| 2.1.0 RC1 — căn mốc lồng tiếng | Hạ tốc độ giọng tối thiểu xuống 0,70×; tự dùng tối đa 0,10 giây trống trước câu quá dài, không vượt điểm cắt hoặc chồng lên câu khác. | Xem TEST_REPORT.md. |

| 2.1.0 RC1 — Tối ưu xuất MP4 và công cụ timeline | Thêm Intel Quick Sync vào encoder tự động, giới hạn số luồng bộ lọc và bỏ làm mờ tĩnh ngoài mốc; cắt trực tiếp từ thanh timeline. Bản lồng tiếng mặc định phát track Việt; nếu thiếu model Ollama, mở phần chọn model đã cài. | Đo FFmpeg trên clip tổng hợp Windows; xem TEST_REPORT.md. Không yêu cầu cài Rust. |
| 2.1.0 RC1 — Rà soát xuất và cắt | Dừng được phép thử GPU, dùng chung chất lượng/định dạng pixel khi thử và xuất; từ chối khoảng cắt trực tiếp không bỏ được khung nào hoặc xóa hết video. Dùng tùy chọn nạp graph cũ nếu FFmpeg không nhận tùy chọn mới. | Tùy chọn graph cũ được kiểm tra qua mô phỏng; xem TEST_REPORT.md. |
| 2.1.0 RC1 — Ảnh chèn riêng và thiết kế giọng | Thư viện ảnh PNG/JPEG riêng theo bản dịch, cho phép chèn nhiều ảnh độc lập theo mốc, chỉnh vị trí và xuất MP4. OmniVoice có 33 mẫu và chế độ tự thiết kế dùng chung cho nghe thử và xuất. | Xem TEST_REPORT.md và [đối chiếu Concat](docs/concat-editor-parity.md). |
| 2.1.0 RC1 — Bố cục trình chỉnh sửa video | Khung xem có công cụ vẽ/dời vùng, bảng ba tab và timeline nhiều làn dùng chung thước, vạch phát và khoảng chỉnh. Giữ quy trình duyệt và xuất cũ. | Xem TEST_REPORT.md. |
| 2.1.0 RC1 — Danh sách model từ hãng | Bỏ model cloud mặc định ghi cứng. Tải danh sách từ API OpenAI, Claude, Gemini và DeepSeek; mở danh mục chính thức cho Qwen quốc tế. Giữ nguyên ID đã lưu cho đến khi người dùng đổi; có thể dừng tải và bỏ kết quả đến muộn. | Xem TEST_REPORT.md; dùng API giả lập. |
| 2.1.0 RC1 — Cài đặt AI và BaoNghia EditVideo | Khóa API theo nhà cung cấp trong Windows Credential Manager; hiệu đính cloud theo xác nhận từng lượt. Timeline hiệu ứng kéo mốc, kéo vị trí, đặt ảnh từng đoạn hoặc cả phim. | Xem TEST_REPORT.md; provider dùng phản hồi giả lập. |

| 2.1.0 RC1 — Dịch cloud có xác nhận và nghe giọng trong editor | Dịch tiếng Trung sang tiếng Việt trong luồng tạo phụ đề bằng provider đã lưu; tạo và nghe giọng Việt từng câu trong trình duyệt; mở CapCap/Concat đã cài để nhập thủ công; thêm lựa chọn NLLB khi chưa dùng được Ollama. | Xem TEST_REPORT.md. Chưa gộp editor upstream vào Vietsub. |

| 2.1.0 RC1 — Concat thay trình biên tập video mặc định | Bỏ nút mở bàn BaoNghia và CapCap; tự chuẩn bị Concat 0.2.15 trên Windows x64, tạo dự án Concat có video và phụ đề Việt, mở lại dự án đã chỉnh mà không ghi đè. | Đã mở giao diện Concat thật và xuất MP4 thử ở tốc độ 2× bằng Concat; chưa gộp mã nguồn hai ứng dụng hay chuyển hiệu ứng và OmniVoice. Xem TEST_REPORT.md. |

| 2.1.0 RC1 — Giọng Việt trên timeline Concat | Tạo giọng cục bộ theo các câu đã chọn và đặt mỗi câu thành clip âm thanh có thể dời, lưu và xuất trong Concat. | Đã thử OmniVoice CPU và Concat thật trên clip tổng hợp; xem TEST_REPORT.md. Chưa phải bản hợp nhất mã nguồn hoặc bộ cài chung. |
| 2.1.0 RC1 — Lồng tiếng toàn bộ và nền phụ đề trong Concat | Lồng toàn bộ SRT hoặc các câu đã chọn; dùng lại WAV nghe mẫu giọng cục bộ; nhập phụ đề mới với nền bán trong suốt ôm từng dòng. | Giữ nguyên dự án Concat cũ. Bản vá hiện thêm thông tin mốc vào mã nguồn, chưa có trong chương trình cài sẵn. Xem TEST_REPORT.md. |
| 2.1.0 RC1 — Kiểm tra SRT trước khi lồng tiếng | Chặn tạo dự án từ SRT đã đổi hoặc phạm vi còn câu chưa dịch; chia lô nhập SRT lớn; đối chiếu mốc cuối khi trùng lời và mốc đầu; xử lý dừng lưu và dừng nghe mẫu. | Không ghi đè timeline đã chỉnh. Nếu chưa xác nhận được lệnh lưu, giữ WAV để tránh mất tiếng đã lưu. Xem TEST_REPORT.md. |
| 2.1.0 RC1 — BaoNghia EditVideo, phần 1 | Bàn dựng riêng với kho video, xem hình qua điểm nối, cắt đầu/cuối, tách, kéo đổi thứ tự, hoàn tác và lưu timeline cục bộ. | Ra mắt thử nghiệm song song với Concat. |
| 2.1.0 RC1 — Giao diện màu, hiệu ứng và xuất timeline | Bảng hiệu ứng theo clip, tông ấm/lạnh, đơn sắc, làm mờ; hiệu ứng đi theo clip khi tách và lưu. Xuất MP4 từ thứ tự và mốc cắt hiện tại, kèm tiếng gốc. | Chưa có nghe tiếng khi xem trước, chuyển cảnh, SRT/giọng Việt hoặc làm mờ theo vùng ở bàn dựng mới. Xem TEST_REPORT.md. |
| 2.1.0 RC1 — Cường độ hiệu ứng và vách ngăn bàn dựng | Kéo hoặc nhập cường độ 0–100% cho từng clip; dùng cùng giá trị khi xem trước và xuất. Kéo vách để đổi độ rộng hai bảng bên và chiều cao timeline. | Một hiệu ứng toàn khung cho mỗi clip, chưa có chồng hiệu ứng hay keyframe. Đọc được timeline cũ. Xem TEST_REPORT.md. |

| 2.1.0 RC1 — Phát tiếng gốc trong bàn dựng | Nghe luồng tiếng đầu tiên theo mốc cắt và thứ tự clip; tắt/bật tiếng mà không đổi hình hoặc MP4 xuất. | Khung xem cục bộ, chưa có trộn tiếng hay giọng Việt; xem TEST_REPORT.md. |
| 2.1.0 RC1 — Cắt clip bằng kéo mép | Kéo đầu/cuối clip, xem khung tại mốc cắt trước khi thả, tự dồn các clip sau và hoàn tác cả lượt kéo. | Đối chiếu trên cùng nguồn với Concat 0.2.15; chưa có làn độc lập ở mốc này. |
| 2.1.0 RC1 — Làn hiệu ứng theo đoạn | Thêm, dời, co giãn, xóa khối FX, nhập mốc và chỉnh cường độ; giữ hiệu ứng theo clip, xem trước và xuất MP4 theo cùng khoảng thời gian. Sửa chọn khối nhỏ, giữ đúng mốc khi thêm FX, khóa ô mốc khi chưa chọn khối và hủy đúng thao tác kéo khi hoàn tác. | Làn đơn không chồng khối, chưa có ramp/keyframe. Đọc lại dự án v1–3, lưu mới ở v4. Xem TEST_REPORT.md. |
| 2.1.0 RC1 — Khôi phục bộ mã nguồn và log Windows (vmnghia) | Bổ sung các mô-đun, bài thử, ảnh mẫu và hướng dẫn còn thiếu cho bàn dựng, Concat, làm sạch, lồng tiếng và cấu hình AI. `test.bat` dùng UTF-8; console cũ chỉ thay ký tự không mã hóa được bằng mã thoát, không bỏ dấu trên giao diện. | Kết quả kiểm thử theo từng mốc ở TEST_REPORT.md. Chưa xác minh tương đương CapCut. |
| 2.1.0 RC1 — Mô hình lớp phủ (vmnghia) | Thêm các làn độc lập V2–V8, dời, cắt, tách và hoàn tác; giữ timeline đơn ở v4, nhiều làn lưu v5. | Mốc nội bộ, chưa nối giao diện và bộ xuất. |
| 2.1.0 RC1 — Ghép nhiều làn (vmnghia) | Thêm video, ảnh và kéo giữa các làn; chỉnh vị trí, kích thước, độ hiện. Ghép ảnh trong khung xem và MP4. | Lúc này mới xuất tiếng V1. |
| 2.1.0 RC1 — Keyframe (vmnghia) | Đặt, sửa và xóa mốc cho tâm và độ hiện trong preview và MP4. | Chưa có đường cong tùy biến. |
| 2.1.0 RC1 — Trộn tiếng (vmnghia) | Nghe thử và xuất nhiều làn, chỉnh âm lượng và tắt riêng clip hoặc làn, hoàn tác và lưu trong timeline v6. | Giữ im tiếng lớp phủ của v5. |
| 2.1.0 RC1 — Sửa sau rà soát bàn dựng (vmnghia) | Sửa lấy hình, tiếng ngoài điểm cắt; giữ alpha MOV, thông số lớp và keyframe sau cắt. Đóng bộ giải mã khi bỏ lớp. | Chặn xuất và tạo giọng cho câu chưa dịch; chia phần khi phát và xuất nhiều đoạn. |
| 2.1.0 RC1 — Tua và xuất ảnh phủ (vmnghia) | Khung xem dùng lại ảnh đã co; FFmpeg chỉ co và lọc mỗi ảnh tĩnh một lần trên mỗi clip trước khi lặp khung. | Không gộp mốc, vị trí hoặc keyframe. Số đo clip tổng hợp trong TEST_REPORT.md. |
| 2.1.0 RC1 — Giọng Việt trên bàn dựng (vmnghia) | Tạo hoặc thay giọng OmniVoice từng câu hay cả làn; dời, trộn, tắt tiếng, nhận biết lời cũ và WAV lỗi. | Timeline v10. Sửa lỗi dừng luồng phát trên Windows và tránh cắt đuôi giọng ở khung cuối. |
| 2.1.0 RC1 — Phụ đề trên bàn dựng (vmnghia) | Nhập theo từng đoạn V1, thêm, sửa và dời câu; xem và in lên MP4 sau hiệu ứng. | Bản sao độc lập trong timeline v9, không sửa SRT. |
| 2.1.0 RC1 — Tốc độ (vmnghia) | Chạy đều hoặc tăng/giảm dần 25–400%, giữ mốc nguồn khi cắt và tách, đồng bộ khung xem và MP4. | Timeline v8, sửa lệnh nghe thử quá dài trên Windows. |
| 2.1.0 RC1 — Chuyển cảnh (vmnghia) | Hòa tan và quét trái giữa hai clip V1, chỉnh mili giây, trộn chéo tiếng khi xem và xuất. | Không dời FX và lớp phủ. |

[Thiết kế làm sạch video, từ điển hot trend và lồng tiếng](docs/superpowers/specs/2026-12-27-video-cleanup-trend-dubbing-design.md), [kế hoạch đợt 1](docs/superpowers/plans/2026-12-27-video-cleanup-phase-1.md) và [kế hoạch lồng tiếng tùy chọn](docs/superpowers/plans/2026-12-27-omnivoice-optional-dubbing.md) là tài liệu phát triển. Xem [TEST_REPORT.md](TEST_REPORT.md) để phân biệt bài kiểm thử dùng mô hình giả lập với phép xuất trên clip tổng hợp bằng OmniVoice thật.

## 9. Quy định cập nhật tài liệu

`README.md` là tài liệu giới thiệu, cài đặt, sử dụng và trạng thái hiện hành của ứng dụng. Mỗi lần cập nhật mã nguồn phải rà soát và cập nhật README trong cùng thay đổi: chức năng, thao tác giao diện, yêu cầu cài đặt, cấu hình, giới hạn, lịch sử phiên bản và trạng thái kiểm thử tương ứng. Với sửa lỗi nội bộ, ghi ngắn gọn nội dung sửa trong lịch sử thay đổi, không sửa các hướng dẫn không bị ảnh hưởng. Xem [AGENTS.md](AGENTS.md) để biết quy trình dành cho lập trình viên và agent. Kết quả kiểm thử chi tiết lưu tại [TEST_REPORT.md](TEST_REPORT.md); không ghi nhận tính năng hoặc bài kiểm thử chưa thực hiện là đã hoàn thành.

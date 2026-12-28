# Vietsub Studio cho Windows x64

Đây là bản phát triển chưa ký số. Chạy `VietsubStudio.exe` trong thư mục xuất bản hoặc cài từ `VietsubStudio-Setup-win-x64.exe`. Nếu Windows chặn, hãy dừng lại và kiểm tra nguồn cùng chữ ký. Giữ nguyên chính sách bảo vệ của máy.

Bộ cài hoạt động ngoại tuyến theo tài khoản Windows hiện tại. Đóng ứng dụng trước khi cài hoặc cập nhật. Mở từ Start sau khi cài. Gỡ qua Settings → Apps. Việc gỡ giữ nguyên dự án, khóa đã lưu bằng Windows DPAPI, mô hình và video. Xóa khóa trong ứng dụng trước khi gỡ nếu cần.

Ứng dụng có sẵn .NET Desktop Runtime. Các tác vụ video cần FFmpeg và FFprobe trên PATH. Nhận diện âm thanh cần bộ lọc whisper của FFmpeg hoặc whisper-cli và mô hình đa ngôn ngữ. Dịch qua Gemini, OpenAI hoặc OpenRouter cần mạng, khóa riêng, ngân sách và xác nhận của người dùng. Xem [hướng dẫn bản phát triển](https://github.com/tbao4151/translate_film/tree/feature/dotnet-subtitle-workflow).

## Đóng gói từ mã nguồn

Trên Windows x64 có .NET 10 SDK, chạy tại thư mục gốc. Có thể cần Internet để NuGet khôi phục các thư viện lần đầu.

```powershell
.\scripts\publish.ps1
.\scripts\publish.ps1 -Installer -Iscc 'C:\Program Files\Inno Setup 7\ISCC.exe'
```

Lệnh thứ hai tạo cả thư mục ứng dụng và bộ cài, cần [Inno Setup](https://jrsoftware.org/isdl.php). Chọn đúng đường dẫn ISCC.exe trên máy. Mỗi lần chạy tạo một thư mục mới trong `artifacts` theo thời gian UTC. Giữ nguyên toàn bộ nội dung thư mục `win-x64` khi dùng bản giải nén. Không phát hành thư mục trung gian `artifacts/build`. Làm mới bộ cài với bản vá .NET phù hợp khi triển khai.

## Thành phần bên thứ ba

- .NET Runtime và Windows Desktop Runtime của .NET Foundation cùng các bên đóng góp. Xem bản quyền MIT và thông báo từ các gói runtime tương ứng trong `licenses`.
- [Microsoft.Data.Sqlite.Core](https://www.nuget.org/packages/Microsoft.Data.Sqlite.Core) © Microsoft Corporation. All rights reserved. Áp dụng giấy phép MIT kèm trong `licenses/Microsoft.NETCore.App.Runtime.win-x64/LICENSE.TXT`.
- [SQLitePCLRaw](https://github.com/ericsink/SQLitePCL.raw) core, bundle_winsqlite3 và provider.winsqlite3. Copyright 2014–2024 SourceGear, LLC. Xem `licenses/Apache-2.0.txt`. Thư viện SQLite gốc do Windows cung cấp.
- Bộ cài tạo bằng [Inno Setup](https://jrsoftware.org/), © Jordan Russell và Martijn Laan. Xem [giấy phép](https://github.com/jrsoftware/issrc/blob/main/license.txt).
- Gói không chứa FFmpeg, FFprobe, whisper.cpp, mô hình AI hoặc phim. Kiểm tra giấy phép của bản công cụ và mô hình do bạn lựa chọn trước khi sử dụng hoặc phân phối.

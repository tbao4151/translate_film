# Đối chiếu chức năng dựng video: Concat và BaoNghia EditVideo

## Thử trực tiếp trên cùng một video cục bộ

| Thao tác | Concat 0.2.15 | BaoNghia EditVideo |
|---|---|---|
| Tua và tách clip | Tách ở vạch phát; clip hiện waveform, thư viện hiện thumbnail. | Tách ở vạch phát; clip hiện tên và thời lượng, chưa có thumbnail/waveform trên timeline. |
| Cắt bằng kéo mép | Kéo mép phải clip đầu để rút ngắn; lần thử này giữ nguyên vị trí clip sau nên để lại khoảng trống. | Đã thêm kéo hai mép và xem khung nguồn khi kéo. Khi thả, các clip sau tự dồn; chưa có chế độ giữ khoảng trống. |
| Hiệu ứng qua một đoạn | Kéo Old Film lên làn riêng và dời khối độc lập; đổi từ 100% xuống 40% làm đổi hình tại cùng mốc. Inspector có cường độ và ramp-in/out riêng. | Chọn preset và chỉnh cường độ cho cả clip; muốn giới hạn theo thời gian phải tách clip. Chưa có khối độc lập, ramp hoặc chồng hiệu ứng. |

Đây là kết quả thao tác trong hai bản nháp tách biệt, không phải kiểm kê toàn bộ Concat hoặc CapCut.

## Sau lần đối chiếu: làn FX trong BaoNghia

BaoNghia đã có làn FX riêng: thêm hiệu ứng tại vạch phát, kéo thân để dời, kéo mép để đổi độ dài, nhập mốc bằng số, chỉnh cường độ và xóa/hoàn tác. Khối bám vào thời gian bản dựng và có thể đi qua mốc nối clip. Khung xem và MP4 áp dụng sau hiệu ứng theo clip. Làn này chưa hỗ trợ khối chồng nhau, ramp hoặc keyframe.

REA xác định thư mục bản CapCut cài trên Windows là `10.1.0.4336` (bằng chứng tĩnh `ev_971b449b7122618143f442e0ded58a6535e3c13213bc940b97234b5e3cb30101`). Khi mở bằng `agent-desktop`, CapCut dừng ở hộp **Bật thông báo?**; UI Automation không hiện nút để thao tác. Chưa vào bàn dựng, chưa thử hiệu ứng CapCut, không đổi cài đặt hay nhập video. Làn FX mới là triển khai độc lập theo thao tác đã kiểm chứng ở Concat, không phải bản sao tính năng CapCut.

## Mốc nghiệm thu cho bàn dựng kiểu CapCut

Chỉ đánh dấu khớp sau khi thử cùng một thao tác trong CapCut Desktop và BaoNghia trên dự án tổng hợp cục bộ. So sánh thao tác, mốc sau sửa, khung xem và MP4; việc có nút cùng tên không đủ để kết luận. Chưa có tỷ lệ tương đương đã kiểm chứng.

1. **Timeline và xem trước:** thử cắt, tách, dời sát/để hở, kéo mép, hoàn tác và tua đến hai phía điểm nối; so mốc thực tế và nghe tiếng gốc qua điểm nối.
2. **Làm sạch và lớp phủ:** chèn ảnh/logo hoặc đặt vùng mờ trong một đoạn, chỉnh vị trí/kích thước trong khung xem; xác nhận hình ngoài vùng và ngoài đoạn không đổi vì hiệu ứng, kể cả sau khi lưu/mở lại.
3. **Phụ đề và giọng Việt:** hiển thị câu trên timeline, nghe và dời từng đoạn giọng, chỉnh âm lượng tương đối với tiếng gốc; kiểm tra phụ đề và tiếng Việt ở đầu, giữa và cuối MP4.
4. **Hiệu ứng và chuyển động:** thử chồng hiệu ứng, chỉnh cường độ, nội suy keyframe/ramp và chuyển cảnh; xác nhận các mốc đầu/giữa/cuối khớp giữa khung xem và bản xuất.

Ưu tiên ghép các công cụ Vietsub đã có vào bàn dựng: dùng vùng theo thời gian và bước render làm sạch cho che mờ/thay logo; giữ khác biệt giữa vùng làm sạch bám nguồn và ảnh phủ đặt theo mốc bản dựng. BaoNghia đã ánh xạ phụ đề theo từng lần video gốc xuất hiện trên V1. Tạo lại giọng theo ID câu đã có trên bàn dựng; vùng làm sạch vẫn dùng quy trình Vietsub riêng.

### Ca thử giọng Việt — 29/12/2026

- Mở BaoNghia trên Windows với video tổng hợp 8 s không có tiếng. Tạo riêng câu thứ hai bằng OmniVoice CPU, đặt giọng ở 2,250 s và 85%, giữ phụ đề ở 1,500–5,800 s, lưu rồi đọc lại. WAV dài 1,960 s. Đỉnh PCM của bản nghe thử và AAC giải mã lần lượt là 10.229 và 10.221 trong khoảng giọng, bằng 0 khi đo trước và sau đoạn đó. FFplay dùng thiết bị giả lập, chưa đánh giá phát âm hay độ trễ loa.
- Ca ngoại tuyến dùng PCM tổng hợp: kéo giọng không dời chữ; tạo lại sau khi sửa lời không nhân đôi, giữ mốc và âm lượng. Giọng sai lời không phát, xuất bị chặn cho đến khi sửa hoặc tắt. Đây là kết quả trong BaoNghia, **chưa xác nhận khớp CapCut**; cây UI Automation của CapCut vẫn chỉ có cửa sổ modal.

### Ca thử phụ đề — 29/12/2026

- Trong BaoNghia, giữ 0,50–1,50 s, tách ở 0,95 s rồi nối lại cùng nguồn 2 s chạy 2×. Câu 0,90–1,20 s thành **một** khối 0,40–0,70 s và một bản sao riêng 1,45–1,60 s; lớp phủ không tạo thêm câu. Với ramp 50→150% và hòa tan 400 ms, hai bên đổi lời ở 1,80 s. Sửa mốc hình sau nhập không dời câu.
- Câu đã sửa 500–1500 ms hiện trên Tk ở 500 và 1499 ms, không hiện ở 499 và 1500 ms. Ca xuất khác, sau FX đơn sắc, hai câu 501–700 và 1000–1450 ms hiện chính xác ở khung 16–20 và 30–43 trong 60 khung (đếm từ 0); còn tiếng. Không đổi SRT khi lưu/mở lại. Chưa đo thao tác tương ứng trong CapCut.

### Ca thử tốc độ và chuyển cảnh — 29/12/2026

Dùng video tổng hợp 2 s (đỏ rồi xanh lá, 440 Hz từ giây thứ hai). Trong BaoNghia, `200% → 200%` còn 1 s: đỏ và im ở 0,30 s, xanh và có tiếng ở 0,65 s. Với `50% → 150%` còn 2 s: mốc nguồn 0,75 s nằm ở 1,00 s trên timeline; màu và tiếng đổi giữa các điểm đo 1,05 và 1,45 s. Với clip đến chạy 50%, hòa tan 600 ms vẫn ở giữa sau 300 ms. Dùng lại các mốc này khi thử cùng nguồn ở CapCut, ghi cả khác biệt lúc tua, tách và xuất.

Lần mở CapCut Desktop này gặp cửa sổ mời mua Pro; Windows UI Automation chỉ trả về cửa sổ modal, không có nút biên tập khả dụng. Không mua, đăng nhập, nhập tệp hoặc thay đổi thiết lập. **Chưa xác nhận khớp CapCut** ở bất kỳ ca nào trên đây.

## Hướng tích hợp Concat + CapCap

| Nhóm | Giữ hoặc đưa vào | Trạng thái |
|---|---|---|
| Dựng hình, hiệu ứng, keyframe, tốc độ và xuất | Timeline, công cụ dựng và bộ render của [Concat v0.2.15](https://github.com/jub0t/concat/tree/v0.2.15), thay vì dựng lại trình chỉnh sửa trong trình duyệt. | Dùng chương trình chính thức được Vietsub chuẩn bị tự động; chưa build bản sửa mã nguồn. |
| Phụ đề và lồng tiếng | Chọn câu và tạo từng clip giọng như [CapCap V10](https://github.com/notepower2k1/CapCap/tree/a1be748357c54087c515ad36fef87cb9c1a29837); giữ worker OmniVoice cục bộ của Vietsub và dùng Concat để phát/trộn. | Đưa clip âm thanh vào timeline cho toàn bộ SRT hoặc phạm vi được chọn; lưu mẫu nghe thử cục bộ. Phụ đề nhập mới có nền ôm từng dòng. Chưa port bảng thao tác CapCap hoặc chức năng liên kết câu với bản thu để thay giọng tại chỗ. |
| Làm sạch video | Giữ kế hoạch Vietsub cho vùng chữ, logo, QR, đoạn cắt và ảnh phủ; chuyển quyết định đã duyệt sang các công cụ tương ứng của Concat khi có ánh xạ. | Chưa chuyển kế hoạch; vẫn xuất theo luồng Vietsub cũ. |

Điểm tích hợp native cho bước sau: `ui/dialogs/captions.slint` và `src/panes/captions.rs` trong crate `concat`, dùng ID caption thay cho số dòng, gọi worker theo dự án rồi đưa kết quả vào làn audio qua lệnh của document. Cần build Windows x64 với Rust 1.95.0 và `x86_64-pc-windows-msvc`, MSVC/SDK, FFmpeg dev shared, libclang và phụ thuộc theo [workflow upstream](https://github.com/jub0t/concat/blob/v0.2.15/.github/workflows/build-app.yml). Kiểm kê máy thử hiện chỉ có Rust GNU và FFmpeg CLI; chưa build. Trước khi đóng gói bản sửa phải rà điều kiện AGPL của Concat, Apache-2.0 của các tệp CapCap áp dụng, thông báo bên thứ ba và quyền dùng tài sản/thương hiệu; không suy điều kiện từ tên kho mã nguồn.

### Thông tin từng câu trong Concat

[Bản vá danh sách phụ đề](concat-caption-details.patch) nhắm đến Concat `v0.2.15` (`00d2365aeb0efbd77ac02a5229e46b8ea7546773`). Bản vá lấy mốc bắt đầu/kết thúc từ clip native và hiện số thứ tự trong danh sách hiện hành (không phải số câu cố định từ SRT). Có thể kiểm tra bằng `git apply --check <đường-dẫn-bản-vá>` trong checkout upstream. Đây mới là bản vá nguồn, chưa biên dịch; executable do Vietsub chuẩn bị không dùng bản vá. Tiếng Trung và QC hiện vẫn ở bảng Vietsub. Nếu chuyển vào Concat sau này, cần ánh xạ theo ID clip và chỉ đính kèm lời Trung ở mốc khớp duy nhất; sau khi sửa, tách hoặc gộp, không trình bày dữ liệu cũ như kết quả kiểm tra hiện tại.

## Kiểm kê bàn biên tập trình duyệt cũ

Đối chiếu tài liệu và khai báo công khai tại [Concat `81012e145`](https://github.com/jub0t/concat/tree/81012e14545df3854928043e831df9d190dc02ff), cùng [bản v0.2.15](https://github.com/jub0t/concat/releases/tag/v0.2.15). Đây là kiểm kê tĩnh, không khẳng định đã chạy mọi chức năng upstream. BaoNghia triển khai độc lập theo hành vi: không nhập mã, bộ cài, thương hiệu, nhạc, font, preset hoặc model của Concat. Xem [giấy phép tại revision tham chiếu](https://github.com/jub0t/concat/blob/81012e14545df3854928043e831df9d190dc02ff/LICENSING.md) (`AGPL-3.0-or-later` hoặc các điều khoản thay thế khi dùng mã Concat).

| Nhóm | BaoNghia hiện có | Chưa triển khai |
|---|---|---|
| Tài nguyên | Video nguồn, ảnh logo/mẫu, thư viện ảnh PNG/JPEG theo bản dịch, nhiều ảnh phủ độc lập | Bin video/ảnh/âm thanh, nhập lô/thư mục, thumbnail/waveform, proxy, relink media thiếu |
| Timeline | Nhiều làn duyệt, tua/zoom, kéo mốc hiệu ứng và vị trí ô; thanh công cụ cắt trực tiếp một khoảng mới khi xuất, không cần tạo đề xuất; tách/xóa/hoàn tác xóa **câu phụ đề** | Timeline dựng đa nguồn, ảnh thành cảnh, nhiều sequence, split/trim clip, snap/ripple/magnet, đổi thứ tự, copy/duplicate/merge, undo/redo cho thao tác dựng |
| Xem và xuất | Preview mục hiệu ứng đang chọn; xuất MP4 áp dụng các mục đã duyệt, SRT theo thời gian mới, MKV soft-sub theo luồng cũ | Preview bản dựng tổng hợp, lựa chọn canvas/kích thước/FPS/bitrate, codec bổ sung, HDR/alpha |
| Hình và chữ | Vùng che/mờ, vùng chữ theo mốc OCR, thay logo, ảnh phủ, phụ đề Việt | Crop/fit/fill, rotate/flip/opacity, title/shape/sticker, chỉnh màu/curve/LUT, chuyển cảnh, blend/key/mask, keyframe và speed ramp/freeze/reverse |
| Âm thanh | Giữ track nguồn, thêm track Việt bằng OmniVoice và xem/nghe câu nguồn | Track audio độc lập, waveform/meter, detach/reattach, thu voiceover, gain/fade/mixer, normalize/denoise/effects |
| Dựng thông minh | OCR/Whisper trích phụ đề, biên tập/dịch SRT, TTS cho cả track lồng tiếng | Phụ đề theo từ/Karaoke, cắt hình và tiếng từ transcript, phát hiện im lặng/filler, shorts/reframe, thao tác theo beat từ audio được phép, tách stem, xóa nền, ổn định/upscale, TTS thành clip và tùy chọn mẫu giọng được phép |
| Tương thích dự án | Kế hoạch làm sạch riêng cho mỗi bản dịch, nhập quyết định đã duyệt tương thích | Bản mẫu dự án có chỗ thay media, nhập chỉ đọc draft CapCut và báo chức năng không ánh xạ được |

Đối chiếu thêm: [lệnh dựng](https://github.com/jub0t/concat/blob/81012e14545df3854928043e831df9d190dc02ff/src/crates/concat-doc/src/commands/mod.rs), [phím tắt](https://github.com/jub0t/concat/blob/81012e14545df3854928043e831df9d190dc02ff/docs/KEYBOARD_SHORTCUTS.md), [hộp xuất](https://github.com/jub0t/concat/blob/81012e14545df3854928043e831df9d190dc02ff/src/crates/concat/ui/dialogs/export.slint). Không tính tài khoản, máy chủ công khai, kho nội dung, trình cập nhật và bản mobile vào parity công cụ dựng.

## Thiết kế bước tiếp theo: timeline dựng riêng

1. **Hợp đồng tài liệu dựng.** Dùng ID ổn định cho media/sequence/track/clip; lưu `source in/out` riêng với vị trí và thời lượng trên timeline dựng. Dùng timestamp hữu tỉ hoặc frame với FPS hữu tỉ; nếu hỗ trợ nguồn VFR, ánh xạ bằng PTS thay vì nhân mili giây với FPS. Lệnh chỉnh yêu cầu revision đúng, có undo/redo, ghi nguyên tử, không sửa trực tiếp video nguồn, SRT hay quyết định làm sạch.
2. **Ánh xạ theo clip.** Chỉ chuyển mục làm sạch đã duyệt từ nguồn. Với phụ đề, lấy phần giao của mỗi câu với phần clip còn lại rồi chuyển sang vị trí clip trên bản dựng; khi dùng lại một đoạn nguồn, tạo bản sao câu cho từng lần xuất hiện. Ảnh đứng không tự có lời thoại. Lồng tiếng đi theo câu nguồn; lồng lại từ phần lời đã duyệt khi cue bị cắt một phần, không âm thầm cắt tiếng hoặc lặp nguyên câu cho phần đã mất. Đảo chiều và đổi tốc độ cần quy tắc riêng trước khi bật.
3. **Ba phần có thể làm song song sau khi chốt schema:** media bin/kiểm tra tài nguyên; timeline/inspector; compiler FFmpeg cho preview và export. Preview và xuất dùng cùng snapshot. Trình duyệt chỉ nhận media theo ID trong phiên loopback, không nhận đường dẫn tệp tùy ý.
4. **Mốc nghiệm thu đầu:** hai clip tự tạo, ảnh phủ và audio tổng hợp; kiểm tra đúng khung hình, lớp phủ, âm thanh, phụ đề sau khi đổi thứ tự/cắt, undo/redo, mở lại, nguồn bị đổi, tranh chấp revision và hủy không để sản phẩm dở. Giữ cửa làm sạch, MP4/MKV và lồng tiếng hiện có, kể cả khi chưa mở chế độ dựng mới.

# Video Cleanup Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cho người dùng tự quét logo, chữ và đoạn nghi vấn, duyệt vùng/đoạn cần sửa, rồi xuất MP4 mới đồng bộ hình, tiếng và phụ đề.

**Architecture:** Lưu đề xuất và trạng thái duyệt riêng theo revision, luôn dùng mốc video gốc trong bàn biên tập. Một phép ánh xạ khoảng giữ điều khiển render và phụ đề; bộ quét chạy nền, chỉ tạo đề xuất. Tích hợp vào bàn biên tập loopback và hộp thoại xuất Tk hiện có, giữ đường xuất cũ khi không áp dụng kế hoạch.

**Tech Stack:** Python 3.11/3.12, Tk, trình duyệt Chrome/Edge, FFmpeg/ffprobe, NumPy, RapidOCR/OpenCV tùy chọn, `unittest`, Playwright trong CI.

**Spec:** [Thiết kế đã duyệt, mục Đợt 1](../specs/2026-12-27-video-cleanup-trend-dubbing-design.md). Từ điển hot trend, lồng tiếng và quét quảng cáo chuyên sâu dùng kế hoạch riêng; không chặn việc bàn giao đợt 1.

## Global Constraints

- “Bảo toàn video gốc, SRT Trung, SRT Việt tự động/đã sửa, cache nhận diện và các bản xuất cũ.” Không tự hiện logo hoặc cắt từ đề xuất chưa duyệt.
- “Mặc định không gửi khung hình, audio, lời thoại hay khóa ra ngoài. Không tự cài mô hình, chọn dịch vụ cloud hoặc dùng gói tính phí.” Dữ liệu nhập bởi người dùng chỉ ở đĩa/loopback.
- “Phạm vi bản đầu: mở từ dự án đã có SRT và video phát được trong bàn biên tập (ưu tiên MP4 H.264/AAC).” Không tự chuyển mã nguồn để preview.
- “Dùng **MP4 mã hóa lại** khi có cắt/che/thay logo”; MKV sao chép chỉ khi không áp dụng kế hoạch.
- “Giữ mốc số nguyên theo mili giây và vùng chuẩn hóa theo khung hiển thị”; không nhận NaN, giá trị bool thay cho số, khoảng rỗng, hộp vượt khung hoặc nguồn không khớp.
- “Mục tiêu không quá một khung nguồn hoặc 50 ms, lấy ngưỡng lớn hơn”; giữ audio theo thứ tự, AAC, ngôn ngữ và nhãn nếu có; từ chối thay vì xuất dở nếu không hỗ trợ an toàn.
- Không tự tăng phiên bản. Đọc README/TEST_REPORT trước khi sửa nguồn; cập nhật hướng dẫn/lịch sử và báo cáo cùng thay đổi. Không ghi đè thay đổi có sẵn của người dùng. Không commit/push khi chưa được yêu cầu; các điểm dừng cuối task là mốc xác minh độc lập.

## Review Focus

1. Kết quả quét đến sau khi người dùng chỉnh vùng và duyệt trong tab khác: không làm mất nội dung vừa duyệt (Task 1, `test_stale_tab_and_scan_merge_preserve_manual_item`).
2. Video dọc xoay bằng metadata hoặc kích thước hiển thị lệch vùng preview: một vùng phải trùng cả ở quét, preview và render, hoặc báo không hỗ trợ (Task 3, `test_rotated_source_is_rejected_before_output`; Task 4, `test_cleanup_letterbox_region`).
3. Nhiều luồng tiếng có offset hoặc tiếng kết thúc sớm: không đảo track, bỏ tiếng hay tạo lỗi nối im lặng ngoài dự kiến (Task 3, `test_audio_track_order_metadata_and_offset`).
4. Ảnh mang đuôi PNG nhưng hỏng hoặc nội dung quá lớn; đường dẫn dự án có dấu và khoảng trắng: từ chối ảnh không hợp lệ, nhận được ảnh hợp lệ mà không cho đọc tùy ý (Task 1, `test_asset_rejects_invalid_and_escaping_paths`; Task 4, `test_cleanup_assets_and_origin`).
5. File đích xuất hiện trong lúc render, hoặc SRT/kế hoạch bị đổi sau xác nhận: không ghi đè, báo cần xác nhận lại (Task 3, `test_publish_race_and_cancel_leave_existing_file`; Task 5, `test_cleanup_export_snapshot_changed`).

---

## File map

| File | Trách nhiệm |
|---|---|
| `video_cleanup_plan.py` | Mô hình mục duyệt, lưu nguyên tử, nhập revision, giới hạn và chuẩn hóa ảnh, gộp cắt/ánh xạ SRT. |
| `video_cleanup_scan.py` | Probe hình, lấy mẫu FFmpeg theo lô, bộ dò hữu hạn, kết quả và tiến độ. |
| `video_cleanup_render.py` | Preflight, filter/trim/ghép, kiểm chứng output, xuất MP4/SRT mới. |
| `video_cleanup_session.py` | Điều phối worker quét, ảnh bằng chứng và giao thức duyệt; không render trong HTTP. |
| `video_cleanup_review.js` | Bảng duyệt, xem bằng chứng và tương tác vùng; phục vụ như asset cố định. |
| `video_review.py`, `video_review.html`, `app.py` | Mở bàn duyệt và kết nối các chức năng hiện có; xuất với snapshot xác nhận. |
| `test_video_cleanup_{plan,scan,render}.py`, `test_video_review.py`, `test_video_review_browser.py`, `test_ui.py` | TDD đơn vị, FFmpeg tích hợp, HTTP, desktop và browser. |
| `test.bat`, `.github/workflows/video-review.yml`, `README.md`, `TEST_REPORT.md`, `screenshots/06-lam-sach-video-mau.png` | Chạy bộ kiểm thử và tài liệu/ảnh từ clip tổng hợp. |

### Task 1: Kế hoạch duyệt bền vững và ánh xạ thời gian

**Files:** Tạo `video_cleanup_plan.py`, `test_video_cleanup_plan.py`.

**Interfaces:**
- `Rect(x: float, y: float, w: float, h: float)`; `Item(id: str, kind: str, start_ms: int, end_ms: int, reason: str, evidence_ms: int, rect: Rect | None, status: str = 'pending', action: str | None = None)`; `kind` là `logo/text/ad/map/content`, `status` là `pending/approved/skipped`, `action` là `blur/cover/cut/logo/overlay` (chỉ có khi `approved`). `logo` làm mờ nền trước khi đặt ảnh; `overlay` đặt ảnh mà không làm mờ nền, tại vị trí và mốc do người dùng chọn.
- `Plan(source_id: tuple[str, int, int], duration_ms: int, revision: int, items: tuple[Item, ...], logo: str | None, map_sample: str | None)`; ID ảnh là nội bộ, không phải đường dẫn từ browser. `PlanStore(root: Path, video: Path, duration_ms: int, lock: Callable)`; `.load() -> Plan`, `.update(expected: int, change: Callable[[Plan], Plan]) -> Plan`, `.merge_pending(items: Iterable[Item]) -> Plan`, `.import_approved(previous: PlanStore, expected: int) -> Plan`, `.save_asset(kind: str, data: bytes, expected: int) -> Plan`, `.asset(asset_id: str) -> Path`.
- `approved_cuts(plan: Plan) -> tuple[tuple[int, int], ...]`; `kept_ranges(duration_ms: int, cuts: Sequence[tuple[int, int]]) -> tuple[tuple[int, int, int], ...]`; mỗi tuple giữ `(start_ms, end_ms, output_start_ms)`. `remap_cues(cues: Sequence[engine.Cue], kept: Sequence[tuple[int, int, int]]) -> tuple[list[engine.Cue], list[int]]`; danh sách sau là số câu gốc (từ 1) bị cắt một phần.

- [ ] **Viết test đỏ** trong `test_video_cleanup_plan.py`:

  ```python
  # Các test dùng TemporaryDirectory và project_lock thật.
  # test_half_open_overlapping_cuts_and_cues; duration=10_000
  self.assertEqual(approved_cuts(plan), ((1000, 4000), (7000, 8000)))  # chồng + tiếp giáp; bỏ pending
  self.assertEqual(kept_ranges(10000, approved_cuts(plan)), ((0, 1000, 0), (4000, 7000, 1000), (8000, 10000, 4000)))
  self.assertEqual([(c.start, c.end) for c in mapped], [(0.5, 1.5), (3.5, 4.5)])  # cue .5–4.5, 6.5–8.5, cue 1.2–2 bị bỏ
  self.assertEqual(partial, [1, 2])
  # test_stale_tab_and_scan_merge_preserve_manual_item
  with self.assertRaises(RuntimeError): store.update(old_revision, stale_edit)
  self.assertIn(approved_edited_item, store.merge_pending([overlapping_candidate]).items)
  # test_asset_rejects_invalid_and_escaping_paths
  with self.assertRaises(ValueError): store.asset('../outside.png')
  with self.assertRaises(ValueError): store.save_asset('logo', b'not-a-png', current)
  with self.assertRaises(ValueError): store.save_asset('logo', b'x' * (4 * 1024 * 1024 + 1), current)
  self.assertTrue(unicode_project_store.asset(valid_image_id).is_file())
  # test_import_checks_source_and_copies_assets
  self.assertEqual(imported.items, prior_approved_items)
  self.assertTrue(new_store.asset(imported.logo).is_file())
  with self.assertRaises(ValueError): other_source_store.import_approved(store, 0)
  ```

- [ ] **Chạy đỏ:** `python -m unittest -v test_video_cleanup_plan`; phải thất bại do module/interface chưa có.
- [ ] **Cài mô hình và store.** Dùng schema v1 `video-cleanup.json`, `engine.file_id`, `engine.atomic_text`/`save_json`, lock revision dùng chung gốc dự án. Không coi JSON lỗi hoặc nguồn đổi là kế hoạch rỗng. Khóa đọc-sửa-ghi và kiểm revision; UUID mục thủ công, khóa ID ổn định cho đề xuất. Chỉ bỏ đề xuất trùng cùng loại nếu giao đều cao theo vùng và mốc, không sửa trạng thái, bằng chứng hoặc vùng mục cũ. Nhập kế hoạch phải khớp nguồn, chép ảnh chuẩn hóa vào revision mới; không thay kế hoạch đã có mà chưa xác nhận. Đọc snapshot cả hai revision trong một lock gốc (không gọi lại API tự khóa khi lock đang giữ). Ảnh PNG/JPEG giới hạn 4 MiB, cạnh tối đa 2048; kiểm giới hạn kích thước khai báo trước khi decode và kiểm lại đầu ra. Decode FFmpeg giới hạn timeout và chỉ một ảnh, xuất PNG giữ alpha, không tin đuôi/tên file. Đọc ảnh chỉ từ ID đã lưu, kiểm `resolve()` nằm trong thư mục asset. Logo/mẫu cần hai ID độc lập; đổi logo đã dùng thì phải duyệt lại các mục thay logo trước khi xuất. Gộp khoảng nửa mở; nếu cue có hai phần giữ ngăn bởi khoảng cắt, chúng liền nhau trên timeline mới nên trả một cue và một cảnh báo. Không cho duyệt kế hoạch cắt hết video.
- [ ] **Chạy xanh:** `python -m unittest -v test_video_cleanup_plan`; mọi bài đạt, kiểm `git diff --check`.

### Task 2: Quét thưa có bằng chứng và dừng được

**Files:** Tạo `video_cleanup_scan.py`, `test_video_cleanup_scan.py`. Dùng `ocr_subtitles.py:35` làm đối chiếu kiểu kết quả RapidOCR, không đổi pipeline OCR dịch hiện tại.

**Interfaces:** `ScanOptions(start_ms: int, end_ms: int, step_ms: int = 1000)`; `Frame(at_ms: int, rgb: numpy.ndarray)`; `TextBox(rect: Rect, text: str, score: float)`; `ScanCapabilities(ocr: bool, qr: bool, map_sample: bool)`; `check_cleanup_geometry(video: Path) -> None`; `capabilities(map_sample: Path | None) -> ScanCapabilities`; `scan(video: Path, options: ScanOptions, *, map_sample: Path | None, job: engine.Job, on_batch: Callable[[tuple[Item, ...]], None]) -> None`. `classify(frames: Iterable[Frame], *, step_ms: int, end_ms: int, text_boxes: Callable[[Frame], Sequence[TextBox]] | None, qr_boxes: Callable[[Frame], Sequence[Rect]] | None, reference: numpy.ndarray | None) -> Iterator[Item]` để test độc lập decoder.

- [ ] **Viết test đỏ** bằng 12 ảnh tổng hợp có timestamp `0…11000` và một clip FFmpeg:

  ```python
  # test_sparse_proposals_need_evidence_and_stay_pending
  self.assertEqual({i.kind for i in found}, {'logo', 'text', 'ad', 'map'})
  self.assertTrue(all(i.status == 'pending' and i.start_ms <= i.evidence_ms < i.end_ms for i in found))
  self.assertFalse(any(i.kind == 'ad' and i.start_ms <= 1000 < i.end_ms for i in found))  # chỉ tên thương hiệu
  # test_missing_optional_detectors_and_no_map_reference
  self.assertEqual(capabilities(None), ScanCapabilities(False, False, False))  # adapter chưa có
  self.assertFalse(any(i.kind in {'text', 'ad', 'map'} for i in without_detectors))
  # test_real_frames_and_cancel_preserve_committed_batch
  self.assertTrue(batches[0]); self.assertTrue(all(i.evidence_ms < 60000 for i in batches[0]))
  with self.assertRaises(engine.Cancelled): scan_again_with_stop_set()
  ```

- [ ] **Chạy đỏ:** `python -m unittest -v test_video_cleanup_scan`; phải thất bại do chưa có scanner.
- [ ] **Cài decoder và detector.** Dùng FFmpeg lấy mẫu theo PTS trình chiếu, mốc là timestamp khung thực đã giải mã (không lấy chỉ số ảnh chia FPS), cạnh dài không quá 640, đọc streaming theo lô 60 giây; chỉ giữ dữ liệu trạng thái vùng chứ không giữ cả lô ảnh. Dùng pipe nhị phân riêng với stderr/log được drain, `job.check()` cả lúc chờ ảnh, dọn/kill child khi hủy. `check_cleanup_geometry` từ chối rotation metadata khác 0 hoặc SAR khác 1 ở bản đầu, chấp nhận dọc vuông pixel. Logo dùng ô có chi tiết biên ổn định trên ít nhất ba mẫu liên tiếp và nền lân cận biến đổi, để cảnh quay tĩnh không tự thành logo. Quét cả khung, ưu tiên góc/viền khi xếp hạng; thêm fixture logo giữa khung để xác minh không giới hạn theo vị trí. Giữ tọa độ hộp từ adapter RapidOCR CPU, min score 0,75; chữ rộng và thấp ở đáy hoặc vị trí ổn định từ ít nhất hai mẫu, không lọc theo ngôn ngữ. Quảng cáo: QR hoặc tín hiệu OCR (quét mã/mua ngay, lời kêu gọi đặt hàng kèm thông tin liên hệ; tập nhỏ tiếng Trung/Việt), cần tồn tại qua ít nhất hai mẫu liền nhau; nhãn “nghi quảng cáo”, không báo từ tên thương hiệu đứng riêng. Dùng `cv2.QRCodeDetector` nếu sẵn có, không tự cài; ghi rõ khả năng thiếu. Mẫu bản đồ là ảnh **toàn khung** người dùng chụp, so gần trùng sau resize chuẩn về cùng tỉ lệ; từ chối tỉ lệ chênh quá 5%, không tự suy ra hộp bản đồ; dùng hộp toàn khung mặc định và cho vẽ lại. Không dùng logo mới làm mẫu. Hợp nhất bằng vùng/tín hiệu và tối đa một bước lấy mẫu có bằng chứng; chia lô không xóa kết quả, khi dừng flush đề xuất đã đủ bằng chứng. `on_batch` không ghi trạng thái approved.
- [ ] **Chạy xanh:** `python -m unittest -v test_video_cleanup_plan test_video_cleanup_scan`; mọi bài đạt, không cần model thật cho CI. Nếu RapidOCR có sẵn, chạy thử ảnh tổng hợp và báo riêng.

### Task 3: Export an toàn, nhịp hình và tiếng đồng nhất

**Files:** Tạo `video_cleanup_render.py`, `test_video_cleanup_render.py`; tham chiếu `engine.py:473-554` (ASS, encoder, tiến độ và file tạm). Không thay đường xuất cũ ở task này.

**Interfaces:** `ExportRequest(revision: int, source_id: tuple[str, int, int], subtitle_digest: str, kept: tuple[tuple[int, int, int], ...], cut_ms: int, partial_cues: tuple[int, ...], remaining_cues: int, has_visual_edits: bool)`; `prepare_export(video: Path, srt: Path, store: PlanStore) -> ExportRequest`; `render_cleanup(video: Path, srt: Path, dest: Path, settings: engine.Settings, job: engine.Job, *, store: PlanStore, expected: ExportRequest, srt_dest: Path | None = None) -> Path`. Dùng `.asset()` của Task 1 và `check_cleanup_geometry()` của Task 2.

- [ ] **Viết test đỏ** bằng FFmpeg thật, clip dọc 4 giây 24 fps có vạch tương phản, màu đổi và mỗi track có tần số riêng. Với test `test_overlap_blur_logo_cut_and_subtitles`, duyệt cắt `[1000,2000)` và `[1500,2500)`, mờ `[0,800)`, logo `[2800,3400)`, có một vùng khác đang chờ duyệt; SRT có cue `[500,3000)` và cue `[1200,1400)` nằm trọn trong phần cắt:

  ```python
  # test_overlap_blur_logo_cut_and_subtitles
  self.assertLessEqual(abs(probe_duration(dest) - 2.5), 0.05)
  self.assertTrue(region_is_blurred(0.4)); self.assertTrue(logo_is_visible(1.7))
  self.assertFalse(logo_is_visible(0.4)); self.assertTrue(unapproved_region_is_unchanged())
  self.assertEqual(read_srt_times(sidecar), [(0.5, 1.5)])
  self.assertEqual(source_bytes_after, source_bytes_before)
  # test_audio_track_order_metadata_and_offset; thêm track bắt đầu muộn, kết thúc sớm
  self.assertEqual(probed_languages, ['zho', 'vie'])
  self.assertLessEqual(max(measured_offsets_at_joins_and_end), max(1 / 24, 0.05))
  # test_rotated_source_is_rejected_before_output
  with self.assertRaisesRegex(ValueError, 'xoay'): prepare_export(rotated, srt, rotated_store)
  # test_publish_race_and_cancel_leave_existing_file
  self.assertEqual(existing_dest.read_bytes(), b'external'); self.assertFalse(partials)
  # test_cut_all_blocked_but_no_remaining_cues_allowed; also cover silent input and MKV rejection
  self.assertEqual(no_cues_request.remaining_cues, 0); self.assertTrue(silent_mp4.is_file())
  ```

- [ ] **Chạy đỏ:** `python -m unittest -v test_video_cleanup_render`; thất bại do chưa có renderer.
- [ ] **Cài `prepare_export` và `render_cleanup`.** Kiểm snapshot nguồn + SHA-256 SRT + revision/asset của kế hoạch trước và ngay trước publish; bảo đảm export không lấy trạng thái quét mới ngoài snapshot. Chốt biên cắt theo khung trình chiếu thực (điểm biên tiến đến khung tiếp theo; hợp nhất lại), rồi dùng cùng `kept` cho audio, phụ đề và cảnh báo. Kiểm tra stream start, PTS, thời lượng và thứ tự track qua ffprobe; bù phần trống đầu/cuối của track ngắn bằng im lặng đúng vị trí, không xóa offset tương đối. Từ chối timestamp không đáng tin hoặc VFR/codec nếu không giữ được biên an toàn, kèm lý do. Dùng timeline gốc cho `enable` của che/mờ/logo, trước trim hoặc ánh xạ rõ từ khoảng giữ; với `logo` đặt ảnh sau khi mờ nền theo tỷ lệ chứa trong hộp; với `overlay` dùng đúng cách đặt ảnh nhưng không mờ nền. Dùng filter script trong thư mục tạm với chỉ tên nội bộ và số đã kiểm tra; xử lý theo khoảng giữ, `trim/atrim`, đặt PTS theo mốc chung, ghép và gắn ASS cuối trên timeline mới. Trước khi ghép, áp dụng dải đen cũ trên hình nếu `settings.cover_bottom` khác 0; không làm mờ chữ Việt đã gắn. Giữ mọi track AAC và nhãn/ngôn ngữ; kiểm output track count, duration và timestamp tại điểm nối/cuối trước publish, chặn nếu vượt sai số. Nếu cue bị cắt trọn thì không còn trong bản xuất; chỉ bỏ qua kiểm `[CHƯA DỊCH]` cho cue đã bị loại, giữ chặn trên phần còn lại. Không có cue thì tắt ASS và không ghi SRT rỗng. Temp trên cùng volume và publish không ghi đè bằng `os.link` (Windows NTFS/Linux); nếu filesystem không hỗ trợ publish an toàn thì báo và hướng dẫn chọn thư mục khác. Nếu SRT tùy chọn đã publish mà MP4 không publish được, chỉ dọn SRT sidecar do job vừa tạo khi còn cùng file; không xóa file của tiến trình khác. Hủy/dọn temp theo `engine.Job`.
- [ ] **Chạy xanh:** `python -m unittest -v test_video_cleanup_plan test_video_cleanup_render test_engine`; mọi bài đạt. Các bài logo/mask kiểm vùng buffer có dung sai mã hóa, không so từng byte MP4.

### Task 4: Bàn quét/duyệt và giao thức loopback

**Files:** Tạo `video_cleanup_session.py`, `video_cleanup_review.js`; sửa `video_review.py:13-157`, `video_review.html`, `app.py:449-506`, `test_video_review.py`, `test_video_review_browser.py`, `test_ui.py:186`.

**Interfaces:** `CleanupSession(store: PlanStore, video: Path, previous: Mapping[str, PlanStore] | None = None)`; `.state(page: int = 0) -> dict`, `.command(body: dict) -> dict`, `.upload(kind: str, data: bytes, expected: int) -> dict`, `.image(asset_id: str) -> bytes`, `.evidence(at_ms: int) -> bytes`, `.close() -> None`. `VideoReview(..., cleanup: CleanupSession | None = None)` thêm keyword cuối; schema phản hồi chứa `revision`, `items` (50/trang), `total`, `scan` (`running`, `progress`, `warnings`), `logo`, `map_sample`, `summary`. `command` dùng `op` là `scan_start/scan_stop/add/edit/approve/skip/reopen/import`; mutation bắt buộc `revision`; `approve` nhận `ids` duy nhất và `action`.

- [ ] **Viết test đỏ** HTTP và browser:

  ```python
  # test_cleanup_assets_and_origin: cùng Host/token nhưng thiếu Origin không được POST
  self.assertEqual(post_without_origin.status, 403)
  self.assertEqual(unknown_assets_route.status, 404)
  self.assertEqual(too_large_upload.status, 413)
  # test_cleanup_approval_is_explicit_and_persists
  self.assertEqual(actions_after_preview, [])
  self.assertEqual(approved_ids_after_reload, [chosen_id]); self.assertIn(other_id, pending_ids)
  # test_cleanup_letterbox_region: video dọc căn giữa, lề không tính vào tọa độ
  self.assertEqual(relative_drag, {'x': .1, 'y': .2, 'w': .5, 'h': .4})
  # test_cleanup_batch_overlap_and_cancel_browser
  self.assertEqual(cut_ms_in_confirmation, 3000); self.assertEqual(approved_after_cancel, 0)
  self.assertEqual(approved_after_accept, 2); self.assertEqual(pending_after_accept, 1)
  ```

- [ ] **Chạy đỏ:** `python -m unittest -v test_video_review test_video_review_browser`; bài mới phải thất bại vì route/control chưa có. Nếu browser không chạy được, xác minh đỏ ở HTTP và ghi browser là chưa kiểm cho đến khi có đầu ra thật.
- [ ] **Cài session và routes.** `GET cleanup/state?page=…`, `GET cleanup/evidence?ms=…` chỉ ở mốc mục hiện có hoặc một mẫu trước/sau, `GET cleanup/asset/<id>` chỉ phục vụ PNG đã quản lý, `GET cleanup.js` là file cố định. `POST cleanup/command` giữ JSON tối đa 65536; `POST cleanup/upload/<logo|map_sample>` nhận byte ảnh, Content-Length ≤4 MiB, revision qua header, cùng Origin/token/Host, không nhận URL hoặc path do browser cung cấp. CSP thêm `img-src 'self'` và script nguồn `self` cho JS mới, giữ các rào chắn khác. Worker scan độc lập, đọc tiến độ không chặn stream, mỗi batch merge dưới lock, đóng phiên hủy và join có giới hạn; xử lý lỗi có thể hành động, không log token/đường dẫn nhạy cảm. Snapshot state flush/nguyên tử không xung đột sửa phụ đề.
- [ ] **Gắn giao diện và Tk.** Thêm bảng **Làm sạch video** trong phiên review có dự án; quét toàn phim hoặc khoảng chọn, dừng, phân trang, xem bằng chứng/tua trước-sau và vẽ hộp theo khung video thực (không tính viền đen do CSS). Cho nhập mốc đầu/cuối, thêm thủ công, bỏ qua và đưa về chờ duyệt. Đặt hai nút **Tự làm mờ**, **Tự cắt bỏ**; thêm **Thay bằng logo của tôi** (mờ nền rồi đặt ảnh), **Chèn ảnh của tôi** (đặt ảnh mà không mờ nền) và che kín. Nếu chưa có ảnh/khung, vô hiệu hành động cần nó. Cảnh báo quảng cáo cho che riêng hoặc cắt; loại nội dung cần che cho phép thêm vùng thủ công không gắn nhãn pháp lý hoặc kết luận sai sự thật. Tóm tắt số mục và tổng thời lượng hợp nhất, yêu cầu xác nhận; hủy không làm gì. Khung preview mô phỏng, dùng ảnh đã xử lý để preview logo/mờ tại mốc nếu trình duyệt không thể hiện đúng. Import từ danh sách revision cùng dự án do desktop/server cấp, không nhận đường dẫn do browser nhập. Nếu browser báo codec lỗi, vẫn cho sửa văn bản theo luồng cũ; không hiển thị như đã quét/duyệt trên media phát lỗi. Không đổi CSS/layout của biên tập phụ đề khi phần làm sạch đóng.
- [ ] **Chạy xanh:** `python -m unittest -v test_video_review test_ui test_video_review_browser`; mọi bài đạt trên môi trường hỗ trợ Tk/Chrome, không có page error hoặc luồng scan còn sống sau kết thúc. Ưu tiên xác minh thật trên Windows; Linux dùng `xvfb-run` cho Tk.

### Task 5: Xuất từ desktop và xác minh phát hành nội bộ

**Files:** sửa `app.py:804-857`, `test_ui.py`, `test.bat:4`, `.github/workflows/video-review.yml:39-48`, `README.md:53-60,115-129,275-314`, thêm `screenshots/06-lam-sach-video-mau.png` từ clip tổng hợp và bổ sung mục mới ở `TEST_REPORT.md` (không ghi đè chỉnh sửa hiện có).

**Interfaces:** Consumes `PlanStore.load()`, `prepare_export(...)`, `render_cleanup(..., store=..., expected=..., srt_dest=...)`; `engine.render(...)` vẫn được gọi cho trường hợp người dùng chọn không áp dụng kế hoạch. Dùng lại `App.launch` cho tác vụ xuất; không xuất video từ request HTTP.

- [ ] **Viết test đỏ** Tk, mock điểm gọi cuối nhưng dùng store/SRT thật:

  ```python
  # test_cleanup_export_snapshot_changed
  self.assertFalse(renderer_called); self.assertIn('xác nhận lại', shown_error)
  # test_cleanup_export_mode_and_cover_choice
  self.assertFalse(mkv_render_called_when_cleanup_selected)
  self.assertEqual(cleanup_settings.cover_bottom, 0)  # khi có vùng che và chưa bật dải đen
  self.assertEqual(explicit_legacy_settings.cover_bottom, 16)
  # test_cleanup_export_reports_partial_and_empty_cues
  self.assertEqual(confirmation_partial_cue_numbers, [1, 4]); self.assertIn('không gắn phụ đề', empty_cues_message)
  ```

- [ ] **Chạy đỏ:** `python -m unittest -v test_ui`; các test mới thất bại ở luồng chưa có lựa chọn áp dụng.
- [ ] **Gắn điều khiển xuất.** Khi có mục duyệt, mặc định chọn áp dụng, ghi rõ cho phép bỏ chọn để dùng luồng cũ. Hộp thoại tính cảnh báo từ snapshot (số đoạn, tổng thời lượng, câu bị cắt một phần hoặc không còn câu). Nếu chọn MKV và áp dụng, yêu cầu chuyển MP4. Dải đen tắt riêng cho lần xuất có vùng che trừ khi bật, không tự đổi preset cũ. Chuyển kiểm tra `[CHƯA DỊCH]` đầu hộp thoại sang đường xuất tương ứng: luồng cũ vẫn chặn mọi cue có nhãn, luồng cleanup gọi `prepare_export` và chỉ chặn cue còn lại. Khi xác nhận người dùng mới chọn đường dẫn và xuất; renderer đối chiếu snapshot lần cuối. Dialog preview ghi rõ chế độ nào đang xem và cho mở bàn biên tập với hiệu ứng nếu cần, không dùng preview dải đen để ám chỉ đã xem trước cắt/che vùng.
- [ ] **Đưa vào runner và tài liệu.** Thêm `test_video_cleanup_plan test_video_cleanup_scan test_video_cleanup_render` vào `test.bat` và CI offline Windows/Linux; CI vẫn chỉ cần NumPy và Playwright, không tải model. Cập nhật README quy trình, giới hạn mã hóa/rotation, mô tả bản đồ cần ảnh toàn khung gần trùng và phân biệt sửa video với xóa câu SRT. Chụp ảnh giao diện thật với clip tổng hợp, không chứa URL phiên/token; thêm dòng lịch sử dưới cùng phiên bản 2.1.0 RC1. Báo cáo lệnh, OS/Python/FFmpeg, số đạt/lỗi/bỏ qua, và lý do chưa chạy RapidOCR/AI, GPU, YouTube hay browser nếu thiếu môi trường.
- [ ] **Chạy xanh và xác minh bản bàn giao.**

  ```text
  python -m py_compile app.py engine.py video_review.py video_cleanup_plan.py video_cleanup_scan.py video_cleanup_render.py video_cleanup_session.py test_video_cleanup_plan.py test_video_cleanup_scan.py test_video_cleanup_render.py test_video_review.py test_video_review_browser.py test_ui.py
  node --check video_cleanup_review.js
  python -m unittest -v test_engine test_ui test_ocr test_pipeline test_ollama_recovery test_repair_subtitles test_context_review test_manual_subtitles test_video_review test_video_cleanup_plan test_video_cleanup_scan test_video_cleanup_render
  python -m unittest -v test_video_review_browser
  git diff --check
  ```

  Dùng `.venv/Scripts/python.exe` nếu có môi trường dự án ở Windows; Linux dùng `xvfb-run -a` cho suite có Tk. Nếu mô hình và clip được phép đã có thì dùng clip ngắn cho thử nghiệm model thật; không lấy phim, tải model hoặc chạy browser bên ngoài quyền được cấp. Cần thấy số bài và mã thoát thực tế trước khi ghi đạt. Kiểm tra `git status` và giữ nguyên những thay đổi không thuộc đợt này.

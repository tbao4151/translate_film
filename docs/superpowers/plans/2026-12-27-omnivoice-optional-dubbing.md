# Optional OmniVoice Dubbing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Giữ lựa chọn **Chỉ Vietsub** không phụ thuộc OmniVoice và cho phép **Vietsub + lồng tiếng Việt** khi có môi trường OmniVoice cục bộ đã kiểm tra.

**Architecture:** Worker Python riêng nạp trọng số một lần, nhận batch lời Việt và trả audio mono; app giữ nhiệm vụ căn timeline và xuất track. FFmpeg không thay lời thoại gốc, thêm track Việt sau các track gốc.

**Tech Stack:** Python, Tk, FFmpeg, OmniVoice 0.2.1, PyTorch CPU 2.8.0, WAV PCM; `unittest` và FFmpeg thật, OmniVoice thật chỉ trong smoke có môi trường phù hợp.

**Spec:** [Đợt 3 — Lồng tiếng Việt](../specs/2026-12-27-video-cleanup-trend-dubbing-design.md#đợt-3--lồng-tiếng-việt).

## Global Constraints

- Mặc định **Chỉ Vietsub**; không dò/nạp model hoặc thay kết quả xuất nếu không bật lồng tiếng. Không thêm dependency vào `.venv` chính.
- Cục bộ, không lấy giọng diễn viên làm mẫu. `language='vi'`, không ASR, offline với bản model đã tải đầy đủ. Gói `omnivoice==0.2.1`, model chính thức `k2-fsa/OmniVoice` revision `3fc979d1cd72492cd679c5ac2611e0d7ac047ba1`.
- Trọng số CC-BY-NC; ghi rõ khác với code Apache-2.0, không quảng cáo sử dụng thương mại. Không bật Gemini hoặc dịch vụ khác thay thế khi lỗi.
- Giữ các track tiếng gốc, video/SRT gốc và bản xuất cũ. Không xuất track được ghi nhận “đầy đủ” nếu có cue thất bại hoặc quá dài. Không tự cắt giữa từ.

## Review Focus

- Cài gói nhưng thiếu tokenizer/model → từ chối offline trước khi nạp, chỉ Vietsub vẫn được (`test_missing_files_do_not_start_worker`).
- Câu đã sửa chữ hoặc mốc → không dùng audio cache cũ (`test_edits_invalidate_cached_cue`).
- Câu bị cắt hoặc hai lời thoại chồng thời gian → bỏ câu cắt trọn, báo duyệt lại câu còn một phần hoặc chồng (`test_cues_touching_cuts_and_overlap`).
- Cancel lúc worker đang sinh âm → dọn job, không publish bản dở (`test_cancel_leaves_no_dub_or_video`).
- Có nhiều track gốc hoặc không có audio → track đầu ra không đảo thứ tự, Việt luôn riêng (`test_mux_keeps_original_tracks` và `test_mux_silent_source`).

---

### Task 1: Worker tiếng Việt ngoại tuyến

**Files:** Tạo `omnivoice_worker.py`, `video_dubbing.py`, `test_video_dubbing.py`; cập nhật README/TEST_REPORT theo kết quả thực.

**Interfaces:** `OmniVoiceConfig(python: Path, model_dir: Path, num_step: int = 16)`; `validate_config(config: OmniVoiceConfig) -> None`; `synthesize(config: OmniVoiceConfig, texts: Sequence[str], out: Path, job: engine.Job) -> list[Path]`. Worker được gọi trực tiếp bằng Python môi trường OmniVoice `-I`, nhận file JSON nội bộ UTF-8 chứa danh sách lời thoại và xuất WAV `000001.wav…`. App không import `torch`.

- [ ] **Viết test đỏ:** `test_missing_files_do_not_start_worker` asserts thiếu `audio_tokenizer/model.safetensors` là `ValueError`; `test_worker_manifest_contains_only_text` dùng worker giả và asserts lời là UTF-8, không có đường dẫn phim, dữ liệu tùy ý hoặc âm thanh tham chiếu; `test_cancel_leaves_no_dub_or_video` kiểm không công bố WAV cuối khi hủy.
- [ ] **Chạy đỏ:** `python -m unittest -v test_video_dubbing` (module/API chưa có).
- [ ] **Cài worker/runner.** Kiểm Python và hai `safetensors`, đặt HF offline/không telemetry trước import, `from_pretrained(local_path, device_map='cpu', dtype=torch.float32, load_asr=False, local_files_only=True)`; gọi `generate(text=…, language='vi', num_step=…)`, không truyền tham chiếu. PCM mono 24 kHz, không ghi đè. Giới hạn batch và ký tự/cue, dọn temp khi hủy, báo số cue lỗi. Installer/docs dùng môi trường riêng ngoài repo; không tải model khi người dùng chỉ chọn Vietsub.
- [ ] **Chạy xanh:** `python -m unittest -v test_video_dubbing`; nếu model đã tải, chạy thêm smoke một câu tự viết, đo số frame/tín hiệu và ghi report riêng.

### Task 2: Căn timeline, WAV riêng và track Việt tùy chọn

**Files:** Mở rộng `video_dubbing.py`, `test_video_dubbing.py`, `app.py` hộp thoại Xuất, runner CI/test.bat, README/TEST_REPORT và ảnh giao diện nếu đổi đáng kể.

**Interfaces:** `prepare_dub(cues: Sequence[engine.Cue], kept: Sequence[tuple[int,int,int]]) -> list[engine.Cue]` nhận khoảng giữ đã được chốt, không suy mốc mới; `assemble_track(cues: Sequence[engine.Cue], audio: Sequence[Path], duration_ms: int, dest: Path, job: engine.Job) -> Path`; `mux_dub(mp4: Path, wav: Path, dest: Path, job: engine.Job) -> Path`; bộ lưu audio theo khóa `model + voice config + language + text + duration`.

- [ ] **Viết test đỏ:** `test_cues_touching_cuts_and_overlap`, `test_edits_invalidate_cached_cue`, `test_mux_keeps_original_tracks`, `test_mux_silent_source`, `test_dub_disabled_never_calls_runner`, `test_overlong_dub_is_not_truncated`. Các test mux dùng nguồn tổng hợp với hai tần số tiếng riêng, kiểm tiêu đề/ngôn ngữ và track count bằng ffprobe; WAV phải có tín hiệu đúng vị trí sau cắt, im ở khoảng trống, đủ độ dài video.
- [ ] **Chạy đỏ:** `python -m unittest -v test_video_dubbing test_ui` (chưa có assembler/điều khiển).
- [ ] **Cài căn mốc và export.** Từ chối cue chạm biên cắt hoặc chồng lời nếu chưa sửa; câu bị cắt trọn không synthesize. Dùng khoảng giữ từ phần làm sạch; với luồng không cắt, dùng toàn bộ timeline nguồn. Nghe thử cue riêng, nếu audio dài cần sửa câu hoặc thử giọng/tốc độ lại; không cắt đuôi. PCM mono viết theo số mẫu tính từ mili giây với khoảng trống bằng im lặng. Export WAV có kiểm tra hoàn chỉnh; mux track AAC Việt riêng vào MP4 đã render trung gian, bảo toàn thứ tự track gốc, thêm nhãn/ngôn ngữ `vie`, publish không ghi đè sau thành công. Nếu người dùng không bật, gọi export cũ; không tự chạy cloud. Lưu lỗi từng cue và hủy an toàn. Chưa làm tách nhạc nền hoặc nhân bản giọng.
- [ ] **Chạy xanh:** `python -m py_compile video_dubbing.py omnivoice_worker.py app.py test_video_dubbing.py`; `python -m unittest -v test_video_dubbing test_engine test_ui` và toàn bộ offline suite. Dùng clip/audio tổng hợp để đối chiếu FFmpeg. Báo rõ phần actor/giọng, chất lượng, GPU và phim dài chưa được kiểm nếu chưa thực chạy.

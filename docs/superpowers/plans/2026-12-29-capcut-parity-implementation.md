# CapCut Parity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform the BaoNghia EditVideo workspace into a CapCut-like multi-track editor, supporting multi-track overlays, keyframes, transitions, and audio mixing.

**Architecture:** Extend the `Project` data model to support a graph of clips and effect blocks. The UI will shift from a single-track sequence to a multi-track timeline visualization.

**Tech Stack:** Python, Tkinter, FFmpeg, PyAV.

**Spec:** `docs/superpowers/specs/2026-12-29-capcut-parity-design.md`

## Global Constraints

Local, no new JS dependencies, no plan schema bump, no third-party code/assets, no user footage in tests, no commits unless requested.

## Review Focus

1. Track stacking order and compositing (do clips on higher tracks overlay properly?).
2. Keyframe interpolation accuracy (does it transition smoothly between points?).
3. Audio mixing (are levels mixed before export?).
4. Timeline synchronization (do clips on different tracks stay synced after moves?).
5. Memory usage for high-track-count projects.

---

### Task 1: Multi-track Timeline Data Model

**Files:**
- Modify: `video_edit_project.py`
- Test: `test_video_edit_project.py`

**Interfaces:**
- Produces: `Project.add_track(media_id)`, `Project.move_clip(clip_id, track_index)`

- [ ] **Step 1: Write failing test in `test_video_edit_project.py` for multi-track support**
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Update `Clip` and `Project` in `video_edit_project.py` to support track IDs**
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

### Task 2: Multi-track UI Rendering

**Files:**
- Modify: `video_edit_ui.py`
- Test: `test_video_edit_ui.py`

**Interfaces:**
- Consumes: `Project.add_track`, `Project.move_clip`
- Produces: `VideoEditor._draw_timeline` (multi-track version)

- [ ] **Step 1: Write failing test in `test_video_edit_ui.py` for rendering multiple tracks**
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Modify `video_edit_ui.py` to draw tracks**
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

### Task 3: Keyframe Engine

**Files:**
- Create: `video_edit_keyframes.py`
- Modify: `video_edit_project.py`
- Test: `test_video_edit_keyframes.py`

**Interfaces:**
- Produces: `Keyframe` dataclass, `interpolate(start, end, time)`

- [ ] **Step 1: Write failing test for keyframe interpolation**
- [ ] **Step 2: Implement keyframe engine**
- [ ] **Step 3: Run test to verify it passes**
- [ ] **Step 4: Commit**

### Task 4: Audio Mixing

**Files:**
- Modify: `video_edit_audio.py`
- Test: `test_video_edit_audio.py`

- [ ] **Step 1: Write failing test for multi-track audio mixing**
- [ ] **Step 2: Implement mixing logic**
- [ ] **Step 3: Run test to verify it passes**
- [ ] **Step 4: Commit**

### Task 5: V1 transitions

- [ ] Test overlapping V1 times, invalid edits, undo and round-trip. Measure a fade and wipe halfway in Tk and MP4 and check the audio crossfade.
- [ ] Implement selectable incoming transitions with adjustable duration, keeping other lanes fixed. Verify and commit.

### Task 6: Speed and ramp

- [ ] Test source/timeline mapping, split, trim, keyframes, preview, rendered frames and audio timing with non-unit rates.
- [ ] Use one editable speed map for video and audio. Verify and commit.

### Task 7: Native Vietnamese subtitles

- [ ] Test repeated and trimmed source intervals, text and timing edits, undo, persistence, real preview and MP4 pixels.
- [ ] Import the saved translation locally, edit a timeline copy and preserve the source. Verify and commit.

### Task 8: Native Vietnamese voice

- [ ] Test independent local speech placement, regeneration, stale text, undo, persistence, preview and AAC export.
- [ ] Reuse the installed OmniVoice runtime, validated PCM and mixer; exercise the real app on synthetic content. Verify and commit.

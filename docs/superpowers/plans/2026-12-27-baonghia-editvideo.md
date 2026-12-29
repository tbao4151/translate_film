# BaoNghia EditVideo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trim effects on a timeline and position them on the source preview without replacing the current editor.

**Architecture:** Reuse the loopback review page and validated plan. Keep visual edits as drafts until explicit save; approved visual edits require confirmation and preserve the action. Separate items can place the shared logo in different positions.

**Tech Stack:** Python, Tk launcher, HTML/CSS/JS, FFmpeg, Playwright Chrome.

**Spec:** `docs/superpowers/specs/2026-12-27-ai-settings-editor-design.md`

## Global Constraints

Local, no new JS dependencies, no plan schema bump, no third-party code/assets, no user footage in tests, no commits unless requested.

## Review Focus

Check concurrent revisions (reject stale drafts), tracked OCR (interval trim retains samples), letterboxing (coordinates use media content), mixing preview and approval (clear unsaved state), short intervals on long video (zoom or numeric inputs).

### Task 1: Persist visual edits

- [ ] Add `test_video_review.py` coverage: `edit` on a pending item still works, `edit_visual` changes an approved overlay interval, rejects old revisions and cut edits, and keeps approval on valid save.
- [ ] Run `python -m unittest -q test_video_review` and verify missing `edit_visual` fails.
- [ ] Extend `CleanupSession._revise` and `command` in `video_cleanup_session.py` via separate `edit_visual` op. Reuse `_item` range/rect normalization and preserve the approved visual action, kind and asset scope.
- [ ] Run the API test and real FFmpeg range regression.

### Task 2: Timeline and preview

- [ ] Add a Chrome test for dragging `#cleanupTrimEnd`, moving a logo over a portrait video, saving/reopening, and `#cleanupWhole` applying 0–8000 ms. Observe the initial failure.
- [ ] Update `video_review.html` and `video_cleanup_review.js`: visible current-page tracks, playhead/zoom, edge handles, exact inputs, move and whole-video shortcuts, explicit confirm for edits to a previously approved visual item.
- [ ] Run all browser and cleanup regressions, capture synthetic screenshot, and document workflow and limits in README/TEST_REPORT.

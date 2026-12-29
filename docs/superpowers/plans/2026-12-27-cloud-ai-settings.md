# Contextual AI Settings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user manage provider keys and choose a provider for a consented subtitle proofreading pass.

**Architecture:** Desktop stores credentials in Windows Credential Manager and calls fixed provider HTTPS endpoints. The existing context proofreader consumes a provider adapter with the same request/response shape as its Ollama adapter.

**Tech Stack:** Tk, Python standard library, Windows Credential Manager.

**Spec:** `docs/superpowers/specs/2026-12-27-ai-settings-editor-design.md`

## Global Constraints

No credential in app preferences or project JSON; no external model calls during tests; no cloud fallback; no commit unless authorized.

## Review Focus

Reject redirects and header injection; distinguish auth from billing; don't imply a list call guarantees generation; require consent again on resume; preserve local checkpoint and default.

### Task 1: Provider client and key storage

- [ ] Add offline tests for all five fixed endpoint/auth contracts, model-list GET without a body, generation success/truncation, and sanitized failures.
- [ ] Observe failing tests, then implement `cloud_ai.py` and test Windows credential CRUD with isolated fake values only.
- [ ] Run provider tests on the app Python runtime.

### Task 2: Desktop entry point and consent

- [ ] Add coverage for `00 Cài đặt` and for rejecting cloud use without per-run consent.
- [ ] Build settings in `app.py`, attach a cloud adapter only during explicitly authorized `Hiệu đính 100 câu`, and separate its checkpoint from the Ollama checkpoint.
- [ ] Run Tk and context review suites; update screenshots, README and TEST_REPORT once integrated.

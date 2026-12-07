# Project Progress: Bilingual AI Customer Support Voice Agent

**Repository:** `d:\projects\Voice Agent`  
**Voice Engine Reference (read-only):** `D:\projects\stttts` (`voicegw` — untouched)  
**LLM Endpoint:** LM Studio `http://127.0.0.1:1234/v1` (`qwen/qwen3-4b-2507`, `reasoning_effort=none`)  
**Current GPU Runtime (RTX 4050 Laptop · 6141 MiB VRAM):** `.env` configured for `VOICEGW_PROFILE=gpu` (`cohere-asr` `nf4/bfloat16` ~`1413 MiB` + `omnivoice` `float16` ~`1937 MiB` in `shared` residency, `VOICEGW_MIN_VRAM_MIB=3000`) alongside `qwen/qwen3-4b-2507` (`--gpu 0.2`, `-c 4096`) in LM Studio. `.env.example` preserves the CPU fallback preset (`faster-whisper` + `piper`).

---

## Phase 0 — Workspace Bootstrap & Environment
- [x] Inspect `D:\projects\stttts`, GPU VRAM limits, local caches, Docker Desktop, and LM Studio (`qwen/qwen3-4b-2507`)
- [x] Create `PROGRESS.md`, root `pyproject.toml`, `.env.example`, `.env`, and `.gitignore` (`HF_HUB_DISABLE_XET=1`)
- [x] Create Python 3.11 `.venv` via `uv` and install root + `services/voicegw` dependencies, later upgraded with CUDA PyTorch (`cu124`) for GPU `cohere-asr` + `omnivoice`

## Phase 1 — `voicegw` Vendoring & Integration (`services/voicegw/`)
- [x] Vendor core runtime (`core.py`, `cli.py`, `common/`, `engines/`, `api/`, plus `realtime/` for preserved tests; omit standalone `web/` and `mcp/`)
- [x] Copy scripts (`quant_compare.py`, `turn_latency.py`, `bench.py`, `vram_budget.py`, `check_cancel.py`), `voices/`, and `tests/`
- [x] Expand `services/voicegw/voices/lexicon.json` with bilingual customer-support acronyms (`VoIP`, `Wi-Fi`, `Router`, `OTP`, `App`, `Login`, `InstaPay`, etc.)
- [x] Support `VOICEGW_DEFAULT_LANGUAGE=auto` for bilingual Arabic + English auto-detection on `faster-whisper` (safe `"ar"` fallback on `cohere-asr`)
- [x] Normalize `/v1/audio/speech` PCM streaming to 24 kHz (`SAMPLE_RATE_OUT`) with `urgent=True` first-chunk acceleration
- [x] Add `commercial-tts` adapter stub in `engines/commercial_tts.py` + register in `engines/registry.py`
- [x] Enforce `127.0.0.1` loopback security default and fix `PiperVoice.load` `.onnx` path handling for `piper-tts`
- [x] Verify `services/voicegw/tests` passes (`249 passed`)

## Phase 2 — Backend, Database, SOPs & SOP Engine
- [x] Create bilingual sample SOPs (`data/sops/login_issues.yaml`, `internet_connectivity.yaml`, `billing_and_payment.yaml`)
- [x] Create bilingual FAQ knowledge base (`data/faqs.yaml`, 5 entries)
- [x] Implement `agent/sop_engine.py` (Arabic diacritics/aleph/ta-marbuta/digit normalization, RapidFuzz phrase + token-overlap scoring, strict single-step progression)
- [x] Implement `backend/schemas.py`, `backend/db.py` (async SQLite WAL), and `backend/app.py` (LiveKit JWT tokens, REST APIs, `/ws/events` WebSocket bus, SPA static serving from `web/dist/`)

## Phase 3 — LiveKit Infrastructure, SIP Readiness & Agent Worker
- [x] Create `docker-compose.yml` (`redis`, `livekit`, and `livekit-sip` under `sip` profile), `livekit/livekit.yaml`, `livekit/sip.yaml`
- [x] Create `sip/inbound_trunk.template.json`, `sip/dispatch_rule.template.json`, `sip/SIP_INTEGRATION_GUIDE.md`, and `scripts/setup_sip.py`
- [x] Implement `agent/config.py`, `agent/prompts.py`, `agent/voicegw_client.py`, `agent/state.py`, `agent/tools.py`, `agent/main.py`
- [x] Verify `docker compose` (`redis` + `livekit`) startup and `agent.main start` worker registration (`support-agent`)

## Phase 4 — VertoUI Frontend Migration (`web/`) & Launchers
- [x] Migrate the Web Test UI to React + TypeScript + Vite using offline vendored `@vertowave-products/ui` and `@vertowave-products/icons` (`web/vendor/vertoui/`) and bundled `livekit-client`
- [x] Implement 5 sidebar-routed pages (`App.tsx`): `VoiceConsole.tsx`, `CallsPage.tsx`, `SuggestionsPage.tsx`, `HandoffsPage.tsx`, and `KnowledgePage.tsx`
- [x] Implement WebSocket + LiveKit Data Channel (`support.state`) live synchronization (`VoiceConsoleContext.tsx`) and real-time audio level visualizer (`AudioVisualizer.tsx`)
- [x] Create `scripts/start_all.ps1`, `scripts/start_all.sh`, and `README.md`

## Phase 5 — GPU Egyptian Arabic Speech (`cohere-asr` + `omnivoice`) & Microphone Diagnostics
- [x] Enable Windows GPU `omnivoice` (`k2-fsa/OmniVoice`, `use_kernels=False`) and align `voices/manifest.json` (`TEST`) & `voices/voices.py` (`default`) to `ar-eg`
- [x] Copy gated `HF_TOKEN` into `.env`, junction `CohereLabs/cohere-transcribe-arabic-07-2026` HF cache to `D:\hf_cache` (`4.13 GB` `model.safetensors`, `18/18` files verified), add `use_kernels=False` in `cohere_asr.py`, and set `VOICEGW_MIN_VRAM_MIB=3000`
- [x] Tune LM Studio (`qwen/qwen3-4b-2507` at `--gpu 0.2 -c 4096`) + `voicegw` GPU (`cohere-asr` `nf4` + `omnivoice` `float16` in `shared` residency) fitting inside 6141 MiB RTX 4050 VRAM
- [x] Add Web UI microphone input `<Select>` (`localStorage` persistence + fallback), active device indicator, `Stereo Mix` warning, `3.5s` silence alert, and `AudioContext.resume()` fix
- [x] Raise LiveKit `AgentSession` endpointing window (`min_endpointing_delay=1.2`, `max_endpointing_delay=4.5`) in `agent/main.py` for clean `cohere-asr` turn boundaries
- [x] Verify end-to-end live WebRTC call (`CALL-34410DE9`) with Egyptian Arabic transcription (`0.41 s` post-speech), `classify_intent`, `find_troubleshooting_sop` (`internet_connectivity` Step 1), and OmniVoice audio delivery

## Phase 6 — Current Verification, Documentation & Remaining Manual QA
- [x] Pass all automated checks after latest edits: `pytest tests -q` (`25 passed`), `pytest services/voicegw/tests -q` (`249 passed`), `pnpm --dir web check` (`0 errors, 0 warnings`), `pnpm --dir web build`, and `ruff check agent backend tests`
- [x] Document system architecture (`ARCHITECTURE.md`) and runtime algorithms (`ALGORITHM.md`), and refresh `README.md` & `PROGRESS.md`
- [ ] User performs live interactive microphone check in Microsoft Edge (`http://127.0.0.1:8080`, selecting `Microphone Array`) across troubleshooting, FAQ, suggestion, barge-in, and handoff scenarios

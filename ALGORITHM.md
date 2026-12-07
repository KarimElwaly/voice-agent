# Core Algorithms & Decision Logic

This document details the algorithms, heuristics, thresholds, and state machines implemented across `services/voicegw`, `agent/`, and `web/`.

---

## 1. End-to-End Voice Turn, VAD & Endpointing Pipeline

### 1.1 Browser-Side Microphone Selection & Silence Detection
Implemented in [`web/src/components/VoiceConsoleContext.tsx`](web/src/components/VoiceConsoleContext.tsx) and [`web/src/components/AudioVisualizer.tsx`](web/src/components/AudioVisualizer.tsx):

1. **Persistent Input Binding with Graceful Fallback:**
   - Selected device IDs persist under `localStorage` key `'voice-agent:selected-mic-id'`.
   - Call startup calls `createLocalAudioTrack({ echoCancellation: true, noiseSuppression: true, autoGainControl: true, deviceId: { exact: selectedMicId } })`; if the browser raises `OverconstrainedError` or `NotFoundError`, it clears the stored selection and retries immediately with default `baseOptions` (keeping AEC/NS/AGC active).
   - Changing input mid-call invokes LiveKit `localTrackRef.current.restartTrack({ deviceId: normalized ? { exact: normalized } : undefined, ... })`.
2. **Zero-Signal Silence Monitor:**
   - Attaches a Web Audio `AnalyserNode` (`fftSize = 512`) after calling `audioCtx.resume()` if `AudioContext.state === 'suspended'`.
   - Polls every `250 ms` using `getFloatTimeDomainData(samples)` to compute peak amplitude `max(|sample|)`. Once `peak >= MIC_SIGNAL_THRESHOLD (0.0005)`, `hasDetectedSignalRef` clears the alarm.
   - If the unmuted track stays below `0.0005` past `MIC_SILENCE_TIMEOUT_MS (3500 ms)` or raises native `MediaStreamTrack` `"mute"` / `readyState === 'ended'`, `micSilentWarning` triggers in the UI.
   - Additionally, `activeMicLabel` matching `/stereo mix/i` triggers a dedicated Stereo Mix warning banner.
3. **Visualizer Bar Mapping:**
   - Uses `analyser.fftSize = 64` (32 frequency bins via `getByteFrequencyData`), normalizes `raw = data[i] / 255`, applies gamma scaling `Math.pow(raw, 0.75)` (or fixed `0.05` while muted), and renders bars in `[3 px, 56 px]` on a `480×64` canvas (`24` static baseline bars when disconnected).

### 1.2 LiveKit Agent VAD & STT-Tolerant Endpointing
Implemented in [`agent/voicegw_client.py`](agent/voicegw_client.py) and [`agent/main.py`](agent/main.py):

- **Silero VAD (`build_vad`):**
  - `min_speech_duration = 0.25 s`
  - `min_silence_duration = 0.60 s`
  - `prefix_padding_duration = 0.20 s`
- **Batch STT Adapter (`build_stt`):** Uses `openai.STT(..., use_realtime=False, vad=vad)` so complete utterances segmented by VAD are posted to `voicegw /v1/audio/transcriptions`.
- **Turn Endpointing (`AgentSession`):**
  - `allow_interruptions = True`
  - `min_endpointing_delay = 1.2 s`
  - `max_endpointing_delay = 4.5 s`
  - *Why `1.2 s` / `4.5 s` instead of `0.6 s`:* GPU `cohere-asr` processes HTTP batch audio chunks in ~0.4–2.0 s (and ~4 s cold). Raising `min_endpointing_delay` from `0.60` to `1.2` avoids premature turn commitment while the final STT response is still in flight.

---

## 2. VoiceGW Mandatory VAD Gating & Long-Audio Segmentation

Implemented in [`services/voicegw/src/voicegw/engines/vad.py`](services/voicegw/src/voicegw/engines/vad.py). Because `cohere-asr` is eager to hallucinate text on ambient hiss/music/silence, every transcription request executes `gate_audio()` (`apply_vad=True` by default in `POST /v1/audio/transcriptions`) before touching the ASR model.

### 2.1 Frame & Segment Algorithm (`VadConfig` Defaults)
- **Constants:** `SAMPLE_RATE_IN = 16000`, `FRAME_MS = 32`, `FRAME_SAMPLES = 512` (matches Silero v5 `16 kHz` window).
- **Thresholds:**
  - `noise_gate_rms = 0.005`
  - `threshold = 0.5`
  - `min_speech_ms = 250`
  - `min_silence_ms = 600` (`max_silence_frames = max(1, 600 // 32) = 18` frames)
  - `speech_pad_ms = 160`

```text
for each 32 ms frame (512 samples @ 16 kHz):
  rms = sqrt(mean(frame^2))
  if rms < 0.005 -> prob = 0.0                     # hard noise-floor gate
  else           -> prob = silero_onnx(frame)       # fallback: min(1.0, rms / (0.005 * 6))

  if prob >= 0.5:
      silence_run = 0
      if not in_speech: start = t
  elif in_speech:
      silence_run += 1
      if silence_run >= max_silence_frames:
          end = t - (silence_run - 1) * 0.032
          if (end - start) >= 0.25 s:
              emit Segment(max(0, start - 0.16), end + 0.16)
          reset in_speech
```

- **`gate_audio()`:** Extracts and concatenates only `[start_s, end_s]` intervals; returns an empty `float32` array if zero segments pass, causing `VoiceCore.transcribe()` to short-circuit and return an empty `Transcript` without invoking GPU inference.
- **`chunk_long_audio(max_chunk_s=28.0)`:** For inputs exceeding `28 s`, merges consecutive VAD segments greedily while `seg.end_s - buf_start <= 28.0`, splitting only at detected silence boundaries so the ASR decoder stays within training distribution.

---

## 3. GPU Profile, Quantization & VRAM Residency Solver

Implemented in [`services/voicegw/src/voicegw/common/config.py`](services/voicegw/src/voicegw/common/config.py) and [`services/voicegw/src/voicegw/core.py`](services/voicegw/src/voicegw/core.py).

### 3.1 Startup Profile Selection (`resolve_profile`)
1. `VOICEGW_PROFILE=cpu`: Pins `CUDA_VISIBLE_DEVICES=""` and runs CPU-only engines (`faster-whisper` + `piper` / CPU engines).
2. `VOICEGW_PROFILE=gpu`: Calls `_cuda_probe(settings.min_vram_mib)`. Raises `RuntimeError` if PyTorch CUDA is missing or `free_mib < min_vram_mib`.
3. `VOICEGW_PROFILE=auto`: Uses GPU if `_cuda_probe` succeeds; otherwise pins `CUDA_VISIBLE_DEVICES=""` and falls back cleanly to CPU.

> **RTX 4050 Dual-Workload Calibration:** With `qwen/qwen3-4b-2507` partially loaded in LM Studio (`--gpu 0.2 -c 4096`), free VRAM reported by CUDA at `voicegw` startup is below the default `4500 MiB` threshold (`~4012–5080 MiB` depending on state). Setting `VOICEGW_MIN_VRAM_MIB=3000` in `.env` allows GPU boot while still leaving space for quantized ASR + FP16 TTS.

### 3.2 Quantization Selection (`Quantization`)
On `NVIDIA GeForce RTX 4050 Laptop GPU` (measured in `config.py` docstring on a 2.7 s Arabic utterance):

| Mode | VRAM Footprint | Latency | Notes |
| :--- | :---: | :---: | :--- |
| `none` (`bfloat16`) | `3940 MiB` | `210 ms` | Exceeds shared budget with OmniVoice on 6 GiB GPU |
| `int8` | `2244 MiB` | `1067 ms` | Avoided by `AUTO` (~5× latency penalty in bitsandbytes) |
| `nf4` | `1413 MiB` | `310 ms` | Chosen by `AUTO` on tight cards; enables `SHARED` residency |

### 3.3 Residency Solver & Swap Guard (`resolve_residency`, `_claim_gpu`)
```text
if profile == CPU:
    return SHARED
if VOICEGW_RESIDENCY != auto:
    return VOICEGW_RESIDENCY

needed_mib = stt.vram_mib + tts.vram_mib      # 1413 + 1937 = 3350 MiB (0 if unknown)
if needed_mib > 0:
    budget = needed_mib + vram_headroom_mib   # 3350 + 700 = 4050 MiB
    return SHARED if budget <= free_mib else EXCLUSIVE
else:
    return SHARED if total_mib >= shared_residency_min_vram_mib (10000) else EXCLUSIVE
```
- **When `SHARED`:** Separate `_stt_lock` and `_tts_lock`; both models stay resident in CUDA memory (active runtime in `.env`).
- **When `EXCLUSIVE`:** Both locks alias to one shared lock (`self._tts_lock = self._stt_lock`). `_resolve_allocator_conflict()` proactively demotes `allocator == "ct2"` (CTranslate2) engines to CPU if paired with PyTorch engines, avoiding Windows CUDA caching-allocator fragmentation between CTranslate2 and PyTorch. Before each call, `_claim_gpu(engine)` offloads competing engines (`offload()`) and loads the target (`onload()`), falling back to `demote_to_cpu()` on OOM.

---

## 4. Bilingual Streaming TTS Acceleration Pipeline

Implemented in [`services/voicegw/src/voicegw/common/lexicon.py`](services/voicegw/src/voicegw/common/lexicon.py), [`text_chunker.py`](services/voicegw/src/voicegw/common/text_chunker.py), [`core.py`](services/voicegw/src/voicegw/core.py), and [`api/app.py`](services/voicegw/src/voicegw/api/app.py).

### 4.1 ReDoS-Safe Pronunciation Lexicon (`LexiconManager`)
- Loads rules from [`services/voicegw/voices/lexicon.json`](services/voicegw/voices/lexicon.json) (e.g., mapping acronyms/loanwords such as `Wi-Fi`, `OTP`, `InstaPay`, `Router`, `VoIP`, `App`, `Login` to spoken Arabic/phonetic forms).
- `compile_lexicon()` sorts keys **longest-first**, wraps alphanumeric boundaries with `\b`, escapes regex literals, compiles one case-insensitive alternation regex, and executes replacement in a single regex pass ($O(N)$ scan, ReDoS-safe).

### 4.2 Asymmetric First-Chunk Segmentation (`StreamingChunker`) & `urgent=True`
Nothing is audible until Chunk 1 finishes synthesis, whereas later chunks overlap playback in parallel:

1. **Chunk 1 (`urgent=True`):**
   - Breaks early on either sentence boundaries (`SENTENCE_END = ".!?؟…\n"`) **or** clause delimiters (`CLAUSE_END = "،,;؛:"`) once `len >= FIRST_MIN_CHUNK_CHARS (8)`, hard-capped at `FIRST_CHUNK_CHARS (70)`.
   - Protects decimals (`\d[.,]\d`) from false breaks (e.g., `3.5`).
   - Reduces diffusion denoising steps (`VOICEGW_TTS_FIRST_CHUNK_NUM_STEP = 8` on GPU vs `2` on CPU) to cut time-to-first-audio in half while preserving natural quality on subsequent chunks.
2. **Subsequent Chunks:**
   - Hold until full sentence boundaries (`SENTENCE_END`), bounded by `[MIN_CHUNK_CHARS=12, MAX_CHUNK_CHARS=220]` with an incremental scan cursor (`self._scanned`) so appending deltas avoids quadratic rescanning.
   - Uses full configured steps (`VOICEGW_TTS_NUM_STEP = 16` GPU, `4` CPU).
3. **Edge-Silence Trim, Crossfade & Resampling:**
   - `VoiceCore.synthesize` trims leading/trailing silence per chunk (`trim_edge_silence`).
   - Non-streaming responses stitch chunks with a **`35 ms`** crossfade (`int(sr * 0.035)`); streaming PCM outputs resample cleanly to `SAMPLE_RATE_OUT = 24000 Hz` (`16-bit` little-endian PCM).

### 4.3 Backpressured Barge-In Queue (`core.py`)
`VoiceCore.synthesize()` uses an **unbounded `asyncio.Queue` + `threading.Semaphore(_TTS_BUFFER_CHUNKS=8)` + `threading.Event` stop flag polling every `0.1 s`** (`_STOP_POLL_S`). Because `asyncio.Task.cancel()` cannot abort a thread blocked inside `queue.put()`, polling a semaphore ensures barge-in or client disconnect immediately releases the worker thread within 100 ms.

---

## 5. Bilingual Text Normalization & Hybrid Fuzzy SOP/FAQ Matching

Implemented in [`agent/sop_engine.py`](agent/sop_engine.py).

### 5.1 Arabic + English Normalization (`normalize_text` & `_tokenize`)
Applied identically to user queries, YAML SOP triggers/titles, and YAML FAQ keywords/questions:
1. Strip Arabic diacritics (`\u064B-\u065F`, `\u0670`) and tatweel (`\u0640`).
2. Fold orthographic variants: `أ`, `إ`, `آ` $\to$ `ا`; `ة` $\to$ `ه`; `ى` $\to$ `ي`.
3. Map Arabic-Indic digits `٠–٩` $\to$ ASCII `0–9`.
4. Lowercase Latin characters, replace non-word punctuation with single spaces, and drop standalone `"ال"` prefix artifacts produced by Arabic/English code-switching (e.g., `"الـ app"` $\to$ `{"app"}`).

### 5.2 Phrase & Token Similarity Scoring (`_score_phrase`)
For normalized query $Q$ with token set $T_Q$ and candidate trigger/keyword $C$ with token set $T_C$:

$$
\text{score}(Q, C) =
\begin{cases}
100.0 & \text{if } C \subseteq Q \text{ (exact substring)} \\
\max\left( 92.0 \cdot \dfrac{|T_Q \cap T_C|}{|T_C|},\; 0.65 \cdot \text{token\_set\_ratio}(Q, C) + 0.35 \cdot \text{token\_sort\_ratio}(Q, C) \right) & \text{otherwise}
\end{cases}
$$

- **SOP Retrieval (`match_sop`):** Evaluates `[...sop.triggers, sop.title_ar, sop.title_en]` across all loaded YAML playbooks (`data/sops/*.yaml`) and accepts the maximum score if **`score >= 52.0`**.
- **FAQ Retrieval (`search_faq`):** Scores `[...faq.keywords, faq.question_ar, faq.question_en]` across `data/faqs.yaml`, filters **`score >= 45.0`**, sorts descending, and returns top `limit = 3` hits.

---

## 6. Agent Conversation State Machine & Deterministic SOP Gating

Implemented in [`agent/prompts.py`](agent/prompts.py) and [`agent/tools.py`](agent/tools.py).

```mermaid
stateDiagram-v2
    [*] --> Greeting: Room connected -> GREETING_INSTRUCTION
    Greeting --> Listening: Agent finishes bilingual welcome

    Listening --> Classify: User finishes utterance
    Classify --> Troubleshooting: intent = "troubleshooting" -> find_troubleshooting_sop()
    Classify --> Suggestion: intent = "suggestion" -> log_suggestion()
    Classify --> FAQ: intent = "general_inquiry" -> search_faq()
    Classify --> Handoff: intent = "human_handoff" -> transfer_to_human()

    state Troubleshooting {
        [*] --> ActiveStep: get_step(sop_id, step=1)
        ActiveStep --> EvaluateStep: Caller tries step -> advance_sop_step(resolved, feedback)
        EvaluateStep --> Resolved: resolved == true -> create_ticket(resolved)
        EvaluateStep --> ActiveStep: resolved == false & step < total_steps (step += 1)
        EvaluateStep --> Escalate: step == total_steps -> create_ticket(escalated)
    }

    Escalate --> Handoff: all_steps_exhausted -> transfer_to_human()
    Resolved --> Listening: Confirm fixed & offer more help
    Suggestion --> Listening: Confirm SUG-xxxx code
    FAQ --> Listening: Concise 1-2 sentence reply
    Handoff --> [*]: SIP REFER (VoIP) or Simulated WebRTC HND-xxxx
```

### Key Deterministic Safety Invariants
1. **Strict Single-Step Information Hiding:** `SopEngine.get_step(sop_id, step_number)` returns **only** the single requested step dictionary. Future steps (`step_number + 1..N`) are never included in the tool response, physically preventing the LLM from reading multiple steps ahead or skipping checks.
2. **State Synchrony:** `classify_intent` updates `CallSessionState` + `calls` row first; every action tool immediately follows (`find_troubleshooting_sop`, `advance_sop_step`, `log_suggestion`, `search_faq`, `transfer_to_human`) and publishes state atomically to SQLite, `support.state` LiveKit Data Channel, and `/api/internal/events`.
3. **Dual-Mode Escalation Routing:** When `is_sip_call == True`, `SupportAgent.transfer_to_human` first speaks a 1-sentence transfer announcement before calling LiveKit `TransferSIPParticipantRequest` (`SIP REFER`); for local WebRTC callers (`is_sip_call == False`), it records `mode="simulated"` (`HND-xxxx`) with `steps_tried_json` intact so operators can inspect the exact escalation state in the UI.

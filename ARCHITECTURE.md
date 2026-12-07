# Architecture — Bilingual Customer Support Voice Agent

This document describes the runtime topology, component responsibilities, interfaces, storage schema, and GPU/CPU deployment layout of the **Bilingual AI Customer Support Voice Agent**.

---

## 1. System Topology

```mermaid
flowchart LR
    subgraph Client["Caller & Operator UI"]
        Browser["WebRTC Browser (Edge / Chrome)\nVertoUI React SPA (:8080)"]
        SIP["Standby PBX / VoIP Trunk\n(UDP/TCP 5060, RTP 10000-10050)"]
    end

    subgraph Media["Docker Media Plane"]
        LiveKit["LiveKit Server\nWS :7880 · TCP :7881 · UDP :7882"]
        Redis["Redis\n:6379"]
        SipBridge["livekit-sip\n(--profile sip)"]
        LiveKit <--> Redis
        SipBridge <--> LiveKit
        SipBridge <--> Redis
    end

    subgraph Control["Backend & Worker Plane (Python 3.11)"]
        Backend["FastAPI Backend (:8080)\nJWT / REST / WS Bus / Static SPA"]
        DB[("SQLite WAL\ndata/support.db")]
        YAML[("Knowledge YAML\ndata/sops/*.yaml · data/faqs.yaml")]
        Worker["LiveKit Agent Worker\n(agent/main.py: support-agent)"]
    end

    subgraph Inference["Local AI Inference"]
        VoiceGW["services/voicegw (:8000)\nVAD · cohere-asr/faster-whisper · omnivoice/piper"]
        LLM["Pluggable LLM (:1234/v1)\nLM Studio qwen/qwen3-4b-2507"]
    end

    Browser <-- "WebRTC Audio + DataChannel (support.state)" --> LiveKit
    Browser <-- "HTTP REST + WS (/ws/events)" --> Backend
    SIP -. "SIP / RTP (when enabled)" .-> SipBridge
    LiveKit <-- "WebRTC Worker Session" --> Worker
    Worker -- "POST /v1/audio/transcriptions\nPOST /v1/audio/speech" --> VoiceGW
    Worker -- "POST /v1/chat/completions" --> LLM
    Worker -- "Direct async writes" --> DB
    Worker -- "Fallback POST /api/internal/events" --> Backend
    Worker --> YAML
    Backend --> DB
    Backend --> YAML
```

---

## 2. Service & Port Inventory

| Component | Entry Point | Bind / Ports | Role |
| :--- | :--- | :--- | :--- |
| **Redis** | [`docker-compose.yml`](docker-compose.yml) | `127.0.0.1:6379` | LiveKit state/room coordination |
| **LiveKit Server** | [`docker-compose.yml`](docker-compose.yml) | `127.0.0.1:7880`, `7881`, `7882/udp` | WebRTC SFU, ICE/UDP media routing, agent dispatch |
| **LiveKit SIP** *(standby)* | `docker compose --profile sip up -d` | `5060/udp+tcp`, `10000-10050/udp` | Optional SIP/RTP PBX bridge (`sip/SIP_INTEGRATION_GUIDE.md`) |
| **voicegw Gateway** | [`services/voicegw/src/voicegw/cli.py`](services/voicegw/src/voicegw/cli.py) | `127.0.0.1:8000` | Warm STT/TTS/VAD singleton + OpenAI-compatible audio HTTP API |
| **LM Studio (LLM)** | External OpenAI-compat server | `127.0.0.1:1234/v1` | Tool-calling dialogue brain (`qwen/qwen3-4b-2507`) |
| **FastAPI Backend** | [`backend/app.py`](backend/app.py) | `127.0.0.1:8080` | LiveKit JWT issuance, REST admin API, WS event bus, VertoUI static host |
| **LiveKit Agent Worker** | [`agent/main.py`](agent/main.py) | Connects outbound to `:7880` (`HTTP :8081`) | Real-time voice session orchestration, SOP/FAQ/handoff tools |
| **Vite Dev Server** *(dev only)* | [`web/vite.config.ts`](web/vite.config.ts) | `localhost:5173` | React HMR + proxy (`/api`, `/ws`) to `:8080` |

---

## 3. Layer Responsibilities

### 3.1 Frontend Layer (`web/`)
Built with React, TypeScript, Vite, React Router, bundled `livekit-client`, and offline vendored VertoUI packages (`@vertowave-products/ui` and `@vertowave-products/icons` in `web/vendor/vertoui/`). Production artifacts compile to `web/dist/` and are served directly by FastAPI on `:8080`.

- **Application Shell & Navigation ([`web/src/App.tsx`](web/src/App.tsx)):** Renders a collapsible `Sidebar` with global health `Banner` alerts when FastAPI, `voicegw`, or LiveKit is unreachable. Exposes five routes:
  - `/` (`VoiceConsole.tsx`): Live WebRTC call controller, microphone input `<Select>` (`localStorage` key `'voice-agent:selected-mic-id'`, fallback on `OverconstrainedError`/`NotFoundError`), active mic label, `Stereo Mix` warning, `3.5s` zero-signal alert, `AudioVisualizer` (`AudioContext.resume()` + `AnalyserNode`), live triage/SOP stepper, live bilingual transcript, and tool call latency log.
  - `/calls` (`CallsPage.tsx`): Searchable, filterable (`Intent`, `Language`) table of recorded calls with a `SidePanel` showing room metadata, recorded transcript replay, and tool execution trace.
  - `/suggestions` (`SuggestionsPage.tsx`): Logged caller feature requests/feedback filtered by category, priority, and webhook delivery status.
  - `/handoffs` (`HandoffsPage.tsx`): Two tabs (`Handoffs` and `Troubleshooting tickets`) showing human transfers (`SIP REFER` vs `Simulated`), steps attempted prior to escalation, and ticket resolution status.
  - `/knowledge` (`KnowledgePage.tsx`): Read/search inspector for `Troubleshooting SOPs` and `General FAQs`.
- **Dual-Path Event Synchronization ([`web/src/components/VoiceConsoleContext.tsx`](web/src/components/VoiceConsoleContext.tsx)):** Subscribes simultaneously to the LiveKit Data Channel (`topic="support.state"`) during active calls and to `/ws/events` over WebSocket, deduplicating events in `seenEventsRef` and refreshing `/api/health` every 15 seconds.

### 3.2 Control Backend & Persistence (`backend/`)
- **REST + WebSocket API ([`backend/app.py`](backend/app.py)):**
  - `POST /api/token`: Generates room `test-call-<8hex>` (`call_id=CALL-<8HEX>`), embeds `RoomAgentDispatch(agent_name=settings.agent_name)` in the LiveKit JWT, and initializes the call record in SQLite.
  - `GET /api/health`: Runs concurrent probes (`asyncio.gather`) against `voicegw /healthz`, LLM `/models`, LiveKit HTTP `:7880`, and reports counts of loaded SOPs/FAQs.
  - Read endpoints: `GET /api/calls`, `GET /api/calls/{call_id}`, `GET /api/suggestions`, `GET /api/tickets`, `GET /api/handoffs`, `GET /api/sops`, `GET /api/faqs`.
  - Event ingestion & broadcast: `POST /api/internal/events` and `WS /ws/events` (`ConnectionManager`).
- **SQLite WAL Store ([`backend/db.py`](backend/db.py)):**
  - `calls`: Per-session state (`call_id`, `room_name`, `caller_identity`, `is_sip_call`, `detected_language`, `intent`, `active_sop_id`, `current_step`, `status`, `summary`, timestamps).
  - `call_events`: Chronological audit stream (`state.updated`, `transcript.entry`, `tool.call`, `handoff.sip`, `handoff.simulated`).
  - `troubleshooting_tickets` (`TKT-0001+`): Outcomes from resolved or exhausted SOP runs.
  - `suggestions` (`SUG-0001+`): Categorized caller feedback + webhook status.
  - `handoffs` (`HND-0001+`): Escalation records including serialized `steps_tried_json`.

### 3.3 Agent Worker (`agent/`)
- **Worker Lifecycle ([`agent/main.py`](agent/main.py)):**
  - Bounds native BLAS pools (`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`) on Windows to prevent worker thread commit exhaustion.
  - `prewarm` eagerly imports heavy OpenAI SDK submodules, preloads Silero VAD (`min_speech_duration=0.25s`, `min_silence_duration=0.60s`, `prefix_padding_duration=0.20s`), and validates `voicegw /healthz`.
  - Per call (`entrypoint`), joins the room, detects WebRTC vs `PARTICIPANT_KIND_SIP` caller identity, builds `SupportLogic` + `SupportAgent`, and runs `AgentSession` with `allow_interruptions=True`, `min_endpointing_delay=1.2`, and `max_endpointing_delay=4.5`.
- **Voice Pipeline Integration ([`agent/voicegw_client.py`](agent/voicegw_client.py)):**
  - `openai.STT(..., use_realtime=False, vad=vad)` sends VAD-segmented user turns to `http://127.0.0.1:8000/v1/audio/transcriptions`.
  - `openai.TTS(..., sample_rate=24000, response_format="pcm")` streams 24 kHz PCM audio from `/v1/audio/speech`.
  - `openai.LLM(..., extra_body={"reasoning_effort": "none"})` calls LM Studio without thinking-token overhead.
- **Knowledge & Tool Suite ([`agent/sop_engine.py`](agent/sop_engine.py), [`agent/tools.py`](agent/tools.py), [`agent/state.py`](agent/state.py)):**
  - Loads YAML playbooks (`data/sops/*.yaml`) and FAQs (`data/faqs.yaml`).
  - Exposes six `@function_tool` methods on `SupportAgent`: `classify_intent`, `find_troubleshooting_sop`, `advance_sop_step`, `log_suggestion`, `search_faq`, and `transfer_to_human`.
  - Every tool call runs through `SupportLogic._timed()` to record latency and publish live updates to SQLite, the LiveKit Data Channel, and `/api/internal/events`.

### 3.4 Speech Gateway (`services/voicegw/`)
- **`VoiceCore` Singleton ([`services/voicegw/src/voicegw/core.py`](services/voicegw/src/voicegw/core.py)):**
  - Holds one warm instance each of active STT, TTS, alternate TTS fallback, VAD (`SileroVad` with `EnergyVad` fallback), `VoiceRegistry` ([`voices.py`](services/voicegw/src/voicegw/engines/voices.py)), and `LexiconManager` ([`services/voicegw/voices/lexicon.json`](services/voicegw/voices/lexicon.json)).
  - Serializes STT and TTS safely (separate locks in `SHARED` VRAM residency; single shared lock + active GPU swapping in `EXCLUSIVE` residency).
  - Applies `use_kernels=False` in [`cohere_asr.py`](services/voicegw/src/voicegw/engines/cohere_asr.py) and [`omnivoice_tts.py`](services/voicegw/src/voicegw/engines/omnivoice_tts.py) for Windows compatibility (bypassing `triton` Hub kernels).

---

## 4. Real-Time Conversation Data Flow

```mermaid
sequenceDiagram
    participant U as Caller (Edge WebRTC)
    participant B as Backend (:8080)
    participant LK as LiveKit (:7880)
    participant A as Agent Worker (agent/main.py)
    participant V as voicegw (:8000)
    participant L as LM Studio (:1234)
    participant D as SQLite (data/support.db)

    U->>B: POST /api/token (caller_name)
    B->>D: upsert_call(status="token_issued")
    B-->>U: LiveKit JWT + room_name + call_id
    U->>LK: Connect + publish Microphone AudioTrack
    LK->>A: Dispatch job -> entrypoint()
    A->>D: upsert_call(status="active")
    A->>V: POST /v1/audio/speech (GREETING_INSTRUCTION)
    V-->>A: 24 kHz streaming PCM chunks (urgent=True)
    A-->>U: Greeting audio + DataChannel transcript.entry

    U->>LK: Spoken Arabic/English audio frames
    LK->>A: Room audio stream -> Silero VAD segment
    A->>V: POST /v1/audio/transcriptions (file + language)
    V->>V: SileroVad gate_audio() + cohere-asr / faster-whisper
    V-->>A: Transcript JSON
    A->>L: ChatCompletion + tool definitions
    L-->>A: tool_calls: classify_intent + action tool
    A->>D: Sync state / ticket / suggestion / handoff
    A-->>U: DataChannel (state.updated + tool.call)
    A->>V: POST /v1/audio/speech (stream=true)
    V-->>A: Lexicon + StreamingChunker -> 24 kHz PCM
    A-->>U: Agent voice reply + transcript.entry
```

---

## 5. Dual-Mode Human Escalation (`transfer_to_human`)

`SupportLogic.transfer_to_human` inspects `CallSessionState.is_sip_call` (`PARTICIPANT_KIND_SIP` detection in [`agent/main.py`](agent/main.py)):

1. **SIP/VoIP Caller (`is_sip_call == True`)**: Calls `default_sip_transfer` (`livekit.api.sip.transfer_sip_participant` with `play_dialtone=True`), logs `HND-xxxx` with `mode="sip_refer"`, updates `calls.status` to `handoff_initiated` (or `handoff_failed`), and emits `handoff.sip`.
2. **WebRTC Test Caller (`is_sip_call == False`)**: Skips PBX SIP REFER, persists `HND-xxxx` with `mode="simulated"` and complete `steps_tried_json`, updates `calls.status` to `handoff_simulated`, emits `handoff.simulated` so the UI displays the warning alert Banner, and instructs the LLM to summarize the escalation verbally to the caller.


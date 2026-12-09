# Bilingual AI Customer Support Voice Agent (`LiveKit` + `voicegw`, VoIP-Ready)

End-to-end **Bilingual (Arabic Egyptian/MSA + English + Code-Switching)** real-time voice customer support agent built with **LiveKit Server**, **LiveKit Agents (Python)**, **LiveKit SIP (standby)**, a local **`services/voicegw`** speech gateway (`cohere-asr` / `faster-whisper` + `omnivoice` / `piper`), **LM Studio (`qwen/qwen3-1.7b`)**, and a **FastAPI + SQLite (WAL)** backend serving a **VertoUI (React + TypeScript + Vite)** WebRTC console & inspector.

- System architecture details: [`ARCHITECTURE.md`](ARCHITECTURE.md)
- Core algorithms & state machines: [`ALGORITHM.md`](ALGORITHM.md)
- Implementation status & milestones: [`PROGRESS.md`](PROGRESS.md)
- VoIP / SIP trunk integration guide: [`sip/SIP_INTEGRATION_GUIDE.md`](sip/SIP_INTEGRATION_GUIDE.md)

---

## High-Level Architecture

- **`services/voicegw/` (`127.0.0.1:8000`)**: Self-contained OpenAI-compatible speech gateway providing `/v1/audio/transcriptions` (mandatory Silero VAD gating + `cohere-asr` or `faster-whisper`), `/v1/audio/speech` (streaming 24 kHz PCM / WAV / Opus / MP3 / FLAC / AAC with `urgent=True` first-chunk acceleration + pronunciation lexicon `services/voicegw/voices/lexicon.json`), `/v1/voices`, and `/healthz`.
- **LiveKit Server + Redis (`docker-compose.yml`)**: Local WebRTC media router (`ws://127.0.0.1:7880`) backed by Redis (`127.0.0.1:6379`), plus an optional `livekit-sip` container under `--profile sip` for PBX/VoIP trunks.
- **Pluggable LLM (`http://127.0.0.1:1234/v1`)**: Defaults to `qwen/qwen3-1.7b` in LM Studio with `LLM_REASONING_EFFORT=none` for low-latency structured tool calling. Works with any OpenAI-compatible API via `.env`.
- **Support Agent Worker (`agent/main.py`)**: LiveKit Agents worker (`support-agent`) orchestrating Silero VAD (`0.25 s` min speech, `0.60 s` min silence), barge-in (`allow_interruptions=True`), STT-tolerant turn endpointing (`min_endpointing_delay=1.2`, `max_endpointing_delay=4.5`), intent classification, strict one-step-at-a-time SOP guidance, suggestion logging, FAQ retrieval, and dual-mode human handoff (`sip_refer` for VoIP calls or `simulated` handoff + full summary for WebRTC callers).
- **FastAPI Backend & VertoUI Web App (`127.0.0.1:8080`)**: Issues scoped LiveKit room JWTs (`POST /api/token`), persists calls/events/tickets/suggestions/handoffs in `data/support.db`, broadcasts real-time updates over WebSocket (`/ws/events`) alongside the LiveKit Data Channel (`support.state`), and serves the 5-page React SPA from `web/dist/` (`Voice console`, `Call history`, `Suggestions`, `Handoffs & tickets`, `SOPs & FAQs`).

---

## Hardware & VRAM Presets (RTX 4050 Laptop · 6141 MiB VRAM)

Because an RTX 4050 Laptop GPU has **6 GiB VRAM**, you can run either of two tested layouts:

1. **GPU Speech + Split-LLM Preset (Current `.env` Setup):**
   - **LM Studio (`qwen/qwen3-1.7b`)**: Load with partial GPU offload (e.g., `--gpu 0.2`, `-c 4096`) or CPU/cloud LLM so ~3.9–5.0 GiB VRAM remains available.
   - **`voicegw` (`VOICEGW_PROFILE=gpu`)**:
     - `VOICEGW_ASR_ENGINE=cohere-asr` (`CohereLabs/cohere-transcribe-arabic-07-2026`, `nf4/bfloat16`, ~`1413 MiB` VRAM, gated model requiring `HF_TOKEN`).
     - `VOICEGW_TTS_ENGINE=omnivoice` (`k2-fsa/OmniVoice`, `float16`, ~`1937 MiB` VRAM, `ar-eg` default/cloned voices).
     - `VOICEGW_MIN_VRAM_MIB=3000` and `VOICEGW_RESIDENCY=auto` so both voice models stay resident together in `shared` residency (~`5.4–5.7 GiB` total card usage with LM Studio `--gpu 0.2`).
2. **CPU Speech + Full-GPU LLM Preset (`.env.example` Default):**
   - Set `VOICEGW_PROFILE=cpu`, `VOICEGW_ASR_ENGINE=faster-whisper` (`small`, `VOICEGW_DEFAULT_LANGUAGE=auto` for Arabic + English code-switching), and `VOICEGW_TTS_ENGINE=piper` (`0 MiB` VRAM), leaving full GPU memory to LM Studio.

### Windows & Commercial Notes
- **Windows `triton` & Hugging Face Cache:** Both [`cohere_asr.py`](services/voicegw/src/voicegw/engines/cohere_asr.py) and [`omnivoice_tts.py`](services/voicegw/src/voicegw/engines/omnivoice_tts.py) pass `use_kernels=False` to `from_pretrained()` so `transformers` does not attempt to load `triton` Hub kernels on Windows. Keep `HF_HUB_DISABLE_XET=1` in `.env` to avoid Xet download stalls; if system drive `C:` is low on space, an NTFS Directory Junction can redirect specific `huggingface/hub` model folders to `D:\hf_cache`.
- **Commercial TTS Licensing:** `omnivoice` weights carry a `CC-BY-NC` license. For commercial production, switch `VOICEGW_TTS_ENGINE` to `piper` or `commercial-tts` and configure `VOICEGW_COMMERCIAL_TTS_URL` / `VOICEGW_COMMERCIAL_TTS_API_KEY` in `.env`.

---

## Quick Start

### 1. Environment Setup
```powershell
uv venv .venv --python 3.11
uv pip install --python .\.venv\Scripts\python.exe --index-strategy unsafe-best-match `
  -e .\services\voicegw[gpu,cpu,dev] -e .[dev] --extra-index-url https://download.pytorch.org/whl/cu124
copy .env.example .env

# Optional: build frontend bundle manually (start_all.ps1 / start_all.sh auto-build if web/dist is missing)
pnpm --dir web install
pnpm --dir web build
```
If using `cohere-asr` (`CohereLabs/cohere-transcribe-arabic-07-2026`), set `HF_TOKEN` in `.env` and set `VOICEGW_PROFILE=gpu`, `VOICEGW_ASR_ENGINE=cohere-asr`, `VOICEGW_TTS_ENGINE=omnivoice`, `VOICEGW_MIN_VRAM_MIB=3000`.

### 2. Start LM Studio
1. Open **LM Studio**, load **`qwen/qwen3-1.7b`** (e.g., `--gpu 0.2 -c 4096` when running GPU `voicegw` concurrently on 6 GB VRAM), and start the local OpenAI-compatible server on **`http://127.0.0.1:1234`**.

### 3. Launch the Full Stack
**Windows (PowerShell):**
```powershell
.\scripts\start_all.ps1
```
**Linux / macOS:**
```bash
chmod +x scripts/start_all.sh
./scripts/start_all.sh
```
Open **`http://127.0.0.1:8080`**, choose your real microphone (e.g., **Microphone Array** rather than **Stereo Mix**) in **Microphone input**, click **Start test call**, wait for the greeting to finish, and speak. The console also warns automatically if `Stereo Mix` is active or if no microphone signal is detected for 3.5 seconds.

For frontend development with Vite HMR:
```powershell
pnpm --dir web dev   # serves on :5173 and proxies /api and /ws to 127.0.0.1:8080
```

---

## Running Tests, Typechecks & Lint

```powershell
# Support agent, SOP engine, handoff, and FastAPI backend tests
.\.venv\Scripts\pytest.exe tests -q

# Preserved voicegw unit & contract tests
.\.venv\Scripts\pytest.exe services\voicegw\tests -q

# VertoUI design-system lint, TypeScript build check, and production bundle
pnpm --dir web check
pnpm --dir web build

# Python lint
.\.venv\Scripts\ruff.exe check agent backend tests
```

---

## Optional: Test Tiny Voca Egyptian TTS

Tiny Voca runs in an optional CPU-only Linux container because its Egyptian
phonemizer needs a custom eSpeak build. The first build downloads the pinned
upstream model and CPU PyTorch and can take several minutes. Docker Desktop
must be running. From the project root:

```powershell
docker compose --profile tiny-voca up -d --build tiny-voca
docker compose ps tiny-voca
```

Wait until `tiny-voca` is healthy. For a local gateway, set in `.env`:

```dotenv
VOICEGW_TTS_ENGINE=tiny-voca
VOICEGW_TTS_VOICE=arzcs_female
VOICEGW_TINY_VOCA_URL=http://127.0.0.1:8002
```

Use `arzcs_male` for the other voice. `default` maps to the female voice; the
OmniVoice design and clone voices cannot be used with Tiny Voca. Restart the
gateway and agent (or restart `scripts/start_all.ps1`), then start a call.
Check `http://127.0.0.1:8000/healthz`: the TTS engine should be `tiny-voca`.
The gateway sends original text to Tiny Voca, bypassing its OmniVoice lexicon,
to preserve English words and the Egyptian article `الـ`.

To switch back, set `VOICEGW_TTS_ENGINE=omnivoice` and
`VOICEGW_TTS_VOICE=default`, then restart the gateway and agent. Stop only the
optional sidecar with `docker compose --profile tiny-voca stop tiny-voca`.
Tiny Voca has two fixed voices, no cloning, and its model card cautions about
long English-only text. Its model/code are Apache-2.0, but its required
eSpeak fork is GPL-3.0; review both licenses before distribution.
The sidecar returns each synthesis request as a complete PCM buffer, so its
time to first audio is not the same as true streaming synthesis.

If `voicegw` runs on a separate VM, set `VOICEGW_TINY_VOCA_URL` in the VM's
gateway environment to the laptop's reachable address (for example,
`http://192.168.30.13:8002`). Bind the sidecar only to the required network
interface and restrict inbound port 8002 to the VM in the firewall. On the
laptop, set `VOICEGW_TTS_ENGINE=tiny-voca` and `VOICEGW_TTS_VOICE=arzcs_female`
in `.env`; restart the VM gateway with the sidecar URL and Tiny Voca engine,
then restart the laptop agent worker.

---

## Optional: Remote GPU VM for Speech (ASR + TTS)

Run `voicegw` on a separate Windows GPU machine and keep the backend, agent worker, LiveKit and Redis on the laptop.

**On the VM** (from `services\voicegw`; `scripts\setup_vm.ps1` installs Python 3.11 and the venv and reads `HF_TOKEN` from the repo `.env`):

```powershell
.\.venv\Scripts\Activate.ps1
$env:VOICEGW_ASR_ENGINE="cohere-asr-2"; $env:VOICEGW_TTS_ENGINE="supertonic"; $env:VOICEGW_TTS_VOICE="st_m2"; $env:VOICEGW_DEFAULT_LANGUAGE="ar"
voicegw serve --host 0.0.0.0 --port 8000
```

For an existing VM venv, after pulling these changes, install the CUDA-enabled ONNX Runtime through the GPU extra (this replaces the CPU-only package):

```powershell
pip uninstall -y onnxruntime
pip install -e ".[gpu,voxcpm,supertonic]" --extra-index-url https://download.pytorch.org/whl/cu124
```

In the gateway log, confirm Supertonic reports `cuda:0` and `CUDAExecutionProvider`. GPU profile startup now fails clearly if that provider is unavailable instead of silently running Supertonic on CPU.

The gateway has **no authentication**; only expose it on a trusted network.

**On the laptop**, point `.env` at the VM (`VOICEGW_HEALTH_URL`, STT/TTS base URLs) and set `VOICEGW_TTS_VOICE` to a voice the VM's active TTS engine supports (otherwise `/v1/audio/speech` returns 400 and the agent stays silent). `scripts\start_all.ps1` skips the local gateway when `VOICEGW_HEALTH_URL` is remote.

### Engines
| Kind | Engine id | Notes |
|---|---|---|
| STT | `cohere-asr` | Cohere Transcribe Arabic (default GPU) |
| STT | `cohere-asr-2`, `cohere-asr-2-nano` | Cohere Transcribe 2 (needs transformers main; hub kernels are disabled automatically because Windows has no `triton`) |
| TTS | `omnivoice` | Description voices (`female_msa`, `male_deep`, `narrator_en`) and clone voice `TEST` |
| TTS | `voxcpm2` | Description and clone voices; slower for clones |
| TTS | `supertonic` | ONNX Runtime CUDA in the GPU profile (requires `onnxruntime-gpu`); CPU in the CPU profile. Fixed presets `st_f1`–`st_f5`, `st_m1`–`st_m5` (and `default`) |
| TTS | `tiny-voca` | Egyptian, `arzcs_*` voices, needs sidecar |

### Voice picker & runtime TTS switching
Open `http://<gateway>:8000/voices` to audition voices, play all, and switch the active TTS engine without restarting (`GET /v1/tts/engines`, `POST /v1/tts/engine`). A first switch to an engine not in the HF cache downloads its weights.

---

## Egyptian Arabic Replies

The system prompt in `agent/prompts.py` instructs the LLM to answer all Arabic in spoken Egyptian colloquial (عامية مصرية), not MSA, while keeping technical terms in English. Small LLMs may still drift to MSA; use a larger model if needed. Set `VOICEGW_DEFAULT_LANGUAGE=ar` for better Arabic ASR accuracy than `auto`.

## Diagnosing Reply Latency

The agent worker logs per-call timing metrics. Look for `Turn timing` (end-of-utterance and transcription delays), `LLM timing` (total generation and time to first token), and `TTS timing` (total synthesis and time to first audio). These values identify which stage is taking time; TTS may begin while the LLM is still generating, so do not simply add the LLM and TTS totals to estimate when speech starts.

---

## VoIP / SIP Standby Setup (Later)

See [`sip/SIP_INTEGRATION_GUIDE.md`](sip/SIP_INTEGRATION_GUIDE.md) for PBX trunk templates (`sip/`), `docker compose --profile sip up -d`, and `python scripts/setup_sip.py`.

# VoIP / PBX SIP Integration Guide

This repository ships with the **LiveKit SIP bridge** (`livekit-sip`) pre-configured on standby (`profiles: ["sip"]` in `docker-compose.yml`). Local browser testing runs without SIP enabled; connecting a real VoIP provider or on-prem PBX (Asterisk, FreePBX, 3CX, Twilio, Telnyx) takes only the steps below.

---

## 1. PBX / SIP Trunk Requirements
1. **Audio Codecs:** Enable **G.711 PCMU (`ulaw`)** and/or **PCMA (`alaw`)** (Opus optional).
2. **SIP REFER (Call Transfer):** Enable **SIP REFER** on your PBX/carrier trunk so `transfer_to_human` can perform cold transfers (`TransferSIPParticipantRequest`) to `SIP_DEFAULT_TRANSFER_TARGET`.
3. **Firewall / NAT Ports:**
   - SIP Signaling: `5060/udp` and `5060/tcp`
   - RTP Media: `10000-10050/udp` (expand `rtp_port` in `livekit/sip.yaml` and `docker-compose.yml` to `10000-20000/udp` for high concurrent call volume on Linux with `network_mode: host`).
4. **Public IP (Cloud / NAT Deployments):**
   - Set `use_external_ip: true` in `livekit/sip.yaml` and `livekit/livekit.yaml` when deployed behind a public IP.

---

## 2. Configure `.env`
Fill in the SIP section of `.env`:
```dotenv
SIP_TRUNK_NAME=support-pbx-inbound
SIP_INBOUND_NUMBERS=+201000000000
SIP_ALLOWED_ADDRESSES=203.0.113.10/32
SIP_AUTH_USER=your_sip_username
SIP_AUTH_PASSWORD=your_sip_password
SIP_DEFAULT_TRANSFER_TARGET=sip:100@pbx.example.com
```
*(Comma-separate multiple numbers or CIDR blocks in `SIP_INBOUND_NUMBERS` and `SIP_ALLOWED_ADDRESSES`.)*

---

## 3. Start LiveKit with SIP Profile
```powershell
docker compose --profile sip up -d
```

---

## 4. Register Inbound Trunk & Dispatch Rule
Preview the rendered configuration first:
```powershell
.\.venv\Scripts\python.exe scripts\setup_sip.py --dry-run
```

Then provision LiveKit SIP:
```powershell
.\.venv\Scripts\python.exe scripts\setup_sip.py
```

`setup_sip.py` creates:
1. An **Inbound SIP Trunk** matching `SIP_INBOUND_NUMBERS` / `SIP_ALLOWED_ADDRESSES` / digest credentials.
2. A **SIP Dispatch Rule** placing each caller into an isolated room (`call-<caller>-...`) and dispatching the `support-agent` worker automatically.

---

## 5. Verify End-to-End
1. Start `services/voicegw`, `backend/app.py`, and `agent/main.py`.
2. Dial your DID number from a phone or softphone.
3. Confirm in the Web Inspector (`http://127.0.0.1:8080`) that the call appears with `is_sip_call = 1`.
4. Ask *"عايز أكلم موظف"* or *"transfer me to an agent"* and verify LiveKit sends a `SIP REFER` to `SIP_DEFAULT_TRANSFER_TARGET`.


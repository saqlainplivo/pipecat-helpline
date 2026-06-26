# pipecat-helpline

A production-ready **multilingual AI voice helpline bot** built with [Pipecat](https://github.com/pipecat-ai/pipecat), [Plivo](https://www.plivo.com/), [Sarvam AI](https://www.sarvam.ai/), and [Groq](https://groq.com/). The bot answers inbound calls and places outbound calls, speaks naturally in **English, Hindi, and Tamil**, and switches languages in real time based on what the caller says.

Deployed as "Priya" — a virtual assistant for TechNova Solutions (Bengaluru).

---

## Features

- **Inbound & outbound calls** via Plivo WebSocket streaming
- **Real-time multilingual support** — EN / HI / TA, auto-detected per utterance
- **Voice Activity Detection** (Silero VAD) with interruption handling
- **Provider-agnostic LLM / STT / TTS** — swap via a single `.env` variable
- **Automatic provider fallback chains** — if Groq is down, falls back to Gemini, then Nemotron
- **Language-adaptive TTS voices** — different feminine voices per language (Sarvam)
- **Call transcript logging** — full JSONL log per call with resolution tagging
- **Static web dashboard** — live status, outbound dialler, call history viewer

---

## Architecture

### High-Level System Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                         PSTN / Caller                               │
└───────────────────────────────┬─────────────────────────────────────┘
                                │  Voice call (PSTN)
                                ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        Plivo Platform                               │
│                                                                     │
│   POST /plivo/answer ──► Returns <Stream> XML with WebSocket URL    │
│                                                                     │
│   Bidirectional mulaw audio (8 kHz) over WebSocket                  │
└───────────────────────────────┬─────────────────────────────────────┘
                                │  wss://host/ws
                                ▼
┌─────────────────────────────────────────────────────────────────────┐
│                     FastAPI Application                             │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │                    Pipecat Pipeline                          │   │
│  │                                                              │   │
│  │  Plivo Transport Input                                       │   │
│  │        │                                                     │   │
│  │        ▼                                                     │   │
│  │  VAD Processor  ← Silero Voice Activity Detection           │   │
│  │        │                                                     │   │
│  │        ▼                                                     │   │
│  │  STT Service    ← Sarvam (saarika:v2.5) / Deepgram          │   │
│  │        │                                                     │   │
│  │        ▼                                                     │   │
│  │  Language Tracker  ← Unicode regex + STT metadata           │   │
│  │        │           → Emits TTS voice-swap on change         │   │
│  │        ▼                                                     │   │
│  │  LLM Aggregator + LLM Service                               │   │
│  │        │           ← Groq (llama-3.3-70b) / Gemini /        │   │
│  │        │              Nemotron                              │   │
│  │        ▼                                                     │   │
│  │  TTS Service    ← Sarvam (bulbul:v3) / ElevenLabs /         │   │
│  │        │           Cartesia / Gemini TTS / EdgeTTS          │   │
│  │        ▼                                                     │   │
│  │  Call Logger    ← Writes JSONL transcript + metadata        │   │
│  │        │                                                     │   │
│  │        ▼                                                     │   │
│  │  Plivo Transport Output                                      │   │
│  │                                                              │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  REST API:  /health  /status  /logs  /call/outbound                 │
│  Static UI: /  (index.html — dashboard)                             │
└─────────────────────────────────────────────────────────────────────┘
```

---

### Pipecat Frame Flow

Every piece of data in Pipecat is a **Frame** that flows downstream through processors. Here is what happens for a single caller utterance:

```
  Plivo WebSocket (mulaw audio bytes)
          │
          │  AudioRawFrame (8 kHz, 16-bit PCM)
          ▼
  ┌─────────────────┐
  │  VAD Processor  │  ─── detects speech start/stop
  └────────┬────────┘
           │  UserStartedSpeakingFrame / UserStoppedSpeakingFrame
           ▼
  ┌─────────────────┐
  │   STT Service   │  ─── Sarvam Websocket STT
  └────────┬────────┘
           │  TranscriptionFrame { text, language }
           ▼
  ┌──────────────────────┐
  │   Language Tracker   │  ─── detects "hi" / "ta" / "en"
  └──────────┬───────────┘      emits TTSUpdateSettingsFrame upstream
             │  TranscriptionFrame (pass-through)
             ▼
  ┌─────────────────────────┐
  │  LLM User Aggregator    │  ─── accumulates utterances
  └──────────┬──────────────┘
             │  LLMMessagesFrame
             ▼
  ┌─────────────────┐
  │   LLM Service   │  ─── streaming token generation (Groq)
  └────────┬────────┘
           │  TextFrame (streamed tokens)
           ▼
  ┌─────────────────┐
  │   TTS Service   │  ─── Sarvam bulbul:v3 (pavithra / meera / anushka)
  └────────┬────────┘
           │  AudioRawFrame
           ▼
  ┌─────────────────┐
  │   Call Logger   │  ─── records turn to in-memory transcript
  └────────┬────────┘
           │  AudioRawFrame
           ▼
  Plivo WebSocket (mulaw audio sent to caller)
```

---

### Language Detection & Voice Switching

The `LanguageTracker` processor fires on every `TranscriptionFrame` and uses a two-tier detection strategy:

```
TranscriptionFrame received
         │
         ├─► Does STT provide an explicit language field?
         │         │
         │         └─ YES → map to "hi" / "ta" / "en"
         │
         └─► No STT field — scan text with Unicode regex:
                   [\u0900-\u097F]  ──► Hindi (Devanagari)
                   [\u0B80-\u0BFF]  ──► Tamil
                   default           ──► English

   Language changed?
         │
         └─ YES ─► emit TTSUpdateSettingsFrame
                        └── Sarvam: { voice_id: "meera" | "anushka" | "pavithra" }
                        └── LLM system prompt already instructs: reply in caller's language
```

---

### Provider Fallback Chains

When `LLM_PROVIDER=auto` or `TTS_PROVIDER=auto`, the system tries providers in order until one succeeds:

```
LLM fallback chain:
  groq  ──►  gemini  ──►  nemotron

TTS fallback chain:
  elevenlabs  ──►  sarvam  ──►  gemini_tts  ──►  edge_tts

STT:  sarvam  (Deepgram available as explicit override)
```

Each provider is skipped if its API key is absent. A warning is logged for each failure before the next is tried.

---

### Outbound Call Flow

```
  POST /call/outbound  { "to": "+919876543210" }
          │
          ▼
  Plivo REST API  →  call queued
          │
          │  (call connects)
          ▼
  POST /plivo/answer  (Plivo callback)
          │
          ▼
  Returns <Stream> XML  →  Plivo opens WebSocket to /ws
          │
          ▼
  Full pipeline starts  →  Priya greets the called party
```

---

### Web Dashboard

```
  ┌─────────────────────────────────────────────────┐
  │              TechNova Helpline Dashboard        │
  │                                                 │
  │  Status                                         │
  │  ┌─────────┬──────────────────────────────────┐ │
  │  │ Server  │ ● Online                         │ │
  │  │ LLM     │ groq                             │ │
  │  │ STT     │ sarvam                           │ │
  │  │ TTS     │ sarvam                           │ │
  │  └─────────┴──────────────────────────────────┘ │
  │                                                 │
  │  Outbound Call                                  │
  │  ┌──────────────────────────────┐ ┌───────────┐ │
  │  │ +91 98765 43210              │ │ 📞 Call   │ │
  │  └──────────────────────────────┘ └───────────┘ │
  │                                                 │
  │  Recent Calls                                   │
  │  ┌──────────┬──────┬──────┬──────────┬────────┐ │
  │  │ Time     │ Lang │ Dur  │ Status   │ Detail │ │
  │  ├──────────┼──────┼──────┼──────────┼────────┤ │
  │  │ 19:34:17 │ hi   │ 45s  │ 🟢 ok   │ show   │ │
  │  │ 18:22:01 │ en   │ 78s  │ 🟡 cb   │ show   │ │
  │  └──────────┴──────┴──────┴──────────┴────────┘ │
  └─────────────────────────────────────────────────┘
```

---

## Providers at a Glance

| Layer | Provider | Model | Env Key |
|-------|----------|-------|---------|
| STT | **Sarvam** (default) | `saarika:v2.5` | `SARVAM_API_KEY` |
| STT | Deepgram | `nova-2` | `DEEPGRAM_API_KEY` |
| LLM | **Groq** (default) | `llama-3.3-70b-versatile` | `GROQ_API_KEY` |
| LLM | Gemini | `gemini-2.0-flash-001` | `GOOGLE_API_KEY` |
| LLM | Nemotron (NVIDIA) | `llama-3.1-nemotron-70b` | `NEMOTRON_API_KEY` |
| TTS | **Sarvam** (default) | `bulbul:v3` | `SARVAM_API_KEY` |
| TTS | ElevenLabs | `eleven_turbo_v2_5` | `ELEVENLABS_API_KEY` |
| TTS | Cartesia | `sonic-english` | `CARTESIA_API_KEY` |
| TTS | Google Gemini TTS | — | `GOOGLE_API_KEY` |
| TTS | EdgeTTS (Microsoft) | `en-US-AriaNeural` | *(free, no key)* |

---

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Liveness check |
| `GET` | `/status` | Active LLM / STT / TTS providers |
| `GET` | `/logs` | Last 50 call records (JSON) |
| `POST` | `/call/outbound` | Trigger an outbound call `{ "to": "+91..." }` |
| `GET/POST` | `/plivo/answer` | Plivo answer callback — returns `<Stream>` XML |
| `POST` | `/plivo/hangup` | Plivo hangup callback |
| `WS` | `/ws` | Bidirectional audio WebSocket (Plivo streaming) |
| `GET` | `/` | Web dashboard |

---

## Quick Start

### Prerequisites

- Python 3.11+
- A [Plivo](https://console.plivo.com/) account with a phone number
- A [Sarvam AI](https://www.sarvam.ai/) API key
- A [Groq](https://console.groq.com/) API key
- [ngrok](https://ngrok.com/) (or any public HTTPS tunnel) for local development

### 1. Clone & install

```bash
git clone https://github.com/saqlainplivo/pipecat-helpline.git
cd pipecat-helpline

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure `.env`

Copy the example and fill in your keys:

```bash
cp .env.example .env
```

Minimum required keys:

```env
PLIVO_AUTH_ID=your_plivo_auth_id
PLIVO_AUTH_TOKEN=your_plivo_auth_token
PLIVO_FROM_NUMBER=+1XXXXXXXXXX
BOT_WS_URL=wss://your-ngrok-subdomain.ngrok-free.app/ws

SARVAM_API_KEY=sk_...
GROQ_API_KEY=gsk_...
```

### 3. Start the tunnel

```bash
ngrok http 8000
```

Update `BOT_WS_URL` in `.env` with the ngrok `wss://` URL.

### 4. Run the server

```bash
python main.py
```

Open `http://localhost:8000` in your browser to see the dashboard.

### 5. Configure Plivo

In your Plivo console, set the **Answer URL** for your phone number to:

```
https://your-ngrok-subdomain.ngrok-free.app/plivo/answer
```

Call your Plivo number — Priya will answer.

---

## Project Structure

```
pipecat-helpline/
├── main.py                  # FastAPI app, WebSocket endpoint, Plivo callbacks
├── pipeline.py              # Pipecat pipeline assembly & event handlers
├── config.py                # Typed config dataclass loaded from .env
├── prompts.py               # System prompt & TechNova FAQ (Priya persona)
├── providers/
│   ├── llm_factory.py       # Creates LLM service (Groq / Gemini / Nemotron)
│   ├── stt_factory.py       # Creates STT service (Sarvam / Deepgram)
│   └── tts_factory.py       # Creates TTS service (Sarvam / ElevenLabs / …)
├── handlers/
│   ├── language.py          # LanguageTracker — detects & adapts to caller language
│   └── logging_processor.py # CallLogger — writes JSONL transcript per call
├── static/
│   └── index.html           # Dashboard UI (status, outbound dialler, call log)
├── .env.example             # Template for environment variables
├── requirements.txt
└── README.md
```

---

## Customising the Persona

Edit `prompts.py`:

- `_FAQ` — company name, address, services, pricing
- `_BASE_PROMPT` — bot name, tone instructions, language rules
- `GREETING` — opening line spoken at call start

---

## Call Log Format

Every call is appended to `logs/calls.jsonl`:

```json
{
  "call_id": "9ccdbb54-76aa-485e-b03a-eab9f06b9e80",
  "start_time": 1719249497.3,
  "duration_s": 45.2,
  "detected_language": "hi",
  "resolution": "resolved",
  "transcript": [
    { "role": "user",      "text": "मुझे क्लाउड सर्विस के बारे में जानना है", "ts": 3.1 },
    { "role": "assistant", "text": "बिल्कुल! हमारे Cloud Infrastructure plans...", "ts": 5.4 }
  ]
}
```

Resolution values: `resolved` | `fallback` (escalated to human) | `error`

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Voice framework | [Pipecat](https://github.com/pipecat-ai/pipecat) 1.4.0 |
| Web framework | FastAPI + Uvicorn |
| Voice provider | Plivo (WebSocket bidirectional streaming) |
| STT | Sarvam AI (`saarika:v2.5`) |
| LLM | Groq (`llama-3.3-70b-versatile`) |
| TTS | Sarvam AI (`bulbul:v3`) |
| VAD | Silero VAD (via Pipecat) |
| Languages | English · Hindi · Tamil |

---

## Provider Swappability

**LLM** and **STT** are fully plug-and-play — swap via `.env` with zero functional impact:

```env
LLM_PROVIDER=gemini        # groq | gemini | nemotron | auto
STT_PROVIDER=deepgram      # sarvam | deepgram
```

**TTS** is plug-and-play for **English-only** deployments — ElevenLabs, Cartesia, EdgeTTS, Gemini TTS, and Sarvam all work at the required 8 kHz mulaw rate.

> **Caveat — Indic languages (Hindi / Tamil):** Language-adaptive voice switching is implemented only for Sarvam TTS. Swapping TTS to any other provider still works, but all languages will be served with the English voice — only Sarvam supports per-language feminine voice selection for Hindi and Tamil. All other functionality is unaffected.

---

## Provider Swappability

**LLM** and **STT** are fully plug-and-play — swap via `.env` with zero functional impact:

```env
LLM_PROVIDER=gemini        # groq | gemini | nemotron | auto
STT_PROVIDER=deepgram      # sarvam | deepgram
```

**TTS** is plug-and-play for **English-only** deployments — ElevenLabs, Cartesia, EdgeTTS, Gemini TTS, and Sarvam all produce valid audio at the required 8 kHz mulaw rate.

> **Caveat — Indic languages (Hindi / Tamil):** Language-adaptive voice switching is implemented only for Sarvam TTS. If you swap TTS to ElevenLabs, EdgeTTS, or another provider, Hindi and Tamil callers will be served but the voice will not switch to an Indic-language-specific voice — the English voice is used for all languages. All other functionality (language detection, response generation, transcript logging) is unaffected.

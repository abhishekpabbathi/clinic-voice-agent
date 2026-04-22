# Clinic Voice Agent

A real-time multilingual appointment booking assistant for clinical scheduling. This project includes a Python FastAPI backend with voice input handling and a TypeScript frontend for browser-based interaction.

## What is included

- `backend/` — FastAPI app, voice WebSocket endpoint, appointment scheduler, memory store, LLM reasoning, STT/TTS pipeline
- `frontend/` — Vite + TypeScript UI for recording voice and sending messages
- `docs/architecture.svg` — architecture diagram
- `backend/clinic.db` — generated SQLite appointment database after first run

## Features

- Real-time audio input via WebSocket
- Speech-to-text using Google speech recognizer
- Language detection for English, Hindi, Tamil
- LLM-based intent parsing with OpenAI ChatCompletion
- Appointment booking, rescheduling, cancellation, availability checks
- Conversation session memory and patient persistent memory with prompt integration
- Outbound reminder campaign endpoint plus response handling
- Latency logging and traceability

## Requirements

- Python 3.11+
- Node.js 18+ / npm
- `OPENAI_API_KEY` environment variable
- Optional `REDIS_URL` for Redis-backed memory storage

## Setup

```bash
cd /home/abhishekpabbathi07/clinic-voice-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cd frontend
npm install
cd ..
```

If you are on Ubuntu/Debian, install these packages for audio support:

```bash
sudo apt-get update
sudo apt-get install -y ffmpeg libasound2 espeak
```

## Run the system

### Local Python + frontend

Terminal 1: start the backend

```bash
cd /home/abhishekpabbathi07/clinic-voice-agent
source .venv/bin/activate
uvicorn backend.app:app --reload --host 0.0.0.0 --port 8000
```

Terminal 2: start the frontend

```bash
cd /home/abhishekpabbathi07/clinic-voice-agent/frontend
npm run dev -- --host
```

Open the browser at `http://localhost:5173` and interact with the voice agent.

### Docker

If you want a containerized backend only:

```bash
docker compose up --build
```

Then use the frontend separately from `frontend/` or deploy the built `frontend/dist` folder.

## Backend endpoints

- `GET /health` — health check
- `POST /api/message` — text-based conversation request
- `GET /api/appointments` — view stored appointments
- `POST /api/outbound?patient_id=patient_001&campaign_type=reminder` — trigger an outbound reminder in patient language
- `POST /api/outbound?patient_id=patient_001&campaign_type=followup` — trigger an outbound follow-up notification
- `POST /api/outbound/response` — process an outbound campaign response for booking, rescheduling, cancellation, or polite rejection
- `ws://localhost:8000/ws/voice` — voice websocket endpoint

## How to use

1. Open UI in browser
2. Press **Start Recording** and speak in English, Hindi, or Tamil
3. Stop recording to send the audio
4. The agent will respond with text and audio
5. Use the text box to send fallback text requests

## Latency and architecture

The backend logs both STT latency and full pipeline latency for voice interactions. The full pipeline is:

- Browser audio capture → WebSocket → backend STT
- Language detection → OpenAI reasoning → appointment tool orchestration
- Response generation → TTS conversion → browser audio playback

The target is under 450ms from speech end to audio response. Actual latency is measured in the backend and printed in logs as both STT and end-to-end pipeline timings.

## Memory design

- Session memory is stored in Redis if configured, otherwise in-process dictionary
- Persistent patient memory stores known patient language preferences and history
- Memory keys are namespaced as `session:<id>` and `patient:<id>`

## Known limitations

- Speech recognition uses Google SR and may not work offline
- OpenAI API is required for intent parsing
- The frontend records audio in browser-supported formats and converts them to WAV
- Doctor scheduling is simplified and uses SQLite as the appointment store

## Notes

- Set `OPENAI_API_KEY` before running the backend
- If no Redis is available, the app runs with local fallback memory
- For outbound campaigns, use `curl "http://localhost:8000/api/outbound?patient_id=patient_001"`

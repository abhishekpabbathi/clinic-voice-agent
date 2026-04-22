import os
from dotenv import load_dotenv
load_dotenv()

import time
import uuid
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from .services import SpeechService, LanguageService, TTSService, LatencyLogger, Stopwatch
from .memory import MemoryStore
from .agent import AppointmentAgent
from .models import init_db, SessionLocal, Appointment
from .scheduler import CampaignScheduler

app = FastAPI(title="Clinic Voice Agent")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

init_db()
memory = MemoryStore()
speech = SpeechService()
language_service = LanguageService()
tts = TTSService()
agent = AppointmentAgent(memory)
scheduler = CampaignScheduler()
latency_logger = LatencyLogger()

class MessageRequest(BaseModel):
    text: str
    patient_id: str | None = None
    patient_name: str = "Guest"
    language: str | None = None
    session_id: str | None = None

class CampaignResponseRequest(BaseModel):
    text: str
    patient_id: str
    patient_name: str = "Guest"
    language: str | None = None
    session_id: str | None = None

@app.get("/health")
def health():
    return {"status": "running", "version": "1.0"}

@app.post("/api/message")
def process_message(request: MessageRequest):
    language = request.language or language_service.detect(request.text)
    response = agent.handle_text(request.text, request.patient_id or "guest", request.patient_name, language, session_id=request.session_id)
    audio = tts.synthesize(response.get("text", ""), language)
    return {"response": response, "audio_base64": audio, "language": language}

@app.post("/api/outbound/response")
def outbound_response(request: CampaignResponseRequest):
    language = request.language or language_service.detect(request.text)
    response = agent.handle_text(request.text, request.patient_id, request.patient_name, language, session_id=request.session_id)
    audio = tts.synthesize(response.get("text", ""), language)
    return {"response": response, "audio_base64": audio, "language": language}

@app.get("/api/appointments")
def list_appointments():
    db = SessionLocal()
    try:
        appointments = db.query(Appointment).order_by(Appointment.start_time.asc()).all()
        return [
            {
                "id": a.id,
                "patient_id": a.patient_id,
                "doctor_name": a.doctor_name,
                "speciality": a.speciality,
                "start_time": a.start_time.isoformat(),
                "status": a.status,
            }
            for a in appointments
        ]
    finally:
        db.close()

@app.post("/api/outbound")
def outbound_reminder(patient_id: str, campaign_type: str = "reminder"):
    campaign = scheduler.build_reminder(patient_id, campaign_type=campaign_type)
    if not campaign["success"]:
        raise HTTPException(status_code=404, detail=campaign["text"])
    audio = tts.synthesize(campaign["text"], campaign.get("language", "english"))
    return {"campaign": campaign, "audio_base64": audio}

@app.websocket("/ws/voice")
async def websocket_voice(websocket: WebSocket):
    await websocket.accept()
    session_id = str(uuid.uuid4())
    memory.write_session(session_id, {"messages": []})
    try:
        while True:
            payload = await websocket.receive_json()
            stopwatch = Stopwatch()
            payload_type = payload.get("type")
            if payload_type == "audio":
                audio_data = payload.get("audio_base64", "")
                transcript, stt_ms = speech.transcribe(audio_data)
                language = language_service.detect(transcript)
                latency_logger.log("stt", stt_ms)
                record = {"type": "user", "text": transcript, "language": language, "time": time.time()}
                session_data = memory.read_session(session_id)
                messages = session_data.get("messages", [])
                messages.append(record)
                memory.write_session(session_id, {"messages": messages})
                response = agent.handle_text(transcript, payload.get("patient_id", "guest"), payload.get("patient_name", "Guest"), language, session_id=session_id)
                audio = tts.synthesize(response.get("text", ""), language)
                pipeline_ms = stopwatch.elapsed_ms()
                latency_logger.log("pipeline", pipeline_ms)
                session_data = memory.read_session(session_id)
                messages = session_data.get("messages", [])
                messages.append({"type": "agent", "text": response.get("text", ""), "language": language, "time": time.time()})
                session_data["messages"] = messages
                session_data["state"] = response.get("session_state", session_data.get("state", {}))
                memory.write_session(session_id, session_data)
                websocket_response = {
                    "type": "response",
                    "transcript": transcript,
                    "response_text": response.get("text", ""),
                    "audio_base64": audio,
                    "stt_latency_ms": stt_ms,
                    "pipeline_latency_ms": pipeline_ms,
                    "language": language,
                    "session_state": session_data.get("state", {}),
                }
                await websocket.send_json(websocket_response)
            elif payload_type == "text":
                text = payload.get("text", "")
                language = payload.get("language") or language_service.detect(text)
                record = {"type": "user", "text": text, "language": language, "time": time.time()}
                session_data = memory.read_session(session_id)
                messages = session_data.get("messages", [])
                messages.append(record)
                memory.write_session(session_id, {"messages": messages})
                response = agent.handle_text(text, payload.get("patient_id", "guest"), payload.get("patient_name", "Guest"), language, session_id=session_id)
                audio = tts.synthesize(response.get("text", ""), language)
                pipeline_ms = stopwatch.elapsed_ms()
                latency_logger.log("pipeline", pipeline_ms)
                session_data = memory.read_session(session_id)
                messages = session_data.get("messages", [])
                messages.append({"type": "agent", "text": response.get("text", ""), "language": language, "time": time.time()})
                session_data["messages"] = messages
                session_data["state"] = response.get("session_state", session_data.get("state", {}))
                memory.write_session(session_id, session_data)
                await websocket.send_json({
                    "type": "response",
                    "response_text": response.get("text", ""),
                    "audio_base64": audio,
                    "pipeline_latency_ms": pipeline_ms,
                    "language": language,
                    "session_state": session_data.get("state", {}),
                })
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        await websocket.send_json({"type": "error", "detail": str(exc)})

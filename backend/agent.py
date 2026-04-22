import os
import json
from openai import OpenAI
from datetime import datetime, timedelta
from .models import SessionLocal, Patient, Appointment, Doctor
from .services import DateParser
from .memory import MemoryStore

class AppointmentAgent:
    def __init__(self, memory: MemoryStore):
        self.memory = memory
        self.date_parser = DateParser()
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for agent reasoning.")
        self.client = OpenAI(api_key=api_key)

    def _load_or_create_patient(self, patient_id: str, name: str, language: str):
        db = SessionLocal()
        try:
            patient = db.query(Patient).filter(Patient.patient_id == patient_id).first()
            if not patient:
                patient = Patient(patient_id=patient_id, name=name or "Guest", preferred_language=language)
                db.add(patient)
                db.commit()
                db.refresh(patient)
            else:
                patient.preferred_language = language or patient.preferred_language
                patient.name = name or patient.name
                db.commit()
            self.memory.write_patient(patient.patient_id, {
                "patient_id": patient.patient_id,
                "name": patient.name,
                "preferred_language": patient.preferred_language,
            })
            return patient
        finally:
            db.close()

    def _tool_prompt(self, language: str = "english"):
        lang_instructions = {
            "english": "Respond in English. ",
            "hindi": "Respond in Hindi (हिंदी). ",
            "tamil": "Respond in Tamil (தமிழ்). ",
        }
        lang_msg = lang_instructions.get(language, "Respond in English. ")
        return (
            f"{lang_msg}"
            "You are a clinical appointment booking assistant for a healthcare platform. "
            "Patient requests can be booking, rescheduling, cancellation, availability, history, or polite decline. "
            "If the user asks to reschedule or cancel, verify the most recent confirmed appointment for the patient. "
            "If the user is responding to an outbound reminder, handle booking, rescheduling, cancellation, or polite rejection naturally. "
            "Analyze the request and return a JSON object with keys: intent, doctor, speciality, date, time, patient_name, patient_id, status, reason. "
            "Always respond with a natural, conversational summary in the user's language first, then the JSON. "
            "If the request is unclear, ask a clarifying question. "
        )

    def _build_prompt(self, text: str, patient: Patient, session_id: str | None):
        messages = [
            {"role": "system", "content": self._tool_prompt(patient.preferred_language)},
        ]

        if session_id:
            session = self.memory.read_session(session_id)
            history = session.get("messages", [])
            if history:
                history_items = history[-5:]
                history_text = "\n".join([f"{item['type']}: {item['text']}" for item in history_items])
                messages.append({
                    "role": "system",
                    "content": f"Conversation history (latest first): {history_text}",
                })
            state = session.get("state")
            if state:
                messages.append({
                    "role": "system",
                    "content": f"Current session state: {json.dumps(state)}",
                })

        patient_history = self._patient_history_summary(patient.patient_id)
        if patient_history:
            messages.append({
                "role": "system",
                "content": f"Patient memory: {patient_history}",
            })

        messages.append({"role": "user", "content": f"User request: {text}"})
        return messages

    def _patient_history_summary(self, patient_id: str) -> str:
        db = SessionLocal()
        try:
            appointments = db.query(Appointment).filter(Appointment.patient_id == patient_id).order_by(Appointment.start_time.desc()).limit(3).all()
            if not appointments:
                return "No prior appointment history available."
            lines = [f"{a.status} appointment with {a.doctor_name} on {a.start_time.strftime('%d %b %Y at %I:%M %p')}" for a in appointments]
            return "Previous appointments: " + "; ".join(lines)
        finally:
            db.close()

    def _call_llm(self, text: str, patient: Patient, session_id: str | None):
        messages = self._build_prompt(text, patient, session_id)
        response = self.client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=messages,
            temperature=0.2,
            max_tokens=400,
        )
        return response.choices[0].message.content.strip()

    def _parse_agent_json(self, raw: str):
        try:
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end != -1:
                json_str = raw[start:end+1]
                payload = json.loads(json_str)
                natural_text = raw[:start].strip()
                payload["natural_text"] = natural_text
                return payload
        except Exception:
            pass
        
        return {
            "intent": "clarify",
            "reason": "Could not parse request.",
            "natural_text": raw
        }

    def _find_doctor(self, speciality: str, doctor_name: str):
        db = SessionLocal()
        try:
            query = db.query(Doctor).filter(Doctor.active == True)
            if speciality:
                query = query.filter(Doctor.speciality.ilike(f"%{speciality}%"))
            if doctor_name:
                query = query.filter(Doctor.name.ilike(f"%{doctor_name}%") | Doctor.doctor_id.ilike(f"%{doctor_name}%"))
            return query.first()
        finally:
            db.close()

    def _localize(self, key: str, language: str, **kwargs):
        templates = {
            "doctor_not_found": {
                "english": "I could not find a doctor for that speciality. Please try internal medicine, cardiology, dermatology, or paediatrics.",
                "hindi": "मैं उस विशेषता के लिए कोई डॉक्टर नहीं ढूंढ पाया। कृपया सामान्य चिकित्सक, कार्डियोलॉजी, डर्मेटोलॉजी, या पीडियाट्रिक्स आज़माएँ।",
                "tamil": "அந்த நிபுணத்துவத்திற்கான மருத்துவரைப் பார்க்க முடியவில்லை. தயவுசெய்து பொது மருத்துவர், கார்டியாலஜி, டெர்மடாலஜி அல்லது பீடியாட்ட்ரிக்ஸ் முயற்சிக்கவும்.",
            },
            "date_parse_error": {
                "english": "I could not understand the date or time. Please say something like 'tomorrow at 3 pm'.",
                "hindi": "मैं तारीख़ या समय समझ नहीं पाया। कृपया कुछ इस तरह कहें: 'कल दोपहर 3 बजे'.",
                "tamil": "நேற்று அல்லது நேரத்தை நான் புரிந்து கொள்ளவில்லை. 'நாளை மதியம் 3 மணிக்கு' என்று சொல்லவும்.",
            },
            "past_date": {
                "english": "That slot is in the past. Please choose a future date and time.",
                "hindi": "यह समय पहले का है। कृपया भविष्य की तारीख और समय चुनें।",
                "tamil": "அந்த நேரம் ஆம்பல் ஆகிவிட்டது. ஊடகமாக அடுத்தொரு நாளையும் நேரத்தையும் தேர்ந்தெடுக்கவும்.",
            },
            "booking_conflict": {
                "english": "{doctor} already has a booking at {time}. The next available slot is {alternative}. Would you like to book that instead?",
                "hindi": "{doctor} के पास {time} पर पहले से एक बुकिंग है। अगला उपलब्ध समय {alternative} है। क्या आप इसे बुक करना चाहेंगे?",
                "tamil": "{doctor} அவருக்கு {time} மணிக்கு ஏற்கனவே பதிவு உள்ளது. அடுத்த கிடைக்கும் நேரம் {alternative}. இதை பதிவு செய்ய விரும்புகிறீர்களா?",
            },
            "booked": {
                "english": "Your appointment with {doctor} is confirmed for {time}.",
                "hindi": "{doctor} के साथ आपकी अपॉइन्टमेंट {time} के लिए सुनिश्चित कर दी गई है।",
                "tamil": "{doctor} உடன் உங்கள் சந்திப்பு {time} க்கு உறுதிசெய்யப்பட்டது.",
            },
            "no_active_cancel": {
                "english": "I could not find an active appointment to cancel.",
                "hindi": "मैं कोई सक्रिय अपॉइंटमेंट नहीं ढूंढ पाया जिसे रद्द किया जा सके।",
                "tamil": "நான் முடக்கத்திற்கான செயலில் உள்ள சந்திப்பை காணவில்லை.",
            },
            "cancelled": {
                "english": "Your appointment with {doctor} on {time} has been cancelled.",
                "hindi": "{doctor} के साथ आपकी अपॉइंटमेंट {time} को रद्द कर दी गई है।",
                "tamil": "{doctor} உடன் {time} இல் உங்கள் சந்திப்பு ரத்துசெய்யப்பட்டது.",
            },
            "no_active_reschedule": {
                "english": "No active appointment found to reschedule.",
                "hindi": "पुनर्निर्धारण के लिए कोई सक्रिय अपॉइंटमेंट नहीं मिला।",
                "tamil": "மீண்டும் திட்டமிடுவதற்கான செயலில் உள்ள சந்திப்பு காணப்படவில்லை.",
            },
            "rescheduled": {
                "english": "Your appointment has been rescheduled to {time}.",
                "hindi": "आपकी अपॉइंटमेंट {time} पर पुनर्निर्धारित कर दी गई है।",
                "tamil": "உங்கள் சந்திப்பு {time} க்கு மறுவிதமாக திட்டமிடப்பட்டது.",
            },
            "history_empty": {
                "english": "No previous appointment history found.",
                "hindi": "कोई पिछला अपॉइंटमेंट इतिहास नहीं मिला।",
                "tamil": "முந்தைய சந்திப்பு வரலாறு எதுவும் காணப்படவில்லை.",
            },
            "decline": {
                "english": "Okay, I understand. If you need anything else, I am here to help.",
                "hindi": "ठीक है, मैं समझता हूँ। यदि आपको कुछ और चाहिए तो मैं यहाँ हूँ।",
                "tamil": "சரி, நான் புரிந்துகொண்டேன். வேறு என்ன வேண்டுமானாலும் நான் உதவிற்கு தயார்.",
            },
            "doctor_unavailable": {
                "english": "That doctor is currently unavailable. Please choose another doctor or speciality.",
                "hindi": "वह डॉक्टर वर्तमान में उपलब्ध नहीं है। कृपया कोई अन्य डॉक्टर या विशेषज्ञता चुनें।",
                "tamil": "அந்த மருத்துவர் இப்போது கிடைக்கவில்லை. மற்றொரு மருத்துவரை அல்லது நிபுணத்துவத்தை தேர்ந்தெடுக்கவும்.",
            },
            "availability": {
                "english": "{doctor} is available for booking. Please tell me a preferred date and time.",
                "hindi": "{doctor} बुकिंग के लिए उपलब्ध हैं। कृपया मुझे एक तारीख और समय बताएं।",
                "tamil": "{doctor} பதிவு செய்ய கிடைக்கும். தயவுசெய்து ஒரு தேதி மற்றும் நேரம் கூறுங்கள்.",
            },
            "default": {
                "english": "I am not sure how to help with that. Can you provide more details?",
                "hindi": "मुझे समझ नहीं आ रहा कि मैं इसमें कैसे मदद कर सकता हूँ। क्या आप अधिक जानकारी दे सकते हैं?",
                "tamil": "இதில் எப்படி உதவ வேண்டும் என்று எனக்கு நன்றாக தெரியவில்லை. நீங்கள் மேலும் விவரங்களை வழங்க முடியுமா?",
            },
        }
        return templates.get(key, templates["default"]).get(language, templates["default"]["english"]).format(**kwargs)

    def _parse_datetime(self, date_str: str, time_str: str | None = None):
        query = " ".join(filter(None, [date_str or "", time_str or ""])) or "today"
        parsed = self.date_parser.parse(query)
        if not parsed:
            return None
        if not time_str and parsed.hour == 0 and parsed.minute == 0:
            parsed = parsed.replace(hour=10, minute=0, second=0, microsecond=0)
        if parsed < datetime.now():
            return None
        return parsed

    def _find_available_slot(self, doctor_id: str, start_dt: datetime, max_attempts: int = 5):
        db = SessionLocal()
        try:
            candidate = start_dt
            for _ in range(max_attempts):
                if candidate > datetime.now():
                    conflict = db.query(Appointment).filter(Appointment.doctor_id == doctor_id, Appointment.start_time == candidate, Appointment.status == "confirmed").first()
                    if not conflict:
                        return candidate
                candidate += timedelta(hours=1)
            return None
        finally:
            db.close()

    def _decline(self, parsed):
        return {"text": self._localize("decline", parsed.get("language", "english")), "tool": "decline"}

    def handle_text(self, text: str, patient_id: str, patient_name: str, language: str, session_id: str | None = None):
        stored_patient = self.memory.read_patient(patient_id) or {}
        preferred_language = language if language else stored_patient.get("preferred_language", "english")
        patient = self._load_or_create_patient(patient_id or "guest", patient_name, preferred_language or "english")
        raw = self._call_llm(text, patient, session_id)
        parsed = self._parse_agent_json(raw)
        parsed.update({"patient_id": patient.patient_id, "patient_name": patient.name, "language": patient.preferred_language})
        intent = parsed.get("intent", "clarify")
        natural_text = parsed.get("natural_text", "")

        if intent == "book":
            result = self._book(parsed)
        elif intent == "reschedule":
            result = self._reschedule(parsed)
        elif intent == "cancel":
            result = self._cancel(parsed)
        elif intent == "availability":
            result = self._availability(parsed)
        elif intent == "history":
            result = self._history(parsed)
        elif intent in ("decline", "reject", "no"):
            result = self._decline(parsed)
        elif intent == "clarify":
            result = {"text": natural_text or self._localize("default", patient.preferred_language), "tool": "clarify"}
        else:
            result = {"text": natural_text or self._localize("default", patient.preferred_language), "tool": intent}

        if not result.get("text"):
            result["text"] = natural_text or self._localize("default", patient.preferred_language)

        result["session_state"] = {
            "current_intent": intent,
            "pending_confirmation": intent in ("clarify", "book", "reschedule"),
            "last_tool": result.get("tool", intent),
        }
        return result

    def _availability(self, parsed):
        doctor = self._find_doctor(parsed.get("speciality", ""), parsed.get("doctor", ""))
        if not doctor:
            return {"text": self._localize("doctor_not_found", parsed.get("language", "english"))}
        return {"text": self._localize("availability", parsed.get("language", "english"), doctor=doctor.name), "doctor": doctor.name}

    def _book(self, parsed):
        db = SessionLocal()
        try:
            doctor = self._find_doctor(parsed.get("speciality", ""), parsed.get("doctor", ""))
            if not doctor:
                return {"text": self._localize("doctor_not_found", parsed.get("language", "english"))}
            appointment_dt = self._parse_datetime(parsed.get("date", ""), parsed.get("time"))
            if not appointment_dt:
                return {"text": self._localize("date_parse_error", parsed.get("language", "english"))}
            preferred_time = appointment_dt.strftime("%I:%M %p on %d %b %Y")
            conflict = db.query(Appointment).filter(Appointment.doctor_id == doctor.doctor_id, Appointment.start_time == appointment_dt, Appointment.status == "confirmed").first()
            if conflict:
                alternative = self._find_available_slot(doctor.doctor_id, appointment_dt + timedelta(hours=1))
                if alternative:
                    return {"text": self._localize("booking_conflict", parsed.get("language", "english"), doctor=doctor.name, time=preferred_time, alternative=alternative.strftime("%I:%M %p on %d %b %Y"))}
                return {"text": self._localize("doctor_unavailable", parsed.get("language", "english"))}
            appointment = Appointment(
                patient_id=parsed["patient_id"],
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                speciality=doctor.speciality,
                start_time=appointment_dt,
                status="confirmed",
                notes="Booked from voice agent."
            )
            db.add(appointment)
            db.commit()
            return {"text": self._localize("booked", parsed.get("language", "english"), doctor=doctor.name, time=preferred_time), "appointment_id": appointment.id}
        finally:
            db.close()

    def _cancel(self, parsed):
        db = SessionLocal()
        try:
            appointment = db.query(Appointment).filter(Appointment.patient_id == parsed["patient_id"], Appointment.status == "confirmed").order_by(Appointment.start_time.desc()).first()
            if not appointment:
                return {"text": self._localize("no_active_cancel", parsed.get("language", "english"))}
            appointment.status = "cancelled"
            db.commit()
            return {"text": self._localize("cancelled", parsed.get("language", "english"), doctor=appointment.doctor_name, time=appointment.start_time.strftime('%d %b %Y at %I:%M %p'))}
        finally:
            db.close()

    def _reschedule(self, parsed):
        db = SessionLocal()
        try:
            current = db.query(Appointment).filter(Appointment.patient_id == parsed["patient_id"], Appointment.status == "confirmed").order_by(Appointment.start_time.desc()).first()
            if not current:
                return {"text": self._localize("no_active_reschedule", parsed.get("language", "english"))}
            new_start = self._parse_datetime(parsed.get("date", ""), parsed.get("time"))
            if not new_start:
                return {"text": self._localize("date_parse_error", parsed.get("language", "english"))}
            conflict = db.query(Appointment).filter(Appointment.doctor_id == current.doctor_id, Appointment.start_time == new_start, Appointment.status == "confirmed").first()
            if conflict:
                alternative = self._find_available_slot(current.doctor_id, new_start + timedelta(hours=1))
                if alternative:
                    return {"text": self._localize("booking_conflict", parsed.get("language", "english"), doctor=current.doctor_name, time=new_start.strftime('%I:%M %p on %d %b %Y'), alternative=alternative.strftime('%I:%M %p on %d %b %Y'))}
                return {"text": self._localize("doctor_unavailable", parsed.get("language", "english"))}
            current.start_time = new_start
            db.commit()
            return {"text": self._localize("rescheduled", parsed.get("language", "english"), time=new_start.strftime('%d %b %Y at %I:%M %p'))}
        finally:
            db.close()

    def _history(self, parsed):
        db = SessionLocal()
        try:
            appointments = db.query(Appointment).filter(Appointment.patient_id == parsed["patient_id"]).order_by(Appointment.start_time.desc()).limit(5).all()
            if not appointments:
                return {"text": self._localize("history_empty", parsed.get("language", "english"))}
            lines = [f"{a.doctor_name} on {a.start_time.strftime('%d %b %Y at %I:%M %p')} ({a.status})" for a in appointments]
            return {"text": "Your recent appointments:\n" + '\n'.join(lines)}
        finally:
            db.close()


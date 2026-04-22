from datetime import datetime, timedelta
from .models import SessionLocal, Appointment, Patient

class CampaignScheduler:
    def __init__(self):
        pass

    def build_reminder(self, patient_id: str, campaign_type: str = "reminder"):
        db = SessionLocal()
        try:
            patient = db.query(Patient).filter(Patient.patient_id == patient_id).first()
            appointment = db.query(Appointment).filter(Appointment.patient_id == patient_id, Appointment.status == "confirmed").order_by(Appointment.start_time.asc()).first()
            if not appointment:
                return {
                    "text": "No active appointment found for outbound reminder.",
                    "success": False,
                    "language": "english",
                }
            greeting = {
                "english": "Hello",
                "hindi": "नमस्ते",
                "tamil": "வணக்கம்",
            }.get(patient.preferred_language, "Hello")
            text = self._build_campaign_text(patient, appointment, campaign_type, greeting)
            return {
                "text": text,
                "appointment_id": appointment.id,
                "success": True,
                "language": patient.preferred_language,
            }
        finally:
            db.close()

    def _build_campaign_text(self, patient, appointment, campaign_type: str, greeting: str):
        appointment_time = appointment.start_time.strftime('%d %b %Y at %I:%M %p')
        if campaign_type == "followup":
            if patient.preferred_language == "hindi":
                return f"{greeting} {patient.name}, यह आपके पिछले अपॉइंटमेंट के बाद एक फॉलो-अप है। कृपया बताएं यदि आप अगली मुलाकात बुक करना चाहते हैं, शेड्यूल बदलना चाहते हैं, या अब नहीं।"
            if patient.preferred_language == "tamil":
                return f"{greeting} {patient.name}, இது உங்கள் கடந்த சந்திப்புக்குப் பிறகு ஒரு தொடர்ச்சி அழைப்பு. நீங்கள் அடுத்த சந்திப்பை திட்டமிட விரும்புகிறீர்கள், மாற்ற விரும்புகிறீர்கள் அல்லது இப்போது வேண்டாம் என்று சொல்லுங்கள்."
            return f"{greeting} {patient.name}, this is a follow-up after your last appointment. Please let me know if you want to book the next visit, reschedule, or politely decline."

        if patient.preferred_language == "hindi":
            return f"{greeting} {patient.name}, यह आपकी अपॉइंटमेंट की याद दिलाने का संदेश है। आपकी अगली अपॉइंटमेंट {appointment_time} को है। कृपया कहें 'confirm', 'reschedule', या 'cancel'।"
        if patient.preferred_language == "tamil":
            return f"{greeting} {patient.name}, இது உங்கள் சந்திப்பை நினைவூட்டும் அழைப்பு. உங்கள் அடுத்த சந்திப்பு {appointment_time} அன்று உள்ளது. தயவுசெய்து 'confirm', 'reschedule', அல்லது 'cancel' என்று சொல்லவும்."
        return f"{greeting} {patient.name}, this is your reminder for an appointment with {appointment.doctor_name} on {appointment_time}. Please say confirm, reschedule, or cancel."

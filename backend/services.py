import base64
import io
import time
from typing import Optional
import speech_recognition as sr
from langdetect import detect
from gtts import gTTS
from datetime import datetime

class SpeechService:
    def __init__(self):
        self.recognizer = sr.Recognizer()

    def transcribe(self, wav_base64: str) -> str:
        start = time.time()
        audio_data = base64.b64decode(wav_base64)
        audio_file = io.BytesIO(audio_data)
        with sr.AudioFile(audio_file) as source:
            audio = self.recognizer.record(source)
        try:
            text = self.recognizer.recognize_google(audio)
        except sr.UnknownValueError:
            text = ""
        except sr.RequestError:
            text = self.recognizer.recognize_google(audio, language="en-US")
        latency_ms = int((time.time() - start) * 1000)
        return text, latency_ms

class LanguageService:
    def detect(self, text: str) -> str:
        if not text:
            return "english"
        if any("\u0900" <= ch <= "\u097F" for ch in text):
            return "hindi"
        if any("\u0B80" <= ch <= "\u0BFF" for ch in text):
            return "tamil"
        try:
            code = detect(text)
            if code.startswith("hi"):
                return "hindi"
            if code.startswith("ta"):
                return "tamil"
        except Exception:
            pass
        return "english"

class TTSService:
    def synthesize(self, text: str, language: str = "english") -> str:
        lang_map = {"english": "en", "hindi": "hi", "tamil": "ta"}
        language_code = lang_map.get(language, "en")
        out = io.BytesIO()
        tts = gTTS(text=text, lang=language_code)
        tts.write_to_fp(out)
        audio_data = out.getvalue()
        return base64.b64encode(audio_data).decode("utf-8")

class LatencyLogger:
    def log(self, stage: str, ms: int):
        print(f"[latency] {stage} = {ms}ms")

class DateParser:
    def parse(self, text: str):
        import dateparser
        settings = {"PREFER_DATES_FROM": "future", "DATE_ORDER": "DMY"}
        parsed = dateparser.parse(text, settings=settings)
        return parsed

class Stopwatch:
    def __init__(self):
        self.start = time.time()
    def elapsed_ms(self):
        return int((time.time() - self.start) * 1000)

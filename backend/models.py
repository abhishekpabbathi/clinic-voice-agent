import os
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text, Boolean
from sqlalchemy.orm import sessionmaker, declarative_base

DB_URL = os.getenv("APPOINTMENT_DB_URL", "sqlite:///./backend/clinic.db")
engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if "sqlite" in DB_URL else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

class Patient(Base):
    __tablename__ = "patients"
    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    preferred_language = Column(String, default="english")
    last_intent = Column(String, default="")
    notes = Column(Text, default="")

class Doctor(Base):
    __tablename__ = "doctors"
    id = Column(Integer, primary_key=True, index=True)
    doctor_id = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    speciality = Column(String, nullable=False)
    active = Column(Boolean, default=True)

class Appointment(Base):
    __tablename__ = "appointments"
    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(String, index=True, nullable=False)
    doctor_id = Column(String, index=True, nullable=False)
    doctor_name = Column(String, nullable=False)
    speciality = Column(String, nullable=False)
    start_time = Column(DateTime, nullable=False)
    status = Column(String, default="confirmed")
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


def init_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if not db.query(Doctor).first():
            default_doctors = [
                {"doctor_id": "dr_sharma", "name": "Dr. Sharma", "speciality": "general physician"},
                {"doctor_id": "dr_kumar", "name": "Dr. Kumar", "speciality": "cardiology"},
                {"doctor_id": "dr_ravi", "name": "Dr. Ravi", "speciality": "dermatology"},
                {"doctor_id": "dr_sundar", "name": "Dr. Sundar", "speciality": "pediatrics"},
            ]
            for item in default_doctors:
                doc = Doctor(**item)
                db.add(doc)
            db.commit()
    finally:
        db.close()

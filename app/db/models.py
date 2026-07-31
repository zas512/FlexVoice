from sqlalchemy import Column, Integer, String, DateTime, Text, Boolean, Float
from sqlalchemy.sql import func
from app.db.database import Base

class Customer(Base):
    __tablename__ = "customers"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    phone = Column(String(20), unique=True, index=True)
    email = Column(String(255), nullable=True)
    preferred_contact = Column(String(50), default="phone")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    notes = Column(Text, nullable=True)

class Appointment(Base):
    __tablename__ = "appointments"
    
    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, index=True)
    appointment_type = Column(String(50))  # 'service', 'test_drive', 'consultation'
    vehicle_make = Column(String(100))
    vehicle_model = Column(String(100))
    vehicle_year = Column(String(4))
    preferred_date = Column(String(50))
    preferred_time = Column(String(50))
    status = Column(String(50), default="scheduled")  # scheduled, confirmed, cancelled, completed
    google_event_id = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class CallLog(Base):
    __tablename__ = "call_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    call_sid = Column(String(255), unique=True, index=True)
    caller_number = Column(String(20))
    caller_name = Column(String(255), nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    transcript = Column(Text, nullable=True)
    summary = Column(Text, nullable=True)
    outcome = Column(String(100), nullable=True)  # booked_appointment, transferred, message_taken, etc.
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class DealershipInfo(Base):
    __tablename__ = "dealership_info"
    
    id = Column(Integer, primary_key=True, index=True)
    category = Column(String(100))  # 'hours', 'services', 'inventory', 'policies'
    question = Column(String(500))
    answer = Column(Text)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
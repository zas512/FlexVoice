from typing import Dict, Any
from app.services.calendar_service import GoogleCalendarService
from app.db.crud import create_appointment, update_appointment_status, get_customer_by_phone
from app.db.database import AsyncSessionLocal

calendar_service = GoogleCalendarService()

async def book_appointment(
    customer_phone: str,
    customer_name: str,
    appointment_type: str,
    vehicle_make: str = "",
    vehicle_model: str = "",
    vehicle_year: str = "",
    preferred_date: str = "",
    preferred_time: str = ""
) -> Dict[str, Any]:
    """Book an appointment and save to database and Google Calendar"""
    try:
        async with AsyncSessionLocal() as db:
            # Get or create customer
            customer = await get_customer_by_phone(db, customer_phone)
            if not customer:
                from app.db.crud import create_customer
                customer = await create_customer(db, name=customer_name, phone=customer_phone)
            
            # Create Google Calendar event
            vehicle_info = f"{vehicle_year} {vehicle_make} {vehicle_model}".strip()
            calendar_result = await calendar_service.create_appointment(
                customer_name=customer_name,
                phone=customer_phone,
                appointment_type=appointment_type,
                vehicle_info=vehicle_info,
                preferred_date=preferred_date,
                preferred_time=preferred_time
            )
            
            # Save to database
            appointment_data = {
                "appointment_type": appointment_type,
                "vehicle_make": vehicle_make,
                "vehicle_model": vehicle_model,
                "vehicle_year": vehicle_year,
                "preferred_date": preferred_date,
                "preferred_time": preferred_time,
                "status": "scheduled",
                "google_event_id": calendar_result.get("event_id")
            }
            
            appointment = await create_appointment(db, customer.id, appointment_data)
            
            return {
                "success": True,
                "appointment_id": appointment.id,
                "message": f"Appointment booked for {preferred_date} at {preferred_time}"
            }
            
    except Exception as e:
        print(f"Booking Error: {e}")
        return {
            "success": False,
            "message": "I wasn't able to book the appointment. Would you like to try again or leave a message?"
        }

async def check_appointment_status(appointment_id: int) -> Dict[str, Any]:
    """Check the status of an existing appointment"""
    try:
        async with AsyncSessionLocal() as db:
            from app.db.models import Appointment
            from sqlalchemy import select
            
            result = await db.execute(select(Appointment).where(Appointment.id == appointment_id))
            appointment = result.scalar_one_or_none()
            
            if appointment:
                return {
                    "success": True,
                    "status": appointment.status,
                    "appointment_type": appointment.appointment_type,
                    "date": appointment.preferred_date,
                    "time": appointment.preferred_time
                }
            else:
                return {
                    "success": False,
                    "message": "I couldn't find that appointment. Can you verify the details?"
                }
                
    except Exception as e:
        return {"success": False, "message": "Error checking appointment status."}
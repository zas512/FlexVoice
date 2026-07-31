from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from typing import Optional, List
from app.db.models import Customer, Appointment, CallLog, DealershipInfo

# Customer operations
async def get_customer_by_phone(db: AsyncSession, phone: str) -> Optional[Customer]:
    result = await db.execute(select(Customer).where(Customer.phone == phone))
    return result.scalar_one_or_none()

async def create_customer(db: AsyncSession, name: str, phone: str, email: Optional[str] = None) -> Customer:
    customer = Customer(name=name, phone=phone, email=email)
    db.add(customer)
    await db.commit()
    await db.refresh(customer)
    return customer

async def update_customer(db: AsyncSession, customer_id: int, **kwargs) -> Optional[Customer]:
    await db.execute(
        update(Customer).where(Customer.id == customer_id).values(**kwargs)
    )
    await db.commit()
    result = await db.execute(select(Customer).where(Customer.id == customer_id))
    return result.scalar_one_or_none()

# Appointment operations
async def create_appointment(db: AsyncSession, customer_id: int, appointment_data: dict) -> Appointment:
    appointment = Appointment(customer_id=customer_id, **appointment_data)
    db.add(appointment)
    await db.commit()
    await db.refresh(appointment)
    return appointment

async def get_appointments_by_customer(db: AsyncSession, customer_id: int) -> List[Appointment]:
    result = await db.execute(
        select(Appointment).where(Appointment.customer_id == customer_id)
    )
    return result.scalars().all()

async def update_appointment_status(db: AsyncSession, appointment_id: int, status: str) -> Optional[Appointment]:
    await db.execute(
        update(Appointment).where(Appointment.id == appointment_id).values(status=status)
    )
    await db.commit()
    result = await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    return result.scalar_one_or_none()

# Call log operations
async def create_call_log(db: AsyncSession, call_data: dict) -> CallLog:
    call_log = CallLog(**call_data)
    db.add(call_log)
    await db.commit()
    await db.refresh(call_log)
    return call_log

async def update_call_log(db: AsyncSession, call_sid: str, **kwargs) -> Optional[CallLog]:
    await db.execute(
        update(CallLog).where(CallLog.call_sid == call_sid).values(**kwargs)
    )
    await db.commit()

# Dealership info operations
async def get_dealership_info(db: AsyncSession, category: Optional[str] = None) -> List[DealershipInfo]:
    query = select(DealershipInfo).where(DealershipInfo.is_active == True)
    if category:
        query = query.where(DealershipInfo.category == category)
    result = await db.execute(query)
    return result.scalars().all()

async def search_dealership_info(db: AsyncSession, query_text: str) -> List[DealershipInfo]:
    # Simple search - in production, use proper full-text search
    result = await db.execute(
        select(DealershipInfo).where(
            DealershipInfo.is_active == True,
            DealershipInfo.question.ilike(f"%{query_text}%")
        )
    )
    return result.scalars().all()
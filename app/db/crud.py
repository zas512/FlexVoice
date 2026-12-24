from datetime import datetime
from typing import Any, Optional


# --- Customer operations -------------------------------------------------------
async def get_customer_by_phone(db, phone: str) -> Any | None:
    return await db.customer.find_first(where={"phone": phone})


async def create_customer(db, name: str, phone: str, email: str | None = None) -> Any:
    data = {"name": name, "phone": phone}
    if email:
        data["email"] = email
    return await db.customer.create(data=data)


async def update_customer(db, customer_id: int, **kwargs) -> Any | None:
    if not kwargs:
        return await db.customer.find_unique(where={"id": customer_id})
    return await db.customer.update(where={"id": customer_id}, data=kwargs)


# --- Appointment operations ----------------------------------------------------
async def create_appointment(db, customer_id: int, appointment_data: dict) -> Any:
    data = {"customer_id": customer_id, **appointment_data}
    return await db.appointment.create(data=data)


async def get_appointments_by_customer(db, customer_id: int) -> list[Any]:
    return await db.appointment.find_many(where={"customer_id": customer_id})


async def get_appointment(db, appointment_id: int) -> Any | None:
    return await db.appointment.find_unique(where={"id": appointment_id})


async def list_appointments(
    db, status: str | None = None, limit: int = 200
) -> list[Any]:
    where: dict[str, Any] = {}
    if status:
        where["status"] = status
    return await db.appointment.find_many(
        where=where, order={"created_at": "desc"}, take=limit, include={"customer": True}
    )


async def update_appointment_status(db, appointment_id: int, status: str) -> Any | None:
    return await db.appointment.update(
        where={"id": appointment_id}, data={"status": status}
    )


# --- Call log operations -------------------------------------------------------
async def create_call_log(db, call_data: dict) -> Any:
    call_sid = call_data.get("call_sid")
    if call_sid:
        existing = await db.calllog.find_unique(where={"call_sid": call_sid})
        if existing:
            return await db.calllog.update(where={"call_sid": call_sid}, data=call_data)
    return await db.calllog.create(data=call_data)


async def update_call_log(db, call_sid: str, **kwargs) -> Any | None:
    if not kwargs:
        return await db.calllog.find_unique(where={"call_sid": call_sid})
    return await db.calllog.update(where={"call_sid": call_sid}, data=kwargs)


async def list_call_logs(
    db,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 100,
) -> list[Any]:
    where: dict[str, Any] = {}
    if date_from or date_to:
        ranges: list[dict[str, Any]] = []
        if date_from:
            ranges.append({"created_at": {"gte": date_from}})
        if date_to:
            ranges.append({"created_at": {"lte": date_to}})
        where["AND"] = ranges
    return await db.calllog.find_many(
        where=where, order={"created_at": "desc"}, take=limit
    )


async def count_call_logs(
    db,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    outcome: str | None = None,
) -> int:
    where: dict[str, Any] = {}
    ranges: list[dict[str, Any]] = []
    if date_from:
        ranges.append({"created_at": {"gte": date_from}})
    if date_to:
        ranges.append({"created_at": {"lte": date_to}})
    if ranges:
        where["AND"] = ranges
    if outcome:
        where["outcome"] = outcome
    return await db.calllog.count(where=where)


# --- Company info operations ---------------------------------------------------
async def get_company_info(db, category: str | None = None) -> list[Any]:
    where: dict[str, Any] = {"is_active": True}
    if category:
        where["category"] = category
    return await db.companyinfo.find_many(where=where)


async def search_company_info(db, query_text: str) -> list[Any]:
    # Keep broad and database-portable search semantics using Prisma string filters.
    return await db.companyinfo.find_many(
        where={
            "is_active": True,
            "question": {"contains": query_text, "mode": "insensitive"},
        }
    )


# --- User operations -----------------------------------------------------------
async def get_user_by_username(db, username: str) -> Any | None:
    return await db.user.find_unique(where={"username": username})


async def create_user(db, username: str, hashed_password: str, full_name: str | None = None) -> Any:
    return await db.user.create(
        data={
            "username": username,
            "hashed_password": hashed_password,
            "full_name": full_name,
            "is_active": True,
        }
    )


# --- Agent settings ------------------------------------------------------------
async def get_settings_row(db) -> Any | None:
    return await db.agentsettings.find_unique(where={"id": 1})


async def upsert_settings(db, data: dict) -> Any:
    existing = await db.agentsettings.find_unique(where={"id": 1})
    if existing:
        return await db.agentsettings.update(where={"id": 1}, data=data)
    return await db.agentsettings.create(data={"id": 1, **data})

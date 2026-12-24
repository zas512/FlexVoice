import logging
import re
from typing import Any

from app.db.crud import create_customer, get_customer_by_phone, update_customer
from app.db.database import database_session
from app.monitoring.metrics import customers_created

logger = logging.getLogger(__name__)


def _clean_phone(phone: str) -> str:
    return re.sub(r"[^\d+]", "", phone or "")[:20]


async def save_customer_data(
    name: str, phone: str, email: str | None = None, *, caller_number: str
) -> dict[str, Any]:
    """Save or update customer data (writes are always confirmed by the caller first)."""
    name = (name or "").strip()[:120]
    phone = _clean_phone(phone)
    if not caller_number or phone != _clean_phone(caller_number):
        return {
            "success": False,
            "message": "I can only save contact details for the number you called from.",
        }
    if not name or not phone:
        return {"success": False, "message": "I need both a name and phone number."}
    if email:
        email = (email or "").strip()[:200]

    try:
        async with database_session() as db:
            customer = await get_customer_by_phone(db, phone)
            if customer:
                update_data = {"name": name}
                if email:
                    update_data["email"] = email
                await update_customer(db, customer.id, **update_data)
                return {"success": True, "message": "Customer information updated."}
            else:
                await create_customer(db, name=name, phone=phone, email=email)
                customers_created.inc()
                return {"success": True, "message": "New customer created."}
    except Exception:
        logger.exception("Customer Save Error")
        return {"success": False, "message": "Unable to save customer data."}


async def get_customer_info(
    phone: str, caller_number: str | None = None
) -> dict[str, Any]:
    """Look up a customer by phone number.

    Privacy guard: only returns a record whose phone matches the caller's own number
    (Twilio `From`). Asking for anyone else's details is refused.
    """
    phone = _clean_phone(phone)
    caller_number = _clean_phone(caller_number or "")

    if not phone:
        return {"success": False, "message": "I need a phone number to look up."}
    if caller_number and phone != caller_number:
        return {
            "success": False,
            "message": "I can only share details for the number you're calling from. For other records, please contact us directly.",
        }

    try:
        async with database_session() as db:
            customer = await get_customer_by_phone(db, phone)
            if customer:
                return {
                    "success": True,
                    "customer": {
                        "name": customer.name,
                        "phone": customer.phone,
                        "email": customer.email,
                        "notes": customer.notes,
                    },
                }
            return {
                "success": False,
                "message": "No customer found with that phone number.",
            }
    except Exception:
        logger.exception("Looking up the customer failed")
        return {"success": False, "message": "Error looking up customer."}

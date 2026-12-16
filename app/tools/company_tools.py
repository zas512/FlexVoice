from app.db.crud import get_company_info
from app.db.database import AsyncSessionLocal


async def business_facts(settings: dict) -> list[dict]:
    facts = []
    for field, label in (("hours", "Our hours are"), ("address", "Our address is"),
                         ("phone", "Our phone number is"), ("name", "Our company is")):
        value = settings.get(f"company_{field}")
        if value:
            facts.append({"topic": field, "answer": f"{label} {value}."})
    async with AsyncSessionLocal() as db:
        rows = await get_company_info(db)
    for row in rows:
        if row.answer and not (row.category == "hours" and settings.get("company_hours")):
            facts.append({"topic": row.question or row.category, "answer": row.answer})
    return facts

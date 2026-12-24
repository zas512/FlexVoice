from app.db.crud import get_company_info
from app.db.database import database_session


async def business_facts(settings: dict) -> list[dict]:
    facts = [
        {
            "topic": "bookable services and durations",
            "answer": "We offer "
            + ", ".join(
                f"{name} ({minutes} minutes)"
                for name, minutes in settings["services"].items()
            )
            + ".",
        }
    ]
    for field, label in (
        ("hours", "Our hours are"),
        ("address", "Our address is"),
        ("phone", "Our phone number is"),
        ("name", "Our company is"),
    ):
        value = settings.get(f"company_{field}")
        if value:
            facts.append({"topic": field, "answer": f"{label} {value}."})
    async with database_session() as db:
        rows = await get_company_info(db)
    for row in rows:
        if row.answer and row.category not in {"hours", "services"}:
            facts.append({"topic": row.question or row.category, "answer": row.answer})
    return facts

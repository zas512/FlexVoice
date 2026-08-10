"""Idempotent database seed: company info, AgentSettings defaults, and the admin user.

Run after `prisma migrate`:  python prisma/seed.py
"""

import asyncio
import os
import sys

# Allow importing the app package when run as a plain script.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import config  # noqa: E402
from app.db.database import AsyncSessionLocal  # noqa: E402

COMPANY_INFO = [
    {
        "category": "hours",
        "question": "What are your hours?",
        "answer": "We're open Monday through Friday from 9 AM to 6 PM, Saturday from 10 AM to 5 PM, and closed on Sunday.",
    },
    {
        "category": "services",
        "question": "What services do you offer?",
        "answer": "We offer general product assistance, customer support, appointment scheduling, information routing, and query triaging.",
    },
    {
        "category": "inventory",
        "question": "What products do you have available?",
        "answer": "We offer customizable VoIP communication modules, real-time speech analytics tools, agent monitoring software, and cloud telephony solutions.",
    },
    {
        "category": "policies",
        "question": "What is your refund policy?",
        "answer": "We offer a 30-day satisfaction guarantee. If you are not completely satisfied, please contact support for a full refund.",
    },
    {
        "category": "financing",
        "question": "Do you offer flexible billing?",
        "answer": "Yes, we offer monthly subscription plans, pay-as-you-go call volume pricing, and enterprise annual contracts with custom SLA tiers.",
    },
]


async def seed_company_info(db) -> None:
    for row in COMPANY_INFO:
        existing = await db.companyinfo.find_first(where={"question": row["question"]})
        if not existing:
            await db.companyinfo.create(data=row)
            print(f"  + seeded company_info: {row['category']}")
        else:
            print(f"  = existing company_info: {row['category']}")


async def seed_agent_settings(db) -> None:
    defaults = {
        "agent_name": config.AGENT_NAME,
        "company_name": config.COMPANY_NAME,
        "company_hours": config.COMPANY_HOURS,
        "company_address": config.COMPANY_ADDRESS,
        "company_phone": config.COMPANY_PHONE,
        "company_timezone": config.COMPANY_TIMEZONE,
        "elevenlabs_voice_id": config.ELEVENLABS_VOICE_ID,
        "elevenlabs_voice_name": config.ELEVENLABS_VOICE_NAME,
        "elevenlabs_model": config.ELEVENLABS_MODEL,
        "llm_model": config.LLM_MODEL,
        "agent_instructions": config.AGENT_INSTRUCTIONS or None,
    }
    existing = await db.agentsettings.find_unique(where={"id": 1})
    if existing:
        await db.agentsettings.update(where={"id": 1}, data=defaults)
        print("  = updated agent_settings (id=1)")
    else:
        await db.agentsettings.create(data={"id": 1, **defaults})
        print("  + created agent_settings (id=1)")


async def seed_admin_user(db) -> None:
    if not config.ADMIN_PASSWORD:
        print("  ! ADMIN_PASSWORD not set; skipping admin user")
        return
    from app.auth import get_password_hash

    existing = await db.user.find_unique(where={"username": config.ADMIN_USERNAME})
    if existing:
        print(f"  = existing admin user: {config.ADMIN_USERNAME}")
        return
    await db.user.create(
        data={
            "username": config.ADMIN_USERNAME,
            "hashed_password": get_password_hash(config.ADMIN_PASSWORD),
            "full_name": "FlexVoice Admin",
            "is_active": True,
        }
    )
    print(f"  + created admin user: {config.ADMIN_USERNAME}")


async def main() -> None:
    async with AsyncSessionLocal() as db:
        await seed_company_info(db)
        await seed_agent_settings(db)
        await seed_admin_user(db)
    print("Seed complete.")


if __name__ == "__main__":
    asyncio.run(main())

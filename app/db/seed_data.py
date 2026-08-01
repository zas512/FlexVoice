"""Script to populate company dummy data"""
import asyncio
from app.db.database import AsyncSessionLocal, init_db
from app.db.models import CompanyInfo

async def seed_company_data():
    await init_db()
    
    dummy_data = [
        {
            "category": "hours",
            "question": "What are your hours?",
            "answer": "We're open Monday through Friday from 9 AM to 6 PM, Saturday from 10 AM to 5 PM, and closed on Sunday."
        },
        {
            "category": "services",
            "question": "What services do you offer?",
            "answer": "We offer general product assistance, customer support, appointment scheduling, information routing, and query triaging. We also provide full technical and billing support."
        },
        {
            "category": "inventory",
            "question": "What products do you have available?",
            "answer": "We offer customizable VoIP communication modules, real-time speech analytics tools, agent monitoring software, and cloud telephony solutions."
        },
        {
            "category": "policies",
            "question": "What is your refund policy?",
            "answer": "We offer a 30-day satisfaction guarantee. If you are not completely satisfied with our voice services, please contact support for a full refund."
        },
        {
            "category": "financing",
            "question": "Do you offer flexible billing?",
            "answer": "Yes, we offer monthly subscription plans, pay-as-you-go call volume pricing, and enterprise annual contracts with custom SLA tiers."
        },
    ]
    
    async with AsyncSessionLocal() as db:
        for data in dummy_data:
            info = CompanyInfo(**data)
            db.add(info)
        await db.commit()
    
    print("✅ Dummy data seeded successfully!")

if __name__ == "__main__":
    asyncio.run(seed_company_data())
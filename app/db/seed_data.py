"""Script to populate dealership dummy data"""
import asyncio
from app.db.database import AsyncSessionLocal, init_db
from app.db.models import DealershipInfo

async def seed_dealership_data():
    await init_db()
    
    dummy_data = [
        {
            "category": "hours",
            "question": "What are your hours?",
            "answer": "We're open Monday through Friday from 9 AM to 7 PM, Saturday from 10 AM to 5 PM, and closed on Sunday."
        },
        {
            "category": "services",
            "question": "What services do you offer?",
            "answer": "We offer full-service maintenance including oil changes, brake service, tire rotation, engine diagnostics, transmission service, and major repairs. We also have a state-of-the-art body shop."
        },
        {
            "category": "inventory",
            "question": "What cars do you have available?",
            "answer": "We have a wide selection of new and certified pre-owned vehicles. Our inventory includes sedans, SUVs, trucks, and electric vehicles from top manufacturers."
        },
        {
            "category": "policies",
            "question": "Do you offer loaner cars?",
            "answer": "Yes, we offer complimentary loaner vehicles for service appointments lasting more than 4 hours, subject to availability. Please request one when booking your appointment."
        },
        {
            "category": "financing",
            "question": "Do you offer financing?",
            "answer": "Yes, we have a dedicated finance team that works with multiple lenders to find the best rates. We offer financing for both new and pre-owned vehicles with flexible terms."
        },
    ]
    
    async with AsyncSessionLocal() as db:
        for data in dummy_data:
            info = DealershipInfo(**data)
            db.add(info)
        await db.commit()
    
    print("✅ Dummy data seeded successfully!")

if __name__ == "__main__":
    asyncio.run(seed_dealership_data())
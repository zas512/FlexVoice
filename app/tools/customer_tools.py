from typing import Dict, Any
from app.db.crud import get_customer_by_phone, create_customer, update_customer
from app.db.database import AsyncSessionLocal

async def save_customer_data(name: str, phone: str, email: str = None) -> Dict[str, Any]:
    """Save or update customer data"""
    try:
        async with AsyncSessionLocal() as db:
            customer = await get_customer_by_phone(db, phone)
            
            if customer:
                update_data = {"name": name}
                if email:
                    update_data["email"] = email
                await update_customer(db, customer.id, **update_data)
                return {"success": True, "message": "Customer information updated."}
            else:
                await create_customer(db, name=name, phone=phone, email=email)
                return {"success": True, "message": "New customer created."}
                
    except Exception as e:
        print(f"Customer Save Error: {e}")
        return {"success": False, "message": "Unable to save customer data."}

async def get_customer_info(phone: str) -> Dict[str, Any]:
    """Look up customer by phone number"""
    try:
        async with AsyncSessionLocal() as db:
            customer = await get_customer_by_phone(db, phone)
            
            if customer:
                return {
                    "success": True,
                    "customer": {
                        "name": customer.name,
                        "phone": customer.phone,
                        "email": customer.email,
                        "notes": customer.notes
                    }
                }
            else:
                return {"success": False, "message": "No customer found with that phone number."}
                
    except Exception as e:
        return {"success": False, "message": "Error looking up customer."}
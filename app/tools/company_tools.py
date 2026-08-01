from typing import Dict, Any
from app.db.crud import search_company_info
from app.db.database import AsyncSessionLocal
from app.config import config

async def get_company_info(query: str) -> Dict[str, Any]:
    """Search for company information"""
    try:
        # Basic info from config
        basic_info = {
            "hours": config.COMPANY_HOURS,
            "address": config.COMPANY_ADDRESS,
            "phone": config.COMPANY_PHONE,
            "name": config.COMPANY_NAME
        }
        
        # Search database for specific info
        async with AsyncSessionLocal() as db:
            results = await search_company_info(db, query)
            
            if results:
                return {
                    "success": True,
                    "info": [{"question": r.question, "answer": r.answer} for r in results],
                    "basic_info": basic_info
                }
            else:
                return {
                    "success": True,
                    "info": [],
                    "basic_info": basic_info,
                    "message": f"I found some general information about {config.COMPANY_NAME}."
                }
                
    except Exception as e:
        print(f"Company Info Error: {e}")
        return {"success": False, "message": "Unable to retrieve company information."}

from typing import Dict, Any
from app.db.crud import search_dealership_info
from app.db.database import AsyncSessionLocal
from app.config import config

async def get_dealership_info(query: str) -> Dict[str, Any]:
    """Search for dealership information"""
    try:
        # Basic info from config
        basic_info = {
            "hours": config.DEALERSHIP_HOURS,
            "address": config.DEALERSHIP_ADDRESS,
            "phone": config.DEALERSHIP_PHONE,
            "name": config.DEALERSHIP_NAME
        }
        
        # Search database for specific info
        async with AsyncSessionLocal() as db:
            results = await search_dealership_info(db, query)
            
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
                    "message": f"I found some general information about {config.DEALERSHIP_NAME}."
                }
                
    except Exception as e:
        print(f"Dealership Info Error: {e}")
        return {"success": False, "message": "Unable to retrieve dealership information."}
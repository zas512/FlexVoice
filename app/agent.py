import re
from typing import Dict, Any, List
from app.services.llm_service import LLMService
from app.tools.appointment_tools import book_appointment, check_appointment_status
from app.tools.customer_tools import save_customer_data, get_customer_info
from app.tools.company_tools import get_company_info
from app.db.crud import create_call_log, update_call_log
from app.db.database import AsyncSessionLocal
from app.config import config
import json

class VoiceAgent:
    def __init__(self, company_name: str = None, **kwargs):
        self.llm = LLMService()
        self.company_name = company_name or kwargs.get('dealership_name') or config.COMPANY_NAME
        self.conversation_history = []
        self.current_call_sid = None
        
    async def initialize_call(self, call_sid: str, caller_number: str):
        """Initialize a new call session"""
        self.current_call_sid = call_sid
        self.conversation_history = []
        
        # Log call start
        async with AsyncSessionLocal() as db:
            await create_call_log(db, {
                "call_sid": call_sid,
                "caller_number": caller_number
            })
    
    async def process_input(self, user_input: str) -> str:
        """Process user input and generate response"""
        try:
            # Add to conversation history
            self.conversation_history.append({
                "role": "user",
                "content": user_input
            })
            
            # Get LLM response
            response = await self.llm.generate_response(
                user_input, 
                self.conversation_history
            )
            
            # Check for tool calls
            if "[TOOL_CALL:" in response:
                response = await self._handle_tool_call(response)
            
            # Add to conversation history
            self.conversation_history.append({
                "role": "assistant",
                "content": response
            })
            
            # Update call log with transcript
            await self._update_call_log()
            
            return response
            
        except Exception as e:
            print(f"Agent Error: {e}")
            return "I'm having trouble understanding. Could you please repeat that?"
    
    async def _handle_tool_call(self, response: str) -> str:
        """Execute tool calls and return natural language response"""
        # Extract tool call
        tool_pattern = r'\[TOOL_CALL:\s*([^\]]+)\]'
        matches = re.findall(tool_pattern, response)
        
        if matches:
            tool_call = matches[0]
            # Parse function name and parameters
            func_name = tool_call.split('(')[0].strip()
            params_str = tool_call.split('(')[1].split(')')[0].strip()
            
            # Execute the appropriate tool
            result = await self._execute_tool(func_name, params_str)
            
            # Get LLM to format the response
            formatted_response = await self.llm.generate_response(
                f"Tool result: {json.dumps(result)}",
                self.conversation_history
            )
            
            return formatted_response
        
        return response
    
    async def _execute_tool(self, func_name: str, params_str: str) -> Dict[str, Any]:
        """Execute the called tool function"""
        try:
            # Parse parameters
            params = {}
            if params_str:
                # Simple key=value parsing
                pairs = params_str.split(',')
                for pair in pairs:
                    if '=' in pair:
                        key, value = pair.split('=', 1)
                        params[key.strip()] = value.strip().strip('"\'')
            
            # Route to appropriate tool
            if func_name == "save_customer_data":
                return await save_customer_data(
                    name=params.get('name', ''),
                    phone=params.get('phone', ''),
                    email=params.get('email')
                )
            elif func_name == "get_customer_data":
                return await get_customer_info(params.get('phone', ''))
            elif func_name == "book_appointment":
                return await book_appointment(
                    customer_phone=params.get('phone', ''),
                    customer_name=params.get('customer_name', ''),
                    appointment_type=params.get('appointment_type', 'service'),
                    vehicle_make=params.get('vehicle_make', ''),
                    vehicle_model=params.get('vehicle_model', ''),
                    preferred_date=params.get('preferred_date', ''),
                    preferred_time=params.get('preferred_time', '')
                )
            elif func_name == "check_appointment_status":
                return await check_appointment_status(int(params.get('appointment_id', 0)))
            elif func_name == "get_company_info":
                return await get_company_info(params.get('query', ''))
            else:
                return {"success": False, "message": "Unknown tool requested."}
                
        except Exception as e:
            print(f"Tool Execution Error: {e}")
            return {"success": False, "message": "Error executing tool."}
    
    async def get_greeting(self) -> str:
        """Get the initial greeting"""
        greeting = f"Hi, thanks for calling {self.company_name}. I'm your AI assistant and can help book an appointment, check status, or answer questions. What can I help you with today?"
        self.conversation_history.append({
            "role": "assistant",
            "content": greeting
        })
        return greeting
    
    async def _update_call_log(self):
        """Update call log with current conversation"""
        try:
            async with AsyncSessionLocal() as db:
                transcript = "\n".join([
                    f"{msg['role']}: {msg['content']}" 
                    for msg in self.conversation_history
                ])
                await update_call_log(db, self.current_call_sid, transcript=transcript)
        except Exception as e:
            print(f"Log Update Error: {e}")
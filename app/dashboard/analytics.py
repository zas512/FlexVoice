from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
from app.db.database import AsyncSessionLocal
from app.db.models import CallLog, Appointment, Customer
from app.services.redis_service import RedisService
from sqlalchemy import func, select, and_
import json

redis_service = RedisService()

class AnalyticsService:
    async def get_dashboard_stats(self) -> Dict[str, Any]:
        """Get real-time dashboard statistics"""
        async with AsyncSessionLocal() as db:
            # Today's stats
            today = datetime.utcnow().date()
            
            # Total calls today
            calls_today = await db.execute(
                select(func.count(CallLog.id)).where(
                    func.date(CallLog.created_at) == today
                )
            )
            
            # Appointments booked today
            appointments_today = await db.execute(
                select(func.count(Appointment.id)).where(
                    func.date(Appointment.created_at) == today,
                    Appointment.status == 'scheduled'
                )
            )
            
            # New customers today
            new_customers_today = await db.execute(
                select(func.count(Customer.id)).where(
                    func.date(Customer.created_at) == today
                )
            )
            
            # Active calls
            active_calls = await redis_service.get_active_call_count()
            
            # Average call duration
            avg_duration = await db.execute(
                select(func.avg(CallLog.duration_seconds)).where(
                    CallLog.duration_seconds.isnot(None),
                    func.date(CallLog.created_at) == today
                )
            )
            
            return {
                "calls_today": calls_today.scalar() or 0,
                "appointments_booked_today": appointments_today.scalar() or 0,
                "new_customers_today": new_customers_today.scalar() or 0,
                "active_calls": active_calls,
                "average_call_duration": round(avg_duration.scalar() or 0, 2),
                "success_rate": await self._calculate_success_rate(db, today)
            }
    
    async def get_call_history(
        self, 
        date_from: Optional[str] = None,
        date_to: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Get call history with optional date filtering"""
        async with AsyncSessionLocal() as db:
            query = select(CallLog).order_by(CallLog.created_at.desc()).limit(100)
            
            if date_from:
                query = query.where(CallLog.created_at >= datetime.fromisoformat(date_from))
            if date_to:
                query = query.where(CallLog.created_at <= datetime.fromisoformat(date_to))
            
            result = await db.execute(query)
            calls = result.scalars().all()
            
            return [
                {
                    "call_sid": call.call_sid,
                    "caller_number": call.caller_number,
                    "caller_name": call.caller_name,
                    "duration": call.duration_seconds,
                    "outcome": call.outcome,
                    "created_at": call.created_at.isoformat()
                }
                for call in calls
            ]
    
    async def get_call_analytics(self, period: str = "24h") -> Dict[str, Any]:
        """Get detailed call analytics"""
        async with AsyncSessionLocal() as db:
            # Calculate time range
            now = datetime.utcnow()
            if period == "24h":
                since = now - timedelta(hours=24)
            elif period == "7d":
                since = now - timedelta(days=7)
            elif period == "30d":
                since = now - timedelta(days=30)
            else:
                since = now - timedelta(hours=24)
            
            # Hourly call distribution
            hourly_dist = await db.execute(
                select(
                    func.extract('hour', CallLog.created_at).label('hour'),
                    func.count(CallLog.id).label('count')
                ).where(
                    CallLog.created_at >= since
                ).group_by('hour').order_by('hour')
            )
            
            # Outcome distribution
            outcomes = await db.execute(
                select(
                    CallLog.outcome,
                    func.count(CallLog.id)
                ).where(
                    CallLog.created_at >= since
                ).group_by(CallLog.outcome)
            )
            
            return {
                "period": period,
                "total_calls": await self._get_total_calls(db, since),
                "hourly_distribution": {row.hour: row.count for row in hourly_dist},
                "outcomes": {row.outcome: row.count for row in outcomes if row.outcome},
                "avg_duration": await self._get_avg_duration(db, since)
            }
    
    async def get_appointment_analytics(self) -> Dict[str, Any]:
        """Get appointment booking analytics"""
        async with AsyncSessionLocal() as db:
            # Appointment types distribution
            types = await db.execute(
                select(
                    Appointment.appointment_type,
                    func.count(Appointment.id)
                ).group_by(Appointment.appointment_type)
            )
            
            # Status distribution
            statuses = await db.execute(
                select(
                    Appointment.status,
                    func.count(Appointment.id)
                ).group_by(Appointment.status)
            )
            
            return {
                "appointment_types": {row.appointment_type: row.count for row in types},
                "status_distribution": {row.status: row.count for row in statuses}
            }
    
    async def get_performance_metrics(self) -> Dict[str, Any]:
        """Get AI agent performance metrics"""
        # These would come from your monitoring system
        return {
            "avg_response_time": 1.2,  # seconds
            "success_rate": 95.5,  # percentage
            "containment_rate": 78.3,  # percentage handled without human
            "customer_satisfaction": 4.2  # out of 5
        }
    
    async def _calculate_success_rate(self, db, date) -> float:
        """Calculate call success rate for a given date"""
        total = await db.execute(
            select(func.count(CallLog.id)).where(
                func.date(CallLog.created_at) == date
            )
        )
        
        successful = await db.execute(
            select(func.count(CallLog.id)).where(
                func.date(CallLog.created_at) == date,
                CallLog.outcome.in_(['booked_appointment', 'transferred', 'message_taken'])
            )
        )
        
        total_count = total.scalar() or 0
        if total_count == 0:
            return 0.0
        
        return round((successful.scalar() or 0) / total_count * 100, 2)
    
    async def _get_total_calls(self, db, since) -> int:
        result = await db.execute(
            select(func.count(CallLog.id)).where(CallLog.created_at >= since)
        )
        return result.scalar() or 0
    
    async def _get_avg_duration(self, db, since) -> float:
        result = await db.execute(
            select(func.avg(CallLog.duration_seconds)).where(
                CallLog.created_at >= since,
                CallLog.duration_seconds.isnot(None)
            )
        )
        return round(result.scalar() or 0, 2)
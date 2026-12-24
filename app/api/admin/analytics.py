from collections import Counter
from datetime import UTC, datetime, time, timedelta
from typing import Any

from app.db.database import database_session
from app.services.redis_service import redis_service

_SUCCESS_OUTCOMES = {"booked_appointment", "transferred", "message_taken"}


def _start_of_day(now: datetime) -> datetime:
    return datetime.combine(now.date(), time.min, tzinfo=UTC)


class AnalyticsService:
    async def get_dashboard_stats(self) -> dict[str, Any]:
        """Get real-time dashboard statistics."""
        now = datetime.now(UTC)
        today_start = _start_of_day(now)
        today_end = today_start + timedelta(days=1)

        async with database_session() as db:
            calls_today = await db.calllog.count(
                where={"created_at": {"gte": today_start, "lt": today_end}}
            )
            appointments_today = await db.appointment.count(
                where={
                    "status": "scheduled",
                    "created_at": {"gte": today_start, "lt": today_end},
                }
            )
            new_customers_today = await db.customer.count(
                where={"created_at": {"gte": today_start, "lt": today_end}}
            )
            calls_today_rows = await db.calllog.find_many(
                where={"created_at": {"gte": today_start, "lt": today_end}},
                take=500,
            )
            avg_duration = self._avg_duration(calls_today_rows)

        active_calls = await redis_service.get_active_call_count()
        success_rate = self._success_rate(calls_today_rows)

        return {
            "calls_today": calls_today,
            "appointments_booked_today": appointments_today,
            "new_customers_today": new_customers_today,
            "active_calls": active_calls,
            "average_call_duration": round(avg_duration, 2),
            "success_rate": round(success_rate, 2),
        }

    async def get_call_history(
        self, date_from: str | None = None, date_to: str | None = None
    ) -> list[dict[str, Any]]:
        """Get recent calls with optional date filtering."""
        from app.db.crud import list_call_logs

        since = datetime.fromisoformat(date_from) if date_from else None
        until = datetime.fromisoformat(date_to) if date_to else None

        async with database_session() as db:
            calls = await list_call_logs(db, date_from=since, date_to=until, limit=100)

        return [
            {
                "id": c.id,
                "call_sid": c.call_sid,
                "caller_number": c.caller_number,
                "duration": c.duration_seconds,
                "outcome": c.outcome,
                "transcript": c.transcript,
                "summary": c.summary,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in calls
        ]

    async def get_call_analytics(self, period: str = "24h") -> dict[str, Any]:
        """Get call analytics aggregated in Python from recent rows."""
        now = datetime.now(UTC)
        hours = {"24h": 24, "7d": 24 * 7, "30d": 24 * 30}.get(period, 24)
        since = now - timedelta(hours=hours)

        async with database_session() as db:
            rows = await db.calllog.find_many(
                where={"created_at": {"gte": since}},
                order={"created_at": "desc"},
                take=1000,
            )

        hourly: Counter = Counter()
        outcomes: Counter = Counter()
        durations = []
        for row in rows:
            if row.created_at:
                hourly[row.created_at.hour] += 1
            if row.outcome:
                outcomes[row.outcome] += 1
            if row.duration_seconds:
                durations.append(row.duration_seconds)

        avg = sum(durations) / len(durations) if durations else 0
        return {
            "period": period,
            "total_calls": len(rows),
            "hourly_distribution": {str(k): v for k, v in sorted(hourly.items())},
            "outcomes": dict(outcomes),
            "avg_duration": round(avg, 2),
        }

    async def get_appointment_analytics(self) -> dict[str, Any]:
        """Get appointment booking analytics."""
        async with database_session() as db:
            appointments = await db.appointment.find_many(take=1000)

        types: Counter = Counter(
            a.appointment_type for a in appointments if a.appointment_type
        )
        statuses: Counter = Counter(a.status for a in appointments if a.status)
        return {
            "appointment_types": dict(types),
            "status_distribution": dict(statuses),
        }

    async def get_performance_metrics(self) -> dict[str, Any]:
        """Best-effort agent performance metrics derived from available data."""
        stats = await self.get_dashboard_stats()
        return {
            "avg_response_time": None,
            "success_rate": stats["success_rate"],
            "containment_rate": None,
            "customer_satisfaction": None,
        }

    # --- helpers ---------------------------------------------------------------
    @staticmethod
    def _avg_duration(rows) -> float:
        durations = [r.duration_seconds for r in rows if r.duration_seconds]
        return sum(durations) / len(durations) if durations else 0

    @staticmethod
    def _success_rate(rows) -> float:
        if not rows:
            return 0.0
        successful = sum(1 for r in rows if r.outcome in _SUCCESS_OUTCOMES)
        return successful / len(rows) * 100

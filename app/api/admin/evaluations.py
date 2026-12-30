import asyncio
import json
import os
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from prisma.types import EvaluationWhereInput

from app.auth import get_current_active_user
from app.config import config
from app.db.database import database_session

router = APIRouter(
    prefix="/api/admin/evaluations",
    tags=["evaluations"],
    dependencies=[Depends(get_current_active_user)],
)


@router.get("")
async def evaluations(start: date, end: date):
    if start > end or (end - start).days > 365 or end == date.max:
        raise HTTPException(422, "Select a range of up to 366 days.")
    window: EvaluationWhereInput = {
        "created_at": {
            "gte": datetime.combine(start, time.min, UTC),
            "lt": datetime.combine(end, time.min, UTC) + timedelta(days=1),
        }
    }
    async with database_session() as db:
        jobs = await db.evaluation.find_many(
            where=window, order={"id": "desc"}, take=1001
        )
    return {
        "sample": config.EVAL_GEMINI_PERCENT,
        "truncated": len(jobs) > 1000,
        "jobs": [
            {
                "id": j.id,
                "sid": j.call_sid,
                "date": j.created_at,
                "status": j.status,
                "report": json.loads(j.report) if j.report else None,
            }
            for j in jobs[:1000]
        ],
    }


@router.get("/{evaluation_id:int}")
async def transcript(evaluation_id: int):
    async with database_session() as db:
        job = await db.evaluation.find_unique(where={"id": evaluation_id})
        if not job:
            raise HTTPException(404, "Evaluation missing.")
        call = await db.calllog.find_unique(where={"call_sid": job.call_sid})
    return {"transcript": call.transcript if call else None}


# Run a fixed set of mock conversations outside the serving process. Mocked
# dependencies must never be patched globally on a live receptionist.
suite_lock = asyncio.Lock()


def run_suite():
    import subprocess

    root = Path(__file__).resolve().parents[3]
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "VIRTUAL_ENV",
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
        }
    }
    env.update(PYTHON_DOTENV_DISABLED="1", PYTHONDONTWRITEBYTECODE="1")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "scripts.evaluation_scenarios"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=root,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(503, "Scenario run timed out.") from exc
    if result.returncode:
        raise HTTPException(
            503, "Scenario suite unavailable. Check the API installation."
        )
    return json.loads(result.stdout)


@router.post("/scenarios")
async def scenarios():
    if suite_lock.locked():
        raise HTTPException(409, "Scenarios already running.")
    async with suite_lock:
        return await asyncio.to_thread(run_suite)

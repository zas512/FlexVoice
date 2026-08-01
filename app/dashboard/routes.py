from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from app.auth import get_current_active_user
from app.dashboard.analytics import AnalyticsService
from typing import Optional
from datetime import datetime, timedelta

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
analytics = AnalyticsService()
templates = Jinja2Templates(directory="app/dashboard/templates")

@router.get("/", response_class=HTMLResponse)
async def dashboard_home(request: Request):
    """Admin dashboard home page"""
    stats = await analytics.get_dashboard_stats()
    return templates.TemplateResponse(
        "dashboard.html",
        {"request": request, "stats": stats}
    )

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Login page"""
    return templates.TemplateResponse("login.html", {"request": request})

@router.post("/login")
async def login(username: str, password: str):
    """Login endpoint"""
    from app.auth import authenticate_user, create_access_token
    from datetime import timedelta
    
    user = authenticate_user(username, password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    access_token = create_access_token(
        data={"sub": user["username"]},
        expires_delta=timedelta(minutes=30)
    )
    
    return {"access_token": access_token, "token_type": "bearer"}

@router.get("/api/stats")
async def get_stats(current_user = Depends(get_current_active_user)):
    """Get dashboard statistics"""
    return await analytics.get_dashboard_stats()

@router.get("/api/calls")
async def get_calls(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    current_user = Depends(get_current_active_user)
):
    """Get call history with filters"""
    return await analytics.get_call_history(date_from, date_to)

@router.get("/api/analytics/calls")
async def get_call_analytics(
    period: str = "24h",
    current_user = Depends(get_current_active_user)
):
    """Get call analytics"""
    return await analytics.get_call_analytics(period)

@router.get("/api/analytics/appointments")
async def get_appointment_analytics(
    current_user = Depends(get_current_active_user)
):
    """Get appointment analytics"""
    return await analytics.get_appointment_analytics()

@router.get("/api/analytics/performance")
async def get_performance_metrics(
    current_user = Depends(get_current_active_user)
):
    """Get AI agent performance metrics"""
    return await analytics.get_performance_metrics()
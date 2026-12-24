import re
from datetime import datetime
from zoneinfo import ZoneInfo

from app.booking.schedule import is_open, legacy_week

QUESTIONS = {
    "appointment_type": "What would you like to book an appointment for?",
    "customer_name": "What name should I put on the booking?",
    "phone": "What phone number should I use for the booking?",
    "preferred_date": "What day would you like to come in?",
    "preferred_time": "What time would you prefer?",
}


def clean_phone(number):
    phone = re.sub(r"[\s().-]", "", number or "")
    return phone if re.fullmatch(r"\+?[0-9]{7,15}", phone) else ""


def booking_prompt(details, timezone, hours=None, *, weekly_hours=None, duration=60):
    for field, question in QUESTIONS.items():
        if not details.get(field):
            return False, question
    try:
        start = datetime.fromisoformat(
            f"{details['preferred_date']}T{details['preferred_time']}"
        )
        if (
            start.strftime("%Y-%m-%d %H:%M")
            != f"{details['preferred_date']} {details['preferred_time']}"
        ):
            raise ValueError("Expected a local date and minute")
    except ValueError:
        return False, "Could you give me the date and time again?"
    if start <= datetime.now(ZoneInfo(timezone)).replace(tzinfo=None):
        return (
            False,
            "That time has passed. What future date and time would you prefer?",
        )
    week = weekly_hours if weekly_hours is not None else legacy_week(hours or "")
    if not is_open(start, duration, week, timezone):
        return (
            False,
            f"Our hours are {hours}. What other day and time would work for a {duration}-minute appointment?",
        )
    when = start.strftime("%A, %B %d, %Y at %I:%M %p")
    return True, (
        f"A {details['appointment_type']} appointment for {details['customer_name']} on {when}, "
        f"business local time, lasting {duration} minutes, with callback number {details['phone']}. Should I book it?"
    )


def normalized_reply(text):
    return " ".join(re.findall(r"[a-z0-9']+", text.lower()))

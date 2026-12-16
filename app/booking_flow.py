import re
from datetime import datetime
from zoneinfo import ZoneInfo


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


def within_listed_hours(start, hours):
    """Validate a weekly weekday-range schedule when its format is unambiguous."""
    day = r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
    clock = r"(\d{1,2}(?::\d{2})?\s*[ap]m)"
    match = re.fullmatch(
        rf"{day}\s*(?:through|to|-)\s*{day}[, ]+{clock}\s*(?:to|-)\s*{clock}",
        (hours or "").strip(), re.IGNORECASE,
    )
    if not match:
        return True
    first, last, opens, closes = match.groups()
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    first_day = weekdays.index(first.lower())
    if (start.weekday() - first_day) % 7 > (weekdays.index(last.lower()) - first_day) % 7:
        return False

    def minute_of_day(value):
        value = value.replace(" ", "")
        parsed = datetime.strptime(value, "%I:%M%p" if ":" in value else "%I%p")
        return parsed.hour * 60 + parsed.minute

    try:
        minutes = start.hour * 60 + start.minute
        return minute_of_day(opens) <= minutes and minutes + 60 <= minute_of_day(closes)
    except ValueError:
        return True


def booking_prompt(details, timezone, hours=None):
    for field, question in QUESTIONS.items():
        if not details.get(field):
            return False, question
    try:
        start = datetime.fromisoformat(f"{details['preferred_date']}T{details['preferred_time']}")
        if start.strftime("%Y-%m-%d %H:%M") != f"{details['preferred_date']} {details['preferred_time']}":
            raise ValueError("Expected a local date and minute")
    except ValueError:
        return False, "Could you give me the date and time again?"
    if start <= datetime.now(ZoneInfo(timezone)).replace(tzinfo=None):
        return False, "That time has passed. What future date and time would you prefer?"
    if not within_listed_hours(start, hours):
        return False, f"Our hours are {hours}. What other day and time would work for a one-hour appointment?"
    when = start.strftime("%A, %B %d, %Y at %I:%M %p")
    return True, (
        f"A {details['appointment_type']} appointment for {details['customer_name']} on {when}, "
        f"business local time, with callback number {details['phone']}. Should I book it?"
    )


def normalized_reply(text):
    return " ".join(re.findall(r"[a-z0-9']+", text.lower()))

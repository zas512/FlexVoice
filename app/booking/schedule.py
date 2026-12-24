import re
from calendar import day_abbr, day_name
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DEFAULT_SERVICES = {"Consultation": 60, "Service": 60}


def parse_clock(value):
    for fmt in ("%H:%M", "%I:%M%p", "%I%p"):
        try:
            t = datetime.strptime(value.strip().replace(" ", ""), fmt)
            return t.hour * 60 + t.minute
        except ValueError:
            continue
    raise ValueError("Use a time such as 09:00 or 5 PM.")


def intervals(value):
    result = []
    for span in value.split(",") if value.strip() else []:
        opening, closing = span.split("-")
        start, end = parse_clock(opening), parse_clock(closing)
        if end <= start or (result and start < result[-1][1]):
            raise ValueError(
                "Opening intervals must be ordered and end after they start."
            )
        result.append((start, end))
    return result


def validate_week(week):
    if set(week) - set(DAYS):
        raise ValueError("Use Mon through Sun for weekly hours.")
    for span in week.values():
        intervals(span)
    return week


def legacy_week(hours):
    day = r"([A-Za-z]+)"
    clock = r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)"
    match = re.fullmatch(
        rf"{day}\s*(?:through|to|-)\s*{day}[, ]+{clock}\s*(?:to|-)\s*{clock}",
        hours.strip(),
        re.IGNORECASE,
    )
    if not match:
        return {}
    first, last, opening, closing = match.groups()
    try:
        names = {
            name.casefold(): index
            for labels in (day_name, day_abbr)
            for index, name in enumerate(labels)
        }
        first, last = names[first.casefold()], names[last.casefold()]
        start, end = parse_clock(opening), parse_clock(closing)
        span = f"{start // 60:02}:{start % 60:02}-{end // 60:02}:{end % 60:02}"
        return validate_week(
            {
                day: span
                for i, day in enumerate(DAYS)
                if (i - first) % 7 <= (last - first) % 7
            }
        )
    except KeyError, ValueError:
        return {}


def is_open(start, duration, week, zone):
    minutes = start.hour * 60 + start.minute
    end = start + timedelta(minutes=duration)
    tz = ZoneInfo(zone)
    if any(
        t.replace(tzinfo=tz, fold=0).utcoffset()
        != t.replace(tzinfo=tz, fold=1).utcoffset()
        for t in (start, end)
    ):
        return False
    if start.replace(tzinfo=tz).utcoffset() != end.replace(tzinfo=tz).utcoffset():
        return False
    if start.replace(tzinfo=tz) <= datetime.now(UTC):
        return False
    return any(
        a <= minutes and minutes + duration <= b
        for a, b in intervals(week.get(DAYS[start.weekday()], ""))
    )


def spoken_hours(week):
    return (
        "; ".join(f"{day} {week[day]}" for day in DAYS if week.get(day))
        or "Closed all week"
    )


def service_for(name, services):
    return next(
        (
            (label, minutes)
            for label, minutes in services.items()
            if label.casefold() == (name or "").strip().casefold()
        ),
        None,
    )

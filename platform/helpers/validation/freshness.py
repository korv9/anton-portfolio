"""One timestamp policy for the publication gate and the public heartbeat."""
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo


def duration(text: str) -> timedelta:
    match = re.fullmatch(r"(\d+)([hd])", text)
    if not match:
        raise ValueError(f"fresh_within must be <n>h or <n>d, got {text!r}")
    return timedelta(hours=int(match[1]) * (24 if match[2] == "d" else 1))


def problem(label: str, value, now: datetime, within: str, *, stockholm: bool = False) -> str:
    if not value:
        return f"missing {label}"
    try:
        if not isinstance(value, str) or value[10:11] != "T":
            raise ValueError
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            if not stockholm:
                raise ValueError
            stamp = stamp.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
            if stamp.astimezone(UTC).astimezone(stamp.tzinfo) != stamp:
                raise ValueError  # a nonexistent hour when daylight saving begins
        stamp = stamp.astimezone(UTC)
    except (ValueError, OverflowError):
        return f"invalid {label}"
    if stamp > now:
        return f"{label} is in the future"
    if now - stamp > duration(within):
        return f"{label} {stamp.isoformat()}, older than {within}"
    return ""

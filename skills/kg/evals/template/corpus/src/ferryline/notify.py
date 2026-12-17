"""Tells passengers when their sailing changes."""

DELAY_THRESHOLD_MINUTES = 15


def should_alert(delay_minutes: int) -> bool:
    return delay_minutes >= DELAY_THRESHOLD_MINUTES


def departure_message(sailing_id: str, delay_minutes: int) -> str:
    return f"Sailing {sailing_id} leaves {delay_minutes} minutes late."

from __future__ import annotations

from datetime import datetime, timedelta

def format_visit_time(epoch_seconds: int, now: datetime | None = None) -> str:
    moment = datetime.fromtimestamp(epoch_seconds)
    today = (now or datetime.now()).date()
    clock = moment.strftime("%H:%M")
    if moment.date() == today:
        return f"Hoje, {clock}"
    if moment.date() == today - timedelta(days=1):
        return f"Ontem, {clock}"
    return f"{moment.strftime('%d/%m/%Y')}, {clock}"

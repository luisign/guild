from __future__ import annotations
from datetime import datetime, timedelta
from guild.i18n import tr

def format_visit_time(epoch_seconds: int, now: datetime | None = None) -> str:
    moment = datetime.fromtimestamp(epoch_seconds)
    today = (now or datetime.now()).date()
    clock = moment.strftime("%H:%M")
    if moment.date() == today:
        return tr("time.today", clock=clock)
    if moment.date() == today - timedelta(days=1):
        return tr("time.yesterday", clock=clock)
    return tr("time.other", date=moment.strftime(tr("time.date_format")), clock=clock)

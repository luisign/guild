from datetime import datetime
from guild.utils.time_format import format_visit_time

NOW = datetime(2026, 12, 19, 10, 30)

def stamp(year, month, day, hour, minute):
    return int(datetime(year, month, day, hour, minute).timestamp())

def test_today_shows_only_the_clock():
    assert format_visit_time(stamp(2026, 12, 19, 8, 5), NOW) == "Hoje, 08:05"

def test_yesterday_is_named():
    assert format_visit_time(stamp(2026, 12, 18, 23, 59), NOW) == "Ontem, 23:59"

def test_older_days_show_the_date():
    assert format_visit_time(stamp(2026, 12, 17, 9, 0), NOW) == "17/12/2026, 09:00"
    assert format_visit_time(stamp(2025, 1, 2, 14, 7), NOW) == "02/01/2025, 14:07"

def test_midnight_boundaries():
    assert format_visit_time(stamp(2026, 12, 19, 0, 0), NOW) == "Hoje, 00:00"
    assert format_visit_time(stamp(2026, 12, 18, 0, 0), NOW) == "Ontem, 00:00"
    assert format_visit_time(stamp(2026, 12, 17, 23, 59), NOW) == "17/12/2026, 23:59"

def test_without_a_reference_time_uses_the_current_one():
    assert format_visit_time(int(datetime.now().timestamp())).startswith("Hoje, ")

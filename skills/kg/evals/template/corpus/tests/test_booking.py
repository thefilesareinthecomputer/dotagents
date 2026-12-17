from datetime import datetime, timedelta

from ferryline.booking import amendment_cutoff, refund_due


def test_cutoff_is_ninety_minutes_before():
    dep = datetime(2026, 5, 1, 12, 0)
    assert amendment_cutoff(dep) == dep - timedelta(minutes=90)


def test_no_refund_after_a_day():
    t = datetime(2026, 5, 1)
    assert refund_due(t, t + timedelta(hours=25), 10.0) == 0.0

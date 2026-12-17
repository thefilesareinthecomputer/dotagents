"""Readings from one tide gauge."""


def smooth(readings):
    """Median of each window of three, so one bad reading does not raise an alarm."""
    out = []
    for i in range(1, len(readings) - 1):
        out.append(sorted(readings[i - 1:i + 2])[1])
    return out


def level_trend(readings):
    return readings[-1] - readings[0] if readings else 0

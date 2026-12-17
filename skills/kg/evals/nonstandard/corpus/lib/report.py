"""The band a harbor master sees for the latest readings."""
from lib.gauge import smooth
from lib.thresholds import band


def latest_band(readings):
    levels = smooth(readings)
    return band(levels[-1]) if levels else "normal"

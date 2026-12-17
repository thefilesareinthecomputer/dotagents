"""When a level becomes a warning."""

HIGH_WATER_CM = 520
LOW_WATER_CM = 80


def band(level_cm):
    if level_cm >= HIGH_WATER_CM:
        return "high"
    if level_cm <= LOW_WATER_CM:
        return "low"
    return "normal"

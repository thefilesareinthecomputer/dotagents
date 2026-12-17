"""Fares for one seat on one sailing."""

BASE_FARE = 12.50
LOAD_FACTOR_SURGE = 0.8
SURGE_RATE = 1.25


def surge_multiplier(seats_sold: int, capacity: int) -> float:
    """1.0 until the boat is mostly sold, then the surge rate."""
    if capacity and seats_sold / capacity >= LOAD_FACTOR_SURGE:
        return SURGE_RATE
    return 1.0


def fare_for(seats_sold: int, capacity: int, child: bool = False) -> float:
    fare = BASE_FARE * surge_multiplier(seats_sold, capacity)
    return round(fare * (0.5 if child else 1.0), 2)

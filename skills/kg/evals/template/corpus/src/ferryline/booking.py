"""Bookings: hold a seat, confirm it, change or cancel it."""
from datetime import datetime, timedelta

from .pricing import fare_for
from .storage import BookingStore

REFUND_WINDOW_HOURS = 24
CHANGE_CUTOFF_MINUTES = 90


class Booking:
    def __init__(self, sailing_id: str, passenger: str, fare: float):
        self.sailing_id = sailing_id
        self.passenger = passenger
        self.fare = fare


def amendment_cutoff(departure: datetime) -> datetime:
    """After this moment a booking is locked: no new seat, no new name."""
    return departure - timedelta(minutes=CHANGE_CUTOFF_MINUTES)


def refund_due(booked_at: datetime, now: datetime, fare: float) -> float:
    """The whole fare back inside the window, nothing after it."""
    return fare if now - booked_at <= timedelta(hours=REFUND_WINDOW_HOURS) else 0.0


def book(store: BookingStore, sailing, passenger: str) -> Booking:
    booking = Booking(sailing.id, passenger, fare_for(sailing.sold, sailing.capacity))
    store.save(booking)
    return booking

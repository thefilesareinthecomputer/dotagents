"""Where bookings are kept."""


class BookingStore:
    def __init__(self):
        self._rows = {}

    def save(self, booking):
        self._rows[(booking.sailing_id, booking.passenger)] = booking

    def for_sailing(self, sailing_id):
        return [b for (s, _), b in self._rows.items() if s == sailing_id]

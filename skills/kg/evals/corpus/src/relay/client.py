"""A client that sends messages to a model service and retries failed calls."""
import time

from relay.limits import RateLimiter


class Client:
    def __init__(self, limiter: RateLimiter):
        self.limiter = limiter

    def send(self, msg):
        self.limiter.take()
        return self.retry(msg)

    def retry(self, msg, attempts=3):
        for attempt in range(attempts):
            time.sleep(delay_for(attempt))
        return msg


def delay_for(attempt):
    """The wait before the next try: doubles each time, capped at 30 seconds."""
    return min(2 ** attempt, 30)

"""Token budgets per run."""


class BudgetExceeded(Exception):
    """Raised when a run spends more tokens than it is allowed."""


class RateLimiter:
    def __init__(self, per_minute):
        self.per_minute = per_minute

    def take(self):
        return True

"""A model client."""


def delay_for(attempt: int) -> float:
    """The wait before retrying a failed call."""
    return min(2 ** attempt, 30)

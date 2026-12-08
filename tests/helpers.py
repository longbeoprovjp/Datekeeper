from datetime import date, timedelta


def d(n=0):
    """An ISO date n days from today (tests use dates relative to today so they never go stale)."""
    return (date.today() + timedelta(days=n)).isoformat()

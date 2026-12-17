"""Ratio of the wall limit to the 10 seconds the search schedule was written for.

The loader sets SCALE once, before any search runs. Deadlines already follow
the slower clock. Budgets that leave this process, or that count work, convert here.
"""
SCALE = 1.0


def real(seconds):
    """Wall seconds for a helper process, which keeps its own clock."""
    return seconds * SCALE


def work(count):
    """A count limit that grows with the wall limit."""
    return int(count * SCALE)

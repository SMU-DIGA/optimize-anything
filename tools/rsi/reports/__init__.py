"""Shared rendering and data locations for the project page and RSI reports."""


def history_path(docs, filename):
    """The frozen v4 control still reads these two tables directly from docs/."""
    if filename in ('rsi-search-v4.csv', 'rsi-defaults-v4.csv'):
        return docs / filename
    return docs / 'rsi-history' / filename

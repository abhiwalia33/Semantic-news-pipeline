"""Helpers for streamlit_app.py (kept separate so they can be unit tested).

HTML safety: every value that comes from the API/database must go through esc,
snippet or safe_url before being placed into markup rendered with
unsafe_allow_html=True.
"""
import html
from urllib.parse import urlparse

WAKING_UP_MESSAGE = "The demo database may be waking up - please try again in a minute"


def http_error_message(status) -> str:
    """User-facing message for an HTTP error status (an int, or None if unknown).

    A 5xx usually means the free-tier database is paused or still resuming.
    """
    if isinstance(status, int) and status >= 500:
        return WAKING_UP_MESSAGE
    shown = status if status is not None else "unknown"
    return f"The API returned an error (status {shown}). Please try again shortly."


def esc(value) -> str:
    """Escape text for use in HTML element content or a quoted attribute."""
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def snippet(text, max_chars: int = 400) -> str:
    """Truncate first, then escape, so an entity like &amp; is never cut in half."""
    return esc((text or "")[:max_chars].strip())


def safe_url(url) -> str:
    """Escaped URL for an href; anything that isn't http(s) becomes '#'."""
    if not url or urlparse(str(url)).scheme.lower() not in ("http", "https"):
        return "#"
    return esc(url)

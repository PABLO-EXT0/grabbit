"""Turn whatever stopped a download into a message that says what to do next."""

import errno

import httpx

from .probe import FetchError

EXPIRED = "Link expired - open the page again and press Download all (finished videos are skipped)."
LINK = "The link may have expired: open the page again and send it to Grabbit once more."
ADVICE = {
    401: f"The server wants you to sign in. {LINK}",
    403: EXPIRED,
    404: f"The file isn't there. {LINK}",
    410: EXPIRED,
    429: "The server got too many requests: wait a while, then press Resume.",
}


def describe(error: BaseException, folder: str) -> str:
    """The message stored with a failed job; `folder` is where it was writing."""
    text = str(error) or type(error).__name__
    code = getattr(error, "errno", None)
    # ffmpeg and SQLite report a full disk only in words.
    if code in (errno.ENOSPC, errno.EDQUOT) or any(
        words in text for words in ("No space left on device", "database or disk is full")
    ):
        return f"Disk full: free some space for {folder}, then press Resume."
    if code in (errno.EACCES, errno.EPERM, errno.EROFS):
        return f"Can't write to {folder}: permission denied. Choose another folder."
    if isinstance(error, FetchError) and error.status:
        advice = ADVICE.get(error.status)
        if error.status >= 500:
            advice = "The server has a problem: try Resume later."
        return f"{text}. {advice}" if advice else text
    if isinstance(error, httpx.TimeoutException):
        return "The server stopped responding. Check your network, then press Resume."
    if isinstance(error, httpx.ConnectError):
        if "CERTIFICATE" in text or "SSL" in text:
            return f"Could not make a secure connection to the server: {text}"
        return f"Can't reach the server: check your network, then press Resume. ({text})"
    if isinstance(error, httpx.TransportError):
        return f"The connection was lost: check your network, then press Resume. ({text})"
    return text

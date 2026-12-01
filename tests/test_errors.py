import errno

import httpx
import pytest

from grabbit.core.errors import describe
from grabbit.core.probe import FetchError

FOLDER = "/downloads"


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (httpx.ConnectError("[Errno -2] Name or service not known"), "check your network"),
        (httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]"), "secure connection"),
        (httpx.ReadTimeout(""), "stopped responding"),
        (httpx.RemoteProtocolError("connection closed early"), "connection was lost"),
        (OSError(errno.ENOSPC, "No space left on device"), "Disk full"),
        (RuntimeError("ffmpeg: av_write: No space left on device"), "Disk full"),
        (RuntimeError("database or disk is full"), "Disk full"),
        (PermissionError(errno.EACCES, "Permission denied"), "permission"),
        (OSError(errno.EROFS, "Read-only file system"), "permission"),
        (FetchError("HTTP 403 Forbidden", 403), "expired"),
        (FetchError("HTTP 401 Unauthorized", 401), "sign"),
        (FetchError("HTTP 404 Not Found", 404), "expired"),
        (FetchError("HTTP 410 Gone", 410), "expired"),
        (FetchError("HTTP 429 Too Many Requests", 429), "wait"),
        (FetchError("HTTP 503 Service Unavailable", 503), "later"),
    ],
)
def test_messages_say_what_to_do(error, words):
    message = describe(error, FOLDER)
    assert words.lower() in message.lower()
    if isinstance(error, FetchError):
        assert message.startswith(str(error))


def test_folder_is_named_when_it_matters():
    for code in (errno.ENOSPC, errno.EACCES):
        assert FOLDER in describe(OSError(code, "x"), FOLDER)


def test_other_errors_keep_their_own_words():
    assert describe(ValueError("odd"), FOLDER) == "odd"
    assert describe(ValueError(), FOLDER) == "ValueError"

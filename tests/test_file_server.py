from http.client import IncompleteRead
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest


def get(url, range_=None, method="GET"):
    headers = {"Range": range_} if range_ else {}
    return urlopen(Request(url, headers=headers, method=method), timeout=10)


@pytest.mark.parametrize("name", ["1mb.bin", "50mb.bin"])
def test_full_download(file_server, test_files, name):
    with get(file_server.url(name)) as response:
        assert response.status == 200
        assert response.read() == test_files[name]


@pytest.mark.parametrize(
    ("range_", "expected"),
    [
        ("bytes=0-0", slice(0, 1)),
        ("bytes=100-199", slice(100, 200)),
        ("bytes=1000-", slice(1000, None)),
        ("bytes=-10", slice(-10, None)),
    ],
)
def test_range(file_server, test_files, range_, expected):
    with get(file_server.url("1mb.bin"), range_) as response:
        assert response.status == 206
        assert response.read() == test_files["1mb.bin"][expected]


def test_unsatisfiable_range(file_server):
    with pytest.raises(HTTPError) as error:
        get(file_server.url("1mb.bin"), "bytes=99999999-")
    assert error.value.code == 416


def test_head(file_server):
    with get(file_server.url("1mb.bin"), method="HEAD") as response:
        assert response.headers["Content-Length"] == str(1024 * 1024)
        assert response.headers["Accept-Ranges"] == "bytes"


def test_flaky_drops_then_recovers(file_server, test_files):
    file_server.drops = 1
    with get(file_server.url("1mb.bin")) as response, pytest.raises(IncompleteRead):
        response.read()
    with get(file_server.url("1mb.bin")) as response:
        assert response.read() == test_files["1mb.bin"]

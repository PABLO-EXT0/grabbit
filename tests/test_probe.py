import httpx
import pytest

from grabbit.core.probe import FetchError, filename_from, probe


async def run(url, headers=None):
    async with httpx.AsyncClient() as client:
        return await probe(client, url, headers or {})


async def test_head_probe(file_server):
    info = await run(file_server.url("1mb.bin"))
    assert (info.size, info.accept_ranges, info.filename) == (1024 * 1024, True, "1mb.bin")
    assert info.content_type == "application/octet-stream"
    assert info.etag == '"v1"'
    assert info.last_modified
    assert [r[0] for r in file_server.requests] == ["HEAD"]


async def test_falls_back_to_ranged_get(file_server):
    file_server.head = False
    info = await run(file_server.url("1mb.bin"))
    assert (info.size, info.accept_ranges) == (1024 * 1024, True)
    assert file_server.requests[-1][2]["range"] == "bytes=0-0"


async def test_no_range_support(file_server):
    file_server.ranges = False
    info = await run(file_server.url("1mb.bin"))
    assert (info.size, info.accept_ranges) == (1024 * 1024, False)


async def test_missing_file_is_an_error(file_server):
    with pytest.raises(FetchError) as error:
        await run(file_server.url("nope"))
    assert error.value.status == 404


async def test_redirect_keeps_secrets_on_same_origin_only(make_server):
    origin, other = make_server(), make_server()
    origin.redirects = {"same": "/1mb.bin", "cross": other.url("1mb.bin")}
    headers = {"Cookie": "s=1", "Authorization": "Bearer t", "Referer": "http://page/"}

    info = await run(origin.url("same"), headers)
    assert info.url == origin.url("1mb.bin")
    assert info.headers == headers
    assert origin.requests[-1][2]["cookie"] == "s=1"

    info = await run(origin.url("cross"), headers)
    assert info.url == other.url("1mb.bin")
    assert info.headers == {"Referer": "http://page/"}
    assert "cookie" not in other.requests[-1][2]
    assert "authorization" not in other.requests[-1][2]
    assert other.requests[-1][2]["referer"] == "http://page/"


async def test_redirect_loop_is_an_error(file_server):
    file_server.redirects = {"loop": "/loop"}
    with pytest.raises(FetchError, match="redirect"):
        await run(file_server.url("loop"))


@pytest.mark.parametrize(
    ("disposition", "url", "expected"),
    [
        ('attachment; filename="a b.mp4"', "http://x/y", "a b.mp4"),
        ("attachment; filename=plain.zip; size=3", "http://x/y", "plain.zip"),
        (
            "attachment; filename=\"fallback\"; filename*=UTF-8''na%C3%AFve.txt",
            "http://x/y",
            "naïve.txt",
        ),
        ('attachment; filename="../../.bashrc"', "http://x/y", "bashrc"),
        ('attachment; filename="..\\\\..\\\\evil.exe"', "http://x/y", "evil.exe"),
        (None, "http://x/dir/v%20id.mp4?token=1", "v id.mp4"),
        (None, "http://x/%2e%2e%2f%2e%2e%2fetc%2fpasswd", "passwd"),
        (None, "http://x/", "download"),
        ('attachment; filename=".."', "http://x/", "download"),
    ],
)
def test_filename(disposition, url, expected):
    assert filename_from(disposition, url) == expected


def test_filename_is_length_limited():
    name = filename_from(None, "http://x/" + "é" * 300 + ".mp4")
    assert len(name.encode()) <= 200
    assert name.endswith(".mp4")

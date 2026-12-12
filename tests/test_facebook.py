"""Facebook share links: a local server stands in for facebook.com, which tests never contact."""

import pytest

from grabbit.core.streams import StreamError, facebook
from grabbit.core.streams.ytdlp import explain

LOCAL = frozenset({"127.0.0.1"})
SHARE = [
    "https://www.facebook.com/share/v/1R3P1MBF4U",
    "https://facebook.com/share/r/abc/",
    "https://m.facebook.com/share/p/abc",
    "https://web.facebook.com/share/v/abc?mibextid=x",
    "https://fb.watch/abc123/",
]
OTHER = [
    "https://www.facebook.com/watch/?v=1",
    "https://www.facebook.com/reel/1",
    "https://www.facebook.com/share/other/1",
    "https://evilfacebook.com/share/v/1",
    "https://example.test/share/v/1",
    "ftp://fb.watch/abc",
]


@pytest.fixture
def server(make_server):
    return make_server({})


@pytest.mark.parametrize("url", SHARE)
def test_share_links_are_recognised(url):
    assert facebook.is_share_link(url)


@pytest.mark.parametrize("url", OTHER)
def test_other_links_are_left_alone(url):
    assert not facebook.is_share_link(url)


async def test_a_share_link_is_followed_to_the_video_page(server):
    server.redirects["share/v/1"] = "/s2"
    server.redirects["s2"] = "/watch/?v=42"
    server.files["watch/"] = b"x"
    server.requests.clear()
    final = await facebook.follow(server.url("share/v/1"), trusted=LOCAL)
    assert final == server.url("watch/?v=42")
    assert "Chrome" in server.requests[0][2]["user-agent"]


async def test_a_login_redirect_is_explained(server):
    server.redirects["share/v/2"] = "/login/?next=%2Fwatch"
    with pytest.raises(StreamError, match="logged in.*enable browser cookies"):
        await facebook.follow(server.url("share/v/2"), trusted=LOCAL)


async def test_a_redirect_loop_gives_up(server):
    server.redirects["a"] = "/b"
    server.redirects["b"] = "/a"
    server.requests.clear()
    assert await facebook.follow(server.url("a"), trusted=LOCAL) == server.url("a")
    assert len(server.requests) == facebook.HOPS


async def test_an_unreachable_server_leaves_the_address(unused_tcp_port):
    url = f"http://127.0.0.1:{unused_tcp_port}/x"
    assert await facebook.follow(url) == url


async def test_cookies_go_to_facebook_hosts_only(server):
    server.redirects["a"] = "/b"
    server.files["b"] = b"x"
    server.requests.clear()
    await facebook.follow(server.url("a"), "c_user=1")  # local host is not trusted
    assert server.requests == []


async def test_a_redirect_to_another_host_is_not_followed(server):
    server.redirects["a"] = server.url("b").replace("127.0.0.1", "localhost")
    server.files["b"] = b"x"
    server.requests.clear()
    assert await facebook.follow(server.url("a"), "c_user=1", trusted=LOCAL) == server.url("a")
    assert len(server.requests) == 1  # nothing was sent to localhost: no request, no cookie


async def test_a_redirect_to_http_is_not_followed(server):
    server.redirects["a"] = "http://www.facebook.com/watch/?v=1"
    server.requests.clear()
    assert await facebook.follow(server.url("a"), trusted=LOCAL) == server.url("a")
    assert len(server.requests) == 1


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://fb.watch/a", "http://fb.watch/a"])
async def test_an_invalid_scheme_falls_back(url):
    assert await facebook.follow(url, "c_user=1") == url


async def test_a_redirect_to_an_invalid_url_falls_back(server):
    server.redirects["a"] = "http://[bad/"
    assert await facebook.follow(server.url("a"), trusted=LOCAL) == server.url("a")


async def test_resolve_ignores_other_addresses(server):
    url = server.url("share/v/1")  # right path, wrong host
    server.redirects["share/v/1"] = "/login/"
    assert await facebook.resolve(url) == url


@pytest.mark.parametrize(
    "reason",
    [
        "ERROR: [facebook] 1: This video is only available for registered users",
        "ERROR: [facebook] 1: No video found. Check if this post is accessible in your browser",
        "ERROR: [facebook] 1: You must log in to continue",
    ],
)
def test_facebook_login_errors_get_advice(reason):
    assert explain(reason) == facebook.LOGIN_REQUIRED


def test_other_errors_are_not_mistaken_for_facebook_login():
    assert explain("ERROR: [youtube] x: No video found").startswith("yt-dlp:")
    assert explain("ERROR: [facebook] 1: Video unavailable").startswith("yt-dlp:")

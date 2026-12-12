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


# Cookies from the configured browser, for share links of page jobs.


@pytest.fixture
def local_share(monkeypatch):
    monkeypatch.setattr(facebook, "is_share_link", lambda url: True)


async def test_resolve_uses_the_firefox_sign_in(server, local_share, monkeypatch):
    seen = []

    async def site_cookie(browser, domain):
        seen.append((browser, domain))
        return "c_user=1; xs=2"

    monkeypatch.setattr(facebook, "site_cookie", site_cookie)
    server.redirects["share/v/1"] = "/watch/?v=1"
    server.files["watch/"] = b"x"
    server.requests.clear()
    url = server.url("share/v/1")
    assert await facebook.resolve(url, {}, trusted=LOCAL, browser="firefox") == server.url(
        "watch/?v=1"
    )
    assert seen == [("firefox", "facebook.com")]
    assert server.requests[0][2]["cookie"] == "c_user=1; xs=2"


async def test_a_cookie_of_the_job_wins_over_the_browser(server, local_share, monkeypatch):
    async def site_cookie(browser, domain):
        raise AssertionError("the browser must not be read")

    monkeypatch.setattr(facebook, "site_cookie", site_cookie)
    server.requests.clear()
    await facebook.resolve(server.url("x"), {"Cookie": "a=b"}, trusted=LOCAL, browser="firefox")
    assert server.requests[0][2]["cookie"] == "a=b"


async def test_chrome_family_gets_the_open_it_on_facebook_advice(server, local_share):
    server.redirects["share/v/2"] = "/login/?next=1"
    for browser in ("chrome", "brave"):
        with pytest.raises(StreamError, match="Download button") as caught:
            await facebook.resolve(server.url("share/v/2"), {}, trusted=LOCAL, browser=browser)
        assert "cookie" not in str(caught.value).lower().replace("browser's sign-in", "")


async def test_no_browser_setting_keeps_the_old_advice(server, local_share):
    server.redirects["share/v/2"] = "/login/?next=1"
    with pytest.raises(StreamError, match="enable browser cookies"):
        await facebook.resolve(server.url("share/v/2"), {}, trusted=LOCAL)


def _cookie_db(path, rows):
    import sqlite3
    from contextlib import closing

    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT, expiry INTEGER,"
            " isSecure INTEGER, originAttributes TEXT NOT NULL DEFAULT '')"
        )
        db.executemany("INSERT INTO moz_cookies VALUES (?,?,?,?,1,?)", rows)
        db.commit()


async def test_firefox_cookies_of_facebook_only(tmp_path, monkeypatch):
    from grabbit.core.streams import firefox

    db = tmp_path / "p" / "cookies.sqlite"
    _cookie_db(
        db,
        [
            (".facebook.com", "c_user", "1", 4102444800, ""),
            ("www.facebook.com", "xs", "2", 0, ""),
            (".facebook.com", "old", "3", 5, ""),
            (".facebook.com", "box", "4", 4102444800, "^userContextId=2"),
            (".evilfacebook.com", "evil", "5", 4102444800, ""),
            (".example.com", "other", "6", 4102444800, ""),
        ],
    )
    monkeypatch.setattr(firefox, "profile_database", lambda: str(db))
    assert await firefox.site_cookie("firefox", "facebook.com") == "c_user=1; xs=2"
    assert await firefox.site_cookie("chrome", "facebook.com") is None
    monkeypatch.setattr(firefox, "profile_database", lambda: None)
    assert await firefox.site_cookie("firefox", "facebook.com") is None

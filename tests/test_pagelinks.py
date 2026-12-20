"""The page reader: made-up pages, no real sites."""

import httpx
import pytest

from grabbit.core import pagelinks
from grabbit.core.pagelinks import PageError, parse, read

PAGE = "https://www.site.test/profile/x/playlist/y/"


def card(href, title="", image=True):
    picture = '<img src="t.jpg" alt="thumb">' if image else ""
    return f'<a href="{href}">{picture}{title}</a>'


def test_only_same_site_video_links_with_a_thumbnail_are_taken():
    html = "".join(
        [
            "<title>\n Picks </title>",
            card("/video-Ab1/one/"),
            card("/video-Ab1/one/", "One", image=False),
            card("https://site.test/de/view_video.php?viewkey=ph123", "Two"),
            card("/watch?v=9#t=1"),
            card("/hd-porn/Zz9/three-3/"),
            card("/video-aljEWQsYgEq/no-digit/", "Four"),
            card("/video-Ab2/text-only/", "no picture", image=False),
            card("/videos/", "section"),
            card("/video-search/cats/", "a search"),
            card("/profile/x2/", "someone"),
            card("https://ads.test/video-Ab3/ad/", "ad"),
            card("javascript:void(0)"),
            card("http://[bad/video-1/"),
            '<a rel="nofollow next" href="2/">more</a>',
        ]
    )
    title, videos, following = parse(html, PAGE)
    assert title == "Picks"
    assert videos == {
        "https://www.site.test/video-Ab1/one/": "One",
        "https://site.test/de/view_video.php?viewkey=ph123": "Two",
        "https://www.site.test/watch?v=9": "thumb",
        "https://www.site.test/hd-porn/Zz9/three-3/": "thumb",
        "https://www.site.test/video-aljEWQsYgEq/no-digit/": "Four",
    }
    assert following == PAGE + "2/"


def test_a_next_page_on_another_site_is_not_followed():
    assert parse('<link rel="next" href="https://other.test/2">', PAGE)[2] == ""


def site(pages):
    """A client serving `pages`: path -> (status, body or redirect target)."""

    def answer(request):
        status, body = pages.get(request.url.path, (404, ""))
        if status == 302:
            return httpx.Response(302, headers={"Location": body})
        return httpx.Response(status, headers={"Content-Type": "text/html"}, content=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(answer), follow_redirects=True)


def listing(number, following):
    return (200, card(f"/video-{number}/a/") + f'<link rel="next" href="{following}">')


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(pagelinks, "PAUSE", 0)
    monkeypatch.setattr(pagelinks, "LIMIT_PAUSE", 0)


async def test_pages_are_followed_until_they_repeat():
    pages = {"/a": listing(1, "/b"), "/b": listing(2, "/c"), "/c": listing(2, "/d")}
    async with site(pages) as client:
        found = await read("https://site.test/a", 100, client=client)
    assert len(found.videos) == 2 and not found.note


async def test_pages_stop_at_the_limit():
    pages = {f"/{n}": listing(n + 1, f"/{n + 1}") for n in range(50)}
    async with site(pages) as client:
        found = await read("https://site.test/0", 3, client=client)
    assert len(found.videos) == 4  # one more, to know there are more


async def test_stopping_after_too_many_pages_is_said(monkeypatch):
    monkeypatch.setattr(pagelinks, "PAGES", 2)
    pages = {f"/{n}": listing(n + 1, f"/{n + 1}") for n in range(5)}
    async with site(pages) as client:
        found = await read("https://site.test/0", 10, client=client)
    assert len(found.videos) == 2 and "after 2 pages" in found.note


@pytest.mark.parametrize(
    "answer, message",
    [
        ((403, ""), "blocks apps with a browser check.*Download all videos"),
        ((401, ""), "refused"),
        ((302, "/login?back=1"), "refused"),
        ((429, ""), "limiting"),
        ((500, ""), "error 500"),
    ],
)
async def test_a_refusal_is_reported(answer, message):
    async with site({"/a": answer, "/login": (200, card("/video-1/a/"))}) as client:
        with pytest.raises(PageError, match=message):
            await read("https://site.test/a", 10, client=client)


async def test_a_later_refusal_keeps_what_was_found():
    async with site({"/a": listing(1, "/b"), "/b": (429, "")}) as client:
        found = await read("https://site.test/a", 10, client=client)
    assert len(found.videos) == 1 and "incomplete" in found.note


async def test_a_huge_page_is_cut_off(monkeypatch):
    monkeypatch.setattr(pagelinks, "MAX_BYTES", 10)
    async with site({"/a": (200, card("/video-1/a/"))}) as client:
        assert len((await read("https://site.test/a", 10, client=client)).videos) <= 1


async def test_a_429_is_waited_out_and_retried(monkeypatch):
    waits, seen = [], []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(pagelinks.asyncio, "sleep", sleep)

    def answer(request):
        seen.append(1)
        if len(seen) <= 2:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(
            200, headers={"Content-Type": "text/html"}, content=card("/video-1/a/")
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        found = await read("https://site.test/a", 10, client=client)
    assert len(found.videos) == 1 and len(seen) == 3
    assert waits == [3, 3]  # the site's Retry-After, as given


async def test_a_429_without_retry_after_backs_off_with_jitter(monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(pagelinks.asyncio, "sleep", sleep)
    monkeypatch.setattr(pagelinks, "LIMIT_PAUSE", 2.0)
    async with site({"/a": (429, "")}) as client:
        with pytest.raises(PageError, match="limiting"):
            await read("https://site.test/a", 10, client=client)
    assert len(waits) == pagelinks.LIMIT_TRIES - 1
    for n, wait in enumerate(waits):
        assert 2.0 * 2**n * 0.7 <= wait <= 2.0 * 2**n * 1.3

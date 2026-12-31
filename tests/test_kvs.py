"""KVS sites: a local server stands in for the site; tests never contact a real one."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from grabbit.core import playlist
from grabbit.core.api import Manager
from grabbit.core.playlist import PlaylistError
from grabbit.core.streams import kvs

from .helpers import drain

LICENSE = "$518744617311584"
SCRAMBLED = (
    "function/0/https://st1.example.com/get_file/7/0123456789abcdef0123456789abcdef"
    "/12000/12345/12345_720p.mp4/"
)
DECODED = (
    "https://st1.example.com/get_file/7/69a8f4564fd83dcb773c12be1509ae20"
    "/12000/12345/12345_720p.mp4/"
)
MP4 = bytes(range(256)) * 400


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(kvs, "PAUSE", 0)


def test_the_scrambled_link_is_decoded():
    assert kvs.real_url(SCRAMBLED, LICENSE) == DECODED
    assert kvs.real_url("https://a.test/x.mp4", LICENSE) == "https://a.test/x.mp4"


def test_flashvars_in_both_quote_styles_with_alternatives():
    html = f"""<script>kt_player('kt_player', 'x', '100%', '100%', flashvars);
    var flashvars = {{
        video_id: '12345', video_title: "Some \\"clip\\"", license_code: '{LICENSE}',
        video_url: '{SCRAMBLED}', video_url_text: '720p HD',
        video_alt_url: "/get_file/1/a/1/1/1_480p.mp4/", video_alt_url_text: "480p",
        video_alt_url2: 'https://c.test/get_file/1/b/1/1/1_1080p.mp4/',
        video_alt_url3: 'https://c.test/get_file/1/b/1/1/nothing.mp4/', video_alt_url3_text: 'HD',
        rnd: '1'
    }};</script>"""
    found = kvs.parse_video(html, "https://s.test/de/videos/12345/clip/")
    assert found is not None
    assert [(h, u) for h, u, _ in found.variants] == [
        (0, "https://c.test/get_file/1/b/1/1/nothing.mp4/"),
        (480, "https://s.test/get_file/1/a/1/1/1_480p.mp4/"),
        (720, DECODED),
        (1080, "https://c.test/get_file/1/b/1/1/1_1080p.mp4/"),
    ]
    assert {e for _, _, e in found.variants} == {".mp4"}
    assert found.title == 'Some "clip"'


def test_a_page_without_flashvars_is_not_a_video():
    assert kvs.parse_video("<html>nothing</html>", "https://s.test/videos/1/x/") is None


# --- a fake site --------------------------------------------------------------------------------


def card(n):
    return (
        f'<a href="/de/videos/{n}/clip-{n}/" title="Clip {n}"><img src="t.jpg" alt="x"></a>'
        f'<a href="/de/videos/{n}/clip-{n}/">Clip {n}</a>'
    )


def listing(numbers, extra=""):
    cards = "".join(card(n) for n in numbers)
    return f'<title>Anna - Site</title><div class="list-videos">{cards}</div>{extra}'


AJAX = (
    '<div class="pagination"><a data-action="ajax" data-block-id="list_videos"'
    ' data-parameters="sort_by:post_date;from:3" href="#videos">3</a></div>'
)


class Site(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.log: list[tuple[str, dict]] = []
        self.pages = {}
        self.mp4s = {}

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    server: Site
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        headers = {k.lower(): v for k, v in self.headers.items()}
        self.server.log.append((self.path, headers))
        status, kind, body = 404, "text/plain", b""
        if parts.path in self.server.mp4s:
            if headers.get("referer") == self.server.base + self.server.mp4s[parts.path]:
                status, kind, body = 200, "video/mp4", MP4
            else:
                status = 403
        elif parts.path in self.server.pages:
            status, kind, text = self.server.pages[parts.path](query, headers)
            body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if "html" in kind else ""))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site():
    server = Site()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    path = "/de/creators/anna/"

    def profile(query, headers):
        if query.get("mode") == "async":  # the ajax page: from=3
            assert query["block_id"] == "list_videos" and query["from"] == "3"
            return 200, "text/html", listing([5, 6])
        if query.get("per_page") == "2" and query.get("from") == "2":
            return 200, "text/html", listing([3, 4], AJAX)
        if query.get("per_page") == "2":
            return 200, "text/html", listing([1, 2], '<link rel="next" href="?per_page=2&from=2">')
        return 200, "text/html", listing([1, 2], '<link rel="next" href="?from=2">')

    def second(query, headers):
        return 200, "text/html", listing([3, 4], AJAX)

    def routed(query, headers):
        return (second if query.get("from") == "2" else profile)(query, headers)

    server.pages[path] = routed
    yield server
    server.shutdown()
    server.server_close()


def video_page(site, n, *, alt=False):
    path = f"/de/videos/{n}/clip-{n}/"
    low, high = f"/get_file/1/a/{n}/{n}_480p.mp4/", f"/get_file/1/b/{n}/{n}_720p.mp4/"
    site.mp4s[low] = site.mp4s[high] = path
    extra = f"video_alt_url: '{site.base}{high}', video_alt_url_text: '720p HD'," if alt else ""
    html = (
        f"<title>Clip {n}</title><script>kt_player('kt_player', 'x');"
        f"var flashvars = {{ video_title: 'Clip {n}', license_code: '{LICENSE}', {extra}"
        f" video_url: '{site.base}{low}', video_url_text: '480p' }};</script>"
    )
    site.pages[path] = lambda q, h: (200, "text/html", html)
    return site.base + path


async def test_a_profile_over_three_pages_is_listed(site):
    url = site.base + "/de/creators/anna/"
    result = await playlist.list_playlist(url)
    assert [(e.title, e.kind, e.referer) for e in result.entries] == [
        (f"Clip {n}", "ytdlp", url) for n in range(1, 7)
    ]
    assert [e.url for e in result.entries][:2] == [
        f"{site.base}/de/videos/{n}/clip-{n}/" for n in (1, 2)
    ]
    assert (result.title, result.more) == ("Anna - Site", False)
    ajax = [p for p, _ in site.log if "mode=async" in p]
    assert len(ajax) == 1 and "block_id=list_videos" in ajax[0] and "sort_by=post_date" in ajax[0]


async def test_per_page_is_kept_and_the_limit_applies(site):
    url = site.base + "/de/creators/anna/?per_page=2"
    result = await playlist.list_playlist(url)
    assert [e.number for e in result.entries] == [1, 2, 3, 4, 5, 6]
    assert any("per_page=2" in p and "mode=async" in p for p, _ in site.log)
    short = await playlist.list_playlist(url, 3)
    assert (len(short.entries), short.more) == (3, True)


async def test_a_playlist_page_is_listed(site):
    site.pages["/playlists/9/mix/"] = lambda q, h: (200, "text/html", listing([7, 8]))
    result = await playlist.list_playlist(site.base + "/playlists/9/mix/")
    assert [e.title for e in result.entries] == ["Clip 7", "Clip 8"]


async def test_a_single_video_page_gives_its_variants(site):
    url = video_page(site, 4, alt=True)
    result = await playlist.list_playlist(url)
    assert result.single
    (entry,) = result.entries
    assert (entry.kind, entry.referer, entry.title) == ("file", url, "Clip 4")
    assert [v[0] for v in entry.variants] == [480, 720]
    assert entry.url == entry.variants[1][1]
    assert playlist.choose(entry, 480)[0] == entry.variants[0][1]


async def test_a_page_needing_the_referer_downloads_through_the_manager(site, tmp_path):
    url = video_page(site, 5, alt=True)
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        job_id = manager.add(
            url, {"Cookie": "a=1"}, str(tmp_path / "out") + "/", kind="ytdlp", max_height=480
        )
        await drain(manager, 30)
        job = manager.get(job_id)
    assert (job.status, job.error) == ("done", None)
    assert job.path.read_bytes() == MP4
    assert job.path.name == "Clip 5.mp4"
    assert any("_480p" in p for p, _ in site.log)
    assert not any("_720p" in p for p, _ in site.log)
    assert site.log[0][1]["cookie"] == "a=1"


async def test_a_media_hosts_cookie_is_not_sent_to_the_page(site, tmp_path):
    """After "try with yt-dlp" the job's address and cookie are the media server's."""
    page = video_page(site, 8).replace("127.0.0.1", "localhost")
    site.mp4s = {p: urlsplit(v).path for p, v in site.mp4s.items()}
    async with Manager(tmp_path / "jobs.db", backoff=0.01, interval=0.05) as manager:
        manager.add(
            site.base + "/stream.m3u8",
            {"Cookie": "cdn=secret", "Authorization": "Bearer secret"},
            str(tmp_path / "out") + "/",
            kind="ytdlp",
            page_url=page,
        )
        await drain(manager, 30)
    asked = [h for _, h in site.log if h["host"].startswith("localhost")]
    assert asked
    assert not any("cookie" in h or "authorization" in h for h in asked)


async def test_a_direct_link_without_the_referer_is_refused(site):
    url = video_page(site, 6)
    path = next(iter(site.mp4s))
    async with httpx.AsyncClient() as client:
        assert (await client.get(site.base + path)).status_code == 403
        found = await kvs.resolve(url, client)
        assert (
            found and (await client.get(found.variants[0][1], headers={"Referer": url})).is_success
        )


CHALLENGE = (
    "<html><head><title>Just a moment...</title></head><body>"
    "<noscript>Enable JavaScript</noscript></body></html>"
)


async def test_a_browser_check_is_reported_not_solved(site):
    site.pages["/de/creators/blocked/"] = lambda q, h: (403, "text/html", CHALLENGE)
    with pytest.raises(PlaylistError, match="blocks apps with a browser check") as blocked:
        await playlist.list_playlist(site.base + "/de/creators/blocked/")
    assert "Download all videos" in str(blocked.value)
    site.pages["/de/videos/9/x/"] = lambda q, h: (403, "text/html", CHALLENGE)
    async with httpx.AsyncClient() as client:
        with pytest.raises(kvs.Challenge, match="checks your browser"):
            await kvs.resolve(site.base + "/de/videos/9/x/", client)


async def test_other_pages_are_left_alone(site):
    site.pages["/de/creators/plain/"] = lambda q, h: (200, "text/html", "<p>hi</p>")
    async with httpx.AsyncClient() as client:
        assert await kvs.resolve(site.base + "/de/creators/plain/", client) is None


# --- real pages (kvs-demo.com and a browser-check page), saved as fixtures -----------------------

REAL = Path(__file__).parent / "fixtures" / "kvs"
DEMO = "https://www.kvs-demo.com"
ASYNC = (
    f"{DEMO}/playlists/78/pop2/?mode=async&function=get_block"
    "&block_id=playlist_view_playlist_view&sort_by=added2fav_date&from=2"
)


def real(name: str) -> str:
    return (REAL / f"real_{name}.html").read_text(encoding="utf8")


def test_real_video_page_with_a_random_flashvars_name():
    html = real("kd_video")
    assert "var flashvars" not in html
    url = f"{DEMO}/video/2188/easy/"
    assert kvs.classify(200, html, url) == "video"
    found = kvs.parse_video(html, url)
    assert found is not None
    assert [h for h, _, _ in found.variants] == [480, 720, 1080]
    assert found.title == "Easy"
    assert all("/get_file/" in u for _, u, _ in found.variants)


def test_real_playlist_page_has_real_titles_and_a_pager():
    html = real("kd_playlist")
    url = f"{DEMO}/playlists/78/pop2/"
    assert kvs.classify(200, html, url) == "listing"
    links = kvs.video_links(html, url)
    assert links
    assert dict(links)[f"{DEMO}/video/2188/easy/"] == "Easy"
    assert not {t.lower() for _, t in links} & kvs.GENERIC_ALT
    pages = kvs.next_pages(html, url, url)
    assert len(pages) == 1
    assert parse_qs(urlsplit(pages[0]).query)["from"] == ["2"]


def test_real_second_fragment_has_no_duplicates_or_back_links():
    html = real("kd_playlist_p2")
    url = f"{DEMO}/playlists/78/pop2/"
    assert len(kvs.video_links(html, url)) == 3
    assert kvs.next_pages(html, url, ASYNC) == []  # from 1 and 01 are behind page 2
    # a page that does link on gives each parameter once, even from an ajax address
    ahead = html.replace("from:1", "from:3").replace("from:01", "from:03")
    (address,) = kvs.next_pages(ahead, url, ASYNC)
    query = parse_qs(urlsplit(address).query)
    assert query["from"] == ["3"]
    assert all(len(v) == 1 for v in query.values())


def test_real_model_page_links_and_titles():
    html = real("kd_model")
    url = f"{DEMO}/models/beyonce/"
    assert kvs.classify(200, html, url) == "listing"
    links = kvs.video_links(html, url)
    assert len(links) == 9
    assert all(title and title.lower() not in kvs.GENERIC_ALT for _, title in links)
    assert kvs.next_pages(html, url, url) == []


def test_real_challenge_page_is_detected():
    html = real("site_model")
    url = "https://playlist-site.example/models/sample-model/"
    assert kvs.classify(403, html, url) == "challenge"
    assert "extension's Download button" in kvs.CHALLENGE


def test_login_links_are_not_pagers():
    html = '<div class="pagination"><a href="/login-required/">2</a><a href="/x/?p=2">3</a></div>'
    pages = kvs.next_pages(html, "https://s.test/de/creators/a/", "https://s.test/de/creators/a/")
    assert pages == ["https://s.test/x/?p=2"]


def test_a_video_page_without_readable_settings_is_not_a_listing():
    html = "<script>kt_player('a','b','1','1',x);</script>" + "".join(
        f'<a href="/videos/{n}/v/">v</a>' for n in range(3)
    )
    assert kvs.classify(200, html, "https://s.test/videos/9/x/") is None


# --- review fixes ---------------------------------------------------------------------------------


def test_a_bare_block_or_the_word_challenge_is_not_a_browser_check():
    assert not kvs.is_challenge(403, "<html><body>Forbidden</body></html>")
    assert not kvs.is_challenge(429, "<p>Too many requests</p>")
    assert not kvs.is_challenge(200, "<p>Our weekly challenge: bake bread.</p>")
    assert not kvs.is_challenge(403, "<p>challenge</p>" + "x" * 60_000)
    assert kvs.is_challenge(403, "<p>Please solve the challenge</p>")
    assert kvs.is_challenge(200, "<title>Just a moment...</title>")
    assert kvs.is_challenge(200, '<link href="/.bunny-shield/assets/x.css">')


def test_back_and_first_links_are_not_pagers():
    html = (
        '<div class="pagination"><a class="first" href="/x/?from=1">1</a>'
        '<a rel="prev" href="/x/?from=2">2</a><a class="prev" href="/x/?from=2">p</a>'
        '<a class="next" href="/x/?from=4">4</a></div>'
    )
    base = "https://s.test/de/creators/a/?from=3"
    assert kvs.next_pages(html, base, base) == ["https://s.test/x/?from=4"]


class _Job:
    max_height = None
    page_url = ""
    headers: dict = {}


async def test_a_non_kvs_page_that_refuses_the_prefetch_goes_to_ytdlp(site):
    from grabbit.core.streams.ytdlp import _kvs_direct

    site.pages["/videos/123/x"] = lambda q, h: (403, "text/html", "<p>Forbidden</p>")
    job = _Job()
    job.url = site.base + "/videos/123/x"
    seen: dict = {}
    async with httpx.AsyncClient() as client:
        assert await _kvs_direct(None, job, client, seen) is False
    assert not seen


async def test_a_challenge_falls_back_to_ytdlp_and_is_remembered(site):
    from grabbit.core.streams.ytdlp import _kvs_direct

    site.pages["/videos/124/x"] = lambda q, h: (403, "text/html", CHALLENGE)
    job = _Job()
    job.url = site.base + "/videos/124/x"
    seen: dict = {}
    async with httpx.AsyncClient() as client:
        assert await _kvs_direct(None, job, client, seen) is False
    assert seen == {"challenge": True}


@pytest.mark.parametrize(
    "status, said, checked",
    [(403, "HTTP Error 403", True), (403, "no video", False), (404, "HTTP Error 403", False)],
)
async def test_a_check_is_seen_on_a_page_named_without_a_number(site, status, said, checked):
    from grabbit.core.streams.ytdlp import _checked

    site.pages["/videos/a-clip/"] = lambda q, h: (
        status,
        "text/html",
        CHALLENGE if status == 403 else "gone",
    )
    job = _Job()
    job.url = job.page_url = site.base + "/videos/a-clip/"
    async with httpx.AsyncClient() as client:
        assert await _checked(job, client, said) is checked


async def test_ytdlps_own_error_is_kept_unless_it_looks_blocked(site, monkeypatch):
    site.pages["/de/creators/blocked2/"] = lambda q, h: (403, "text/html", CHALLENGE)
    url = site.base + "/de/creators/blocked2/"

    async def signin(*args, **kwargs):
        raise PlaylistError("Sign in to view this video")

    monkeypatch.setattr(playlist, "_ask_ytdlp", signin)
    with pytest.raises(PlaylistError, match="Sign in"):
        await playlist.list_playlist(url)

    async def forbidden(*args, **kwargs):
        raise PlaylistError("HTTP Error 403: Forbidden")

    monkeypatch.setattr(playlist, "_ask_ytdlp", forbidden)
    with pytest.raises(PlaylistError, match="blocks apps with a browser check"):
        await playlist.list_playlist(url)


def test_playlist_video_query_links_are_videos_not_pagers():
    base = "https://kvs.test/playlists/10001/some-list/?video=first-clip"
    html = (
        '<a href="/playlists/10001/some-list/?video=first-clip" title="First clip">x</a>'
        '<a href="https://kvs.test/playlists/10001/some-list/'
        '?video=second-clip&x=1">Second clip</a>'
        '<a href="/playlists/10001/some-list/?video=first-clip">again</a>'
        '<a href="/playlists/999/other/?video=elsewhere">o</a>'
        '<a rel="next" href="/playlists/10001/some-list/?page=2">n</a>'
        '<a class="next" href="/playlists/10001/some-list/?video=third-clip"></a>'
    )
    links = kvs.video_links(html, base)
    assert [a for a, _ in links] == [
        "https://kvs.test/playlists/10001/some-list/?video=first-clip",
        "https://kvs.test/playlists/10001/some-list/?video=second-clip",
        "https://kvs.test/playlists/10001/some-list/?video=third-clip",
    ]
    assert [t for _, t in links] == ["First clip", "Second clip", "third clip"]
    assert kvs.next_pages(html, base, base) == [
        "https://kvs.test/playlists/10001/some-list/?page=2"
    ]
    assert kvs.playlist_video(base) == "first-clip"
    assert kvs.playlist_video("https://kvs.test/playlists/10001/some-list/") == ""


# --- Astro "OpenPlayer" pages (synthetic fixtures mirroring the playlist site) ---

PB = "https://kvs.example.com/de/playlists/21297/example-list/"


def synthetic(name: str) -> str:
    return (REAL / f"openplayer_{name}.html").read_text(encoding="utf8")


def test_open_player_sources_decode_tuples_and_never_the_ad():
    found = kvs.open_player_sources(synthetic("video"), PB)
    assert [h for h, _, _ in found] == [360, 480, 720, 1080]
    assert all(u.startswith("https://kvs.example.com/get_video/28/") for _, u, _ in found)
    assert not any("vesexihutunujo" in u or "vast" in u for _, u, _ in found)
    assert found[-1][1].endswith("484231_1080p.mp4/?v-acctoken=FAKE1080&v-exp=1")
    assert "/484231.mp4/" in found[1][1]
    assert all(ext == ".mp4" for _, _, ext in found)


def test_open_player_fallbacks_and_filters():
    def island(name, props):
        return f"<astro-island component-url='/_astro/{name}.js' props='{props}'></astro-island>"

    initial = (
        '{"initialSource":[0,"https://kvs.example.com/get_video/1/a/b/c/c_720p.mp4/?t=1"],'
        '"vastUrl":[0,"https://x.vesexihutunujo.com/v"]}'
    )
    assert [h for h, _, _ in kvs.open_player_sources(island("OpenPlayer.x", initial))] == [720]
    assert kvs.open_player_sources(island("Other.x", initial)) == ()
    assert kvs.open_player_sources(island("OpenPlayer.x", "{not json")) == ()
    ad = '{"sources":[1,[[0,{"src":[0,"https://ads.vesexihutunujo.com/a.mp4"]}]]]}'
    assert kvs.open_player_sources(island("OpenPlayer.x", ad)) == ()
    tag = (
        '<video id="videoplayer" src="https://kvs.example.com/get_video/1/a/b/c/c_480p.mp4/?t=1">'
        '</video><video src="https://ads.vesexihutunujo.com/ad.mp4"></video>'
    )
    assert [h for h, _, _ in kvs.video_tag_sources(tag, PB)] == [480]


def test_parse_video_and_classify_for_an_open_player_page():
    html = synthetic("video")
    url = PB + "?video=clip-1"
    video = kvs.parse_video(html, url)
    assert video is not None
    assert video.title == "Example Clip & More"
    assert len(video.variants) == 4
    assert kvs.classify(200, html, url) == "video"
    assert kvs.parse_video("<html></html>", url) is None
    assert not kvs.is_challenge(200, html)


def test_astro_playlist_links_titles_and_forward_pagers():
    html = synthetic("playlist")
    url = PB + "?video=clip-1"
    assert kvs.classify(200, html, url) == "video"  # a ?video= address is one video
    links = kvs.video_links(html, url)
    assert len(links) == 12
    assert links[0] == (PB + "?video=clip-1", "Example Clip 1")
    assert links[11][1] == "Example Clip 12"
    assert len(kvs.video_links(html, "https://kvs.example.com/playlists/21297/example-list/")) == 12
    assert kvs.next_pages(html, url, url) == [
        PB + "?page=2&per_page=12",
        PB + "?page=3&per_page=12",
    ]
    p2 = PB + "?page=2&per_page=12"
    assert kvs.next_pages(html, p2, p2) == [PB + "?page=3&per_page=12"]
    assert kvs.classify(200, html, PB) == "listing"


PROFILE = "https://kvs.example.com/de/onlyfans-creators/jane-doe/"


def _profile(extra: str = "") -> str:
    def card(slug: str, title: str) -> str:
        return (
            f'<a class="_card_x" href="/de/videos/{slug}/"><img alt="{title}">'
            f'<span class="_title_x">{title}</span></a>'
        )

    return f"""<html><body>
    <astro-island component-url="/_astro/Header.js" props="{{}}"></astro-island>
    <a href="{PROFILE}">Profile</a><a href="/de/videos/">All</a>
    <a href="/de/videos/page/2/">p2</a><a href="/de/videos/popular/">Popular</a>
    <a href="/de/categories/amateur/">Amateur</a>
    {card("first-clip", "First clip")}{card("second-clip", "Second clip")}
    <a href="/de/videos/first-clip/#c">again</a><a href="https://other.test/de/videos/foreign/">x</a>
    <nav><a aria-label="Go to page 1" href="{PROFILE}">1</a>
    <a aria-label="Go to page 2" href="{PROFILE}?page=2">2</a>
    <a aria-label="Go to page 3" href="{PROFILE}?page=3">3</a></nav>{extra}</body></html>"""


def test_profile_page_slug_links_match_the_extension():
    assert kvs.is_listing_url(PROFILE)
    assert kvs.is_listing_url("https://s.test/users/jane/")
    links = kvs.video_links(_profile(), PROFILE)
    assert links == [
        ("https://kvs.example.com/de/videos/first-clip/", "First clip"),
        ("https://kvs.example.com/de/videos/second-clip/", "Second clip"),
    ]
    assert kvs.classify(200, _profile(), PROFILE) == "listing"


def test_slug_links_need_a_listing_path_or_marker_and_not_a_video_page():
    html = '<a href="/videos/a-1/">A</a><a href="/videos/b-2/">B</a>'
    island = '<astro-island component-url="/_astro/OpenPlayer.x.js" props="{}"></astro-island>'
    assert kvs.video_links(html, "https://s.test/about/") == []
    assert len(kvs.video_links(island + html, "https://s.test/about/")) == 2
    assert len(kvs.video_links(html, "https://s.test/tags/x/")) == 2
    assert kvs.video_links(island + html, "https://s.test/de/videos/current-clip/") == []


def test_profile_pagers_go_to_page_page_param_and_path_pages():
    assert kvs.next_pages(_profile(), PROFILE, PROFILE) == [
        PROFILE + "?page=2",
        PROFILE + "?page=3",
    ]
    p2 = PROFILE + "?page=2"
    assert kvs.next_pages(_profile(), p2, p2) == [PROFILE + "?page=3"]
    plain = (
        '<a href="/de/onlyfans-creators/jane-doe/page/2/">2</a>'
        '<a href="/de/onlyfans-creators/jane-doe/page/3/">3</a>'
        '<a href="/de/onlyfans-creators/other/page/2/">o</a>'
    )
    assert kvs.next_pages(plain, PROFILE, PROFILE) == [PROFILE + "page/2/", PROFILE + "page/3/"]
    assert kvs.next_pages(plain, PROFILE, PROFILE + "page/2/") == [PROFILE + "page/3/"]


@pytest.mark.parametrize(
    "extra",
    [
        '<link rel="next" href="http://s.test/tags/a/?from=2">',
        '<div class="pagination"><a href="http://s.test/tags/a/?from=2">2</a></div>',
        '<a href="http://s.test/tags/a/2/" aria-label="Go to page 2">2</a>',
    ],
)
def test_an_https_list_never_pages_over_plain_http(extra):
    base = "https://s.test/tags/a/"
    assert kvs.next_pages(listing([1], extra), base, base) == []
    safe = kvs.next_pages(listing([1], extra.replace("http://", "https://")), base, base)
    assert safe and all(address.startswith("https://") for address in safe)
    plain = base.replace("https", "http")
    assert kvs.next_pages(listing([1], extra), plain, plain)

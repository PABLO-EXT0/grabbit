"""cookies.txt parsing and matching: made-up cookies, no real sites."""

from grabbit.core.cookiefile import CookieJar, header_for, parse

SAMPLE = "\n".join(
    [
        "# Netscape HTTP Cookie File",
        "",
        ".site.test\tTRUE\t/\tTRUE\t0\tsecure_sid\ta1",
        "#HttpOnly_.site.test\tTRUE\t/\tFALSE\t0\thttp_only\tb2",
        "www.site.test\tFALSE\t/\tFALSE\t0\texact\tc3",
        ".site.test\tTRUE\t/members\tFALSE\t0\tscoped\td4",
        ".site.test\tTRUE\t/\tFALSE\t1000\told\te5",
        "garbage line",
        "short\tline",
        ".site.test\tTRUE\t/\tFALSE\tnotanumber\tbad\tx",
        ".evil.test\tTRUE\t/\tFALSE\t0\tsid\tz9",
    ]
)


def test_parse_skips_comments_blanks_and_malformed_lines():
    names = {c.name for c in parse(SAMPLE)}
    assert names == {"secure_sid", "http_only", "exact", "scoped", "old", "sid"}


def test_header_matches_host_path_scheme_and_expiry():
    cookies = parse(SAMPLE)
    header = header_for(cookies, "https://www.site.test/members/a", now=2000)
    assert header is not None
    parts = header.split("; ")
    assert parts[0] == "scoped=d4"  # the most specific path first
    assert set(parts) == {"scoped=d4", "secure_sid=a1", "http_only=b2", "exact=c3"}
    plain = header_for(cookies, "http://www.site.test/", now=2000)
    assert "secure_sid" not in plain and "old" not in plain  # not over http; expired
    assert header_for(cookies, "https://site.test/", now=500) is not None
    assert "exact" not in header_for(cookies, "https://site.test/", now=500)  # host-only cookie
    assert "scoped" not in header_for(cookies, "https://site.test/other", now=500)


def test_other_hosts_and_schemes_get_nothing():
    cookies = parse(SAMPLE)
    assert header_for(cookies, "https://notsite.test/") is None  # not a subdomain
    assert header_for(cookies, "https://site.test.evil.test/") == "sid=z9"  # only its own
    assert header_for(cookies, "ftp://site.test/") is None


def test_the_jar_rereads_a_changed_file_and_tolerates_a_missing_one(tmp_path):
    path = tmp_path / "c.txt"
    jar = CookieJar()
    assert jar.header(str(path), "https://a.test/") is None  # missing
    assert jar.header("", "https://a.test/") is None  # off
    path.write_text(".a.test\tTRUE\t/\tFALSE\t0\tk\tone\n")
    assert jar.header(str(path), "https://a.test/") == "k=one"
    path.write_text(".a.test\tTRUE\t/\tFALSE\t0\tk\ttwo-longer\n")
    assert jar.header(str(path), "https://a.test/") == "k=two-longer"

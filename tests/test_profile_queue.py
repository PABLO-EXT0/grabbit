"""The "Download all videos" queue: fresh links by hand, and no false slow-downs."""

from types import SimpleNamespace

from grabbit.core.pacing import HostPacer
from grabbit.core.queue import JobQueue


def job(**fields):
    base = dict(page_url="https://s.test/videos/1/", kind="file", link_tries=0, link_state="")
    return SimpleNamespace(**{**base, "url": "https://cdn.test/a.mp4", **fields})


def test_an_ended_storage_link_is_asked_for_again():
    again = {"link_state": "need", "link_tries": 0}
    assert JobQueue._fresh_link(job(url="https://st.s.test/remote_control.php?f=1")) == again
    assert JobQueue._fresh_link(job(link_state="have")) == again
    assert JobQueue._fresh_link(job()) == {}  # an ordinary link with a page stays


def test_slow_replies_never_hold_a_site_to_one_download():
    pacer = HostPacer()
    for _ in range(4):
        pacer.reply("a.test", 0.5)
    for _ in range(10):
        pacer.reply("a.test", 30)
    assert pacer.cap("a.test") is None
    assert pacer.gap("a.test") <= 5
    pacer.limited("a.test", 0.0)
    assert pacer.cap("a.test") == 1

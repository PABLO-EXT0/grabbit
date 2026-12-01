"""Manifest parsing that ffmpeg's fixtures don't exercise."""

import pytest

from grabbit.core.streams import StreamError, dash, hls

BASE = "http://h/a/m.mpd"


def tracks(body, attributes='mediaPresentationDuration="PT10S"', height=None):
    text = f'<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" {attributes}>{body}</MPD>'
    return dash.parse(text, BASE, height)


def urls(track):
    return [[part.url for part in group] for group in track]


def test_template_without_timeline_counts_by_duration_and_inherits():
    [video] = tracks(
        "<BaseURL>cdn/</BaseURL><Period><AdaptationSet contentType='video'>"
        "<SegmentTemplate timescale='10' duration='40' startNumber='5' "
        "initialization='$RepresentationID$/init.mp4' "
        "media='$RepresentationID$/$Bandwidth$-$Number%03d$$$.m4s'/>"
        "<Representation id='lo' bandwidth='1' height='100'/>"
        "<Representation id='hi' bandwidth='2' height='200'/>"
        "</AdaptationSet></Period>"
    )
    assert urls(video) == [
        ["http://h/a/cdn/hi/init.mp4"] + [f"http://h/a/cdn/hi/2-{n:03}$.m4s" for n in (5, 6, 7)]
    ]


def test_timeline_with_time_and_open_repeat():
    [video] = tracks(
        "<Period><AdaptationSet mimeType='video/mp4'><Representation id='v' bandwidth='1'>"
        "<SegmentTemplate timescale='1' media='s-$Time$.m4s'><SegmentTimeline>"
        "<S t='0' d='2' r='1'/><S d='3' r='-1'/></SegmentTimeline></SegmentTemplate>"
        "</Representation></AdaptationSet></Period>"
    )
    assert [u.rsplit("/", 1)[1] for u in urls(video)[0]] == [
        "s-0.m4s",
        "s-2.m4s",
        "s-4.m4s",
        "s-7.m4s",
    ]


def test_max_height_main_audio_and_periods():
    period = (
        "<Period duration='PT5S'>"
        "<AdaptationSet mimeType='video/mp4'>"
        "<Representation id='lo' bandwidth='1' height='100'>"
        "<BaseURL>lo{n}</BaseURL></Representation>"
        "<Representation id='hi' bandwidth='2' height='200'>"
        "<BaseURL>hi{n}</BaseURL></Representation>"
        "</AdaptationSet>"
        "<AdaptationSet mimeType='audio/mp4'><Representation id='c' bandwidth='9'>"
        "<BaseURL>commentary{n}</BaseURL></Representation></AdaptationSet>"
        "<AdaptationSet mimeType='audio/mp4'>"
        "<Role schemeIdUri='urn:mpeg:dash:role:2011' value='main'/>"
        "<Representation id='a' bandwidth='1'><BaseURL>main{n}</BaseURL></Representation>"
        "</AdaptationSet>"
        "<AdaptationSet mimeType='text/vtt'><Representation id='t' bandwidth='99'>"
        "<BaseURL>subs</BaseURL></Representation></AdaptationSet></Period>"
    )
    video, audio = tracks(period.format(n=1) + period.format(n=2), height=150)
    assert urls(video) == [["http://h/a/lo1"], ["http://h/a/lo2"]]
    assert urls(audio) == [["http://h/a/main1"], ["http://h/a/main2"]]


@pytest.mark.parametrize(
    "template",
    [
        "<SegmentTemplate media='$Number$' duration='1'/>",  # no period length anywhere
        "<SegmentTemplate media='$Number$'><SegmentTimeline><S d='1' r='999999999'/>"
        "</SegmentTimeline></SegmentTemplate>",
        "<SegmentTemplate media='$Number$' duration='0'/>",
    ],
)
def test_impossible_segment_counts_are_refused(template):
    body = (
        "<Period><AdaptationSet mimeType='video/mp4'><Representation id='v' bandwidth='1'>"
        f"{template}</Representation></AdaptationSet></Period>"
    )
    with pytest.raises(StreamError):
        tracks(body, attributes="")


def test_byteranges_continue_and_keys_get_sequence_ivs():
    media = hls.parse_media(
        "#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:7\n"
        '#EXT-X-KEY:METHOD=AES-128,URI="k,1"\n'
        "#EXTINF:1,\n#EXT-X-BYTERANGE:10@5\nall.ts\n"
        "#EXTINF:1,\n#EXT-X-BYTERANGE:20\nall.ts\n"
        "#EXT-X-KEY:METHOD=NONE\n#EXTINF:1,\nclear.ts\n#EXT-X-ENDLIST\n",
        "http://h/p/i.m3u8",
    )
    [first, second, third] = media[0]
    assert (first.byterange, second.byterange) == ((5, 10), (15, 20))
    assert first.key == ("http://h/p/k,1", (7).to_bytes(16, "big"))
    assert second.key[1] == (8).to_bytes(16, "big")
    assert third.key is None and third.byterange is None

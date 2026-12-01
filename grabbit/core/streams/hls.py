"""HLS playlists (RFC 8216)."""

import re
from collections.abc import Iterator

from .base import DRM_MESSAGE, LIVE_MESSAGE, MAX_PARTS, Part, StreamError, Track, best, resolve

_ATTRIBUTE = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)')


def _lines(text: str) -> Iterator[tuple[str | None, str]]:
    """(tag, value) for tag lines, (None, uri) for the others."""
    for line in map(str.strip, text.splitlines()):
        if line.startswith("#"):
            tag, _, value = line[1:].partition(":")
            yield tag, value
        elif line:
            yield None, line


def _attributes(text: str) -> dict[str, str]:
    return {name: value.strip('"') for name, value in _ATTRIBUTE.findall(text)}


def _check_key(key: dict[str, str]) -> None:
    """Only plain AES-128 with a key we can simply fetch; everything else is DRM."""
    if key.get("METHOD") == "NONE":
        return
    if (
        key.get("METHOD") != "AES-128"
        or key.get("URI", "").strip().lower().startswith("skd:")
        or key.get("KEYFORMAT", "identity") != "identity"
    ):
        raise StreamError(DRM_MESSAGE)


def is_master(text: str) -> bool:
    return any(tag == "EXT-X-STREAM-INF" for tag, _ in _lines(text))


def choose(text: str, base: str, max_height: int | None = None) -> list[str]:
    """Playlist URLs to download from a master: the video one, then separate audio if any."""
    variants, renditions, pending = [], [], None
    for tag, value in _lines(text):
        if tag == "EXT-X-SESSION-KEY":
            _check_key(_attributes(value))
        elif tag == "EXT-X-MEDIA":
            renditions.append(_attributes(value))
        elif tag == "EXT-X-STREAM-INF":
            pending = _attributes(value)
        elif tag is None and pending is not None:
            variants.append((pending, resolve(base, value)))
            pending = None
    if not variants:
        raise StreamError("The stream has no segments")

    def height(variant) -> int:
        return int(variant[0].get("RESOLUTION", "0x0").lower().split("x")[1])

    info, video = best(variants, max_height, height, lambda v: int(v[0].get("BANDWIDTH", 0)))
    audio = [
        r for r in renditions if r.get("TYPE") == "AUDIO" and r.get("GROUP-ID") == info.get("AUDIO")
    ]
    if audio and info.get("AUDIO"):
        chosen = next(
            (r for key in ("DEFAULT", "AUTOSELECT") for r in audio if r.get(key) == "YES"),
            audio[0],
        )
        # Without a URI the audio is already inside the variant.
        if "URI" in chosen and (url := resolve(base, chosen["URI"])) != video:
            return [video, url]
    return [video]


def parse_media(text: str, base: str) -> Track:
    track, group = [], []
    sequence, count, duration, ended = 0, 0, 0.0, False
    key = None  # (url, explicit IV or None)
    init = byterange = None
    ends: dict[str, int] = {}  # where each resource's previous sub-range stopped

    for tag, value in _lines(text):
        if tag == "EXT-X-MEDIA-SEQUENCE":
            sequence = int(value)
        elif tag in ("EXT-X-KEY", "EXT-X-SESSION-KEY"):
            attributes = _attributes(value)
            _check_key(attributes)
            if tag == "EXT-X-KEY":
                key = None
                if attributes["METHOD"] != "NONE":
                    iv = attributes.get("IV")
                    key = (
                        resolve(base, attributes["URI"]),
                        int(iv, 16).to_bytes(16, "big") if iv else None,
                    )
        elif tag == "EXT-X-MAP":
            attributes = _attributes(value)
            if key and key[1] is None:
                raise StreamError("Encrypted initialization segment without an IV")
            span = None
            if "BYTERANGE" in attributes:
                length, _, start = attributes["BYTERANGE"].partition("@")
                span = (int(start or 0), int(length))
            new = Part(resolve(base, attributes["URI"]), span, key)
            if new != init:
                if group:
                    track.append(group)
                    group = []
                init = new
        elif tag == "EXT-X-DISCONTINUITY":
            if group:
                track.append(group)
                group = []
        elif tag == "EXTINF":
            duration = float(value.split(",")[0])
        elif tag == "EXT-X-BYTERANGE":
            byterange = value
        elif tag == "EXT-X-ENDLIST":
            ended = True
        elif tag is None:
            url, span = resolve(base, value), None
            if byterange:
                length, _, start = byterange.partition("@")
                if not start and url not in ends:
                    raise StreamError("Could not read the stream manifest: byte range offset")
                span = (int(start) if start else ends[url], int(length))
                ends[url] = sum(span)
            if not group and init:
                group.append(init)
            iv = key and (key[1] or sequence.to_bytes(16, "big"))
            group.append(Part(url, span, key and (key[0], iv), duration))
            sequence, count, byterange = sequence + 1, count + 1, None
            if count > MAX_PARTS:
                raise StreamError("The stream has too many segments")

    if not ended:
        raise StreamError(LIVE_MESSAGE)
    if group:
        track.append(group)
    if not track:
        raise StreamError("The stream has no segments")
    return track

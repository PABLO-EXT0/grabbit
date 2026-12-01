"""DASH manifests (ISO/IEC 23009-1), static presentations only."""

import math
import re
from xml.etree import ElementTree

from .base import DRM_MESSAGE, LIVE_MESSAGE, MAX_PARTS, Part, StreamError, Track, best, resolve

_DURATION = re.compile(
    r"P(?:0+Y)?(?:0+M)?(?:(\d+(?:\.\d+)?)D)?"
    r"(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)?"
)
_IDENTIFIER = re.compile(r"\$(RepresentationID|Number|Bandwidth|Time|)(?:%0(\d{1,2})d)?\$")
_VIDEO_CODECS = ("avc", "hvc", "hev", "vp0", "vp8", "vp9", "av01")
_AUDIO_CODECS = ("mp4a", "opus", "ac-3", "ec-3", "vorbis", "flac")


def parse(text: str, base: str, max_height: int | None = None) -> list[Track]:
    """The best video and audio representations: [video, audio], or whichever exists."""
    root = _root(text)
    if any(element.tag == "ContentProtection" for element in root.iter()):
        raise StreamError(DRM_MESSAGE)
    if root.get("type") == "dynamic":
        raise StreamError(LIVE_MESSAGE)

    periods = root.findall("Period")
    total = _seconds(root.get("mediaPresentationDuration"))
    base = _base(root, base)
    tracks: dict[str, Track] = {"video": [], "audio": []}
    present, clock, count = None, 0.0, 0
    for index, period in enumerate(periods):
        start = _seconds(period.get("start"))
        start = clock if start is None else start
        length = _seconds(period.get("duration"))
        if length is None:
            following = periods[index + 1 : index + 2]
            end = _seconds(following[0].get("start")) if following else total
            length = None if end is None else end - start
        clock = start + (length or 0)

        chosen = _choose(period, max_height)
        if present not in (None, set(chosen)):
            raise StreamError("The stream changes its tracks halfway; that isn't supported")
        present = set(chosen)
        for kind, (adaptation, representation) in chosen.items():
            chain = [period, adaptation, representation]
            group = _parts(chain, base, length)
            count += len(group)
            if count > MAX_PARTS:
                raise StreamError("The stream has too many segments")
            tracks[kind].append(group)
    found = [track for track in tracks.values() if track]
    if not found:
        raise StreamError("The stream has no segments")
    return found


def _root(text: str) -> ElementTree.Element:
    # Entity definitions can blow up in memory, and no real manifest needs a DTD.
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise StreamError("Could not read the stream manifest: it declares a DTD")
    root = ElementTree.fromstring(text)
    for element in root.iter():
        element.tag = element.tag.rsplit("}", 1)[-1]
    if root.tag != "MPD":
        raise StreamError("Could not read the stream manifest: not an HLS or DASH manifest")
    return root


def _seconds(value: str | None) -> float | None:
    if value is None:
        return None
    match = _DURATION.fullmatch(value.strip())
    if not match:
        raise ValueError(f"bad duration {value!r}")
    days, hours, minutes, seconds = (float(part or 0) for part in match.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def _base(element, base: str) -> str:
    child = element.find("BaseURL")
    return resolve(base, child.text or "") if child is not None else base


def _choose(period, max_height: int | None) -> dict[str, tuple]:
    video, audio = [], []
    for adaptation in period.findall("AdaptationSet"):
        properties = adaptation.findall("EssentialProperty")
        if any("trickmode" in p.get("schemeIdUri", "") for p in properties):
            continue
        for representation in adaptation.findall("Representation"):
            kind = _kind(adaptation, representation)
            if kind == "video":
                video.append((adaptation, representation))
            elif kind == "audio":
                audio.append((adaptation, representation))

    def bandwidth(pair) -> int:
        return int(pair[1].get("bandwidth", 0))

    chosen = {}
    if video:
        chosen["video"] = best(
            video,
            max_height,
            lambda pair: int(pair[1].get("height") or pair[0].get("height") or 0),
            bandwidth,
        )
    if audio:
        main = next(
            (a for a, _ in audio if any(r.get("value") == "main" for r in a.findall("Role"))),
            audio[0][0],
        )
        chosen["audio"] = max((pair for pair in audio if pair[0] is main), key=bandwidth)
    return chosen


def _kind(adaptation, representation) -> str:
    mime = representation.get("mimeType") or adaptation.get("mimeType") or ""
    kind = adaptation.get("contentType") or mime.split("/")[0]
    if kind in ("", "application"):
        codecs = representation.get("codecs") or adaptation.get("codecs") or ""
        if codecs.startswith(_VIDEO_CODECS):
            return "video"
        if codecs.startswith(_AUDIO_CODECS):
            return "audio"
    return kind


def _parts(chain: list, base: str, length: float | None) -> list[Part]:
    """The init and media parts of one representation; `chain` runs Period to Representation."""
    for element in chain:
        base = _base(element, base)
    if templates := [t for e in chain for t in e.findall("SegmentTemplate")]:
        return _from_template(templates, chain[-1], base, length)
    if lists := [t for e in chain for t in e.findall("SegmentList")]:
        return _from_list(lists, base)
    if any(e.find("BaseURL") is not None for e in chain):
        return [Part(base)]  # one self-contained file
    raise StreamError("The stream has no segments")


def _from_list(lists: list, base: str) -> list[Part]:
    inits = [i for e in lists if (i := e.find("Initialization")) is not None]
    urls = next((found for e in reversed(lists) if (found := e.findall("SegmentURL"))), [])
    if not urls:
        raise StreamError("The stream has no segments")
    parts = []
    if inits:
        init = inits[-1]
        parts.append(Part(resolve(base, init.get("sourceURL", "")), _span(init.get("range"))))
    for item in urls:
        parts.append(Part(resolve(base, item.get("media", "")), _span(item.get("mediaRange"))))
    return parts


def _span(value: str | None) -> tuple[int, int] | None:
    if not value:
        return None
    first, last = map(int, value.split("-"))
    return first, last - first + 1


def _from_template(templates: list, representation, base: str, length) -> list[Part]:
    attributes, timeline = {}, None
    for template in templates:  # deeper levels override
        attributes |= template.attrib
        found = template.find("SegmentTimeline")
        timeline = timeline if found is None else found
    values = {
        "RepresentationID": representation.get("id", ""),
        "Bandwidth": int(representation.get("bandwidth", 0)),
        "": "$",
    }

    def fill(pattern: str, **extra) -> str:
        known = values | extra

        def substitute(match):
            value, width = known.get(match[1]), match[2]
            if value is None:
                raise ValueError(f"unexpected ${match[1]}$")
            return str(value).zfill(int(width)) if width else str(value)

        return resolve(base, _IDENTIFIER.sub(substitute, pattern))

    parts = []
    if "initialization" in attributes:
        parts.append(Part(fill(attributes["initialization"])))
    timescale = int(attributes.get("timescale", 1))
    number = int(attributes.get("startNumber", 1))
    for time, duration in _times(attributes, timeline, timescale, number, length):
        url = fill(attributes["media"], Number=number, Time=time)
        parts.append(Part(url, duration=duration / timescale))
        number += 1
    if not parts:
        raise StreamError("The stream has no segments")
    return parts


def _times(attributes, timeline, timescale: int, first: int, length) -> list[tuple]:
    """(start time, duration) of every media segment, in timescale units."""
    offset = int(attributes.get("presentationTimeOffset", 0))
    times: list[tuple] = []

    def repeat(time, duration, count):
        if len(times) + count > MAX_PARTS:
            raise StreamError("The stream has too many segments")
        times.extend((time + i * duration, duration) for i in range(count))
        return time + count * duration

    if timeline is not None:
        entries, time = timeline.findall("S"), 0
        for index, entry in enumerate(entries):
            time = int(entry.get("t", time))
            duration, count = int(entry.attrib["d"]), int(entry.get("r", 0)) + 1
            if duration <= 0:
                raise StreamError("Could not read the stream manifest: segment duration")
            if count <= 0:  # r=-1: repeat until the next entry or the end of the period
                following = entries[index + 1 : index + 2]
                if following and "t" in following[0].attrib:
                    end = int(following[0].attrib["t"])
                elif length is not None:
                    end = offset + length * timescale
                else:
                    raise StreamError("Could not read the stream manifest: unknown length")
                count = math.ceil((end - time) / duration)
            time = repeat(time, duration, count)
        return times

    duration = int(attributes.get("duration", 0))
    if duration <= 0:
        raise StreamError("Could not read the stream manifest: segment duration")
    if "endNumber" in attributes:
        count = int(attributes["endNumber"]) - first + 1
    elif length is not None:
        count = math.ceil(length * timescale / duration - 1e-6)
    else:
        raise StreamError("Could not read the stream manifest: unknown length")
    repeat(offset, duration, count)
    return times

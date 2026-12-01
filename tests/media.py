"""Tiny HLS and DASH streams made by ffmpeg, and ffprobe to check what we download."""

import json
import subprocess
from pathlib import Path

SECONDS = 4
VIDEO = ["-f", "lavfi", "-i", f"testsrc=size=160x120:rate=10:duration={SECONDS}"]
AUDIO = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={SECONDS}"]
H264 = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "10"]
AAC = ["-c:a", "aac", "-b:a", "64k"]
KEY = bytes(range(16))


def ffmpeg(folder: Path, *args: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], cwd=folder, check=True)


def hls(folder: Path, *inputs_and_codecs: str, extra: tuple = ()) -> None:
    """index.m3u8 with one-second segments."""
    ffmpeg(
        folder,
        *inputs_and_codecs,
        *("-f", "hls", "-hls_time", "1", "-hls_playlist_type", "vod", *extra, "index.m3u8"),
    )


def build(root: Path) -> dict[str, bytes]:
    """All fixtures as {relative name: bytes}, ready for the file server."""
    both = [*VIDEO, *AUDIO, *H264, *AAC]
    hls(root / "plain", *both)

    (root / "aes").mkdir()
    (root / "aes" / "key.bin").write_bytes(KEY)
    info = root / "keyinfo"  # URI in the playlist, then the file ffmpeg reads; no IV line
    info.write_text(f"key.bin\n{root / 'aes' / 'key.bin'}\n")
    hls(root / "aes", *both, extra=("-hls_key_info_file", str(info)))

    hls(root / "iv", *both, extra=("-hls_key_info_file", str(_with_iv(root))))

    hls(root / "video", *VIDEO, *H264)
    hls(root / "audio", *AUDIO, *AAC)

    fmp4 = ("-hls_segment_type", "fmp4")
    hls(root / "fmp4", *both, extra=fmp4)
    hls(root / "ranged", *both, extra=(*fmp4, "-hls_flags", "single_file"))

    dash = ("-f", "dash", "-seg_duration", "1", "-adaptation_sets", "id=0,streams=v id=1,streams=a")
    ffmpeg(root / "dash", *both, *dash, "manifest.mpd")
    ffmpeg(root / "dashlist", *both, *dash, "-use_template", "0", "manifest.mpd")
    ffmpeg(root / "dashfile", *both, *dash, "-single_file", "1", "manifest.mpd")

    ffmpeg(root, *both, "clip.mp4")

    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def _with_iv(root: Path) -> Path:
    (root / "iv").mkdir()
    (root / "iv" / "key.bin").write_bytes(KEY[::-1])
    info = root / "keyinfo-iv"
    info.write_text(f"key.bin\n{root / 'iv' / 'key.bin'}\n{'ab' * 16}\n")
    return info


def probe(path: Path) -> dict:
    """{"format": name, "duration": seconds, "streams": [codec types], "starts": {type: s}}"""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams", str(path)],
        check=True,
        capture_output=True,
    ).stdout
    data = json.loads(out)
    return {
        "format": data["format"]["format_name"],
        "duration": float(data["format"]["duration"]),
        "streams": sorted(s["codec_type"] for s in data["streams"]),
        "starts": {s["codec_type"]: float(s["start_time"]) for s in data["streams"]},
        "height": next((s["height"] for s in data["streams"] if "height" in s), None),
    }


def decodes(path: Path) -> bool:
    """Every frame decodes without a single complaint."""
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"], capture_output=True
    )
    return done.returncode == 0 and not done.stderr

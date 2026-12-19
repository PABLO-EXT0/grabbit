import shutil
import subprocess

import pytest

from grabbit.core.compress import compress_video
from grabbit.core.settings import Settings

from .media import AAC, AUDIO, ffmpeg

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


@pytest.fixture
def video(tmp_path):
    out = tmp_path / "clip.mp4"
    # noisy source at a high bitrate, so re-encoding clearly shrinks it
    ffmpeg(
        tmp_path,
        *("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=3"),
        *AUDIO,
        *("-c:v", "libx264", "-preset", "ultrafast", "-b:v", "3M", "-pix_fmt", "yuv420p"),
        *AAC,
        str(out),
    )
    return out


async def test_balanced_shrinks(video):
    before = video.stat().st_size
    result = await compress_video(video, "balanced", FFMPEG)
    assert result.status == "compressed"
    assert result.output and 0 < result.output.stat().st_size < before
    assert video.stat().st_size == before  # swapped in later, by the queue
    shown = subprocess.run(  # noqa: ASYNC221
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(result.output)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert shown.stdout.split()[0] in ("hevc", "h264")


async def test_failure_keeps_original(video):
    data = video.read_bytes()
    result = await compress_video(video, "balanced", "/nonexistent/ffmpeg")
    assert result.status == "failed"
    assert video.read_bytes() == data


async def test_non_video_skipped(tmp_path):
    audio = tmp_path / "a.m4a"
    ffmpeg(tmp_path, *AUDIO, *AAC, str(audio))
    assert (await compress_video(audio, "balanced", FFMPEG)).status == "skipped"
    text = tmp_path / "notes.mp4"
    text.write_text("not a video")
    assert (await compress_video(text, "balanced", FFMPEG)).status in ("skipped", "failed")
    assert text.read_text() == "not a video"


async def test_off_does_nothing(video):
    data = video.read_bytes()
    assert (await compress_video(video, "off", FFMPEG)).status == "skipped"
    assert video.read_bytes() == data


def test_settings_validate():
    assert Settings().compress == "off"
    Settings(compress="small").validate()
    with pytest.raises(ValueError):
        Settings(compress="huge").validate()
    assert Settings.from_json('{"compress": "huge"}') == Settings()


async def test_webm_skipped(tmp_path):
    clip = tmp_path / "clip.webm"
    clip.write_bytes(b"x" * 100)
    assert (await compress_video(clip, "balanced", FFMPEG)).status == "skipped"


def _streams(path):
    shown = subprocess.run(
        ["ffprobe", "-v", "error", "-of", "csv=p=0", str(path),
         "-show_entries", "stream=codec_type,codec_name"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip # noqa: ASYNC221
    return shown.stdout.split()


async def test_mixed_audio_and_subtitle_kept(tmp_path):
    srt = tmp_path / "s.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
    out = tmp_path / "multi.mp4"
    ffmpeg(
        tmp_path,
        *("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=3"),
        *("-f", "lavfi", "-i", "sine=duration=3"),
        *("-f", "lavfi", "-i", "sine=frequency=500:duration=3"),
        *("-i", str(srt)),
        *("-map", "0", "-map", "1", "-map", "2", "-map", "3"),
        *("-c:v", "libx264", "-preset", "ultrafast", "-b:v", "3M", "-pix_fmt", "yuv420p"),
        *("-c:a:0", "aac", "-c:a:1", "libmp3lame", "-c:s", "mov_text"),
        str(out),
    )
    result = await compress_video(out, "balanced", FFMPEG)
    assert result.status == "compressed", result
    assert result.output and result.output.is_file()
    assert _streams(out)[0:1] == ["h264,video"]  # the original is untouched until the swap
    kinds = _streams(result.output)
    assert sum(k.endswith("audio") for k in kinds) == 2
    assert "mov_text,subtitle" in kinds


async def test_progress_is_reported(video):
    seen = []
    result = await compress_video(video, "balanced", FFMPEG, on_progress=seen.append)
    assert result.status == "compressed"
    assert seen and all(0 <= f <= 1 for f in seen)

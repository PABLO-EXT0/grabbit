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
    assert 0 < video.stat().st_size < before
    shown = subprocess.run(  # noqa: ASYNC221
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(video)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert shown.stdout.split()[0] in ("hevc", "h264")
    assert not list(video.parent.glob("*.tmp"))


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

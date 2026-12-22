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


async def test_a_partly_readable_video_keeps_the_original(video, tmp_path):
    subprocess.run(  # noqa: ASYNC221
        ["ffmpeg", "-v", "error", "-i", str(video), "-c", "copy", "-movflags", "+faststart",
         str(tmp_path / "fast.mp4")],
        check=True,
    )  # fmt: skip
    data = (tmp_path / "fast.mp4").read_bytes()
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(data[: len(data) // 2])
    result = await compress_video(broken, "balanced", FFMPEG)
    assert result.status == "failed" and "damaged" in result.reason
    assert broken.read_bytes() == data[: len(data) // 2]
    assert not list(tmp_path.glob("*.tmp"))


async def test_a_copy_that_is_too_short_is_refused(video, monkeypatch):
    from grabbit.core import compress

    real = compress._run_ffmpeg

    async def short(command, on_progress, total):
        return await real([*command[:-1], "-t", "1", command[-1]], on_progress, total)

    monkeypatch.setattr(compress, "_run_ffmpeg", short)
    result = await compress_video(video, "balanced", FFMPEG)
    assert result.status == "failed" and "long" in result.reason
    assert not list(video.parent.glob("*.tmp"))


@pytest.mark.parametrize("name", ["a.zip", "a.pdf", "a.zip.part", "a", "photo.jpg", "photo"])
async def test_what_is_not_a_video_is_skipped(tmp_path, name):
    path = tmp_path / name
    if name.startswith("photo"):
        ffmpeg(tmp_path, "-f", "lavfi", "-i", "testsrc2=size=640x480", "-frames:v", "1",
               "-f", "image2", "-c:v", "mjpeg", str(path))  # fmt: skip
    else:
        path.write_bytes(b"PK\x03\x04 nothing to watch" * 100)
    result = await compress_video(path, "balanced", FFMPEG)
    assert (result.status, result.reason) == ("skipped", "not a video")


@pytest.mark.parametrize(
    "extra",
    [
        ["-pix_fmt", "yuv420p10le"],
        # -color_trc alone writes no VUI tag with this ffmpeg; x264-params does
        [
            "-pix_fmt",
            "yuv420p",
            "-x264-params",
            "colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc",
        ],
    ],
)
async def test_ten_bit_and_hdr_video_is_left_alone(tmp_path, extra):
    path = tmp_path / "deep.mp4"
    ffmpeg(tmp_path, "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=1",
           "-c:v", "libx264", "-preset", "ultrafast", *extra, str(path))  # fmt: skip
    result = await compress_video(path, "balanced", FFMPEG)
    assert result.status == "skipped" and "10-bit or HDR" in result.reason

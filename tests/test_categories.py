import pytest

from grabbit.core.api import Manager
from grabbit.core.categories import category
from tests.helpers import drain


@pytest.mark.parametrize(
    ("name", "folder"),
    [
        ("a.MP4", "Video"),
        ("a.webm", "Video"),
        ("a.mp3", "Audio"),
        ("a.tar.gz", "Archives"),
        ("a.7z", "Archives"),
        ("a.pdf", "Documents"),
        ("a.exe", "Other"),
        ("noextension", "Other"),
    ],
)
def test_category(name, folder):
    assert category(name) == folder


@pytest.mark.parametrize("named", [False, True])
async def test_categorized_job_goes_into_a_subfolder(tmp_path, file_server, named):
    file_server.dispositions["1mb.bin"] = 'attachment; filename="song.mp3"'
    async with Manager(tmp_path / "jobs.db") as manager:
        dest = f"{tmp_path}/out/" + ("clip.mkv" if named else "")
        job_id = manager.add(file_server.url("1mb.bin"), None, dest, categorize=True)
        await drain(manager)
        expected = "Video/clip.mkv" if named else "Audio/song.mp3"
        assert manager.get(job_id).path == tmp_path / "out" / expected
        assert manager.get(job_id).path.is_file()

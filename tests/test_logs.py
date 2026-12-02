import logging
import os
import stat

from grabbit.core.logs import setup_logging


def test_log_file_is_private_rotated_and_redacted(tmp_path):
    path = tmp_path / "logs" / "grabbit.log"
    handler = setup_logging(path, max_bytes=2000, backups=2)
    try:
        log = logging.getLogger("grabbit.test")
        try:
            raise RuntimeError("bad https://user:pw@host.test/v.mp4?token=SECRET#x")
        except RuntimeError:
            log.exception("failed: %s", "http://host.test/a?sig=SECRET2")
        logging.getLogger("httpx").info("GET http://host.test/?t=SECRET3")
        text = path.read_text()
        assert "failed: http://host.test/a?..." in text
        assert "https://host.test/v.mp4?..." in text and "RuntimeError" in text
        assert not any(word in text for word in ("SECRET", "pw@"))
        posix = os.name == "posix"  # Windows has no file modes
        assert not posix or stat.S_IMODE(path.stat().st_mode) == 0o600
        for number in range(200):
            log.info("line %s", number)
        files = sorted(file.name for file in path.parent.iterdir())
        assert files == ["grabbit.log", "grabbit.log.1", "grabbit.log.2"]
        if posix:
            assert all(stat.S_IMODE(f.stat().st_mode) == 0o600 for f in path.parent.iterdir())
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()

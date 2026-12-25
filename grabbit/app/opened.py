"""What the desktop hands Grabbit to open: magnet links and .torrent files."""

import base64
import binascii
from pathlib import Path
from urllib.parse import unquote, urlsplit

from grabbit.core.torrent import MAX_TORRENT, TorrentError, is_magnet


def request(argument: str) -> dict | None:
    """The message for an argument on the command line, or None if it is something else."""
    if is_magnet(argument):
        return {"type": "torrent", "magnet": argument.strip()}
    if argument.startswith("file://"):
        argument = unquote(urlsplit(argument).path)
    if argument.lower().endswith(".torrent"):
        return {"type": "torrent", "path": str(Path(argument).absolute())}
    return None


def source(message: dict) -> str | bytes:
    """The magnet link or the .torrent file's content that a request holds."""
    magnet, data, path = (message.get(key) for key in ("magnet", "data", "path"))
    if isinstance(magnet, str) and is_magnet(magnet):
        return magnet
    try:
        if isinstance(data, str):
            return base64.b64decode(data, validate=True)
        if isinstance(path, str) and path.lower().endswith(".torrent") and Path(path).is_file():
            with open(path, "rb") as file:
                return file.read(MAX_TORRENT + 1)
    except (binascii.Error, OSError) as error:
        raise TorrentError(f"Could not read the torrent: {error}") from error
    raise TorrentError("That is not a magnet link or a .torrent file.")

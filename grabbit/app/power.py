"""Operating-system actions the queue-finish setting can ask for (isolated per platform)."""

import subprocess
import sys


def shutdown_command() -> list[str]:
    if sys.platform == "win32":
        return ["shutdown", "/s", "/t", "0"]
    if sys.platform == "darwin":
        return ["osascript", "-e", 'tell app "System Events" to shut down']
    return ["systemctl", "poweroff"]


def shutdown() -> bool:
    """Power the computer off; False if the system would not."""
    try:
        subprocess.Popen(shutdown_command())  # noqa: S603
    except OSError:
        return False
    return True

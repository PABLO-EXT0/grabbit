"""The pages beside Now: Library, Playlists, Compress, Sites, Schedule and Settings."""

from .compress_page import CompressPage
from .library_page import HistoryPage
from .playlists_page import PlaylistsPage
from .schedule_page import SchedulerPage
from .settings_page import SettingsPage
from .sites_page import SitesLogsPage

__all__ = [
    "CompressPage",
    "HistoryPage",
    "PlaylistsPage",
    "SchedulerPage",
    "SettingsPage",
    "SitesLogsPage",
]

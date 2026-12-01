"""HLS and DASH downloads: parse the manifest, fetch the segments, mux with ffmpeg.

DRM is never worked around: anything that signals it is refused with DRM_MESSAGE.
"""

from .base import DRM_MESSAGE, Part, StreamError, Track, output_name

__all__ = ["DRM_MESSAGE", "Part", "StreamError", "Track", "output_name"]

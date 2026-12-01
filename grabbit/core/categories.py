"""Which subfolder a download is sorted into, judged by its extension."""

import os

EXTENSIONS = {
    "Video": "3gp avi flv m4v mkv mov mp4 mpeg mpg ogv ts webm wmv",
    "Audio": "aac flac m4a mp3 oga ogg opus wav wma",
    "Archives": "7z bz2 gz iso rar tar tbz2 tgz txz xz zip zst",
    "Documents": "csv doc docx epub md odp ods odt pdf ppt pptx rtf txt xls xlsx",
}
_FOLDERS = {f".{ext}": folder for folder, group in EXTENSIONS.items() for ext in group.split()}


def category(name: str) -> str:
    return _FOLDERS.get(os.path.splitext(name)[1].lower(), "Other")

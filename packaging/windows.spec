# PyInstaller spec of the Windows build, dist/Grabbit/: Grabbit.exe (no console window),
# grabbit-host.exe (the browsers talk to it over stdin and stdout, so it is a console program) and
# yt-dlp.exe (yt-dlp itself, for playlists and sites that need it).
#   uv run --group package pyinstaller --noconfirm --clean packaging/windows.spec
from pathlib import Path

root = Path(SPECPATH).parent
analysis = Analysis(
    [str(root / "packaging" / "entry.py")],
    pathex=[str(root)],
    datas=[
        (str(root / "grabbit" / "app" / "icon.png"), "grabbit/app"),
        (str(root / "grabbit" / "app" / "icons"), "grabbit/app/icons"),
        (str(root / "grabbit" / "app" / "fonts"), "grabbit/app/fonts"),
        (str(root / "grabbit" / "app" / "river" / "qml"), "grabbit/app/river/qml"),
        (str(root / "grabbit" / "app" / "river" / "shaders" / "*.qsb"), "grabbit/app/river/shaders"),
    ],
    hookspath=[str(root / "packaging" / "hooks")],
    hiddenimports=["yt_dlp"],  # the bundled yt-dlp, run as yt-dlp.exe
)
modules = PYZ(analysis.pure)


def program(name, console):
    return EXE(
        modules,
        analysis.scripts,
        [],
        exclude_binaries=True,
        name=name,
        console=console,
        icon=str(root / "packaging" / "grabbit.ico"),
        upx=False,
    )


COLLECT(
    program("Grabbit", False),
    program("grabbit-host", True),
    program("yt-dlp", True),  # downloads and playlists; Grabbit finds it beside itself
    analysis.binaries,
    analysis.datas,
    name="Grabbit",
    upx=False,
)

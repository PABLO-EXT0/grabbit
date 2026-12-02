# PyInstaller spec of the Windows build, dist/Grabbit/: Grabbit.exe (no console window) and
# grabbit-host.exe (the browsers talk to it over stdin and stdout, so it is a console program).
#   uv run --group package pyinstaller --noconfirm --clean packaging/windows.spec
from pathlib import Path

root = Path(SPECPATH).parent
analysis = Analysis(
    [str(root / "packaging" / "entry.py")],
    pathex=[str(root)],
    datas=[(str(root / "grabbit" / "app" / "icon.png"), "grabbit/app")],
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
    analysis.binaries,
    analysis.datas,
    name="Grabbit",
    upx=False,
)

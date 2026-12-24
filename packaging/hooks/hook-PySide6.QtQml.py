# PyInstaller's own hook takes every Qt Quick module there is, with the libraries they pull in:
# controls in six styles, 3D, a web map. The river draws everything itself, so these are enough.
from pathlib import PurePath

from PyInstaller.utils.hooks.qt import add_qt6_dependencies, pyside6_library_info

NEEDED = {"QtQml", "QtQml/Models", "QtQml/WorkerScript", "QtQuick"}


def needed(files):
    found = []
    for source, folder in files:
        parts = PurePath(folder).parts
        module = "/".join(parts[parts.index("qml") + 1 :])
        if module in NEEDED and not source.endswith(".qmltypes"):  # those are for editors
            found.append((source, folder))
    return found


hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
qml_binaries, qml_datas = pyside6_library_info.collect_qtqml_files()
binaries = [each for each in binaries if "qmltooling" not in each[0]]  # debugger's end
binaries += needed(qml_binaries)
datas += needed(qml_datas)

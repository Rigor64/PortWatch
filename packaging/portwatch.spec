# Eseguibile portatile in un solo file, per il sistema su cui si lancia la build:
#     uv run pyinstaller packaging/portwatch.spec --noconfirm
# Il risultato è in dist/.

import os

from PyInstaller.utils.hooks import copy_metadata

ROOT = os.path.dirname(SPECPATH)
SRC = os.path.join(ROOT, "src")

a = Analysis(
    [os.path.join(SRC, "portwatch", "__main__.py")],
    pathex=[SRC],
    datas=[
        (os.path.join(SRC, "portwatch", "web"), "portwatch/web"),
        *copy_metadata("portwatch"),  # per `--version`
    ],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="portwatch",
    icon=os.path.join(ROOT, "door.ico"),  # ignorata su Linux
    console=False,  # nessuna finestra su Windows: si spegne dal pulsante nella pagina
    upx=False,  # la compressione aumenta i falsi positivi degli antivirus
)

# -*- mode: python ; coding: utf-8 -*-
# Recette PyInstaller pour HyperOS-wcreator (Windows, dossier autonome).
# Lancer depuis la racine du dépôt :  pyinstaller packaging/HyperOS-wcreator.spec
#
# L'application change son répertoire de travail vers celui de main.py
# (sys._MEIPASS une fois compilée) et y lit ses données par chemins relatifs :
# on copie donc les dossiers de données à côté du code embarqué.

import os

SRC = os.path.abspath(os.path.join(SPECPATH, "..", "src"))

datas = [
    (os.path.join(SRC, d), d)
    for d in ("compiler", "data", "locales", "plugins", "resources", "themes")
]
datas.append((os.path.join(SRC, "window.ui"), "."))

a = Analysis(
    [os.path.join(SRC, "main.py")],
    pathex=[SRC],
    datas=datas,
    hiddenimports=[
        "PyQt6.Qsci",
        "simple.generator",
        "simple.wizard",
        "utils.facecheck",
        "utils.faceid",
        "widgets.facereport",
        "numpy",
        "xmltodict",
        "win32api",
        "win32con",
        "win32gui",
    ],
    excludes=["tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HyperOS-wcreator",
    icon=os.path.join(SRC, "resources", "MiFaceStudioInstaller.ico"),
    console=False,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="HyperOS-wcreator",
)

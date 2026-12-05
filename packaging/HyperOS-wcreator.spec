# -*- mode: python ; coding: utf-8 -*-
# Recette PyInstaller pour HyperOS-wcreator (Windows, dossier autonome).
# Lancer depuis la racine du dépôt :  pyinstaller packaging/HyperOS-wcreator.spec

import os

SRC = os.path.abspath(os.path.join(SPECPATH, "..", "src"))

a = Analysis(
    [os.path.join(SRC, "wcreator.py")],
    pathex=[SRC],
    datas=[(os.path.join(SRC, "studio", "assets"), os.path.join("studio", "assets"))],
    hiddenimports=["numpy", "win32com", "win32com.client", "pythoncom", "pywintypes", "huawei", "huawei.export", "huawei.watchface", "huawei.preview"],
    excludes=["tkinter", "PyQt6.Qsci", "PyQt6.QtWebEngineCore", "PyQt6.QtMultimedia", "PyQt6.QtQml",
              "PyQt6.QtQuick", "PyQt6.Qt3DCore", "PyQt6.QtPdf"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HyperOS-wcreator",
    icon=os.path.join(SRC, "studio", "assets", "icone.ico"),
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

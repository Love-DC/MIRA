# -*- mode: python ; coding: utf-8 -*-
"""Two Windows entry points sharing one PyInstaller runtime directory."""

import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).resolve().parents[1]
fixture_directory = Path(os.environ["MIRA_PINNED_FIXTURES"]).resolve()
a = Analysis(
    [str(root / "packaging/windows/entrypoint.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "fixtures/preview"), "fixtures/preview"),
        (str(fixture_directory), "fixtures/platform-check-preview"),
    ],
    hiddenimports=collect_submodules("securesystemslib"),
)
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FrontierHub",
          console=False, upx=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FrontierHub-CLI",
          console=True, upx=False)
bundle = COLLECT(gui, cli, a.binaries, a.datas, name="FrontierHub", upx=False)

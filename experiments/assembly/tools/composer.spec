# -*- mode: python ; coding: utf-8 -*-
"""Standalone Assembly Field composer; intentionally not the MIRA launcher."""

import json
from pathlib import Path

tools = Path(SPECPATH).resolve()
demo = tools.parent
resources = (
    "components.json", "composition.json",
    "grid_world.gd", "unit_orders.gd", "path_grid.gd", "path_external.gd",
    "fog_basic.gd", "fog_shadow.gd", "save_json.gd",
)
# Fail instead of picking up undeclared content or pretending a missing provider is available.
providers = json.loads((demo / "components.json").read_text(encoding="utf-8"))["providers"]
if {provider["script"] for provider in providers.values()} != set(resources[2:]):
    raise ValueError("Update the explicit composer resource list to match the shipped catalogue.")
notices = (
    "upstream/GridSearch-LICENSE.txt", "upstream/GridSearch.md",
    "upstream/SymmetricShadowcasting-CC0.txt", "upstream/SymmetricShadowcasting.md",
)
if any((demo / name).resolve() != (demo / name) or not (demo / name).is_file()
       for name in (*resources, *notices)):
    raise ValueError("A required Assembly Field resource is missing or symlinked.")

a = Analysis(
    [str(tools / "standalone_composer.py")],
    pathex=[str(tools)],
    binaries=[],
    # The frozen entry point selects this fixed directory before importing the Tk UI.
    datas=[(str(demo / name), "assembly") for name in resources] + [
        (str(demo / name), "assembly/upstream") for name in notices
    ],
)
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MIRA-Composer",
          console=False, upx=False)
bundle = COLLECT(gui, a.binaries, a.datas, name="MIRA-Composer", upx=False)

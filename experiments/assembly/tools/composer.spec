# -*- mode: python ; coding: utf-8 -*-
"""Standalone Assembly Field composer; intentionally not the MIRA launcher."""

import json
import os
from pathlib import Path

tools = Path(SPECPATH).resolve()
demo = tools.parent
resources = (
    "components.json", "composition.json",
    "grid_world.gd", "canal_world.gd", "unit_orders.gd", "path_grid.gd", "path_external.gd",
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

editor_paths, editor_modules, editor_data = [], [], []
paired = []
if os.name == "nt":
    editor = demo.parents[1] / "examples" / "assembly-authored-field"
    fixture = editor / "field.txt"
    if fixture.resolve() != fixture or not fixture.is_file():
        raise ValueError("Missing fixed authored-field canvas example.")
    editor_paths = [str(editor)]
    editor_modules = ["hosted_field_editor"]
    editor_data = [(str(fixture), "authored-field")]
    player = demo.parents[1] / "build" / "assembly-pair" / "MIRA-Assembly.exe"
    if player.resolve() != player or not player.is_file():
        raise ValueError("Run the pinned assembly export before freezing the Windows composer.")
    # Treat the embedded-PCK export as opaque data; do not modify or scan it as a Python DLL.
    paired.append((str(player), "assembly-player"))
    for name in ("Godot-LICENSE.txt", "Godot-COPYRIGHT.txt"):
        notice = demo / "upstream" / name
        if notice.resolve() != notice or not notice.is_file():
            raise ValueError("Missing Godot notice required by the paired player.")
        paired.append((str(notice), "assembly-player"))

a = Analysis(
    [str(tools / "standalone_composer.py")],
    pathex=[str(tools), str(demo.parents[1])] + editor_paths,
    hiddenimports=(["assembly_mod_profile"] if os.name == "nt" else []) + editor_modules,
    binaries=[],
    # The frozen entry point selects this fixed directory before importing the Tk UI.
    datas=[(str(demo / name), "assembly") for name in resources] + [
        (str(demo / name), "assembly/upstream") for name in notices
    ] + paired + editor_data,
)
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MIRA-Composer",
          console=False, upx=False)
bundle = COLLECT(gui, a.binaries, a.datas, name="MIRA-Composer", upx=False)

# Reviewed noise terrain example

This is a developer-only, fixed-seed `terrain.cells` v1 provider for Assembly Field. It uses the FastNoiseLite class already built into Godot. No third-party code was copied into MIRA and nothing downloads during the verifier. Named content: 32×24, 8×8 chunk tiles; a fixed walkable launch lane keeps the two scouts connected. The example does not register any provider in MIRA's shipped catalogue or load code from a share package.

After reviewing both GDScript files, from the repository root run:

```sh
python examples/assembly-reviewed-terrain/run_noise_ridge.py --godot /path/to/Godot-console
```

Use the Godot 4.7.2 console binary and Python 3.11 or newer. The script builds two compositions in a disposable copy of the project, with a disposable local profile. It verifies the generated chunk data and a scout's actual move order, saves that location, starts Godot again and restores the scout from the same generated terrain. It compares the full tile fingerprint across those two engine processes and checks the unmodified terrain's checkpoint bytes remain unchanged. This is a developer/headless check, not a player-facing installer, universal seed format, or a cross-engine determinism guarantee.

## Open the interactive preview

```sh
python examples/assembly-reviewed-terrain/run_noise_ridge.py --play --godot "C:/path/to/Godot.exe"
```

The **MIRA Noise Ridge Preview** window shows the fixed terrain. Click a scout or drag-select, then right-click a clear tile; use F to hide/show fog. F5/F9 do not save or load in this mode. Closing the window removes the temporary project and profile; no user save or shipped registry is touched. Omit `--play` to run the headless proof above.

## Use the editable starter composition

Copy [noise-ridge-composition.json](noise-ridge-composition.json) as a new JSON file. It already selects the Noise Ridge terrain, GridSearch-derived BFS and no fog. To make a different combination, set only `routes` to `grid_astar` (A*) or `external` (BFS), and `fog` to `simple_fog`, `shadow_fog` or `null`. Then open your copy:

```powershell
python examples/assembly-reviewed-terrain/run_noise_ridge.py --play --selection "C:/work/my-noise-ridge.json" --godot "C:/path/to/Godot.exe"
```

You can share that small JSON with someone who has this source example and Godot 4.7.2. It selects existing components only: script paths, additional providers and remote locations are not accepted. The source JSON is not rewritten. This is a source starter, not a Creator import or installable MOD.

Godot 4.7.2 source is pinned to [ed1daf0](https://github.com/godotengine/godot/commit/ed1daf0bf001b61586d9930840f2f1394092c079). Its [third-party inventory](https://github.com/godotengine/godot/blob/ed1daf0bf001b61586d9930840f2f1394092c079/thirdparty/README.md) identifies Auburn FastNoiseLite 1.1.0 at [f7af54b](https://github.com/Auburn/FastNoiseLite/commit/f7af54b56518aa659e1cf9fb103c0b6e36a833d9) and the Godot namespace-warning patch; the [upstream MIT license](https://github.com/Auburn/FastNoiseLite/blob/f7af54b56518aa659e1cf9fb103c0b6e36a833d9/LICENSE) remains with the upstream implementation already shipped by Godot.

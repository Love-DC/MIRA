# Author a data-only Assembly Field map

To paint the same plain map format instead of counting columns in a text editor, open the source-mode map editor:

```powershell
python examples/assembly-authored-field/edit_authored_field.py
```

Walls and empty tiles can be drawn by dragging; click to move scout A or B. Keep one scout per tile, save a new text file, then explicitly select your local Godot 4 executable to try the saved map with the chosen bundled route/fog options.

Turn on **显示 A 的可达区域** while painting to see where scout A can walk by cardinal terrain alone; an isolated B gets a different outline and explicit text. The overlay neither modifies the map nor blocks saving. It does not evaluate fog, unit collisions or the selected route provider; use actual Play or verification for that.

Alternatively, copy `field.txt`, then edit 24 lines of 32 characters: `.` is space, `#` is a wall, and `A` and `B` are each scout's one starting square. Open an existing gap in the wall or make a new one, save the text, and try it:

```powershell
python examples/assembly-authored-field/run_authored_field.py --godot "C:/Godot/Godot.exe" "C:/Temp/my-field.txt"
```

This opens a real Assembly Player using the checked-in terrain adapter and the game's existing scouts, orders, fog and A*. Use left-click to select and right-click to move. The author input contains only map data; it cannot supply a script, a route provider or an executable. Testing uses a disposable copy of the world and does not read or write checkpoints. Editing the map does not replace the original Assembly map. To practice, move scout A across the wall through its gap.

If the preview process reports a failure in the editor, click Play again to choose a working local Godot 4 executable. The editor does not retry automatically or confirm that a window opened just because the process exited normally.

In a **source Creator** window started with an explicitly configured trusted local Godot, choose the route and fog you want, click **用当前寻路/迷雾试玩自绘地图…**, then choose a local map `.txt`. It does not open or import a composition, change your draft, save the map path or read/write progress. The installed Creator/Launcher does not include this source-only action.

## Verify and transfer an edited map

Before sending your map, optional proof mode starts the actual non-saving
Player without a window. It checks the loaded collision layout and scout
starts against your text and verifies that the current A* provider can walk
from one start to the other. This does not evaluate balance or every route.

```powershell
python examples/assembly-authored-field/run_authored_field.py --godot "C:/Godot/Godot.exe" "C:/Temp/my-field.txt" --verify-share --emit-text "C:/Temp/field-to-share.txt"
```

Send the resulting plain text file and the SHA-256 printed on the
`MIRA_AUTHORED_HANDOFF` line. The export normalizes CRLF/LF to LF and never
overwrites a file. It is written only after the Player passes the proof.
The recipient can repeat verification against the given lowercase hash
without using your filename or path:

```powershell
python examples/assembly-authored-field/run_authored_field.py --godot "C:/Godot/Godot.exe" "C:/Temp/received-field.txt" --verify-share --expect-sha256 "<64 hex characters>"
```

The hash matches this map's normalized bytes, not its authorship or trust.
This is still an ASCII input document, not a new package format.

## Try a different combination on the same map

Add `--routes external --fog none` to use bundled GridSearch BFS and no fog,
or `--routes grid_astar --fog shadow_fog` to try native A* and wall-occluding
fog. The default is `--routes grid_astar --fog simple_fog`. These are fixed
bundled IDs, never file names or scripts. A proof can report the selected
providers, a visible occlusion witness where the board allows one, and
movement to an available tile on the checked route.

If you already saved a local Creator `composition.json`, reuse its routing and fog without re-entering the choices:

```powershell
python examples/assembly-authored-field/run_authored_field.py --godot "C:/Godot/Godot.exe" "C:/Temp/my-field.txt" --route-fog-from "C:/Temp/my-composition.json"
```

The complete recipe is checked against the bundled catalog, but only its routing and fog choices are used. The text map still supplies terrain and starts. No other recipe component, names, objectives or saved progress are imported. Do not combine this option with explicit `--routes` or `--fog`. Map SHA verification still applies independently if you supply `--expect-sha256`.

After saving in the editor, click **复制试玩参数** to copy `--expect-sha256`, `--routes` and `--fog` for that map without local paths. Send the text map and the copied options. The recipient can append them to the normal `run_authored_field.py --godot <local-engine> <received-map>` invocation. Ordinary Play from the editor uses the same map check. A recipient can also open the received text map, copy just the shared three options to the clipboard, and click **粘贴试玩参数**. The editor adopts the two bundled choices only when the map already loaded matches the supplied digest; it does not open a file or launch Play.

When sending a reproducible **gameplay configuration**, share the two option
values as well as the text and hash. The map's SHA-256 identifies only map
bytes: it is identical for the same ASCII board with different routing or
fog. No component choices are written into the map or checkpoint.


Map editor keyboard shortcuts: **Ctrl+Z** undoes a stroke; **Ctrl+Y** or
**Ctrl+Shift+Z** redoes it. These apply only in the map editor, not to text
fields or the main Creator window. Neither action edits a saved file.

## Experimental A → B → C: a single editable map work

In the source editor started by `edit_authored_field.py`, **打开地图或场地作品…**
reads a local `.mira-field.json` and fills the map, route and fog controls together.
Change the map or components, then click **另存场地作品…** to create a separate
child. The plain-text **另存地图…** button still exports only the map and does
not save the project's components. The optional Windows Creator edition uses the same data-only editor when
opened via **编辑地图**. The standard launcher remains unchanged.

The source editor shows the currently opened work's full direct-parent SHA-256
(or no parent for an original). **试玩已保存场地作品…** opens that exact saved
work. The source editor asks for a trusted local Godot; the Windows Creator
edition uses only its bundled Player and does not ask for an executable. Unsaved changes to
the map or either provider disable the button, and a replaced file is refused.
The digest names the claimed exact parent, not a located or licensed copy.
The CLI remains available below.

This local experiment is separate from the existing
`.mira-assembly.zip` format. A `.mira-field.json` keeps the canonical 24×32
board, two bundled provider IDs and (for derivatives) the SHA-256 of the
direct parent file read by the tool. Send just that one file. The fingerprint
can match an independently supplied copy; it is not a signature, proof of
authorship, or permission to redistribute.

```powershell
$tool = "examples/assembly-authored-field/field_work.py"
python $tool create examples/assembly-authored-field/field.txt A.mira-field.json --routes external --fog none
python $tool extract A.mira-field.json edit-B.txt
# Paint a new wall or move a scout in edit-B.txt before the next command.
python $tool derive A.mira-field.json B.mira-field.json --board edit-B.txt
python $tool derive B.mira-field.json C.mira-field.json --fog shadow_fog
python $tool play C.mira-field.json --godot "C:/Godot/Godot.exe"
```

Use `play ... --verify-share` for the existing headless topology, movement
and no-save proof. Optional `--expect-sha256` on play/extract checks the
whole incoming file; on derive it checks the exact parent. Output paths
must be new. Play prepares a private temporary map and the checked-in
Player; nothing in the work names a script, executable, file path, or save.

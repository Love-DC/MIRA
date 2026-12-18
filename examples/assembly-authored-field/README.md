# Author a data-only Assembly Field map

Copy `field.txt`, then edit 24 lines of 32 characters: `.` is space, `#` is a wall, and `A` and `B` are each scout's one starting square. Open an existing gap in the wall or make a new one, save the text, and try it:

```powershell
python examples/assembly-authored-field/run_authored_field.py --godot "C:/Godot/Godot.exe" "C:/Temp/my-field.txt"
```

This opens a real Assembly Player using the checked-in terrain adapter and the game's existing scouts, orders, fog and A*. Use left-click to select and right-click to move. The author input contains only map data; it cannot supply a script, a route provider or an executable. Testing uses a disposable copy of the world and does not read or write checkpoints. Editing the map does not replace the original Assembly map. To practice, move scout A across the wall through its gap.

This is an independent creator experiment, not an installed game/import format or a current Launcher feature.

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

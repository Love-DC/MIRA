# Author a data-only Assembly Field map

Copy `field.txt`, then edit 24 lines of 32 characters: `.` is space, `#` is a wall, and `A` and `B` are each scout's one starting square. Open an existing gap in the wall or make a new one, save the text, and try it:

```powershell
python examples/assembly-authored-field/run_authored_field.py --godot "C:/Godot/Godot.exe" "C:/Temp/my-field.txt"
```

This opens a real Assembly Player using the checked-in terrain adapter and the game's existing scouts, orders, fog and A*. Use left-click to select and right-click to move. The author input contains only map data; it cannot supply a script, a route provider or an executable. Testing uses a disposable copy of the world and does not read or write checkpoints. Editing the map does not replace the original Assembly map. To practice, move scout A across the wall through its gap.

This is an independent creator experiment, not an installed game/import format or a current Launcher feature.

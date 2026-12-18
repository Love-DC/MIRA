extends SceneTree
## A data handoff proof for any authored board accepted by the existing strict input format.

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	if change_scene_to_file("res://main.tscn") != OK:
		quit(2)
		return
	await process_frame
	await process_frame
	var board := FileAccess.get_file_as_string("res://authored-field.txt")
	var digest := board.sha256_text()
	var args := OS.get_cmdline_user_args()
	var index := args.find("--board-sha256")
	if index < 0 or index + 1 >= args.size() or args[index + 1] != digest:
		printerr("Loaded map does not match the declared ASCII board SHA-256.")
		quit(2)
		return
	var demo := current_scene
	if demo == null:
		quit(2)
		return
	demo.set_process(false)
	var spawns := {}
	var topology := true
	var lines := board.split("\n", false)
	if lines.size() != 24:
		quit(2)
		return
	for y in range(lines.size()):
		if lines[y].length() != 32:
			quit(2)
			return
		for x in range(lines[y].length()):
			var mark: String = lines[y][x]
			var cell := Vector2i(x, y)
			if mark == "A" or mark == "B":
				spawns[mark] = cell
			var walkable: bool = demo.call("is_walkable", cell)
			topology = topology and walkable == (mark != "#")
	var cells: Array[Vector2i] = demo.call("unit_cells")
	var live_spawns: bool = spawns.has("A") and spawns.has("B") and cells == [spawns["A"], spawns["B"]]
	var draft: bool = str(demo.call("snapshot_path")).is_empty()
	if not live_spawns or not topology or not draft:
		printerr("Player topology, authored spawns, or non-saving mode did not match.")
		quit(1)
		return
	var route: Array = demo.call("_route", cells[0], cells[1])
	var connected: bool = not route.is_empty() and route.back() == cells[1]
	var previous: Vector2i = cells[0]
	for tile: Vector2i in route:
		var delta := (tile - previous).abs()
		connected = connected and delta.x + delta.y == 1 and demo.call("is_walkable", tile)
		previous = tile
	print("MIRA_AUTHORED_HANDOFF sha256=%s spawns=1 topology=1 route=%d draft=1" % [digest, int(connected)])
	if not connected:
		printerr("No path connects the two scout starts on this map.")
	quit(0 if connected else 1)

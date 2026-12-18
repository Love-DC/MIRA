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
	var fog: Variant = demo.get("_manifest").get("fog")
	var actual_fog := "none" if fog == null else str(fog)
	var occluded := behind_wall_is_hidden(demo, cells[0])
	# Move to a free cell on the route, never try to move into the other scout.
	var attempted := connected and route.size() > 1
	var moved := false
	if attempted:
		var goal: Vector2i = route[route.size() - 2]
		await click(demo, cells[0], MOUSE_BUTTON_LEFT)
		await click(demo, goal, MOUSE_BUTTON_RIGHT)
		for _step in range(route.size()):
			demo.call("_process", 0.10)
		moved = demo.call("unit_cells") == [goal, cells[1]]
	print("MIRA_AUTHORED_HANDOFF sha256=%s spawns=1 topology=1 route=%d draft=1" % [digest, int(connected)])
	print("MIRA_AUTHORED_COMPONENTS routes=%s fog=%s occluded=%d moved=%d" %
		[str(demo.call("path_provider")), actual_fog, int(occluded), int(moved)])
	if not connected:
		printerr("No path connects the two scout starts on this map.")
	elif attempted and not moved:
		printerr("The selected Player components did not reach the tested free tile.")
	quit(0 if connected and (not attempted or moved) else 1)

func behind_wall_is_hidden(demo: Node, start: Vector2i) -> bool:
	if not demo.call("fog_enabled"):
		return false
	var visibility: Dictionary = demo.get("_visible")
	var blocked: Dictionary = demo.get("_terrain").get("blocked")
	for dir: Vector2i in [Vector2i.LEFT, Vector2i.RIGHT, Vector2i.UP, Vector2i.DOWN]:
		if blocked.has(start + dir) and demo.call("is_walkable", start + dir * 2) \
				and not visibility.has(start + dir * 2):
			return true
	return false

func click(demo: Node, cell: Vector2i, button: MouseButton) -> void:
	var pos: Vector2 = demo.call("tile_center", cell)
	for pressed in [true, false]:
		var event := InputEventMouseButton.new()
		event.position = pos
		event.global_position = pos
		event.button_index = button
		event.pressed = pressed
		root.push_input(event, true)
	await process_frame

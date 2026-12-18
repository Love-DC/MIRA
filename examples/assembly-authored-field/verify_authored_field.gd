extends SceneTree
## Launch normal assembled scene with a data-only terrain and existing RTS orders/A*.

const FIRST := Vector2i(4, 4)
const SECOND := Vector2i(7, 10)
const GAP := Vector2i(12, 8)
const GOAL := Vector2i(18, 4)

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	if change_scene_to_file("res://main.tscn") != OK:
		quit(2)
		return
	await process_frame
	await process_frame
	var demo := current_scene
	demo.set_process(false)
	var spawns: bool = demo.call("unit_cells") == [FIRST, SECOND] and demo.get("_manifest").get("terrain") == "authored_field"
	var map_applied: bool = not demo.call("is_walkable", Vector2i(12, 4)) and demo.call("is_walkable", GAP)
	if not spawns or not map_applied:
		printerr("Authored terrain or distinct spawn points were not loaded.")
		quit(1)
		return
	var route: Array = demo.call("_route", FIRST, GOAL)
	var crosses: bool = route.size() == 22 and route.has(GAP)
	await click(demo, FIRST, MOUSE_BUTTON_LEFT)
	await click(demo, GOAL, MOUSE_BUTTON_RIGHT)
	for _step in route:
		demo.call("_process", 0.10)
	var arrived: bool = demo.call("unit_cells") == [GOAL, SECOND]
	var isolated: bool = str(demo.call("snapshot_path")).is_empty()
	print("MIRA_AUTHORED_FIELD spawns=%d wall=%d gap=%d moved=%d draft=%d" %
		[int(spawns), int(map_applied), int(crosses), int(arrived), int(isolated)])
	quit(0 if spawns and map_applied and crosses and arrived and isolated else 1)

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

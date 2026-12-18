extends SceneTree
## The route preview does not change queued moves or query a fogged map.

class RouteSpy extends RefCounted:
	var calls := 0
	func find_route(_start: Vector2i, _goal: Vector2i, _bounds: Vector2i, _blocked: Dictionary) -> Array[Vector2i]:
		calls += 1
		return []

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
	var units: Array[Vector2i] = demo.call("unit_cells")
	if units.size() != 2 or demo.call("fog_enabled"):
		quit(2)
		return
	var goal := Vector2i(7, 8)
	var orders: RefCounted = demo.get("_orders")
	await mouse(demo, units[0], MOUSE_BUTTON_LEFT)
	await mouse(demo, Vector2i(7, 4), MOUSE_BUTTON_RIGHT)
	var queues: Dictionary = orders.get("queues")
	var before: Array = queues.get(0, []).duplicate()
	var target: Vector2i = demo.get("_target")
	await mouse(demo, goal, MOUSE_BUTTON_RIGHT, true)
	var native: bool = demo.call("path_provider") == "grid_astar" and matches(demo, units[0], goal)
	await key(KEY_ESCAPE)
	var cleared: bool = demo.get("_route_preview").is_empty()
	await key(KEY_P)
	await mouse(demo, goal, MOUSE_BUTTON_RIGHT, true)
	var external: bool = demo.call("path_provider") == "external" and matches(demo, units[0], goal)
	await key(KEY_F)
	var spy := RouteSpy.new()
	demo.set("_routes", spy)
	await mouse(demo, goal, MOUSE_BUTTON_RIGHT, true)
	var fog_safe: bool = demo.call("fog_enabled") and spy.calls == 0 and demo.get("_route_preview").is_empty()
	var unchanged: bool = before.size() == 4 and queues.get(0, []) == before and demo.get("_target") == target \
		and demo.call("unit_cells") == units and demo.call("snapshot_path") == ""
	demo.call("_process", 0.10)
	var continues: bool = demo.call("unit_cells")[0] == Vector2i(4, 4)
	print("MIRA_ROUTE_PREVIEW astar=%d bfs=%d escape=%d fog_no_query=%d unchanged=%d continues=%d" %
		[int(native), int(external), int(cleared), int(fog_safe), int(unchanged), int(continues)])
	quit(0 if native and external and cleared and fog_safe and unchanged and continues else 1)

func matches(demo: Node, start: Vector2i, goal: Vector2i) -> bool:
	var tiles: Array = demo.call("_route", start, goal)
	var line: PackedVector2Array = demo.get("_route_preview")
	if tiles.is_empty() or line.size() != tiles.size() + 1 or line[0] != demo.call("tile_center", start):
		return false
	for index in range(tiles.size()):
		if line[index + 1] != demo.call("tile_center", tiles[index]):
			return false
	return tiles.back() == goal

func key(code: Key) -> void:
	for pressed in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.pressed = pressed
		root.push_input(event, true)
	await process_frame

func mouse(demo: Node, cell: Vector2i, button: MouseButton, control := false) -> void:
	var point: Vector2 = demo.call("tile_center", cell)
	for pressed in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = button
		event.position = point
		event.global_position = point
		event.ctrl_pressed = control
		event.pressed = pressed
		root.push_input(event, true)
	await process_frame

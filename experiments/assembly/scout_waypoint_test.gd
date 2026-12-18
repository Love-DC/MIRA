extends SceneTree
## Drive the actual Player right-click path and advance one simulation step at a time.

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
	var cells: Array[Vector2i] = demo.call("unit_cells")
	if cells.size() != 2 or cells[0] != Vector2i(3, 4):
		quit(2)
		return
	var first := Vector2i(7, 4)
	var second := Vector2i(7, 8)
	await mouse_at(demo, cells[0], MOUSE_BUTTON_LEFT)
	await mouse_at(demo, first, MOUSE_BUTTON_RIGHT)
	var old_order := route_for(demo)
	await mouse_at(demo, second, MOUSE_BUTTON_RIGHT, true)
	var order := route_for(demo)
	var prefix: bool = old_order.size() == 4 and old_order.back() == first and order.size() == 8 \
		and order.slice(0, old_order.size()) == old_order and order.back() == second \
		and order.count(first) == 1
	var queue_feedback: bool = "queued" in str(demo.get("_status"))
	# This assertion is about explicit unreachable feedback for known terrain.
	# Unexplored destinations now intentionally give the same neutral message.
	for pressed in [true, false]:
		var key := InputEventKey.new()
		key.keycode = KEY_F
		key.pressed = pressed
		root.push_input(key, true)
	await process_frame
	# Turn the built-in ridge into a wall with no passages for this test only.
	var blocked: Dictionary = demo.get("_terrain").get("blocked")
	for y in range(24):
		blocked[Vector2i(15, y)] = true
	await mouse_at(demo, Vector2i(19, 12), MOUSE_BUTTON_RIGHT, true)
	var declined: bool = not demo.call("fog_enabled") and route_for(demo) == order and "previous orders kept" in str(demo.get("_status"))
	for _step in range(4):
		demo.call("_process", 0.10)
	var first_reached := first_cell(demo) == first
	for _step in range(4):
		demo.call("_process", 0.10)
	var final_reached := first_cell(demo) == second and route_for(demo).is_empty()
	await mouse_at(demo, first, MOUSE_BUTTON_RIGHT)
	await mouse_at(demo, Vector2i(4, 4), MOUSE_BUTTON_RIGHT, true)
	await mouse_at(demo, Vector2i(8, 8), MOUSE_BUTTON_RIGHT)
	var override := route_for(demo)
	var replaced: bool = override.size() == 1 and override[0] == Vector2i(8, 8)
	demo.call("_process", 0.10)
	replaced = replaced and first_cell(demo) == Vector2i(8, 8) and route_for(demo).is_empty()
	print("MIRA_WAYPOINT_QUEUE prefix=%d feedback=%d declined=%d first=%d final=%d replace=%d" %
		[int(prefix), int(queue_feedback), int(declined), int(first_reached), int(final_reached), int(replaced)])
	quit(0 if prefix and queue_feedback and declined and first_reached and final_reached and replaced else 1)

func first_cell(demo: Node) -> Vector2i:
	return demo.call("unit_cells")[0]

func route_for(demo: Node) -> Array:
	var orders: RefCounted = demo.get("_orders")
	var next: Dictionary = orders.get("queues")
	return next.get(0, []).duplicate()

func mouse_at(demo: Node, cell: Vector2i, button: MouseButton, shift := false) -> void:
	var point: Vector2 = demo.call("tile_center", cell)
	for pressed in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = button
		event.position = point
		event.global_position = point
		event.pressed = pressed
		event.shift_pressed = shift
		root.push_input(event, true)
	await process_frame

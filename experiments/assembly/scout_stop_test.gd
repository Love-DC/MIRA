extends SceneTree
## Drive the normal Player input and observe two real movement queues.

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
	var start: Array[Vector2i] = demo.call("unit_cells")
	if start.size() != 2:
		quit(2)
		return
	await click(demo, start[0], MOUSE_BUTTON_LEFT)
	await click(demo, Vector2i(7, 4), MOUSE_BUTTON_RIGHT)
	await click(demo, Vector2i(7, 8), MOUSE_BUTTON_RIGHT, true)
	await click(demo, start[1], MOUSE_BUTTON_LEFT)
	await click(demo, Vector2i(10, 6), MOUSE_BUTTON_RIGHT)
	var queued: bool = pending(demo, 0).size() == 8 and pending(demo, 1).size() == 5
	demo.call("_process", 0.10)
	var before: Array[Vector2i] = demo.call("unit_cells").duplicate()
	await click(demo, before[0], MOUSE_BUTTON_LEFT)
	var a_route := pending(demo, 0)
	var b_route := pending(demo, 1)
	await key(KEY_S, true)
	var shortcut_guard: bool = pending(demo, 0) == a_route and pending(demo, 1) == b_route
	mouse(demo, before[0], MOUSE_BUTTON_LEFT, true)
	await process_frame
	await key(KEY_S)
	var drag_guard: bool = demo.get("_dragging") and pending(demo, 0) == a_route
	await key(KEY_ESCAPE)
	mouse(demo, before[0], MOUSE_BUTTON_LEFT, false)
	await process_frame
	await key(KEY_S)
	var removed: bool = pending(demo, 0).is_empty() and pending(demo, 1) == b_route \
			and "stopped" in str(demo.get("_status"))
	for _tick in range(8):
		demo.call("_process", 0.10)
	var after: Array[Vector2i] = demo.call("unit_cells").duplicate()
	var separated: bool = before[0] != start[0] and before[1] != start[1] \
			and after[0] == before[0] and after[1] == Vector2i(10, 6) and after[1] != before[1]
	await click(demo, Vector2i(7, 4), MOUSE_BUTTON_RIGHT)
	for _tick in range(4):
		demo.call("_process", 0.10)
	var resumed: bool = demo.call("unit_cells")[0] == Vector2i(7, 4)
	print("MIRA_SCOUT_STOP queued=%d modifiers=%d drag=%d removed_only_selected=%d unmoved_and_other_reached=%d resumed=%d" %
			[int(queued), int(shortcut_guard), int(drag_guard), int(removed), int(separated), int(resumed)])
	quit(0 if queued and shortcut_guard and drag_guard and removed and separated and resumed else 1)

func pending(demo: Node, index: int) -> Array:
	var orders: RefCounted = demo.get("_orders")
	var queues: Dictionary = orders.get("queues")
	return queues.get(index, []).duplicate()

func key(code: Key, ctrl := false) -> void:
	for pressed in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.pressed = pressed
		event.ctrl_pressed = ctrl
		root.push_input(event, true)
	await process_frame

func mouse(demo: Node, cell: Vector2i, button: MouseButton, press: bool, shift := false) -> void:
	var point: Vector2 = demo.call("tile_center", cell)
	var event := InputEventMouseButton.new()
	event.button_index = button
	event.pressed = press
	event.position = point
	event.global_position = point
	event.shift_pressed = shift
	root.push_input(event, true)

func click(demo: Node, cell: Vector2i, button: MouseButton, shift := false) -> void:
	mouse(demo, cell, button, true, shift)
	mouse(demo, cell, button, false, shift)
	await process_frame

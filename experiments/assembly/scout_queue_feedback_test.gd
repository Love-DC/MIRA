extends SceneTree
## Present the real remaining move counts in the native Player sidebar.

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	if DisplayServer.get_name() == "headless" or change_scene_to_file("res://main.tscn") != OK:
		quit(2)
		return
	await process_frame
	await process_frame
	var demo := current_scene
	demo.set_process(false)
	var meter := demo.get_node("ScoutQueue") as Label
	if meter == null:
		quit(2)
		return
	var show_idle: bool = meter.is_visible_in_tree() \
			and meter.get_global_rect().size.x > 0.0 and meter.get_global_rect().size.y > 0.0 \
			and shows(meter, "idle", "idle")
	var starts: Array[Vector2i] = demo.call("unit_cells")
	await click(demo, starts[0], MOUSE_BUTTON_LEFT)
	await click(demo, Vector2i(7, 4), MOUSE_BUTTON_RIGHT)
	await click(demo, Vector2i(7, 8), MOUSE_BUTTON_RIGHT, true)
	await click(demo, starts[1], MOUSE_BUTTON_LEFT)
	await click(demo, Vector2i(10, 6), MOUSE_BUTTON_RIGHT)
	# Scout B's nearby starting vision covers all of A's route, not its own farther goal.
	var orders: RefCounted = demo.get("_orders")
	var queues: Dictionary = orders.get("queues")
	var explored: Dictionary = demo.get("_explored")
	var a_known := true
	for tile: Vector2i in queues.get(0, []):
		a_known = a_known and explored.has(tile)
	var b_hidden := false
	for tile: Vector2i in queues.get(1, []):
		b_hidden = b_hidden or not explored.has(tile)
	var hidden_counts: bool = demo.call("fog_enabled") and a_known and b_hidden \
			and shows(meter, "8 steps", "scouting")
	await key(KEY_F)
	var shows_queues: bool = not demo.call("fog_enabled") and shows(meter, "8 steps", "5 steps")
	demo.call("_process", 0.10)
	var shows_step := shows(meter, "7 steps", "4 steps")
	var moved: Array[Vector2i] = demo.call("unit_cells")
	await click(demo, moved[0], MOUSE_BUTTON_LEFT)
	await key(KEY_S)
	var shows_stop := shows(meter, "idle", "4 steps")
	for _step in range(5):
		demo.call("_process", 0.10)
	var shows_arrival := shows(meter, "idle", "idle")
	print("MIRA_SCOUT_QUEUE_UI display=%s visible=%d fog_concealed=%d queued=%d decremented=%d stopped=%d arrived=%d" %
			[DisplayServer.get_name(), int(show_idle), int(hidden_counts), int(shows_queues), int(shows_step), int(shows_stop), int(shows_arrival)])
	quit(0 if show_idle and hidden_counts and shows_queues and shows_step and shows_stop and shows_arrival else 1)

func shows(meter: Label, first: String, second: String) -> bool:
	return ("Scout 1: " + first) in meter.text and ("Scout 2: " + second) in meter.text

func key(code: Key) -> void:
	for pressed in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.pressed = pressed
		root.push_input(event, true)
	await process_frame

func click(demo: Node, tile: Vector2i, button: MouseButton, shift := false) -> void:
	var point: Vector2 = demo.call("tile_center", tile)
	for pressed in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = button
		event.pressed = pressed
		event.position = point
		event.global_position = point
		event.shift_pressed = shift
		root.push_input(event, true)
	await process_frame

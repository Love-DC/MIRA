extends SceneTree
## Blind right-click feedback must not tell floor from wall before exploration.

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
	var hidden_wall := Vector2i(15, 6)
	var hidden_floor := Vector2i(14, 6)
	var known: Dictionary = demo.get("_explored")
	var hidden_fixture: bool = demo.call("fog_enabled") and not known.has(hidden_wall) and not known.has(hidden_floor)
	await click(demo, start[0], MOUSE_BUTTON_LEFT)
	await click(demo, Vector2i(7, 4), MOUSE_BUTTON_RIGHT)
	var old := pending(demo, 0)
	var known_initial: bool = old.size() == 4 and demo.call("_target_marker_visible")
	await click(demo, hidden_wall, MOUSE_BUTTON_RIGHT)
	var blocked_status := str(demo.get("_status"))
	var preserved: bool = pending(demo, 0) == old and not demo.call("_target_marker_visible")
	demo.call("_process", 0.10)
	var continued: bool = demo.call("unit_cells")[0] == Vector2i(4, 4)
	await click(demo, hidden_floor, MOUSE_BUTTON_RIGHT)
	var floor_queue := pending(demo, 0)
	var indistinguishable: bool = blocked_status == str(demo.get("_status")) \
			and blocked_status == "Unexplored destination. Movement not confirmed." \
			and not demo.call("_target_marker_visible")
	var moved_from: Vector2i = demo.call("unit_cells")[0]
	for _step in range(20):
		demo.call("_process", 0.10)
	var finished: Array[Vector2i] = demo.call("unit_cells")
	var arrived: bool = not floor_queue.is_empty() and moved_from != hidden_floor \
			and finished == [hidden_floor, start[1]]
	var revealed: bool = known.has(hidden_wall) and known.has(hidden_floor) and demo.call("_target_marker_visible")
	await click(demo, hidden_wall, MOUSE_BUTTON_RIGHT)
	var explored_wall: bool = str(demo.get("_status")) == "That tile is blocked."
	await click(demo, Vector2i(13, 6), MOUSE_BUTTON_RIGHT)
	var explored_floor: bool = str(demo.get("_status")).begins_with("1 scout(s) sent") \
			and demo.call("_target_marker_visible")
	print("MIRA_BLIND_MOVE_FEEDBACK fixture=%d known_start=%d old_queue_retained=%d old_moves=%d neutral_no_marker=%d arrives=%d reveal_marker=%d known_wall_floor=%d" %
			[int(hidden_fixture), int(known_initial), int(preserved), int(continued), int(indistinguishable),
			int(arrived), int(revealed), int(explored_wall and explored_floor)])
	quit(0 if hidden_fixture and known_initial and preserved and continued and indistinguishable \
			and arrived and revealed and explored_wall and explored_floor else 1)

func pending(demo: Node, index: int) -> Array:
	var orders: RefCounted = demo.get("_orders")
	var queues: Dictionary = orders.get("queues")
	return queues.get(index, []).duplicate()

func click(demo: Node, tile: Vector2i, button: MouseButton) -> void:
	var point: Vector2 = demo.call("tile_center", tile)
	for pressed in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = button
		event.pressed = pressed
		event.position = point
		event.global_position = point
		root.push_input(event, true)
	await process_frame

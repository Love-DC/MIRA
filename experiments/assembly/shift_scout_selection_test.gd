extends SceneTree
## Drive the actual Player with left-click and shifted mouse input.

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	if change_scene_to_file("res://main.tscn") != OK:
		quit(2)
		return
	await process_frame
	await process_frame
	var player := current_scene
	var cells: Array[Vector2i] = player.call("unit_cells")
	if cells.size() != 2:
		quit(2)
		return
	var first: Vector2 = player.call("tile_center", cells[0])
	var second: Vector2 = player.call("tile_center", cells[1])
	var empty: Vector2 = player.call("tile_center", Vector2i.ZERO)
	await left_at(first, true)
	await left_at(first, false)
	var original := selected(player) == [0]
	await left_at(second, true, true)
	# Releasing Shift before the mouse must not replace the existing selection.
	await left_at(second, false)
	var added := selected(player) == [0, 1]
	await left_at(first, true, true)
	await left_at(first, false, true)
	var removed := selected(player) == [1]
	await left_at(empty, true, true)
	await left_at(empty, false, true)
	var empty_kept := selected(player) == [1]
	await left_at(first.min(second) - Vector2(10, 10), true, true)
	await left_at(first.max(second) + Vector2(10, 10), false, true)
	var box_add := selected(player) == [1, 0]
	await left_at(first.min(second) - Vector2(10, 10), true, true)
	var motion := InputEventMouseMotion.new()
	motion.position = first.max(second) + Vector2(10, 10)
	motion.global_position = motion.position
	root.push_input(motion, true)
	await process_frame
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.pressed = true
	root.push_input(escape, true)
	await process_frame
	await left_at(first, false, true)
	var canceled: bool = not player.get("_dragging") and selected(player) == [1, 0]
	await left_at(Vector2(835, 210), true, true)
	await left_at(first, false, true)
	var sidebar: bool = not player.get("_dragging") and selected(player) == [1, 0]
	await left_at(first, true)
	await left_at(first, false)
	var normal_reset: bool = selected(player) == [0] and player.call("unit_cells") == cells
	print("MIRA_SHIFT_SELECTION original=%d add=%d remove=%d empty=%d box=%d cancel=%d sidebar=%d normal=%d" %
		[int(original), int(added), int(removed), int(empty_kept), int(box_add), int(canceled), int(sidebar), int(normal_reset)])
	quit(0 if original and added and removed and empty_kept and box_add and canceled and sidebar and normal_reset else 1)

func selected(player: Node) -> Array:
	return player.get("_orders").get("selected")

func left_at(pos: Vector2, pressed: bool, shift := false) -> void:
	var event := InputEventMouseButton.new()
	event.position = pos
	event.global_position = pos
	event.button_index = MOUSE_BUTTON_LEFT
	event.shift_pressed = shift
	event.pressed = pressed
	root.push_input(event, true)
	await process_frame

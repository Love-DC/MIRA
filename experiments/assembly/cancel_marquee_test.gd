extends SceneTree
## Escape cancels only the live marquee, not the scout(s) already selected.

func _initialize() -> void:
	run.call_deferred()


func left_at(pos: Vector2, pressed: bool) -> void:
	var event := InputEventMouseButton.new()
	event.position = pos
	event.global_position = pos
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = pressed
	root.push_input(event, true)
	await process_frame


func run() -> void:
	var player: Node2D = load("res://main.tscn").instantiate()
	root.add_child(player)
	await process_frame
	var cells: Array[Vector2i] = player.call("unit_cells")
	if cells.size() < 2:
		printerr("MIRA_CANCEL_MARQUEE: expected two scouts")
		quit(1)
		return
	var p0: Vector2 = player.call("tile_center", cells[0])
	var p1: Vector2 = player.call("tile_center", cells[1])
	var start := p0.min(p1) - Vector2(10, 10)
	var finish := p0.max(p1) + Vector2(10, 10)
	await left_at(p0, true)
	await left_at(p0, false)
	var single: bool = player.call("selected_count") == 1
	await left_at(start, true)
	var move := InputEventMouseMotion.new()
	move.position = finish
	move.global_position = finish
	root.push_input(move, true)
	await process_frame
	var marquee: bool = player.get("_dragging") and player.get("_drag_end") == finish
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.pressed = true
	root.push_input(escape, true)
	await process_frame
	var canceled: bool = not player.get("_dragging") and player.call("selected_count") == 1
	await left_at(finish, false)
	var release_kept_selection: bool = player.call("selected_count") == 1
	await left_at(start, true)
	await left_at(finish, false)
	var next_drag: bool = player.call("selected_count") == 2
	var ok := single and marquee and canceled and release_kept_selection and next_drag
	print("MIRA_CANCEL_MARQUEE initial=%d drag=%d canceled=%d release=%d next=%d" %
		[int(single), int(marquee), int(canceled), int(release_kept_selection), int(next_drag)])
	quit(0 if ok else 1)

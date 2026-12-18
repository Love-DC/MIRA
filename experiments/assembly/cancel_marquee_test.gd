extends SceneTree
## Escape or non-map panel interaction never destroys existing map selection.

func _initialize() -> void:
	run.call_deferred()


func mouse_at(pos: Vector2, pressed: bool, button: MouseButton = MOUSE_BUTTON_LEFT) -> void:
	var event := InputEventMouseButton.new()
	event.position = pos
	event.global_position = pos
	event.button_index = button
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
	await mouse_at(p0, true)
	await mouse_at(p0, false)
	var single: bool = player.call("selected_count") == 1
	await mouse_at(start, true)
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
	await mouse_at(finish, false)
	var release_kept_selection: bool = player.call("selected_count") == 1
	await mouse_at(start, true)
	await mouse_at(finish, false)
	var next_drag: bool = player.call("selected_count") == 2
	var ok := single and marquee and canceled and release_kept_selection and next_drag
	print("MIRA_CANCEL_MARQUEE initial=%d drag=%d canceled=%d release=%d next=%d" %
		[int(single), int(marquee), int(canceled), int(release_kept_selection), int(next_drag)])
	var sidebar := Vector2(835, 210)
	await mouse_at(sidebar, true)
	var started_outside: bool = player.get("_dragging")
	await mouse_at(p0, false)
	var left_kept_squad: bool = not started_outside and player.call("selected_count") == 2
	await mouse_at(p1, true, MOUSE_BUTTON_RIGHT)
	var map_order: bool = player.get("_target") == cells[1]
	var status: String = player.get("_status")
	await mouse_at(p1, false, MOUSE_BUTTON_RIGHT)
	await mouse_at(sidebar, true, MOUSE_BUTTON_RIGHT)
	await mouse_at(sidebar, false, MOUSE_BUTTON_RIGHT)
	var right_kept_order: bool = player.get("_target") == cells[1] and player.get("_status") == status
	print("MIRA_FIELD_INPUT sidebar_left=%d field_order=%d sidebar_right=%d" %
		[int(left_kept_squad), int(map_order), int(right_kept_order)])
	var retarget_safe := verify_declined_retarget()
	var routes_safe := preload("res://path_grid_cache_test.gd").verify()
	quit(0 if ok and left_kept_squad and map_order and right_kept_order and retarget_safe and routes_safe else 1)

func verify_declined_retarget() -> bool:
	var units: RefCounted = preload("res://unit_orders.gd").new()
	var astar: RefCounted = preload("res://path_grid.gd").new()
	var bounds := Vector2i(12, 3)
	var walls := {Vector2i(5, 0): true, Vector2i(5, 1): true, Vector2i(5, 2): true}
	var route := func(from: Vector2i, to: Vector2i) -> Array:
		return astar.call("find_route", from, to, bounds, walls)
	var walkable := func(cell: Vector2i) -> bool:
		return Rect2i(Vector2i.ZERO, bounds).has_point(cell) and not walls.has(cell)
	var start: Array[Vector2i] = [Vector2i(1, 1)]
	units.call("reset", start)
	units.call("select_pixels", Rect2(), start[0], Callable())
	var ordered: bool = units.call("order", Vector2i(4, 1), route, walkable) == 1
	var queues: Dictionary = units.get("queues")
	var earlier: Array = queues.get(0, []).duplicate()
	var declined: bool = units.call("order", Vector2i(9, 1), route, walkable) == 0
	var retained: bool = ordered and declined and earlier.size() == 3 and queues.get(0, []) == earlier
	var continuing: bool = units.call("step") and units.get("cells")[0] == Vector2i(2, 1)
	var stopped: bool = units.call("order", Vector2i(2, 1), route, walkable) == 1 \
		and not units.call("step") and units.get("cells")[0] == Vector2i(2, 1)
	print("MIRA_RETARGET_KEEP retained=%d continued=%d explicit_stop=%d" %
		[int(retained), int(continuing), int(stopped)])
	return retained and continuing and stopped

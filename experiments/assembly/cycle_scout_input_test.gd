extends SceneTree
## Use actual Player events while controlling when simulation advances.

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
	if cells.size() != 2:
		quit(2)
		return
	var first: Vector2 = demo.call("tile_center", cells[0])
	var second: Vector2 = demo.call("tile_center", cells[1])
	await key(KEY_TAB)
	var forward := selected(demo) == [0]
	var goal: Vector2 = demo.call("tile_center", Vector2i(7, 4))
	await mouse(goal, MOUSE_BUTTON_RIGHT, true)
	await mouse(goal, MOUSE_BUTTON_RIGHT, false)
	var prior := queued(demo)
	await key(KEY_TAB)
	forward = forward and selected(demo) == [1]
	var kept: bool = prior.size() == 4 and queued(demo) == prior and demo.call("unit_cells") == cells
	await key(KEY_TAB, true)
	var reverse := selected(demo) == [0]
	await key(KEY_TAB, true)
	reverse = reverse and selected(demo) == [1]
	await mouse(first.min(second) - Vector2(10, 10), MOUSE_BUTTON_LEFT, true)
	await key(KEY_TAB)
	var drag_kept: bool = demo.get("_dragging") and selected(demo) == [1]
	await key(KEY_ESCAPE)
	await mouse(first.max(second) + Vector2(10, 10), MOUSE_BUTTON_LEFT, false)
	drag_kept = drag_kept and not demo.get("_dragging") and selected(demo) == [1]
	await mouse(first.min(second) - Vector2(10, 10), MOUSE_BUTTON_LEFT, true)
	await mouse(first.max(second) + Vector2(10, 10), MOUSE_BUTTON_LEFT, false)
	var group_before := selected(demo) == [0, 1]
	await key(KEY_TAB)
	var group: bool = group_before and selected(demo) == [0] and queued(demo) == prior
	demo.call("_process", 0.10)
	var moved: bool = demo.call("unit_cells")[0] == Vector2i(4, 4)
	print("MIRA_SCOUT_CYCLE forward=%d reverse=%d drag=%d group=%d queue=%d moved=%d" %
		[int(forward), int(reverse), int(drag_kept), int(group), int(kept), int(moved)])
	quit(0 if forward and reverse and drag_kept and group and kept and moved else 1)

func selected(demo: Node) -> Array:
	return demo.get("_orders").get("selected")

func queued(demo: Node) -> Array:
	var queues: Dictionary = demo.get("_orders").get("queues")
	return queues.get(0, []).duplicate()

func key(code: Key, shift := false) -> void:
	for pressed in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.shift_pressed = shift
		event.pressed = pressed
		root.push_input(event, true)
	await process_frame

func mouse(pos: Vector2, button: MouseButton, pressed: bool) -> void:
	var event := InputEventMouseButton.new()
	event.position = pos
	event.global_position = pos
	event.button_index = button
	event.pressed = pressed
	root.push_input(event, true)
	await process_frame

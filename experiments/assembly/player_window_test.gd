extends SceneTree
## Drive actual key input and native window modes with the real scene open.

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	if DisplayServer.get_name() == "headless" or change_scene_to_file("res://main.tscn") != OK:
		quit(2)
		return
	await process_frame
	await process_frame
	var demo := current_scene
	if demo == null:
		quit(2)
		return
	var cells: Array[Vector2i] = demo.call("unit_cells")
	var slot: String = demo.call("snapshot_path")
	root.mode = Window.MODE_WINDOWED
	var from_window := await wait_for_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	push_f11()
	var fullscreen := await wait_for_mode(DisplayServer.WINDOW_MODE_FULLSCREEN)
	push_f11()
	var back_to_window := await wait_for_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	root.mode = Window.MODE_MAXIMIZED
	var from_max := await wait_for_mode(DisplayServer.WINDOW_MODE_MAXIMIZED)
	push_f11()
	var full_from_max := await wait_for_mode(DisplayServer.WINDOW_MODE_FULLSCREEN)
	push_f11()
	var back_to_max := await wait_for_mode(DisplayServer.WINDOW_MODE_MAXIMIZED)
	var preserved: bool = demo.call("unit_cells") == cells and demo.call("snapshot_path") == slot \
		and cells.size() == 2 and not FileAccess.file_exists(slot)
	var window_roundtrip := from_window and fullscreen and back_to_window
	var max_roundtrip := from_max and full_from_max and back_to_max
	print("MIRA_PLAYER_FULLSCREEN windowed=%d maximized=%d unchanged=%d" %
		[int(window_roundtrip), int(max_roundtrip), int(preserved)])
	quit(0 if window_roundtrip and max_roundtrip and preserved else 1)

func wait_for_mode(expected: DisplayServer.WindowMode) -> bool:
	for _attempt in range(30):
		if DisplayServer.window_get_mode(root.get_window_id()) == expected:
			return true
		await create_timer(0.025).timeout
	return false

func push_f11() -> void:
	for pressed in [true, false]:
		var key := InputEventKey.new()
		key.keycode = KEY_F11
		key.pressed = pressed
		root.push_input(key)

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
	root.mode = Window.MODE_WINDOWED
	var again_windowed := await wait_for_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	var original_size := DisplayServer.window_get_size(root.get_window_id())
	var input_field := LineEdit.new()
	demo.add_child(input_field)
	input_field.grab_focus()
	await process_frame
	push_key(KEY_ENTER, true)
	await create_timer(0.08).timeout
	var text_guard: bool = input_field.has_focus() and is_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	input_field.release_focus()
	input_field.queue_free()
	push_key(KEY_ENTER)
	push_key(KEY_ENTER, true, true)
	push_key(KEY_F11, true)
	await create_timer(0.08).timeout
	var unrelated: bool = is_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	push_key(KEY_ENTER, true)
	var alt_fullscreen := await wait_for_mode(DisplayServer.WINDOW_MODE_FULLSCREEN)
	push_key(KEY_ENTER, true, false, true)
	await create_timer(0.08).timeout
	var single := is_mode(DisplayServer.WINDOW_MODE_FULLSCREEN)
	push_key(KEY_KP_ENTER, true)
	var alt_back := await wait_for_mode(DisplayServer.WINDOW_MODE_WINDOWED)
	var retained_size := await wait_for_size(original_size)
	var alt_roundtrip: bool = again_windowed and alt_fullscreen and alt_back and retained_size
	var preserved: bool = demo.call("unit_cells") == cells and demo.call("snapshot_path") == slot \
		and cells.size() == 2 and not FileAccess.file_exists(slot)
	var window_roundtrip := from_window and fullscreen and back_to_window
	var max_roundtrip := from_max and full_from_max and back_to_max
	print("MIRA_PLAYER_FULLSCREEN windowed=%d maximized=%d unchanged=%d" %
		[int(window_roundtrip), int(max_roundtrip), int(preserved)])
	print("MIRA_PLAYER_ALT_ENTER windowed=%d single=%d text_guard=%d unrelated=%d original_size=%d" %
		[int(alt_roundtrip), int(single), int(text_guard), int(unrelated), int(retained_size)])
	quit(0 if window_roundtrip and max_roundtrip and preserved and alt_roundtrip and single and text_guard and unrelated else 1)

func wait_for_mode(expected: DisplayServer.WindowMode) -> bool:
	for _attempt in range(30):
		if DisplayServer.window_get_mode(root.get_window_id()) == expected:
			return true
		await create_timer(0.025).timeout
	return false

func is_mode(expected: DisplayServer.WindowMode) -> bool:
	return DisplayServer.window_get_mode(root.get_window_id()) == expected

func wait_for_size(expected: Vector2i) -> bool:
	for _attempt in range(30):
		if DisplayServer.window_get_size(root.get_window_id()) == expected:
			return true
		await create_timer(0.025).timeout
	return false

func push_f11() -> void:
	push_key(KEY_F11)

func push_key(code: Key, alt := false, ctrl := false, echo := false) -> void:
	for pressed in [true, false]:
		var key := InputEventKey.new()
		key.keycode = code
		key.pressed = pressed
		key.alt_pressed = alt
		key.ctrl_pressed = ctrl
		key.echo = echo and pressed
		root.push_input(key)

extends SceneTree
## Verify Player F9 messaging using an already-written throwaway normal checkpoint.
## This does not re-test the provider's rotation logic or run on a real player profile.

const START: Array[Vector2i] = [Vector2i(3, 4), Vector2i(5, 6)]
const MOVED: Array[Vector2i] = [Vector2i(6, 4), Vector2i(7, 6)]
const CORRUPT := "deliberately unreadable test checkpoint"

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var windows := OS.get_name() == "Windows"
	var profile := OS.get_environment("APPDATA" if windows else "XDG_DATA_HOME").replace("\\", "/").simplify_path()
	var userdata := ProjectSettings.globalize_path("user://").replace("\\", "/").simplify_path()
	if windows:
		profile = profile.to_lower()
		userdata = userdata.to_lower()
	if (not windows and OS.get_name() != "Linux") or args.size() != 2 or args[0] != "--composition" \
			or not profile.is_absolute_path() or not profile.get_file().begins_with("mira-slots-") \
			or not userdata.begins_with(profile + "/"):
		printerr("F9 feedback check needs a disposable slot-test profile.")
		quit(2)
		return
	if change_scene_to_file("res://main.tscn") != OK:
		quit(2)
		return
	await process_frame
	await process_frame
	var demo := current_scene
	if demo == null or demo.call("unit_cells") != START:
		quit(2)
		return
	var path := str(demo.call("snapshot_path"))
	var previous := path + ".previous"
	if path.is_empty() or not FileAccess.file_exists(path) or FileAccess.file_exists(previous):
		printerr("Create this isolated checkpoint once with the ordinary F5 harness before running the feedback check.")
		quit(2)
		return
	var original := FileAccess.get_file_as_string(path)
	push_reload()
	await process_frame
	var ordinary: bool = demo.call("unit_cells") == MOVED and demo.get("_status") == "Checkpoint restored."
	demo.get("_orders").call("reset", START)
	if DirAccess.copy_absolute(path, previous) != OK or not write_text(path, CORRUPT):
		quit(2)
		return
	push_reload()
	await process_frame
	var prior: bool = demo.call("unit_cells") == MOVED \
		and demo.get("_status") == "Previous checkpoint restored. Current file was not changed."
	var untouched := FileAccess.get_file_as_string(path) == CORRUPT and FileAccess.get_file_as_string(previous) == original
	var restored_fixture := write_text(path, original) and DirAccess.remove_absolute(previous) == OK
	print("MIRA_PLAYER_F9_FEEDBACK ordinary=%d previous=%d unchanged=%d" % [int(ordinary), int(prior), int(untouched)])
	quit(0 if ordinary and prior and untouched and restored_fixture else 1)

func push_reload() -> void:
	for pressed in [true, false]:
		var event := InputEventKey.new()
		event.keycode = KEY_F9
		event.pressed = pressed
		root.push_input(event)

func write_text(path: String, content: String) -> bool:
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return false
	file.store_string(content)
	file.flush()
	var ok := file.get_error() == OK
	file.close()
	return ok

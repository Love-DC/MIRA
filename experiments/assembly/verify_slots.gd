extends SceneTree
## Check real F5/F9 through the scene, with a disposable OS profile.
const START: Array[Vector2i] = [Vector2i(3, 4), Vector2i(5, 6)]
const MOVED: Array[Vector2i] = [Vector2i(6, 4), Vector2i(7, 6)]
const OTHER_MOVED: Array[Vector2i] = [Vector2i(4, 4), Vector2i(6, 6)]

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var draft := not args.is_empty() and args[0] == "draft"
	var windows := OS.get_name() == "Windows"
	var profile := OS.get_environment("APPDATA" if windows else "XDG_DATA_HOME").replace("\\", "/").simplify_path()
	var userdata := ProjectSettings.globalize_path("user://").replace("\\", "/").simplify_path()
	if windows:
		profile = profile.to_lower()
		userdata = userdata.to_lower()
	if (not windows and OS.get_name() != "Linux") or args.size() != (4 if draft else 3) or args[1] != "--composition" \
			or (draft and args[3] != "--draft-preview") \
			or not profile.is_absolute_path() or not profile.get_file().begins_with("mira-slots-") \
			or not userdata.begins_with(profile + "/") \
			or args[0] not in ["write", "write-alt", "miss", "read", "read-alt", "draft"]:
		printerr("Slot check requires an isolated test profile.")
		quit(2)
		return
	if change_scene_to_file("res://main.tscn") != OK:
		quit(2)
		return
	await process_frame
	await process_frame
	var demo := current_scene
	if demo == null or demo.call("unit_cells") != START or str(demo.call("snapshot_path")).is_empty() != draft:
		quit(2)
		return
	if draft:
		# Use real input, in the same OS profile as a prior normal checkpoint.
		push_key(KEY_F9)
		await process_frame
		if demo.call("unit_cells") != START or str(demo.get("_status")) != "Draft preview does not load checkpoints.":
			quit(1)
			return
		push_key(KEY_F5)
		await process_frame
		if str(demo.get("_status")) != "Draft preview does not save checkpoints.":
			quit(1)
			return
		print("MIRA_DRAFT provider=%s fog=%s checkpoint=none" % [demo.get("_route_id"), str(demo.call("fog_enabled"))])
		quit()
		return
	var expected := START
	var configured := "MIRA_SLOT_SELECTION provider=%s fog=%s" % [demo.get("_route_id"), str(demo.call("fog_enabled"))]
	if args[0] in ["write", "write-alt"]:
		expected = OTHER_MOVED if args[0] == "write-alt" else MOVED
		demo.get("_orders").call("reset", expected)
		push_key(KEY_P)
		push_key(KEY_F)
		await process_frame
		push_key(KEY_F5)
	else:
		push_key(KEY_F9)
		if args[0] in ["read", "read-alt"]:
			expected = OTHER_MOVED if args[0] == "read-alt" else MOVED
	await process_frame
	var path := str(demo.call("snapshot_path"))
	if demo.call("unit_cells") != expected or FileAccess.file_exists(path) != (args[0] != "miss"):
		quit(1)
		return
	if args[0] == "miss" and not str(demo.get("_status")).begins_with("No valid checkpoint"):
		quit(1)
		return
	print(configured)
	print("MIRA_SLOT phase=%s path=%s" % [args[0], path])
	quit()

func push_key(code: Key) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.pressed = true
	root.push_input(event)

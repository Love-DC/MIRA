extends SceneTree
## Source-only fixture: attach inert name labels to the exported scene's real scouts.
const NAME_INPUTS := ["ridge-names.json", "river-names.json"]
const TARGET := Vector2i(22, 11)
const FIXTURE_DIR := "../../tests/fixtures/assembly_scout_names"

func _initialize() -> void:
	run.call_deferred()

func names_from(value: Variant) -> Array[String]:
	var names: Array[String] = []
	if not value is Dictionary or value.keys() != ["scout_names"]:
		return names
	var items: Variant = value["scout_names"]
	if not items is Array or items.size() != 2:
		return names
	var pattern := RegEx.new()
	if pattern.compile("\\A[\\p{L}\\p{N}][\\p{L}\\p{M}\\p{N} .·'-]{0,15}\\z") != OK:
		return names
	for item in items:
		if not item is String or item != item.strip_edges() or pattern.search(item) == null:
			return []
		names.append(item)
	return names

func read_names(fixture: String) -> Array[String]:
	if fixture not in NAME_INPUTS:
		return []
	var directory := ProjectSettings.globalize_path("res://").path_join(FIXTURE_DIR).simplify_path()
	var data := FileAccess.open(directory.path_join(fixture), FileAccess.READ)
	if data == null or data.get_length() > 256:
		return []
	return names_from(JSON.parse_string(data.get_buffer(data.get_length()).get_string_from_utf8()))

func send_mouse(pos: Vector2, button: MouseButton, down: bool) -> void:
	var event := InputEventMouseButton.new()
	event.position = pos
	event.global_position = pos
	event.button_index = button
	event.pressed = down
	root.push_input(event, true)
	await process_frame

func named_labels(world: Node2D, names: Array[String]) -> Array[Label]:
	var labels: Array[Label] = []
	for name in names:
		var label := Label.new()
		label.text = name
		label.mouse_filter = Control.MOUSE_FILTER_IGNORE
		label.add_theme_font_size_override("font_size", 14)
		label.add_theme_color_override("font_color", Color.WHITE)
		label.add_theme_color_override("font_outline_color", Color("#07191d"))
		label.add_theme_constant_override("outline_size", 4)
		world.add_child(label)
		labels.append(label)
	return labels

func position_labels(world: Node2D, labels: Array[Label]) -> void:
	var tiles: Array[Vector2i] = world.call("unit_cells")
	for i in labels.size():
		var center: Vector2 = world.call("tile_center", tiles[i])
		labels[i].position = center + Vector2(-8, -12)

func capture(label: String) -> bool:
	if OS.get_environment("MIRA_SCOUT_NAME_RENDER") != "1":
		return true
	var profile := OS.get_environment("XDG_DATA_HOME").simplify_path()
	var userdata := ProjectSettings.globalize_path("user://").simplify_path()
	if OS.get_name() != "Linux" or DisplayServer.get_name() == "headless" \
			or not profile.is_absolute_path() or not profile.get_file().begins_with("mira-slots-scout-") \
			or not userdata.begins_with(profile + "/"):
		return false
	await RenderingServer.frame_post_draw
	return root.get_texture().get_image().save_png("user://scout-names-" + label + ".png") == OK

func trace(names: Array[String], label: String, checkpoint: bool) -> Dictionary:
	if change_scene_to_file("res://main.tscn") != OK:
		return {}
	await process_frame
	await process_frame
	var world := current_scene as Node2D
	var positions: Array[Vector2i] = world.call("unit_cells")
	if positions.size() != 2:
		return {}
	world.set_process(false)
	var labels := named_labels(world, names)
	position_labels(world, labels)
	await process_frame
	var texts: Array[String] = []
	for item in labels:
		texts.append(item.text)
	if texts != names or not await capture(label):
		return {}
	var start := [world.call("tile_center", positions[0]), world.call("tile_center", positions[1])]
	# Click inside each overlapping name label; input must still reach the scout.
	for i in range(2):
		if not labels.is_empty() and not labels[i].get_global_rect().has_point(start[i]):
			return {}
		await send_mouse(start[i], MOUSE_BUTTON_LEFT, true)
		await send_mouse(start[i], MOUSE_BUTTON_LEFT, false)
		if world.get("_orders").get("selected") != [i]:
			return {}
	await send_mouse(start[0] - Vector2(9, 9), MOUSE_BUTTON_LEFT, true)
	await send_mouse(start[1] + Vector2(9, 9), MOUSE_BUTTON_LEFT, false)
	if world.call("selected_count") != 2:
		return {}
	var destination: Vector2 = world.call("tile_center", TARGET)
	await send_mouse(destination, MOUSE_BUTTON_RIGHT, true)
	await send_mouse(destination, MOUSE_BUTTON_RIGHT, false)
	var seen: Array[Dictionary] = []
	var steps: Array = []
	var slot: String = world.call("snapshot_path")
	for i in range(70):
		world.call("_process", 0.1)
		position_labels(world, labels)
		var current: Array[Vector2i] = world.call("unit_cells")
		steps.append(current)
		var visible: Dictionary = world.get("_visible")
		seen.append(visible.duplicate())
		if current.has(TARGET) and current.has(TARGET + Vector2i.DOWN):
			if checkpoint:
				var key := InputEventKey.new()
				key.keycode = KEY_F5
				key.pressed = true
				root.push_input(key, true)
				await process_frame
			return {"route": world.call("path_provider"), "fog": world.call("fog_enabled"),
				"positions": steps, "visible": seen, "slot": slot}
	return {}

func fail(message: String) -> void:
	printerr("MIRA_SCOUT_NAMES ", message)
	quit(1)

func run() -> void:
	var profile := OS.get_environment("APPDATA" if OS.get_name() == "Windows" else "XDG_DATA_HOME").replace("\\", "/").simplify_path()
	var userdata := ProjectSettings.globalize_path("user://").replace("\\", "/").simplify_path()
	if OS.get_name() == "Windows":
		profile = profile.to_lower()
		userdata = userdata.to_lower()
	if not profile.is_absolute_path() or not profile.get_file().begins_with("mira-slots-scout-") \
			or not userdata.begins_with(profile + "/"):
		fail("a disposable checkpoint profile is required")
		return
	var first := read_names(NAME_INPUTS[0])
	var second := read_names(NAME_INPUTS[1])
	if first.size() != 2 or second.size() != 2 or first == second \
			or not names_from({"scout_names": ["河风", "砾光"]}).size() == 2:
		fail("expected two distinct pairs of valid names")
		return
	for invalid in [
		{"scout_names": ["A", "B"], "script": "res://run.gd"}, {"scout_names": ["../a", "B"]},
		{"scout_names": ["A", 2]}, {"scout_names": ["A", "B", "C"]}, {"scout_names": ["A\nB", "C"]},
		{"scout_names": ["abcdefghijklmnopqrstuvwxyz", "B"]},
	]:
		if not names_from(invalid).is_empty():
			fail("accepted a non-name value")
			return
	var originals := {}
	for source in ["res://composition.json", "res://composition-alt.json"]:
		originals[source] = FileAccess.get_sha256(source)
	var default_run := await trace([], "default", true)
	if default_run.is_empty():
		fail("default scene controls or routes failed")
		return
	var slot: String = default_run["slot"]
	var checkpoint_hash := FileAccess.get_sha256(slot)
	if checkpoint_hash.is_empty():
		fail("default checkpoint was not saved")
		return
	var first_run := await trace(first, "a", false)
	var second_run := await trace(second, "b", false)
	if first_run != default_run or second_run != default_run \
			or checkpoint_hash != FileAccess.get_sha256(slot):
		fail("text editing changed click targets, movement, fog or a checkpoint")
		return
	for source in originals:
		if FileAccess.get_sha256(source) != originals[source]:
			fail("an original composition document was changed")
			return
	print("MIRA_SCOUT_NAMES labels_a=%s labels_b=%s equal_steps=%d route=%s fog=%s old_bytes=unchanged" %
		[JSON.stringify(first), JSON.stringify(second), default_run["positions"].size(),
		default_run["route"], str(default_run["fog"])])
	quit()

extends Node2D
## Composition root: catalog selects providers; this scene handles input and drawing.

const ORIGIN := Vector2(24, 64)
const CELL := 24
const CANAL_RELAY := preload("res://canal_relay.gd")
const SCOUT_NAMES := preload("res://scout_names.gd")
const AUTHORED_TERRAIN := preload("res://authored_draft_terrain.gd")
const SNAPSHOT_NAMESPACE := "user://mira-assembly/selection-v1-"

const MAX_SELECTION_BYTES := 16 * 1024
const SELECTION_CAPABILITIES := {
	"terrain": "terrain.cells", "orders": "units.orders", "routes": "routes.cardinal",
	"fog": "vision.tiles", "snapshot": "snapshot.unit_tiles",
}

var _snapshot_path := ""
var _sample := false
var _draft_preview := false
var _custom_selection := false
var _selection_path := ""
var _scout_names: Array[String] = []
var _scout_font: Font
var _manifest: Dictionary
var _catalog: Dictionary
var _terrain: RefCounted
var _orders: RefCounted
var _routes: RefCounted
var _fog: RefCounted
var _fog_resume_id := "simple_fog"
var _snapshot: RefCounted
var _route_id := ""
var _draw_terrain: Dictionary = {}
var _explored: Dictionary = {}
var _visible: Dictionary = {}
var _dragging := false
var _drag_shift := false
var _drag_start := Vector2.ZERO
var _drag_end := Vector2.ZERO
var _elapsed := 0.0
var _status := "Drag a box around both scouts, then right-click an open tile."
var _failure := ""
var _target := Vector2i(-1, -1)
var _route_preview := PackedVector2Array()
var _relay_active := false
var _relay_zones: Array[Rect2i] = [CANAL_RELAY.ZONE]
var _relay_chinese_font: Font
@onready var _queue_feedback: Label = $ScoutQueue

func _read_object(path: String) -> Dictionary:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return {}
	var parsed: Variant = JSON.parse_string(file.get_as_text())
	return parsed if parsed is Dictionary else {}

func _load_provider(id: String, capability: String) -> RefCounted:
	var entry: Dictionary = _catalog.get(id, {})
	if entry.get("capability") != capability or entry.get("contract") != 1:
		return null
	# Only locally shipped, catalogued scripts; never evaluate a downloaded manifest.
	var file: String = entry.get("script", "")
	if file.is_empty() or file.get_file() != file or not file.ends_with(".gd"):
		return null
	var resource := ResourceLoader.load("res://" + file) as Script
	return resource.new() as RefCounted if resource != null and resource.can_instantiate() else null

func _choose_manifest(arguments: PackedStringArray) -> bool:
	var index := arguments.find("--composition")
	var alternate := "--alternate" in arguments
	_draft_preview = "--draft-preview" in arguments
	if _draft_preview and (arguments.count("--draft-preview") != 1 or index == -1 or alternate or "--sample" in arguments):
		_failure = "Use --draft-preview once with --composition, not --sample or --alternate."
		return false
	if "--sample" in arguments:
		if index != -1 or alternate or arguments.count("--sample") != 1:
			_failure = "Use --sample once, without --composition or --alternate."
			return false
		_manifest = _read_object("res://composition.json")
		_manifest["terrain"] = "canal_crossings"
		_sample = true
		return true
	if index == -1:
		_manifest = _read_object("res://composition-alt.json" if alternate else "res://composition.json")
		return true
	if alternate or arguments.count("--composition") != 1 or index + 1 >= arguments.size():
		_failure = "Use --composition once with one JSON file; do not combine it with --alternate."
		return false
	var path := arguments[index + 1].replace("\\", "/")
	if not path.is_absolute_path() or path.begins_with("//") or "://" in path or path.get_extension().to_lower() != "json":
		_failure = "Composition must be an absolute local .json file path."
		return false
	var parent := DirAccess.open(path.get_base_dir())
	if parent == null or parent.is_link(path.get_file()) or not FileAccess.file_exists(path):
		_failure = "Composition file not found or not a regular local JSON file."
		return false
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null or file.get_length() > MAX_SELECTION_BYTES:
		_failure = "Cannot read composition, or its JSON exceeds 16 KiB."
		return false
	var source := file.get_buffer(mini(file.get_length(), MAX_SELECTION_BYTES + 1)).get_string_from_utf8()
	var decoded := JSON.new()
	if decoded.parse(source) != OK or not decoded.data is Dictionary:
		_failure = "Composition is not a valid JSON object."
		return false
	if _selection_field_count(source) != decoded.data.size():
		_failure = "Composition contains duplicate fields."
		return false
	_manifest = decoded.data
	_selection_path = path
	_custom_selection = true
	return true


# JSON.parse collapses equivalent keys. Count top-level separators only so
# malformed nested values still get their usual slot-specific diagnostics.
func _selection_field_count(source: String) -> int:
	var fields := 0
	var depth := 0
	var quoted := false
	var escaped := false
	for character in source:
		if escaped:
			escaped = false
		elif quoted and character == "\\":
			escaped = true
		elif character == '"':
			quoted = not quoted
		elif quoted:
			continue
		elif character == "{":
			depth += 1
		elif character == "}":
			depth -= 1
		elif depth == 1 and character == ":":
			fields += 1
	return fields


func _check_custom_selection() -> bool:
	var has_relay_site: bool = _manifest.get("schema") == 2
	for key in _manifest:
		if key != "schema" and not SELECTION_CAPABILITIES.has(key) and not (has_relay_site and key == "relay_site"):
			_failure = "Composition contains an unknown field."
			return false
	for slot in SELECTION_CAPABILITIES:
		if not _manifest.has(slot):
			_failure = "Composition is missing the '%s' selection." % slot
			return false
		var id: Variant = _manifest[slot]
		if id == null and slot == "fog":
			continue
		if not id is String or not _catalog.has(id):
			_failure = "Composition '%s' must select a shipped provider ID." % slot
			return false
		var entry: Dictionary = _catalog[id]
		if entry.get("capability") != SELECTION_CAPABILITIES[slot] or entry.get("contract") != 1:
			_failure = "Composition '%s' selects an incompatible provider." % slot
			return false
	if has_relay_site:
		var site: Variant = _manifest.get("relay_site")
		if (_manifest["terrain"] != "canal_crossings" or not site is String
				or (not CANAL_RELAY.SITES.has(site) and site != CANAL_RELAY.SPLIT_SITE)):
			_failure = "Schema-2 requires a fixed relay site on Canal Crossings."
			return false
	return true


func _ready() -> void:
	var arguments := OS.get_cmdline_user_args()
	# All early startup-validation exits share the same recoverable screen.
	call_deferred("_show_startup_failure")
	if "--smoke" in arguments:
		call_deferred("_export_smoke")
	if not _choose_manifest(arguments):
		return
	var catalog := _read_object("res://components.json")
	_catalog = catalog.get("providers", {})
	var version: Variant = _manifest.get("schema")
	if not (version is float or version is int) or (version != 1 and version != 2) or catalog.get("schema") != 1:
		_failure = "A schema-1 or schema-2 composition and schema-1 provider catalogue are required."
		return
	if (_custom_selection or version == 2) and not _check_custom_selection():
		return

	var board_option := "--authored-board"
	var board_index := arguments.find(board_option)
	if board_index == -1:
		_terrain = _load_provider(str(_manifest.get("terrain")), "terrain.cells")
	else:
		# Authored geometry isn't a component ID or part of any saved composition.
		if not _draft_preview or arguments.count(board_option) != 1 or board_index + 1 != arguments.size() - 1 \
				or version != 1 or _manifest.get("terrain") != "chunk_map":
			_failure = "Use one authored map only at the end of a regular draft preview."
			return
		var authored := AUTHORED_TERRAIN.new()
		if not authored.configure(arguments[board_index + 1]):
			_failure = "Invalid authored map: expected 24 x 32 cells and exactly one A and B."
			return
		_terrain = authored
	_orders = _load_provider(str(_manifest.get("orders")), "units.orders")
	_route_id = str(_manifest.get("routes"))
	_routes = _load_provider(_route_id, "routes.cardinal")
	_snapshot = _load_provider(str(_manifest.get("snapshot")), "snapshot.unit_tiles")
	var fog_id: Variant = _manifest.get("fog")
	if fog_id != null:
		_fog_resume_id = str(fog_id)
		_fog = _load_provider(_fog_resume_id, "vision.tiles")
	if _terrain == null or _orders == null or _routes == null or _snapshot == null or (fog_id != null and _fog == null):
		_failure = "A selected component is missing or incompatible. Check composition.json."
		return
	# Hash only the validated startup selections, not the JSON location or runtime toggles.
	var selections: Array = [int(_manifest["schema"])]
	for slot in ["terrain", "orders", "routes", "fog", "snapshot"]:
		selections.append(_manifest[slot])
	if version == 2:
		selections.append(_manifest["relay_site"])
		var site: String = _manifest["relay_site"]
		if site == CANAL_RELAY.SPLIT_SITE:
			_relay_zones.append(CANAL_RELAY.SITES["lower_relay"])
		else:
			_relay_zones[0] = CANAL_RELAY.SITES[site]
	# The snapshot provider limits stems to 48 characters. Schema-1 inputs are unchanged.
	if not _checkpoints_disabled():
		_snapshot_path = SNAPSHOT_NAMESPACE + JSON.stringify(selections).sha256_text().left(32) + ".json"
	_orders.call("reset", _terrain.get("spawns"))
	if _sample:
		# Keep the live queue above the relay task instead of drawing over it.
		_queue_feedback.position.y = 355
	_update_queue_feedback()
	_relay_active = _manifest["terrain"] == "canal_crossings"
	if _relay_active:
		_relay_chinese_font = CANAL_RELAY.simplified_chinese_font(TranslationServer.get_locale(), _relay_zones.size() > 1, _sample)
	# Assemble terrain from identified chunks; providers own blocked cells.
	var bounds: Vector2i = _terrain.get("bounds")
	var last_chunk: Vector2i = _terrain.call("chunk_of", bounds - Vector2i.ONE)
	for y in range(last_chunk.y + 1):
		for x in range(last_chunk.x + 1):
			var chunk: Dictionary = _terrain.call("build_chunk", Vector2i(x, y))
			_draw_terrain.merge(chunk)
	_update_vision()
	_load_scout_names()
	queue_redraw()

func _show_startup_failure() -> void:
	if _failure.is_empty():
		return
	var panel := PanelContainer.new()
	panel.name = "StartupFailure"
	panel.position = Vector2(24, 76)
	panel.size = Vector2(912, 0)
	var margin := MarginContainer.new()
	for side in ["left", "top", "right", "bottom"]:
		margin.add_theme_constant_override("margin_" + side, 16)
	var rows := VBoxContainer.new()
	rows.add_theme_constant_override("separation", 12)
	panel.add_child(margin)
	margin.add_child(rows)
	add_child(panel)
	var title := "This work did not open"
	var recovery := "Close this window (Esc), then reopen the work in Creator. Try the bundled sample if you need a known working example."
	var safety := "No fallback map was opened and no progress was loaded or changed."
	var display_font: Font
	if CANAL_RELAY.wants_simplified_chinese(TranslationServer.get_locale()):
		var chinese: Array[String] = [
			"未能打开这个作品",
			"按 Esc 或关闭窗口，回到创作器重新打开作品。想先确认播放器正常，可试自带示例。",
			"未打开替代地图，也未读取或更改进度。",
		]
		display_font = SCOUT_NAMES.font_for(chinese)
		if display_font != null:
			title = chinese[0]
			recovery = chinese[1]
			safety = chinese[2]
	_add_failure_line(rows, "Title", title, 24, display_font)
	# Keep the exact validator diagnostic, not a guessed localized explanation.
	_add_failure_line(rows, "Reason", _failure, 18)
	_add_failure_line(rows, "Recovery", recovery, 18, display_font)
	_add_failure_line(rows, "Safety", safety, 16, display_font)

func _add_failure_line(rows: VBoxContainer, label_name: String, text: String, font_size: int, font: Font = null) -> void:
	var label := Label.new()
	label.name = label_name
	label.text = text
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.add_theme_font_size_override("font_size", font_size)
	if font != null:
		label.add_theme_font_override("font", font)
	rows.add_child(label)

func _load_scout_names() -> void:
	var appearance := SCOUT_NAMES.from_selection(_selection_path)
	if appearance.invalid:
		_status = "Invalid scout names attachment; playing without names."
		return
	_scout_names = appearance.names
	if not _scout_names.is_empty():
		_scout_font = SCOUT_NAMES.font_for(_scout_names)
		if _scout_font == null:
			_status = "No local font covers the scout names; playing without names."

func _export_smoke() -> void:
	var alternate := "--alternate" in OS.get_cmdline_user_args()
	var expected := "external" if alternate else "grid_astar"
	var expect_fog := not alternate
	if _custom_selection and _failure.is_empty():
		expected = str(_manifest["routes"])
		expect_fog = _manifest["fog"] != null
	if not _failure.is_empty() or _route_id != expected or fog_enabled() != expect_fog or unit_cells().size() != 2:
		printerr("MIRA_ASSEMBLY_SMOKE scene/provider setup failed: ", _failure)
		get_tree().quit(1)
		return

	var authored_index := OS.get_cmdline_user_args().find("--authored-board")
	if authored_index != -1:
		var cells := unit_cells()
		var reconstructed := ""
		for y in range(24):
			for x in range(32):
				var cell := Vector2i(x, y)
				if cell == cells[0]:
					reconstructed += "A"
				elif cell == cells[1]:
					reconstructed += "B"
				else:
					reconstructed += "." if is_walkable(cell) else "#"
		_save()
		var save_disabled := _status == "Draft preview does not save checkpoints."
		_load()
		if reconstructed != OS.get_cmdline_user_args()[authored_index + 1] or not save_disabled \
				or _status != "Draft preview does not load checkpoints." or unit_cells() != cells \
				or not _snapshot_path.is_empty() or _relay_active:
			printerr("MIRA_ASSEMBLY_AUTHORED_DRAFT geometry or checkpoint policy mismatch")
			get_tree().quit(1)
			return
		print("MIRA_ASSEMBLY_AUTHORED_DRAFT geometry=exact route=%s fog=%s save=disabled load=disabled" %
			[_route_id, str(fog_enabled())])
		get_tree().quit()
		return
	var end := Vector2i(22, 11)
	var route: Array = _route(unit_cells()[0], end)
	if route.is_empty() or route.back() != end:
		printerr("MIRA_ASSEMBLY_SMOKE route failed")
		get_tree().quit(1)
		return
	var prior: Vector2i = unit_cells()[0]
	for cell: Vector2i in route:
		var gap := (cell - prior).abs()
		if gap.x + gap.y != 1 or not is_walkable(cell):
			printerr("MIRA_ASSEMBLY_SMOKE route crosses an invalid cell")
			get_tree().quit(1)
			return
		prior = cell
	print("MIRA_ASSEMBLY_SMOKE provider=%s fog=%s route=%d" % [_route_id, str(fog_enabled()), route.size()])
	if _manifest["schema"] == 2:
		if _relay_zones.size() > 1:
			print("MIRA_ASSEMBLY_RELAY_SITE id=%s centers=%s,%s" % [_manifest["relay_site"],
				str(relay_center()), str(_relay_zones[1].get_center())])
		else:
			print("MIRA_ASSEMBLY_RELAY_SITE id=%s center=%s" % [_manifest["relay_site"], str(relay_center())])
	if _sample:
		_save()
		var save_blocked := _status == "This sample does not save checkpoints."
		_load()
		if not save_blocked or _status != "This sample does not load checkpoints." or not _snapshot_path.is_empty() \
				or _manifest.get("terrain") != "canal_crossings" or relay_feedback() != "At relay: 0/2":
			printerr("MIRA_ASSEMBLY_SAMPLE did not open the fixed, non-saving relay")
			get_tree().quit(1)
			return
		print("MIRA_ASSEMBLY_SAMPLE terrain=canal_crossings save=disabled")
	if not _scout_names.is_empty():
		print("MIRA_ASSEMBLY_SCOUT_NAMES count=%d visible=%s" % [_scout_names.size(), str(_scout_font != null)])
	get_tree().quit(0)


func unit_cells() -> Array[Vector2i]:
	if _orders == null:
		return []
	var result: Array[Vector2i] = _orders.get("cells")
	return result.duplicate()

func snapshot_path() -> String:
	return _snapshot_path

func selected_count() -> int:
	var selected: Array = _orders.get("selected") if _orders != null else []
	return selected.size()

func path_provider() -> String:
	return _route_id

func fog_enabled() -> bool:
	return _fog != null

func _field_contains(cell: Vector2i) -> bool:
	return _terrain != null and Rect2i(Vector2i.ZERO, _terrain.get("bounds")).has_point(cell)

func is_walkable(cell: Vector2i) -> bool:
	if not _field_contains(cell):
		return false
	var blocked: Dictionary = _terrain.get("blocked")
	return not blocked.has(cell)

func _is_relay_destination(cell: Vector2i, zone: Rect2i) -> bool:
	return zone.has_point(cell) and is_walkable(cell)


func tile_center(cell: Vector2i) -> Vector2:
	return ORIGIN + (Vector2(cell) + Vector2(0.5, 0.5)) * CELL

func _cell(pixel: Vector2) -> Vector2i:
	return Vector2i(((pixel - ORIGIN) / CELL).floor())

func _route(from: Vector2i, to: Vector2i) -> Array:
	return _routes.call("find_route", from, to, _terrain.get("bounds"), _terrain.get("blocked"))

func _update_vision() -> void:
	if _fog == null:
		_visible.clear()
		return
	var terrain_blocked: Dictionary = _terrain.get("blocked")
	var blocked := terrain_blocked.duplicate()
	blocked.make_read_only()
	_visible = _fog.call("visible_tiles", unit_cells(), _terrain.get("bounds"), blocked)
	_explored.merge(_visible)

func _update_queue_feedback() -> void:
	if not _orders.has_method("pending_step_counts"):
		return
	var steps: PackedInt32Array = _orders.call("pending_step_counts", _explored, _fog == null)
	var lines := PackedStringArray(["Remaining moves"])
	for i in range(steps.size()):
		var amount := steps[i]
		var label := "scouting"
		if amount == 0:
			label = "idle"
		elif amount > 0:
			label = "%d step%s" % [amount, "" if amount == 1 else "s"]
		lines.append("Scout %d: %s" % [i + 1, label])
	var output := "\n".join(lines)
	if _queue_feedback.text != output:
		_queue_feedback.text = output
	_queue_feedback.show()

func _process(delta: float) -> void:
	if _orders == null or not _failure.is_empty():
		return
	_elapsed += delta
	if _elapsed >= 0.095:
		_elapsed = 0.0
		if _orders.call("step"):
			_route_preview.clear()
			_update_vision()
			_update_queue_feedback()
			queue_redraw()

func _unhandled_input(event: InputEvent) -> void:
	if not _failure.is_empty():
		if event is InputEventKey and event.pressed and not event.echo and event.keycode == KEY_ESCAPE:
			get_viewport().set_input_as_handled()
			get_tree().quit()
		return
	if _orders == null:
		return
	if event is InputEventMouseMotion and _dragging:
		_drag_end = event.position
		queue_redraw()
	elif event is InputEventMouseButton:
		var pos: Vector2 = event.position
		if event.button_index == MOUSE_BUTTON_LEFT:
			if event.pressed:
				# The title, status and controls panel are not part of the map.
				if not _field_contains(_cell(pos)):
					return
				_route_preview.clear()
				_drag_start = pos
				_drag_end = pos
				_drag_shift = event.shift_pressed
				_dragging = true
			elif _dragging:
				_dragging = false
				_drag_end = pos
				_orders.call("select_pixels", Rect2(_drag_start, _drag_end - _drag_start).abs(), _cell(pos),
					Callable(self, "tile_center"), _drag_shift)
			queue_redraw()
		elif event.button_index == MOUSE_BUTTON_RIGHT and event.pressed:
			var goal := _cell(pos)
			if event.ctrl_pressed:
				if not event.shift_pressed and not event.alt_pressed and not event.meta_pressed:
					_preview_direct_route(goal)
					queue_redraw()
				get_viewport().set_input_as_handled()
				return
			if not _field_contains(goal):
				return
			_route_preview.clear()
			var known_goal := _target_tile_known(goal)
			if not known_goal and selected_count() == 0:
				_status = "Select a scout to try moving into unexplored terrain."
				queue_redraw()
				return
			if not is_walkable(goal):
				_status = "That tile is blocked."
			elif selected_count() == 0:
				_status = "Select a scout or drag around the squad first."
			else:
				# A squad order anywhere in the marked relay should place both scouts inside it.
				# All other orders keep the ordinary walkable formation candidates.
				var destination := Callable(self, "is_walkable")
				if _relay_active:
					for zone in _relay_zones:
						if zone.has_point(goal):
							destination = Callable(self, "_is_relay_destination").bind(zone)
							break
				var queued: bool = event.shift_pressed
				var routed: int = _orders.call("order", goal, Callable(self, "_route"), destination, queued)
				if routed > 0:
					_update_queue_feedback()
				_target = goal
				if queued:
					_status = "%d scout(s) queued to %s" % [routed, str(goal)] if routed else "Move not queued; previous orders kept."
				else:
					_status = "%d scout(s) sent to %s" % [routed, str(goal)] if routed else "No route to the destination."
			if not known_goal:
				# Keep normal blind orders and old queues. Do not report hidden terrain or order acceptance.
				_target = goal
				_status = "Unexplored destination. Movement not confirmed."
			queue_redraw()
	elif event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_TAB:
				if not _dragging and not event.ctrl_pressed and not event.alt_pressed and not event.meta_pressed:
					var scout: int = _orders.call("cycle_owned_scout", event.shift_pressed)
					if scout >= 0:
						_route_preview.clear()
						_status = "Scout %d selected. Current orders unchanged." % (scout + 1)
						get_viewport().set_input_as_handled()
			KEY_S:
				if not _dragging and not event.shift_pressed and not event.ctrl_pressed \
						and not event.alt_pressed and not event.meta_pressed:
					var stopped: int = _orders.call("stop_selected")
					if stopped > 0:
						_update_queue_feedback()
						_route_preview.clear()
						_target = Vector2i(-1, -1)
						_status = "%d scout(s) stopped. Other orders unchanged." % stopped
					else:
						_status = "No selected scout has orders to stop."
					get_viewport().set_input_as_handled()
			KEY_ESCAPE:
				if _dragging:
					_dragging = false
					_status = "Selection canceled. Previous selection kept."
					get_viewport().set_input_as_handled()
				elif not _route_preview.is_empty():
					_route_preview.clear()
					_status = "Route preview cleared. Current orders unchanged."
					get_viewport().set_input_as_handled()
			KEY_F:
				_route_preview.clear()
				if _fog != null:
					_fog = null
					_status = "Fog removed. Terrain, route and save providers stay active."
				else:
					_fog = _load_provider(_fog_resume_id, "vision.tiles")
					_status = "Fog provider attached." if _fog != null else "Fog provider not available."
				_update_vision()
				_update_queue_feedback()
			KEY_P:
				_route_preview.clear()
				var next := "external" if _route_id != "external" else "grid_astar"
				var provider := _load_provider(next, "routes.cardinal")
				if provider != null:
					_routes = provider
					_route_id = next
					_status = "Route provider switched for the next order."
				else:
					_status = "Alternate provider not available; current provider retained."
			KEY_F5: _save()
			KEY_F9: _load()
		queue_redraw()

func _target_tile_known(tile: Vector2i) -> bool:
	return _fog == null or _explored.has(tile)

func _target_marker_visible() -> bool:
	return _target_tile_known(_target) and is_walkable(_target)

func _preview_direct_route(goal: Vector2i) -> void:
	_route_preview.clear()
	# Never query terrain or the route provider through an active fog layer.
	if _fog != null:
		_status = "Route preview is available only without fog."
		return
	var selected: Array = _orders.get("selected")
	if _dragging or selected.size() != 1:
		_status = "Select one scout to preview a route."
		return
	var cells := unit_cells()
	if not is_walkable(goal) or cells.has(goal):
		_status = "Choose an empty, walkable tile for a route preview."
		return
	var start: Vector2i = cells[selected[0]]
	var steps := _route(start, goal)
	if steps.is_empty():
		_status = "No direct route to preview. Current orders unchanged."
		return
	_route_preview.append(tile_center(start))
	for step: Vector2i in steps:
		_route_preview.append(tile_center(step))
	_status = "Route preview only. Right-click to order."

func _checkpoints_disabled() -> bool:
	return _sample or _draft_preview


func _save() -> void:
	if _checkpoints_disabled():
		_status = "Draft preview does not save checkpoints." if _draft_preview else "This sample does not save checkpoints."
		return
	var cells := unit_cells()
	if cells.size() != 2 or cells[0] == cells[1]:
		_status = "Wait for the scouts to clear the same tile, then save."
		return
	var code: int = _snapshot.call("write_snapshot", _snapshot_path, cells)
	_status = "Checkpoint saved in the demo profile." if code == OK else "Checkpoint could not be saved."

func _load() -> void:
	if _checkpoints_disabled():
		_status = "Draft preview does not load checkpoints." if _draft_preview else "This sample does not load checkpoints."
		return
	var packet: Dictionary = _snapshot.call("read_snapshot", _snapshot_path)
	if not packet.get("ok", false):
		_status = "No valid checkpoint. Existing world left unchanged."
		return
	var cells: Array[Vector2i] = packet["positions"]
	if cells.size() != 2 or cells[0] == cells[1] or not is_walkable(cells[0]) or not is_walkable(cells[1]):
		_status = "Checkpoint incompatible with this terrain. Existing world retained."
		return
	_orders.call("reset", cells)
	_update_queue_feedback()
	_route_preview.clear()
	_target = Vector2i(-1, -1)
	_update_vision()
	_status = ("Previous checkpoint restored. Current file was not changed."
		if packet.get("recovered", false) else "Checkpoint restored.")

func relay_center() -> Vector2i:
	return _relay_zones[0].get_center()


func relay_feedback() -> String:
	if not _relay_active:
		return ""
	return CANAL_RELAY.feedback(_relay_count(unit_cells()), _relay_zones.size() > 1)


func _relay_count(cells: Array[Vector2i]) -> int:
	if _relay_zones.size() > 1:
		return CANAL_RELAY.occupied_stations(cells, _relay_zones)
	return CANAL_RELAY.occupied_tiles(cells, _relay_zones[0])


func _draw_relay(font: Font, cells: Array[Vector2i]) -> void:
	var split := _relay_zones.size() > 1
	var count := _relay_count(cells)
	var complete := count >= CANAL_RELAY.SCOUTS_REQUIRED
	var color := Color("#acecc2") if complete else Color("#ffcf69")
	for zone in _relay_zones:
		var marker_color := Color("#acecc2") if split and CANAL_RELAY.occupied_tiles(cells, zone) > 0 else color
		var outline := Rect2(ORIGIN + Vector2(zone.position) * CELL, Vector2(zone.size) * CELL)
		# Fixed visible map markers, not sources of fog-of-war vision.
		draw_rect(outline, marker_color, false, 2.0)
		draw_arc(tile_center(zone.get_center()), 10.0, 0.0, TAU, 24, marker_color, 2.0, true)
	var panel_font := _relay_chinese_font if _relay_chinese_font != null else font
	for line in CANAL_RELAY.panel_lines(count, _relay_chinese_font != null, split, _sample):
		draw_string(panel_font, Vector2(CANAL_RELAY.PANEL.position.x, float(line["y"])),
			str(line["text"]), HORIZONTAL_ALIGNMENT_LEFT, -1, int(line["size"]),
			color if line["accent"] else Color.WHITE)


func _draw() -> void:
	var font := ThemeDB.fallback_font
	draw_string(font, Vector2(24, 33), "MIRA / ASSEMBLY FIELD", HORIZONTAL_ALIGNMENT_LEFT, -1, 25, Color("#e8f7fa"))
	draw_string(font, Vector2(470, 32), "Independent component composition", HORIZONTAL_ALIGNMENT_LEFT, -1, 16, Color("#79abb5"))
	if not _failure.is_empty():
		return
	if _terrain == null or _orders == null:
		return
	for cell: Vector2i in _draw_terrain:
		var point := ORIGIN + Vector2(cell) * CELL
		var tile := Rect2(point, Vector2(CELL - 1, CELL - 1))
		var wall: bool = _draw_terrain[cell]
		var tint := Color("#8b6954") if wall else (Color("#3b6464") if ((cell.x + cell.y) % 2) == 0 else Color("#396061"))
		if _fog != null and not _visible.has(cell):
			tint = tint.darkened(0.49) if _explored.has(cell) else Color("#18272d")
		draw_rect(tile, tint)
		if cell.x % 8 == 0:
			draw_line(point, point + Vector2(0,CELL), Color("#58767b"), 1.0)
		if cell.y % 8 == 0:
			draw_line(point, point + Vector2(CELL,0), Color("#58767b"), 1.0)
	if _route_preview.size() > 1:
		draw_polyline(_route_preview, Color("#bcecf2"), 2.0, true)
	var cells := unit_cells()
	if _relay_active:
		_draw_relay(font, cells)
	var selection: Array = _orders.get("selected")
	for i in range(cells.size()):
		var center := tile_center(cells[i])
		var tint := Color("#ffd38c") if i == 0 else Color("#a5e9f2")
		draw_circle(center, 8, tint)
		if selection.has(i):
			draw_arc(center, 11.0, 0.0, TAU, 24, Color.WHITE, 1.7, true)
		if _scout_font != null and i < _scout_names.size():
			var text := _scout_names[i]
			var width := _scout_font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, 14).x
			var bounds: Vector2i = _terrain.get("bounds")
			var x := clampf(center.x - width * 0.5, ORIGIN.x + 2, ORIGIN.x + bounds.x * CELL - width - 2)
			var at := Vector2(x, center.y - 12)
			draw_rect(Rect2(at + Vector2(-2, -13), Vector2(width + 4, 17)), Color(0.03, 0.09, 0.11, 0.9))
			draw_string(_scout_font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, 14)
	if _target_marker_visible():
		draw_arc(tile_center(_target), 8.0, 0.0, TAU, 24, Color("#fff1af"), 1.4, true)
	if _dragging:
		var drag := Rect2(_drag_start, _drag_end - _drag_start).abs()
		draw_rect(drag, Color(0.6, 0.95, 1.0, 0.14))
		draw_rect(drag, Color("#b1eff4"), false, 1.3)
	var x := 810.0
	draw_string(font, Vector2(x, 96), "FIRST TRY" if _sample else "COMPONENTS", HORIZONTAL_ALIGNMENT_LEFT, -1, 16, Color("#aed8de"))
	var rows := _sidebar_rows()
	var step := 20 if _sample else 24
	for i in range(rows.size()):
		draw_string(font, Vector2(x, 125 + step * i), rows[i], HORIZONTAL_ALIGNMENT_LEFT, -1, 14, Color("#d3e7eb"))
	draw_string(font, Vector2(24, 650), _status, HORIZONTAL_ALIGNMENT_LEFT, -1, 15, Color("#fbd5a0"))

func _sidebar_rows() -> Array[String]:
	if _sample:
		return ["CONTROLS", "Drag: select", "Right click: move", "Esc: cancel drag",
			"Tab: cycle scouts", "S: stop selected", "Sample: no saves", "Selected: %d" % selected_count()]
	return ["Chunk map: 8 x 8", "Unit orders: active", "Route: " + _route_id,
		"Fog: " + ("enabled" if fog_enabled() else "not loaded"), "Snapshot: JSON", "Tab: cycle scouts",
		"CONTROLS", "Drag: select", "Esc: cancel drag", "Right click: move", "S: stop selected",
		"F: toggle fog", "P: swap routes", ("Draft: no saves" if _draft_preview else "F5: save / F9: load"),
		"Shift: edit selection", "Selected: %d" % selected_count()]

extends SceneTree
## Reach the actual visible goal using the same mouse input as the game.
const RELAY := preload("res://canal_relay.gd")
const FIRST_GATE := Vector2i(10, 5)
const SECOND_GATE := Vector2i(20, 17)

func _initialize() -> void:
	run.call_deferred()

func fail(message: String) -> void:
	printerr("MIRA_CANAL_RELAY ", message)
	quit(1)

func click_at(pos: Vector2, button: MouseButton) -> void:
	for state in [true, false]:
		var event := InputEventMouseButton.new()
		event.position = pos
		event.global_position = pos
		event.button_index = button
		event.pressed = state
		root.push_input(event, true)
		await process_frame

func move_to(demo: Node2D, scout: int, target: Vector2i) -> Array[Vector2i]:
	var cells: Array[Vector2i] = demo.call("unit_cells")
	await click_at(demo.call("tile_center", cells[scout]), MOUSE_BUTTON_LEFT)
	await click_at(demo.call("tile_center", target), MOUSE_BUTTON_RIGHT)
	var visits: Array[Vector2i] = []
	for step in range(70):
		demo.call("_process", 0.1)
		var current: Array[Vector2i] = demo.call("unit_cells")
		visits.append(current[scout])
		if current[scout] == target:
			return visits
	return []

func panel_fits(font: Font, chinese: bool) -> bool:
	for count in range(3):
		var last_bottom: float = RELAY.PANEL.position.y
		for line in RELAY.panel_lines(count, chinese):
			var size := int(line["size"])
			var baseline := float(line["y"])
			var width := font.get_string_size(str(line["text"]), HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
			var bottom := baseline + font.get_descent(size)
			if width > RELAY.PANEL.size.x or baseline - font.get_ascent(size) < last_bottom \
					or bottom > RELAY.PANEL.end.y:
				return false
			last_bottom = bottom
	return true

func verify_objective_panel() -> bool:
	var chinese := RELAY.panel_lines(2, true)
	var english := RELAY.panel_lines(0, false)
	var font: Font = RELAY.simplified_chinese_font("zh-CN")
	var flags := RELAY.wants_simplified_chinese("zh_Hans_CN") and not RELAY.wants_simplified_chinese("zh_Hant_TW") \
		and RELAY.simplified_chinese_font("en-US") == null
	var text_ok: bool = chinese[0]["text"] == "水道中继" and chinese[3]["text"] == "中继完成" \
		and chinese[4]["text"] == "2/2" and english[0]["text"] == "CANAL RELAY" and english[4]["text"] == "0/2"
	# 640×440 keeps the 960×660 aspect. The progress stays at least 16px in that viewport.
	var geometry_ok := RELAY.PANEL.position.x >= 24 + 32 * 24 and RELAY.PANEL.end.x <= 960 \
		and float(RELAY.PROGRESS_SIZE) * 640.0 / 960.0 >= 16.0 \
		and panel_fits(ThemeDB.fallback_font, false)
	if font != null:
		geometry_ok = geometry_ok and panel_fits(font, true)
	print("MIRA_CANAL_PANEL cjk=%s layout=%s" % ["host-font" if font != null else "English fallback", geometry_ok])
	return flags and text_ok and geometry_ok

func run() -> void:
	if not verify_objective_panel():
		fail("objective language, text or narrow panel did not fit")
		return
	if change_scene_to_file("res://main.tscn") != OK:
		fail("scene could not be opened")
		return
	await process_frame
	await process_frame
	var demo := current_scene as Node2D
	if demo == null or demo.call("unit_cells").size() != 2:
		fail("two scouts did not spawn")
		return
	demo.set_process(false)
	if not "--composition" in OS.get_cmdline_user_args():
		if demo.call("relay_feedback") != "":
			fail("default world unexpectedly has the training objective")
			return
		print("MIRA_CANAL_RELAY default_goal=absent")
		quit()
		return
	var chosen: String = demo.get("_manifest").get("relay_site", "east_relay")
	var center: Vector2i = demo.call("relay_center")
	if center != (Vector2i(25, 19) if chosen == "lower_relay" else Vector2i(25, 11)):
		fail("relay did not use the selected fixed site")
		return
	if demo.call("relay_feedback") != "At relay: 0/2":
		fail("relay did not start incomplete")
		return
	if RELAY.occupied_tiles([center, center], Rect2i(center - Vector2i.ONE, Vector2i(3, 3))) != 1:
		fail("two scouts on one tile must not satisfy the relay")
		return
	var first := await move_to(demo, 0, center)
	if not first.has(FIRST_GATE) or not first.has(SECOND_GATE) \
			or demo.call("relay_feedback") != "At relay: 1/2":
		fail("one scout did not cross both gates or reached an invalid goal state")
		return
	var second := await move_to(demo, 1, center + Vector2i.DOWN)
	if not second.has(FIRST_GATE) or not second.has(SECOND_GATE) \
			or demo.call("relay_feedback") != "Relay complete: 2/2":
		fail("both scouts did not complete the relay")
		return
	var departure := await move_to(demo, 1, center + Vector2i(-2, 0))
	if departure.is_empty() or demo.call("relay_feedback") != "At relay: 1/2":
		fail("relay did not update after a scout left")
		return
	var fog_id: String = demo.get("_manifest").get("fog")
	print("MIRA_CANAL_RELAY route=%s fog=%s site=%s progress=0/2,1/2,2/2,1/2" %
		[demo.call("path_provider"), fog_id, chosen])
	quit()

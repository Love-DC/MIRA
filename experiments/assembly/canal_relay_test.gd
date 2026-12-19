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

func drag_select(demo: Node2D) -> void:
	var cells: Array[Vector2i] = demo.call("unit_cells")
	var p0: Vector2 = demo.call("tile_center", cells[0])
	var p1: Vector2 = demo.call("tile_center", cells[1])
	for pressed: bool in [true, false]:
		var event := InputEventMouseButton.new()
		event.position = p0.min(p1) - Vector2(10, 10) if pressed else p0.max(p1) + Vector2(10, 10)
		event.global_position = event.position
		event.button_index = MOUSE_BUTTON_LEFT
		event.pressed = pressed
		root.push_input(event, true)
		await process_frame


func group_move(demo: Node2D, target: Vector2i) -> Array[Array]:
	await click_at(demo.call("tile_center", target), MOUSE_BUTTON_RIGHT)
	var visits: Array[Array] = [[], []]
	for _step in range(70):
		demo.call("_process", 0.1)
		var current: Array[Vector2i] = demo.call("unit_cells")
		visits[0].append(current[0])
		visits[1].append(current[1])
	return visits


func panel_fits(font: Font, chinese: bool, split := false, sample := false) -> bool:
	for count in range(3):
		var last_bottom: float = RELAY.PANEL.position.y
		for line in RELAY.panel_lines(count, chinese, split, sample):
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
	var split_chinese := RELAY.panel_lines(0, true, true)
	var split_english := RELAY.panel_lines(2, false, true)
	var split_steps_fit: bool = split_chinese[1]["text"] == "单击选一人" and split_chinese[2]["text"] == "右键点金色区" \
		and split_chinese[3]["text"] == "每站各留一人。" and split_english[1]["text"] == "Click one scout." \
		and split_english[2]["text"] == "Right-click a relay." and split_english[3]["text"] == "One at each relay." \
		and split_english[5]["text"] == "2/2"
	var flags := RELAY.wants_simplified_chinese("zh_Hans_CN") and not RELAY.wants_simplified_chinese("zh_Hant_TW") \
		and RELAY.simplified_chinese_font("en-US") == null
	var text_ok: bool = chinese[0]["text"] == "水道中继" and chinese[3]["text"] == "中继完成" \
		and chinese[4]["text"] == "2/2" and english[0]["text"] == "CANAL RELAY" and english[4]["text"] == "0/2"
	# 640×440 keeps the 960×660 aspect. The progress stays at least 16px in that viewport.
	var geometry_ok := RELAY.PANEL.position.x >= 24 + 32 * 24 and RELAY.PANEL.end.x <= 960 \
		and float(RELAY.PROGRESS_SIZE) * 640.0 / 960.0 >= 16.0 \
		and panel_fits(ThemeDB.fallback_font, false) and panel_fits(ThemeDB.fallback_font, false, true)
	if font != null:
		geometry_ok = geometry_ok and panel_fits(font, true)
	var split_font: Font = RELAY.simplified_chinese_font("zh-CN", true)
	if split_font != null:
		geometry_ok = geometry_ok and panel_fits(split_font, true, true)
	print("MIRA_CANAL_PANEL cjk=%s layout=%s" % ["host-font" if font != null else "English fallback", geometry_ok])
	return flags and text_ok and geometry_ok and split_steps_fit

func press_key(code: Key) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.pressed = true
	root.push_input(event, true)
	await process_frame


func verify_split(demo: Node2D) -> bool:
	var east: Vector2i = RELAY.SITES["east_relay"].get_center()
	var lower: Vector2i = RELAY.SITES["lower_relay"].get_center()
	if demo.call("relay_feedback") != "Staffed relays: 0/2":
		return false
	await drag_select(demo)
	await group_move(demo, east + Vector2i.ONE)
	var cells: Array[Vector2i] = demo.call("unit_cells")
	if demo.call("relay_feedback") != "Staffed relays: 1/2" or RELAY.occupied_tiles(cells, RELAY.ZONE) != 2:
		return false
	if (await move_to(demo, 1, lower)).is_empty() or demo.call("relay_feedback") != "Relay complete: 2/2":
		return false
	var finished: Array[Vector2i] = demo.call("unit_cells")
	# Exercise real F5/F9 while never selecting an actual player's slot.
	var isolated := "user://mira-assembly/split-test-%d-%d.json" % [OS.get_process_id(), Time.get_ticks_usec()]
	if FileAccess.file_exists(isolated) or DirAccess.dir_exists_absolute(isolated):
		return false
	demo.set("_snapshot_path", isolated)
	await press_key(KEY_F5)
	var written := FileAccess.file_exists(isolated)
	var moved := not (await move_to(demo, 1, lower + Vector2i(3, 0))).is_empty()
	var outside: bool = demo.call("relay_feedback") == "Staffed relays: 1/2"
	await press_key(KEY_F9)
	var restored: bool = demo.call("unit_cells") == finished and demo.call("relay_feedback") == "Relay complete: 2/2"
	if written:
		DirAccess.remove_absolute(isolated)
	return written and moved and outside and restored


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
	if "--sample" in OS.get_cmdline_user_args():
		var queue := demo.get_node("ScoutQueue") as Label
		var rows: Array[String] = demo.call("_sidebar_rows")
		var sample_font: Font = RELAY.simplified_chinese_font("zh_CN", false, true)
		var english := RELAY.panel_lines(0, false, false, true)
		var chinese := RELAY.panel_lines(0, true, false, true)
		if DisplayServer.get_name() != "Windows" or root.mode != Window.MODE_WINDOWED:
			fail("first-try witness requires a native Windows window")
			return
		if (125 + 20 * (rows.size() - 1) + 14 >= queue.position.y
				or queue.get_rect().end.y >= RELAY.PANEL.position.y
				or not queue.is_visible_in_tree() or not panel_fits(ThemeDB.fallback_font, false, false, true)
				or (sample_font != null and not panel_fits(sample_font, true, false, true))
				or english[1]["text"] != "Drag around both." or english[2]["text"] != "Right-click gold."
				or chinese[1]["text"] != "框选两名侦察员" or chinese[2]["text"] != "右键点金色区"):
			fail("first-try instructions or remaining-moves region overlap")
			return
		var site: Vector2i = demo.call("relay_center")
		await drag_select(demo)
		if demo.call("selected_count") != 2:
			fail("first-try drag did not select both scouts")
			return
		await group_move(demo, site)
		if demo.call("relay_feedback") != "Relay complete: 2/2":
			fail("first-try group order did not complete the visible objective")
			return
		print("MIRA_FIRST_TRY windows=1 regions_disjoint=1 selected=2 relay=2/2")
		quit()
		return
	if not "--composition" in OS.get_cmdline_user_args():
		var ordinary_queue := demo.get_node("ScoutQueue") as Label
		var ordinary_rows: Array[String] = demo.call("_sidebar_rows")
		if demo.call("relay_feedback") != "" or ordinary_queue.position.y != 510.0 \\
				or ordinary_rows.size() != 16 or ordinary_rows[0] != "Chunk map: 8 x 8":
			fail("default world unexpectedly has the training objective")
			return
		print("MIRA_CANAL_RELAY default_goal=absent")
		quit()
		return
	var chosen: String = demo.get("_manifest").get("relay_site", "east_relay")
	if chosen == RELAY.SPLIT_SITE:
		if not await verify_split(demo):
			fail("split relay must distinguish stacking at one station from staffing both")
			return
		print("MIRA_CANAL_SPLIT route=%s one_station=1/2 separated=2/2 restored=2/2" % demo.call("path_provider"))
		quit()
		return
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
	# Ordinary first order: drag both spawns then click a bottom-corner tile inside
	# the highlighted region, not a special pixel in its center.
	var spawns: Array[Vector2i] = demo.call("unit_cells")
	await drag_select(demo)
	if demo.call("selected_count") != 2:
		fail("a box around both spawns did not select the two scouts")
		return
	var corner := center + Vector2i(1, 1)
	var group := await group_move(demo, corner)
	var final_cells: Array[Vector2i] = demo.call("unit_cells")
	for visits in group:
		if not visits.has(FIRST_GATE) or not visits.has(SECOND_GATE):
			fail("both scouts must cross the two gates after one relay order")
			return
	if not final_cells.has(corner) or demo.call("relay_feedback") != "Relay complete: 2/2":
		fail("one group order inside the gold zone left %s; final tiles=%s" % [demo.call("relay_feedback"), final_cells])
		return
	var outside := center + Vector2i(3, 0)
	await group_move(demo, outside)
	final_cells = demo.call("unit_cells")
	if not final_cells.has(outside) or demo.call("relay_feedback") != "At relay: 0/2":
		fail("an order outside the zone should stay an ordinary move")
		return
	print("MIRA_CANAL_RELAY first_group_order=corner both_gates=true progress=2/2 outside=0/2")
	demo.get("_orders").call("reset", spawns)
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

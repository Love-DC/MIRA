extends SceneTree
## Reach the actual visible goal using the same mouse input as the game.
const RELAY := preload("res://canal_relay.gd")
const FIRST_GATE := Vector2i(10, 5)
const SECOND_GATE := Vector2i(20, 17)
const STOP := Vector2i(23, 11)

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

func run() -> void:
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
	if demo.call("relay_feedback") != "At relay: 0/2":
		fail("relay did not start incomplete")
		return
	if RELAY.occupied_tiles([RELAY.BEACON, RELAY.BEACON]) != 1:
		fail("two scouts on one tile must not satisfy the relay")
		return
	var first := await move_to(demo, 0, RELAY.BEACON)
	if not first.has(FIRST_GATE) or not first.has(SECOND_GATE) \
			or demo.call("relay_feedback") != "At relay: 1/2":
		fail("one scout did not cross both gates or reached an invalid goal state")
		return
	var second := await move_to(demo, 1, RELAY.BEACON + Vector2i.DOWN)
	if not second.has(FIRST_GATE) or not second.has(SECOND_GATE) \
			or demo.call("relay_feedback") != "Relay complete: 2/2":
		fail("both scouts did not complete the relay")
		return
	var departure := await move_to(demo, 1, STOP)
	if departure.is_empty() or demo.call("relay_feedback") != "At relay: 1/2":
		fail("relay did not update after a scout left")
		return
	var fog_id: String = demo.get("_manifest").get("fog")
	print("MIRA_CANAL_RELAY route=%s fog=%s progress=0/2,1/2,2/2,1/2" %
		[demo.call("path_provider"), fog_id])
	quit()

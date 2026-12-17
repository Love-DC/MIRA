extends SceneTree
## An independent source fixture. No catalog entry, loader or shipped new goal.
const RELAY := preload("res://canal_relay.gd")
const AUTHOR_ZONE := Rect2i(24, 18, 3, 3)
const AUTHOR_CENTER := AUTHOR_ZONE.position + Vector2i.ONE
const WALL_ZONE := Rect2i(19, 18, 3, 3)

func _initialize() -> void:
	run.call_deferred()

func legal_zone(zone: Rect2i, world: Node2D) -> bool:
	if zone.size != RELAY.ZONE.size:
		return false
	for y in range(zone.position.y, zone.end.y):
		for x in range(zone.position.x, zone.end.x):
			if not world.call("is_walkable", Vector2i(x, y)):
				return false
	return true

func score(zone: Rect2i, positions: Array[Vector2i]) -> int:
	# Reuse the shipped distinct-occupancy rule without changing its public scene.
	var translated: Array[Vector2i] = []
	for tile in positions:
		translated.append(tile - zone.position + RELAY.ZONE.position)
	return RELAY.occupied_tiles(translated)

func click(at: Vector2, button: MouseButton) -> void:
	for down in [true, false]:
		var event := InputEventMouseButton.new()
		event.position = at
		event.global_position = at
		event.button_index = button
		event.pressed = down
		root.push_input(event, true)
		await process_frame

func move(world: Node2D, index: int, destination: Vector2i) -> bool:
	var positions: Array[Vector2i] = world.call("unit_cells")
	await click(world.call("tile_center", positions[index]), MOUSE_BUTTON_LEFT)
	await click(world.call("tile_center", destination), MOUSE_BUTTON_RIGHT)
	for _step in range(80):
		world.call("_process", 0.1)
		positions = world.call("unit_cells")
		if positions[index] == destination:
			return true
	return false

func fail(message: String) -> void:
	printerr("MIRA_AUTHOR_RELAY ", message)
	quit(1)

func run() -> void:
	if change_scene_to_file("res://main.tscn") != OK:
		fail("scene could not be opened")
		return
	await process_frame
	await process_frame
	var world := current_scene as Node2D
	if world == null or world.call("unit_cells").size() != 2:
		fail("the real scene did not spawn its scouts")
		return
	world.set_process(false)
	if "--composition" not in OS.get_cmdline_user_args():
		if world.call("relay_feedback") != "":
			fail("the default map picked up an author goal")
			return
		print("MIRA_AUTHOR_RELAY default_goal=absent")
		quit()
		return
	if not legal_zone(AUTHOR_ZONE, world) or legal_zone(WALL_ZONE, world) \
			or legal_zone(Rect2i(-1, 0, 3, 3), world) or AUTHOR_ZONE.intersects(RELAY.ZONE):
		fail("expected a separate legal zone, and rejected blocked and out-of-bounds zones")
		return
	if score(AUTHOR_ZONE, world.call("unit_cells")) != 0 or score(AUTHOR_ZONE, [AUTHOR_CENTER, AUTHOR_CENTER]) != 1:
		fail("invalid starting or overlapping scout score")
		return
	if not await move(world, 0, AUTHOR_CENTER) or score(AUTHOR_ZONE, world.call("unit_cells")) != 1:
		fail("the first scout did not reach the authored relay")
		return
	if not await move(world, 1, AUTHOR_CENTER + Vector2i.DOWN) \
			or score(AUTHOR_ZONE, world.call("unit_cells")) != RELAY.SCOUTS_REQUIRED \
			or RELAY.occupied_tiles(world.call("unit_cells")) != 0:
		fail("the authors' goals were not scored independently")
		return
	print("MIRA_AUTHOR_RELAY route=%s center=%s custom=0/2,1/2,2/2 original=0/2" %
		[world.call("path_provider"), str(AUTHOR_CENTER)])
	quit()

extends SceneTree
## Exercise the actual composed scene and switch routing providers with P.
const START := Vector2i(3, 4)
const GOAL := Vector2i(22, 11)
const FIRST_GATE := Vector2i(10, 5)
const SECOND_GATE := Vector2i(20, 17)
const FIRST_WALL := Vector2i(10, 15)
const SECOND_WALL := Vector2i(20, 5)

func _initialize() -> void:
	run.call_deferred()

func run() -> void:
	if change_scene_to_file("res://main.tscn") != OK:
		fail("Assembly scene did not open")
		return
	await process_frame
	await process_frame
	var demo := current_scene
	if demo == null or demo.get("_terrain") == null:
		fail("Terrain provider was not loaded")
		return
	var terrain: RefCounted = demo.get("_terrain")
	if terrain.get_script().resource_path != "res://canal_world.gd":
		fail("Did not load the shipped canal layout")
		return
	var chunk: Dictionary = terrain.call("build_chunk", terrain.call("chunk_of", FIRST_GATE))
	if chunk.get(FIRST_GATE) != false or chunk.get(Vector2i(10, 4)) != true:
		fail("Chunk occupancy disagrees with the canal gate")
		return
	if not demo.call("is_walkable", FIRST_GATE) or not demo.call("is_walkable", SECOND_GATE) \
			or demo.call("is_walkable", FIRST_WALL) or demo.call("is_walkable", SECOND_WALL):
		fail("The two canals do not have the expected gates and walls")
		return
	for expected in ["grid_astar", "external"]:
		if demo.call("path_provider") != expected:
			fail("Unexpected route provider")
			return
		var route: Array = demo.call("_route", START, GOAL)
		var inaccessible: Array = demo.call("_route", START, FIRST_WALL)
		if route.size() != 38 or route.back() != GOAL or not route.has(FIRST_GATE) \
				or not route.has(SECOND_GATE) or not inaccessible.is_empty():
			fail("Routing did not use both gates or terminate at the correct tile")
			return
		var prior := START
		for cell: Vector2i in route:
			var step := (cell - prior).abs()
			if step.x + step.y != 1 or not demo.call("is_walkable", cell):
				fail("Route left walkable cardinal terrain")
				return
			prior = cell
		print("MIRA_CANAL_ROUTE provider=%s steps=%d" % [expected, route.size()])
		if expected == "grid_astar":
			var key := InputEventKey.new()
			key.keycode = KEY_P
			key.pressed = true
			root.push_input(key)
			await process_frame
	quit()

func fail(message: String) -> void:
	printerr("MIRA_CANAL_ROUTE ", message)
	quit(1)

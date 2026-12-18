# SPDX-License-Identifier: MIT
extends SceneTree

const DESTINATION := Vector2i(28, 4)

func _initialize() -> void:
	run.call_deferred()

func fail(stage: String) -> void:
	print("MIRA_NOISE_TERRAIN_FAILED " + stage)
	quit(1)

func click(world: Node, tile: Vector2i, button: MouseButton, pressed: bool) -> void:
	var event := InputEventMouseButton.new()
	event.position = world.call("tile_center", tile)
	event.button_index = button
	event.pressed = pressed
	world.call("_unhandled_input", event)

func key(world: Node, code: Key) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.pressed = true
	world.call("_unhandled_input", event)

func run() -> void:
	var args := OS.get_cmdline_user_args()
	if change_scene_to_file("res://main.tscn") != OK:
		fail("scene")
		return
	await scene_changed
	var world: Node = current_scene
	if world == null or world.get("_failure") != "" or str(world.call("snapshot_path")).is_empty():
		fail("world")
		return
	world.set_process(false)
	var initial: Array = world.call("unit_cells")
	if initial.size() != 2:
		fail("spawns")
		return
	if "--noise-baseline" in args:
		key(world, KEY_F5)
		if world.get("_status") != "Checkpoint saved in the demo profile.":
			fail("baseline_save")
			return
		print("MIRA_NOISE_BASELINE saved=1")
		quit(0)
		return
	var terrain: Object = world.get("_terrain")
	var manifest: Dictionary = world.get("_manifest")
	if terrain == null or manifest.get("terrain") != "reviewed_noise_ridge":
		fail("provider")
		return
	var bounds: Vector2i = terrain.get("bounds")
	var view: Dictionary = world.get("_draw_terrain")
	var blocked: Dictionary = terrain.get("blocked")
	var bits := ""
	for y in bounds.y:
		for x in bounds.x:
			var tile := Vector2i(x, y)
			var wall := blocked.has(tile)
			if view.get(tile) != wall:
				fail("chunk_content")
				return
			bits += "1" if wall else "0"
	var off_map: Dictionary = terrain.call("build_chunk", Vector2i(-1, 0))
	if view.size() != bounds.x * bounds.y or blocked.is_empty() or not off_map.is_empty():
		fail("chunk_coverage")
		return
	var fingerprint := bits.sha256_text()
	var scout: Vector2i = initial[0]
	if "--noise-read" in args:
		if scout == DESTINATION:
			fail("cold_start_position")
			return
		key(world, KEY_F9)
		var restored: Array = world.call("unit_cells")
		if world.get("_status") != "Checkpoint restored." or restored != [DESTINATION, initial[1]]:
			fail("cold_load")
			return
		print("MIRA_NOISE_READ fingerprint=%s restored=1" % fingerprint)
		quit(0)
		return
	click(world, scout, MOUSE_BUTTON_LEFT, true)
	click(world, scout, MOUSE_BUTTON_LEFT, false)
	click(world, DESTINATION, MOUSE_BUTTON_RIGHT, true)
	var steps := 0
	for i in 128:
		world.call("_process", 0.100)
		var tile: Vector2i = world.call("unit_cells")[0]
		if tile != scout:
			var delta := (tile - scout).abs()
			if delta.x + delta.y != 1 or not bool(world.call("is_walkable", tile)):
				fail("route")
				return
			steps += 1
			scout = tile
		if tile == DESTINATION:
			break
	if world.call("selected_count") != 1 or scout != DESTINATION or steps != 25 or world.call("unit_cells")[1] != initial[1]:
		fail("arrival")
		return
	key(world, KEY_F5)
	if world.get("_status") != "Checkpoint saved in the demo profile.":
		fail("save")
		return
	print("MIRA_NOISE_WRITE fingerprint=%s steps=%d saved=1" % [fingerprint, steps])
	quit(0)

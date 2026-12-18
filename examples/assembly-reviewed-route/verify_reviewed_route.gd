# SPDX-License-Identifier: MIT
extends SceneTree

func _initialize() -> void:
	run.call_deferred()

func click(world: Node, tile: Vector2i, button: MouseButton, press: bool) -> void:
	var event := InputEventMouseButton.new()
	event.position = world.call("tile_center", tile)
	event.button_index = button
	event.pressed = press
	world.call("_unhandled_input", event)

func run() -> void:
	if "--draft-preview" not in OS.get_cmdline_user_args():
		print("MIRA_REVIEWED_ROUTE_PHASE arguments")
		quit(2)
		return
	if change_scene_to_file("res://main.tscn") != OK:
		print("MIRA_REVIEWED_ROUTE_PHASE scene_load")
		quit(1)
		return
	await scene_changed
	var world: Node = current_scene
	if world == null:
		print("MIRA_REVIEWED_ROUTE_PHASE scene_ready")
		quit(1)
		return
	if world.call("path_provider") != "reviewed_relaxation":
		print("MIRA_REVIEWED_ROUTE_PHASE selection")
		quit(1)
		return
	world.set_process(false)
	var provider: Object = world.get("_routes")
	if provider == null:
		print("MIRA_REVIEWED_ROUTE_PHASE registration")
		quit(1)
		return
	var start := Vector2i(0, 0)
	var goal := Vector2i(2, 0)
	var bounds := Vector2i(3, 2)
	var blocked := {Vector2i(1, 0): true}
	var controlled: Array = provider.call("find_route", start, goal, bounds, blocked)
	var reference: Object = (load("res://path_grid.gd") as Script).new()
	var native: Array = reference.call("find_route", start, goal, bounds, blocked)
	var obstacle: bool = controlled == native and controlled == [Vector2i(0, 1), Vector2i(1, 1), Vector2i(2, 1), goal]
	var outside: Array = provider.call("find_route", start, Vector2i(-1, 0), bounds, blocked)
	var impassable: Array = provider.call("find_route", start, Vector2i(1, 0), bounds, blocked)
	var same: Array = provider.call("find_route", start, start, bounds, blocked)
	var sealed: Array = provider.call("find_route", start, goal, bounds, {Vector2i(1, 0): true, Vector2i(1, 1): true})
	var invalid: bool = outside.is_empty() and impassable.is_empty() and same.is_empty() and sealed.is_empty()
	var scouts: Array = world.call("unit_cells")
	if scouts.is_empty():
		print("MIRA_REVIEWED_ROUTE_PHASE scout_setup")
		quit(1)
		return
	var scout: Vector2i = scouts[0]
	var destination := Vector2i(22, 11)
	click(world, scout, MOUSE_BUTTON_LEFT, true)
	click(world, scout, MOUSE_BUTTON_LEFT, false)
	click(world, destination, MOUSE_BUTTON_RIGHT, true)
	var safe: bool = world.call("selected_count") == 1
	var steps: int = 0
	for i in 128:
		world.call("_process", 0.100)
		var tile: Vector2i = world.call("unit_cells")[0]
		if tile != scout:
			var delta: Vector2i = (tile - scout).abs()
			safe = safe and delta.x + delta.y == 1 and bool(world.call("is_walkable", tile))
			steps += 1
			scout = tile
		if tile == destination:
			break
	var arrived: bool = scout == destination
	print("MIRA_REVIEWED_ROUTE obstacle=%d invalid=%d safe=%d arrived=%d steps=%d" % [int(obstacle), int(invalid), int(safe), int(arrived), steps])
	quit(0 if obstacle and invalid and safe and arrived and steps > 0 else 1)

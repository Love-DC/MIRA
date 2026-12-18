extends SceneTree
## Hand-computed fixtures for the shipped interchangeable adapters.
## No upstream files, network access, or pre-existing scene/snapshot state is required.

const ROUTE_ASTAR = preload("res://path_grid.gd")
const ROUTE_EXTERNAL = preload("res://path_external.gd")
const FOG_RADIAL = preload("res://fog_basic.gd")
const FOG_SHADOW = preload("res://fog_shadow.gd")
const MAP = preload("res://grid_world.gd")
const WIRING = preload("res://examples/blocked_cells.gd")
const SNAPSHOT = preload("res://save_json.gd")

var checks := 0
var failures := 0


func _initialize() -> void:
	var catalog: Variant = JSON.parse_string(FileAccess.get_file_as_string("res://components.json"))
	if not catalog is Dictionary or catalog.get("schema") != 1 or not catalog.get("providers") is Dictionary:
		printerr("Expected the shipped schema-1 component catalog.")
		quit(2)
		return

	var providers: Dictionary = catalog["providers"]
	verify_route("grid_astar", ROUTE_ASTAR, providers)
	verify_route("external", ROUTE_EXTERNAL, providers)
	verify_fog("simple_fog", FOG_RADIAL, providers, false)
	verify_fog("shadow_fog", FOG_SHADOW, providers, true)
	verify_data_boundary(providers)
	print("MIRA_ADAPTER_ACCEPTANCE passed=%d/%d" % [checks - failures, checks])
	var recovery_ok := verify_snapshot_recovery()
	quit(0 if failures == 0 and recovery_ok else 1)

func verify_snapshot_recovery() -> bool:
	var checkpoint: RefCounted = SNAPSHOT.new()
	var path := "user://mira-assembly/recovery-test-%d-%d.json" % [OS.get_process_id(), Time.get_ticks_usec()]
	var other := path.replace("recovery-test-", "other-slot-")
	var backup := path + SNAPSHOT.BACKUP_SUFFIX
	var first: Array[Vector2i] = [Vector2i(1, 1), Vector2i(2, 1)]
	var second: Array[Vector2i] = [Vector2i(2, 1), Vector2i(2, 2)]
	var newer: Array[Vector2i] = [Vector2i(4, 4), Vector2i(4, 3)]
	var initial: bool = checkpoint.call("write_snapshot", path, first) == OK and not FileAccess.file_exists(backup)
	var rotated: bool = checkpoint.call("write_snapshot", path, second) == OK and FileAccess.file_exists(backup)
	var current: Dictionary = checkpoint.call("read_snapshot", path)
	var primary: bool = current.get("positions", []) == second and not current.get("recovered", false)
	var corrupt := FileAccess.open(path, FileAccess.WRITE)
	if corrupt == null:
		return false
	corrupt.store_string("invalid test checkpoint")
	corrupt.close()
	var backup_bytes := FileAccess.get_file_as_string(backup)
	var repaired: Dictionary = checkpoint.call("read_snapshot", path)
	var restored: bool = repaired.get("positions", []) == first and repaired.get("recovered", false) \
		and FileAccess.get_file_as_string(path) == "invalid test checkpoint"
	var other_read: Dictionary = checkpoint.call("read_snapshot", other)
	var backup_alias: Dictionary = checkpoint.call("read_snapshot", backup)
	var isolated := not bool(other_read.get("ok", false)) and not bool(backup_alias.get("ok", false))
	var renewed: bool = checkpoint.call("write_snapshot", path, newer) == OK \
		and FileAccess.get_file_as_string(backup) == backup_bytes
	var resumed: Dictionary = checkpoint.call("read_snapshot", path)
	renewed = renewed and resumed.get("positions", []) == newer and not resumed.get("recovered", false)
	DirAccess.remove_absolute(path)
	DirAccess.remove_absolute(backup)
	print("MIRA_SNAPSHOT_RECOVERY prior=%d primary=%d restored=%d isolated=%d renewed=%d" %
		[int(initial and rotated), int(primary), int(restored), int(isolated), int(renewed)])
	return initial and rotated and primary and restored and isolated and renewed


func verify_declaration(id: String, script: Script, providers: Dictionary, capability: String) -> void:
	var actual: Variant = providers.get(id)
	check(matches_v1(actual, capability, script.resource_path.get_file()), id + ": matching provider declaration")


func matches_v1(actual: Variant, capability: String, filename: String) -> bool:
	return actual is Dictionary and actual.get("capability") == capability and actual.get("contract") == 1 \
		and actual.get("script") == filename


func verify_route(id: String, script: Script, providers: Dictionary) -> void:
	verify_declaration(id, script, providers, "routes.cardinal")
	var route: RefCounted = script.new()
	var start := Vector2i(1, 1)
	var goal := Vector2i(3, 1)
	var bounds := Vector2i(5, 5)
	var wall := {Vector2i(2, 0): true, Vector2i(2, 1): true, Vector2i(2, 2): true, Vector2i(2, 3): true}
	# This wall has just one gap, so both algorithms have a unique shortest route.
	var detour: Array[Vector2i] = [
		Vector2i(1, 2), Vector2i(1, 3), Vector2i(1, 4), Vector2i(2, 4),
		Vector2i(3, 4), Vector2i(3, 3), Vector2i(3, 2), Vector2i(3, 1),
	]
	check(route.call("find_route", start, goal, bounds, wall) == detour, id + ": exact shortest detour")
	wall[Vector2i(2, 4)] = true
	check(route.call("find_route", start, goal, bounds, wall).is_empty(), id + ": sealed wall has no route")
	check(route.call("find_route", start, Vector2i(2, 1), bounds, wall).is_empty(), id + ": blocked goal refused")
	check(route.call("find_route", start, Vector2i(5, 1), bounds, wall).is_empty(), id + ": outside goal refused")


func verify_fog(id: String, script: Script, providers: Dictionary, occludes: bool) -> void:
	verify_declaration(id, script, providers, "vision.tiles")
	var fog: RefCounted = script.new()
	var bounds := Vector2i(5, 1)
	var wall := {Vector2i(2, 0): true}
	wall.make_read_only()
	var left: Array[Vector2i] = [Vector2i(1, 0)]
	var right: Array[Vector2i] = [Vector2i(3, 0)]
	var both: Array[Vector2i] = [left[0], right[0]]
	var all_tiles := row_mask(0, 4)
	check(fog.call("visible_tiles", left, bounds, wall) == (row_mask(0, 2) if occludes else all_tiles),
		id + ": exact left-to-right visibility; wall itself is visible")
	check(fog.call("visible_tiles", right, bounds, wall) == (row_mask(2, 4) if occludes else all_tiles),
		id + ": exact mirrored visibility")
	check(fog.call("visible_tiles", both, bounds, wall) == all_tiles, id + ": union of observers")
	check(fog.call("visible_tiles", left, bounds, {}) == all_tiles, id + ": same unobstructed radius")


func verify_data_boundary(providers: Dictionary) -> void:
	var terrain: RefCounted = MAP.new()
	var dense: Dictionary = terrain.call("build_chunk", Vector2i.ZERO)
	var obstacle := Vector2i(2, 1)
	dense[obstacle] = true
	var original := dense.duplicate()
	dense.make_read_only()
	var sparse: Dictionary = WIRING.blocked_cells(dense)
	sparse.make_read_only()
	var start := Vector2i(1, 1)
	var goal := Vector2i(3, 1)
	var bounds := Vector2i(8, 8)

	check(dense.size() == 64 and sparse == {obstacle: true}, "dense chunk: adapt only blocked cells")
	for route_script in [ROUTE_ASTAR, ROUTE_EXTERNAL]:
		var route: RefCounted = route_script.new()
		var actual: Array = route.call("find_route", start, goal, bounds, sparse)
		check(actual.size() == 4 and actual.back() == goal and not actual.has(obstacle),
			route_script.resource_path + ": converted chunk permits detour")
		check(route.call("find_route", start, goal, bounds, dense).is_empty(),
			route_script.resource_path + ": unconverted dense chunk incorrectly blocks the start")
	var shadow: RefCounted = FOG_SHADOW.new()
	var observers: Array[Vector2i] = [start]
	observers.make_read_only()
	var clear: Dictionary = WIRING.blocked_cells(terrain.call("build_chunk", Vector2i.ZERO))
	check(shadow.call("visible_tiles", observers, bounds, clear).has(goal)
		and not shadow.call("visible_tiles", observers, bounds, sparse).has(goal),
		"shadow: converted input distinguishes open sight from an actual obstacle")
	check(dense == original and sparse == {obstacle: true} and observers == [start],
		"producers' dense flags, sparse obstacles and positions remain unchanged")

	var future_route: Dictionary = providers["external"].duplicate()
	future_route["contract"] = 2
	check(not matches_v1(future_route, "routes.cardinal", "path_external.gd"),
		"route: same capability with v2 does not satisfy the v1 consumer")


func row_mask(first: int, last: int) -> Dictionary:
	var cells := {}
	for x in range(first, last + 1):
		cells[Vector2i(x, 0)] = true
	return cells


func check(passed: bool, label: String) -> void:
	checks += 1
	if not passed:
		failures += 1
		printerr(label)

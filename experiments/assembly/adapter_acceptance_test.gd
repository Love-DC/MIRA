extends SceneTree
## Hand-computed fixtures for the shipped interchangeable adapters.
## No upstream files, network access, or scene/snapshot state are required.

const ROUTE_ASTAR = preload("res://path_grid.gd")
const ROUTE_EXTERNAL = preload("res://path_external.gd")
const FOG_RADIAL = preload("res://fog_basic.gd")
const FOG_SHADOW = preload("res://fog_shadow.gd")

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
	print("MIRA_ADAPTER_ACCEPTANCE passed=%d/%d" % [checks - failures, checks])
	quit(0 if failures == 0 else 1)


func verify_declaration(id: String, script: Script, providers: Dictionary, capability: String) -> void:
	var actual: Variant = providers.get(id)
	check(actual is Dictionary and actual.get("capability") == capability and actual.get("contract") == 1
		and actual.get("script") == script.resource_path.get_file(), id + ": matching provider declaration")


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

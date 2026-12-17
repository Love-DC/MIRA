extends SceneTree
## Fixed, headless microbenchmark of the shipped providers. No game-loop claims.

const MAP = preload("res://grid_world.gd")
const ROUTES = {
	"grid_astar": preload("res://path_grid.gd"),
	"gridsearch": preload("res://path_external.gd"),
}
const VISION = {
	"radial": preload("res://fog_basic.gd"),
	"shadow": preload("res://fog_shadow.gd"),
}
const WARMUP := 4
const SAMPLES := 25
const COUNTS := [2, 16, 64]
var errors := 0


func _initialize() -> void:
	var terrain: RefCounted = MAP.new()
	var bounds: Vector2i = terrain.bounds
	var blocked: Dictionary = terrain.blocked.duplicate()
	blocked.make_read_only()
	var starts: Array[Vector2i] = []
	var goals: Array[Vector2i] = []
	for y in range(3, 11):
		for x in range(14, 6, -1):
			starts.append(Vector2i(x, y))
			goals.append(Vector2i(bounds.x - 1, 1 + posmod(y * 3 + x, bounds.y - 2)))
	print("MIRA_ASSEMBLY_BENCH godot=%s map=%sx%s obstacles=%s warmup=%s samples=%s" %
		[Engine.get_version_info()["string"], bounds.x, bounds.y, blocked.size(), WARMUP, SAMPLES])
	for count in COUNTS:
		var observers: Array[Vector2i] = starts.slice(0, count)
		observers.make_read_only()
		var destinations: Array[Vector2i] = goals.slice(0, count)
		measure_routes(observers, destinations, bounds, blocked)
		measure_vision(observers, bounds, blocked)
	var wall := {Vector2i(2, 0): true}
	var left: Array[Vector2i] = [Vector2i(1, 0)]
	var radial: RefCounted = VISION["radial"].new()
	var shadow: RefCounted = VISION["shadow"].new()
	var behind := Vector2i(3, 0)
	check(radial.visible_tiles(left, Vector2i(5, 1), wall).has(behind)
		and not shadow.visible_tiles(left, Vector2i(5, 1), wall).has(behind),
		"wall changes visibility according to selected provider")
	print("MIRA_ASSEMBLY_BENCH errors=%s" % errors)
	quit(0 if errors == 0 else 1)


func measure_routes(starts: Array[Vector2i], goals: Array[Vector2i],
		bounds: Vector2i, blocked: Dictionary) -> void:
	var reference_lengths: Array[int] = []
	for name in ROUTES:
		var provider: RefCounted = ROUTES[name].new()
		var distances: Array[int] = []
		var total := 0
		for i in range(starts.size()):
			var route: Array[Vector2i] = provider.find_route(starts[i], goals[i], bounds, blocked)
			check(valid_route(route, starts[i], goals[i], bounds, blocked),
				"%s: invalid fixture route %s" % [name, i])
			distances.append(route.size())
			total += route.size()
		if reference_lengths.is_empty():
			reference_lengths = distances
		else:
			check(reference_lengths == distances, "route providers disagree on shortest lengths")
		var timings: Array[int] = []
		for sample in range(WARMUP + SAMPLES):
			var tick := Time.get_ticks_usec()
			for i in range(starts.size()):
				provider.find_route(starts[i], goals[i], bounds, blocked)
			if sample >= WARMUP:
				timings.append(Time.get_ticks_usec() - tick)
		report("routes", name, starts.size(), timings, "total_steps=%s" % total)


func measure_vision(observers: Array[Vector2i], bounds: Vector2i, blocked: Dictionary) -> void:
	var sizes := {}
	for name in VISION:
		var provider: RefCounted = VISION[name].new()
		var visible: Dictionary = provider.visible_tiles(observers, bounds, blocked)
		var area := Rect2i(Vector2i.ZERO, bounds)
		for tile: Vector2i in visible:
			check(visible[tile] == true and area.has_point(tile),
				"%s: visibility key outside the world or not true" % name)
		for observer in observers:
			check(visible.has(observer), "%s: observer's own tile missing" % name)
		sizes[name] = visible.size()
		var timings: Array[int] = []
		for sample in range(WARMUP + SAMPLES):
			var tick := Time.get_ticks_usec()
			provider.visible_tiles(observers, bounds, blocked)
			if sample >= WARMUP:
				timings.append(Time.get_ticks_usec() - tick)
		report("vision", name, observers.size(), timings, "visible_cells=%s" % visible.size())
	check(sizes["shadow"] <= sizes["radial"], "shadow mask larger than radial fixture mask")


func valid_route(route: Array[Vector2i], start: Vector2i, goal: Vector2i,
		bounds: Vector2i, blocked: Dictionary) -> bool:
	if route.is_empty() or route.back() != goal:
		return false
	var last := start
	var area := Rect2i(Vector2i.ZERO, bounds)
	for step in route:
		var distance := (step - last).abs()
		if not area.has_point(step) or blocked.has(step) or distance.x + distance.y != 1:
			return false
		last = step
	return true


func report(kind: String, provider: String, units: int, times: Array[int], quality: String) -> void:
	times.sort()
	var p50: int = times[ceili(0.50 * times.size()) - 1]
	var p95: int = times[ceili(0.95 * times.size()) - 1]
	print("%s provider=%s units=%s batch_p50_us=%s batch_p95_us=%s %s" %
		[kind, provider, units, p50, p95, quality])


func check(condition: bool, label: String) -> void:
	if not condition:
		errors += 1
		printerr(label)

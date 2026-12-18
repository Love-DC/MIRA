extends RefCounted
## Grid cache behavior solved against two different topologies at equal dimensions.

static func verify() -> bool:
	var provider: RefCounted = preload("res://path_grid.gd").new()
	var start := Vector2i(1, 1)
	var goal := Vector2i(5, 1)
	var bounds := Vector2i(7, 3)
	var wall := {Vector2i(3, 0): true, Vector2i(3, 2): true}
	var direct: Array[Vector2i] = [Vector2i(2, 1), Vector2i(3, 1), Vector2i(4, 1), goal]
	var first: Array = provider.call("find_route", start, goal, bounds, wall)
	var before: AStarGrid2D = provider.get("_grid")
	var reversed: Array = provider.call("find_route", goal, start, bounds, wall.duplicate())
	var reused: bool = before != null and provider.get("_grid") == before and first == direct \
		and reversed.size() == 4 and reversed.back() == start

	wall[Vector2i(3, 1)] = true
	var sealed: Array = provider.call("find_route", start, goal, bounds, wall)
	var sealed_grid: AStarGrid2D = provider.get("_grid")
	wall.erase(Vector2i(3, 1))
	var reopened: Array = provider.call("find_route", start, goal, bounds, wall)
	var open_again: AStarGrid2D = provider.get("_grid")
	var mutated := sealed.is_empty() and sealed_grid != before and open_again != sealed_grid and reopened == direct

	var another := {Vector2i(3, 0): true, Vector2i(3, 1): true}
	var detour: Array = provider.call("find_route", start, goal, bounds, another)
	var other_grid: AStarGrid2D = provider.get("_grid")
	var distinct: bool = other_grid != open_again and detour.size() == 6 and detour.has(Vector2i(3, 2)) \
		and detour.back() == goal
	var narrower: Array = provider.call("find_route", start, goal, Vector2i(7, 2), another)
	var resized: bool = provider.get("_grid") != other_grid and narrower.is_empty()
	print("MIRA_ASTAR_GRID_CACHE reused=%d mutation=%d same_size_other=%d resized=%d" %
		[int(reused), int(mutated), int(distinct), int(resized)])
	return reused and mutated and distinct and resized
